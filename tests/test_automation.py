"""Podział ludzi między wojsko, ulepszenia i produkcję oraz zadania dzienne."""

from collections import Counter
from dataclasses import replace

import pytest
from simulator import run
from test_dynamic import TS, any_dto, city, roster, workplace
from test_eu import wrap
from test_verified import wallet

from rocbot.models import Recipe, Snapshot, Upgrade
from rocbot.policies import staffing
from rocbot.providers import collections, production, wire
from rocbot.providers.wire import field as f
from rocbot.validation import ProtocolError

AGE = "Building_NewEra_"
FARM, SHOP = AGE + "Farm_Rural_1", AGE + "Workshop_Tailor_1"
ARMY, HOME = AGE + "Barracks_Ranged_1", AGE + "Home_Small_1"
START = 1_800_000_000


def recipe(name, target, seconds, people, quantity, cost=None, unit=None, n=2):
    return Recipe(
        name=f"Production{n}_{name}",
        target=target,
        duration=seconds,
        workers=people,
        quantity=quantity,
        cost=cost,
        unit=unit,
    )


PLANS = {
    FARM: [recipe(FARM, "food", 120, 4, 100, {}), recipe(FARM, "food", 3600, 4, 900, {}, n=3)],
    SHOP: [recipe(SHOP, "wool", 600, 3, 10, {"coins": 50, "food": 20})],
    ARMY: [recipe(ARMY, "units", 300, 3, 8, {"coins": 80, "food": 40}, "Unit_New")],
    HOME: [recipe(HOME, "coins", 21600, 0, 4000, n=1)],
}


@pytest.fixture
def auto(account):
    names = ("ResourceCollector", "ProductionManager", "ConstructionManager", "ArmyManager")
    switches = ("empty_farms", "empty_barracks", "collect_units", "workshops", "start_upgrades")
    return account.model_copy(
        update=dict.fromkeys(switches, True)
        | dict.fromkeys(
            ("production_priority", "army_priority", "construction_priority"), ("AUTO",)
        )
        | {"modules": names, "spending": "AUTO", "worker_reserve": 0, "min_interval": 3}
    )


@pytest.fixture
def town():
    """Dwie farmy, warsztat, puste koszary i dom gotowy do ulepszenia. Ludzi jest za mało."""
    after = HOME[:-1] + "2"
    grow = Upgrade(to=after, duration=900, workers=1, cost={"coins": 500, "wool": 15})
    places = [("f1", FARM), ("f2", FARM), ("s", SHOP), ("b", ARMY), ("h", HOME)]
    buildings = [
        dict(
            uid=uid,
            name=name,
            level=1,
            x=i * 5,
            y=0,
            culture=0,
            slots=1 if name == HOME else 2 if name == ARMY else 3,
            recipes=PLANS[name],
            upgrade=grow if name == HOME else None,
        )
        for i, (uid, name) in enumerate(places)
    ]
    coins = dict(uid="h", name=PLANS[HOME][0].name, recipe=PLANS[HOME][0].name, serial=1)
    coins |= dict(start=START - 100, end=START + 21500, duration=21600, ready=False, workers=None)
    state = Snapshot.model_validate(
        dict(
            city="City_Capital",
            buildings=buildings,
            resources={"coins": 3000, "food": 1000, "premium": 5, "wool": 0},
            workers=9,
            total_workers=9,
            assignments={},
            production=[coins],
            technologies={},
            squad_slots={"b": {}},
        )
    )
    done = [recipe(after, "coins", 21600, 0, 5000, n=1)]
    bare = wire.Definition(1, 1, None, False)
    return state, {after: replace(bare, recipes=tuple(done), level=2)}


async def test_day_in_a_town_without_any_manual_choice(auto, town, store, monkeypatch):
    state, design = town
    done = await run(auto, state, design, store, monkeypatch, START, 8)
    actions = Counter((op, target) for _, op, target, _ in done.log)
    assert done.state.squad_slots["b"] == {"0": 8, "1": 8}
    assert actions["train", "Unit_New"] == 1 and actions["upgrade", HOME[:-1] + "2"] == 1
    assert actions["produce", "food"] > 3 and actions["produce", "wool"] > 3
    assert actions["collect", "coins"] and done.state.resources["premium"] == 5
    first = {op: next(t for t, name, *_ in done.log if name == op) for op in ("train", "produce")}
    # Wojsko ma pierwszeństwo, a reszta ludzi nie czeka bezczynnie.
    assert first["train"] - START < 60 and first["produce"] - START < 60 + 3600
    assert store.db.execute("SELECT COUNT(*) FROM errors").fetchone()[0] == 0


async def test_busy_people_are_released_for_the_army(auto, town, store, monkeypatch):
    state, design = town
    # Najpierw pełne koszary i praca, potem strata wojska w bitwie.
    full = state.model_copy(update={"squad_slots": {"b": {"0": 8, "1": 8}}})
    busy = await run(auto, full, design, store, monkeypatch, START, 2)
    assert not any(op == "train" for _, op, *_ in busy.log) and busy.state.workers < 3
    lost = busy.state.model_copy(update={"squad_slots": {"b": {"0": 8, "1": 3}}})
    later = await run(auto, lost, design, store, monkeypatch, START + 7200, 6)
    assert later.state.squad_slots["b"] == {"0": 8, "1": 8}
    (when, cost) = next((t, cost) for t, op, _, cost in later.log if op == "train")
    assert cost == {"coins": 50, "food": 25}
    assert any(op == "produce" and t > when for t, op, *_ in later.log)


def crowded(state, offers, workers=1, assignments=None, releases=None):
    people = assignments or {"f1": 4, "f2": 4}
    return state.model_copy(
        update=dict(
            offers=offers,
            workers=workers,
            assignments=people,
            worker_releases=releases or {"f1": START + 900, "f2": START + 300},
        )
    )


def test_only_needed_queues_are_left_to_finish(auto, town):
    state, _ = town
    offers = production.offers(state.model_copy(update={"workers": 9}), auto, START)
    train = [o for o in offers if o.operation == "train"]
    task, held = staffing(auto, crowded(state, train), START)
    assert task == train[0] and held == {"f2"}
    # Wolnych ludzi wystarcza, więc nie trzeba niczego wstrzymywać.
    assert staffing(auto, crowded(state, train, workers=3), START) == (train[0], set())
    # Gdy nikt się nie zwolni, produkcja nie może czekać bez końca.
    stuck = crowded(state, train, workers=0, releases={"f1": START + 9}, assignments={"f1": 1})
    assert staffing(auto, stuck, START) == (None, set())
    poor = crowded(state, train).model_copy(update={"resources": {"coins": 1, "food": 1}})
    assert staffing(auto, poor, START) == (None, set())


def test_busy_building_finishes_before_its_upgrade(auto, town):
    state, _ = town
    grow = Upgrade(to=SHOP[:-1] + "2", duration=60, workers=2, cost={"coins": 5})
    buildings = [
        b.model_copy(update={"upgrade": grow if b.uid == "s" else None}) for b in state.buildings
    ]
    job = state.production[0].model_copy(update={"uid": "s", "recipe": PLANS[SHOP][0].name})
    busy = state.model_copy(
        update=dict(buildings=buildings, production=[job], worker_releases={"s": START + 600})
    )
    (offer,) = collections.upgrades(busy, START)
    assert offer.available_at == START + 600
    task, held = staffing(auto, busy.model_copy(update={"offers": [offer]}), START)
    assert task == offer and held == {"s"}


@pytest.mark.parametrize(
    "change, allowed",
    [
        ({}, True),
        ({"research": ["Technology_X"]}, False),
        ({"goods": ["silk"]}, False),
        ({"cost": {"coins": 5, "silk": 1}}, False),
        ({"cost": None}, False),
        ({"workers": 0}, False),
    ],
)
def test_upgrade_needs_everything_the_game_asks_for(town, change, allowed):
    state, _ = town
    plan = state.buildings[4].upgrade.model_copy(update=change)
    home = state.buildings[4].model_copy(update={"upgrade": plan})
    found = list(collections.upgrades(state.model_copy(update={"buildings": [home]}), START))
    assert bool(found) is allowed


def upgrade_part(name, *changes):
    from rocbot.protocol.names import ActionComponentDTO as A
    from rocbot.protocol.names import RequiredWorkersDTO
    from rocbot.protocol.names import UpgradeComponentDTO as U

    start = b"".join(f(A.RESOURCE_CHANGES, f(1, k) + f(2, 2**64 - v)) for k, v in changes)
    return f(
        5,
        any_dto(
            b"UpgradeComponentDTO",
            f(U.TARGET, name)
            + f(U.DURATION, f(1, 2100))
            + f(U.START, start)
            + f(U.WORKERS_REQUIRED, f(RequiredWorkersDTO.AMOUNT, 1)),
        ),
    )


def test_upgrade_request_reply_and_next_read(auto):
    from test_dynamic import design

    from rocbot.protocol.names import PlayerDTO, PlayerSpecificDTO

    after = (HOME[:-1] + "2").encode()
    catalog = design(HOME, 7, upgrade_part(after, (b"coins", 5600), (b"DYN|NewEra_Good1", 11)))
    own = f(PlayerSpecificDTO.GOODS, f(1, b"DYN|NewEra_Good1") + f(2, b"silk"))
    extra = wrap(b"PlayerDTO", f(PlayerDTO.PLAYER_SPECIFIC, own))
    extra += wrap(b"InventoryUpdateDTO", wallet(50, b"silk"))
    state, people = production.prepare(city(workplace(HOME, 7, 1)) + extra, catalog, auto, 5000)
    (offer,) = collections.offers(state, auto, None, 5000)
    # Nazwę towaru epoki podaje gra, osobno dla każdego gracza.
    assert offer.cost == {"coins": 5600, "silk": 11} and offer.workers == 1
    assert collections.body(offer, TS, None, state, people)
    begun = f(1, 5) + f(2, f"Upgrade_{HOME}".encode()) + f(3, 1) + f(4, TS)
    building = workplace(HOME, 7, 1) + f(10, begun + f(6, f(1, 7100)))

    def reply(coins, silk=39):
        balances = wallet(coins, b"coins") + wallet(silk, b"silk")
        raw = wrap(b"BuildingDTO", building) + wrap(b"WorkersPush", roster(2, assigned=1))
        return raw + wrap(b"InventoryUpdateDTO", balances)

    # Dom oddaje przy starcie naliczone monety, więc ubywa trochę mniej niż wynosi cena.
    for coins in (14400, 14421):
        proof = collections.evidence(reply(coins), offer, state, None, people, TS)
    for wrong in (reply(14399), reply(20000), reply(14400, 38)):
        with pytest.raises(ProtocolError):
            collections.evidence(wrong, offer, state, None, people, TS)
    fresh, _ = production.prepare(city(building, 1) + extra, catalog, auto, 5010)
    assert collections.verify(offer, proof, fresh, None).end == 7100
    assert not collections.verify(offer, proof, state, None)


def test_finished_daily_task_is_collected(auto):
    a = auto.model_copy(update={"collect_tasks": True})
    goals = wire.Catalog()
    goals.tasks = {"task_1": {"part": 20}, "task_2": {"part": 30}}

    def read(*rows):
        tasks = b"".join(
            f(1, f(2, f(1, b"part") + f(2, n)) + f(4, name.encode())) for name, n in rows
        )
        raw = city(workplace()) + wrap(b"PoolTaskListDTO", tasks)
        return Snapshot.model_validate(wire.startup(raw, "City_Capital", goals))

    # Katalog bez definicji budynków wystarcza, bo liczą się tylko zadania.
    before = read(("task_1", 20), ("task_2", 29), ("nieznane", 99))
    (offer,) = collections.offers(before, a, None, 5000)
    assert offer.target == "task_1" and not list(collections.offers(before, auto, None, 5000))
    proof = collections.evidence(
        wrap(b"VoidResponse", b"") + wrap(b"RewardsReceivedResponse", b""), offer, before, None
    )
    with pytest.raises(ProtocolError):
        collections.evidence(wrap(b"VoidResponse", b""), offer, before, None)
    assert collections.verify(offer, proof, read(("task_2", 29)), None).outcome == "confirmed"
    assert not collections.verify(offer, proof, before, None)
    unknown = before.model_copy(update={"tasks_ready": None})
    assert not collections.verify(offer, proof, unknown, None)
