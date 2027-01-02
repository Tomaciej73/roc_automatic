"""Podział ludzi między wojsko, ulepszenia i produkcję oraz zadania dzienne."""

from collections import Counter
from dataclasses import replace

import pytest
from simulator import run
from test_dynamic import TS, any_dto, city, roster, workplace
from test_eu import wrap
from test_verified import wallet

from rocbot.config import Issue, options
from rocbot.logging.messages import describe
from rocbot.models import Recipe, Research, Snapshot, Upgrade
from rocbot.policies import handover, refusal, shortages, staffing
from rocbot.providers import collections, production, wire
from rocbot.providers.wire import field as f
from rocbot.tasks import ProductionManager, ResearchManager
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
    # Wełny powstaje tyle, ile trzeba na ulepszenie. Potem ludzie wracają na farmy.
    assert actions["produce", "food"] > 3 and actions["produce", "wool"]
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


@pytest.mark.parametrize("coins, food", [(0, 0), (5, 10), (60, 25), (110, 45)])
async def test_shortage_never_stops_the_account(auto, town, store, monkeypatch, coins, food):
    """Gdy surowców brakuje, drogie zlecenia czekają, a darmowe farmy pracują dalej."""
    state, design = town
    poor = state.model_copy(update={"resources": state.resources | {"coins": coins, "food": food}})
    done = await run(auto, poor, design, store, monkeypatch, START, 6)
    names = [op for _, op, *_ in done.log]
    assert "produce" in names and "collect" in names and "train" in names
    assert min(done.state.resources.values()) >= 0
    assert store.db.execute("SELECT COUNT(*) FROM errors").fetchone()[0] == 0


def test_queue_is_filled_as_far_as_money_allows(auto, town):
    state, _ = town

    def sizes(coins, **change):
        money = state.resources | {"coins": coins}
        a = auto.model_copy(update=change)
        found = production.offers(state.model_copy(update={"resources": money}), a, START)
        return [(o.copies, o.cost["coins"]) for o in found if o.target == "wool"]

    assert sizes(3000) == [(3, 150)] and sizes(149) == [(2, 100)] and sizes(10) == [(1, 50)]
    assert sizes(3000, reserves={"coins": 2940}) == [(1, 50)]
    assert sizes(3000, spending={"coins": 100, "food": 900}) == [(2, 100)]


async def test_quiet_city_is_read_every_few_minutes(auto, town, store, monkeypatch):
    state, design = town
    calm = auto.model_copy(update={"cycle_pause": (300, 600)})
    done = await run(calm, state, design, store, monkeypatch, START, 8)
    assert done.state.squad_slots["b"] == {"0": 8, "1": 8}
    writes = sum(op != "ulepszono" for _, op, *_ in done.log)
    # Poza odczytami po zapisach najwyżej jeden na 5 minut.
    assert done.cycles <= 2 * writes + 8 * 12 + 1


def study(state, points, stock, **change):
    cost = {"research_points": 15, "coins": 100} | change
    row = dict(name="Technology_A", cost=cost, points=points)
    values = state.model_dump()
    values["research"] = [row]
    values["resources"] |= {"research_points": stock}
    return Snapshot.model_validate(values)


def test_research_is_paid_in_parts_then_unlocked(auto, town):
    a = auto.model_copy(update={"do_research": True, "research_priority": ("AUTO",)})
    state, _ = town
    now = START

    def found(s):
        return [*collections.points(s, a), *collections.unlocks(s)]

    def only(s):
        return [(o.operation, o.cost) for o in found(s)]

    assert only(study(state, 3, 10)) == [("invest", {"research_points": 10})]
    assert only(study(state, 10, 10)) == [("invest", {"research_points": 5})]
    assert only(study(state, 3, 0)) == [] and only(study(state, 15, 1)) == [
        ("unlock", {"coins": 100})
    ]
    assert only(study(state, 15, 1, silk=5)) == []
    before = study(state, 3, 10)
    (offer,) = found(before)
    proof = collections.evidence(wrap(b"VoidResponse", b""), offer, before, None)
    for after, good in ((study(state, 13, 0), True), (study(state, 12, 0), False)):
        assert bool(collections.verify(offer, proof, after, None)) is good
    gems = wrap(b"InventoryUpdateDTO", wallet(4, b"premium"))
    with pytest.raises(ProtocolError):
        collections.evidence(wrap(b"VoidResponse", b"") + gems, offer, before, None)
    assert collections.body(offer, f(1, now), None) == f(1, b"Technology_A") + f(3, f(1, now)) + f(
        5, 10
    )


def test_incident_goes_from_people_to_reward(auto, town):
    state, _ = town
    row = dict(serial=7, name="Incident_X", state=0, spawned=START, gone=START + 3600)
    row |= dict(duration=120, workers=4)

    def only(now, timer=START, **change):
        values = state.model_dump() | {"city_serial": 9, "spawn_timer": timer}
        values["incident_rows"] = [row | change]
        return [
            (o.operation, o.workers)
            for o in collections.incidents(Snapshot.model_validate(values), now)
        ]

    assert only(START + 10) == [("solve_incident", 4)]
    assert only(START + 10, workers=0) == [] and only(START + 3590) == []
    assert only(START + 60, state=1, started=START) == []
    assert only(START + 120, state=1, started=START) == [("collect_incident", 0)]
    assert only(START + 60, state=2, started=START) == [("collect_incident", 0)]
    assert only(START + 5500, state=1, started=START + 5490) == [("spawn_incident", 0)]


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


def with_wonders(state, have, *wonders, player=99):
    """Badanie z 3 z 15 punktów i cuda podane jako (nazwa, zapłacone, wolne skrzynie po 3)."""
    values = study(state, 3, have).model_dump() | {"player": player}
    values["wonders"] = [
        dict(name=name, level=4, crate="Crate_4_1", price=3, paid=paid, left=left)
        for name, paid, left in wonders
    ]
    return Snapshot.model_validate(values)


@pytest.mark.parametrize(
    "queue, have, left, expected",
    [
        ("badania", 7, 5, [("invest", 7)]),
        ("cud świata", 7, 5, [("contribute", 6)]),
        ("cud świata, badania", 7, 5, [("contribute", 6)]),
        ("badania, cud świata", 7, 5, [("invest", 7)]),
        # Za mało na skrzynię: bot zbiera dalej, bo cud jest pierwszy.
        ("cud świata, badania", 2, 5, []),
        # Cud ma komplet skrzyń, więc punkty dostaje następny cel.
        ("cud świata, badania", 7, 0, [("invest", 7)]),
        ("cud świata", 7, 0, []),
        ("Wonder_A, badania", 7, 1, [("contribute", 3)]),
        ("Wonder_Inny, Technology_A", 7, 5, [("invest", 7)]),
        ("Technology_Inna, cud świata", 7, 5, [("contribute", 6)]),
        ("", 7, 5, []),
    ],
)
def test_points_follow_the_configured_queue(auto, town, queue, have, left, expected):
    chosen = options({"punkty_badań": queue, "prowadź_badania": "TAK"})
    chosen["research_priority"] = "AUTO"
    a = type(auto).model_validate(auto.model_dump() | chosen)
    state = with_wonders(town[0], have, ("Wonder_A", 20, left))
    found = list(collections.points(state, a))
    assert [(o.operation, o.cost["research_points"]) for o in found] == expected
    assert all(
        refusal(a.model_copy(update={"spending": {}}), state, o, START) is None for o in found
    )
    picked = ResearchManager().select(a, state.model_copy(update={"offers": found}))
    assert [o.operation for o in picked] == [name for name, _ in expected]


def test_research_outside_priorities_does_not_hold_points(auto, town):
    state = with_wonders(town[0], 7, ("Wonder_A", 20, 5))
    change = {"do_research": True, "research_priority": ("Technology_B",)}
    a = auto.model_copy(update=change | {"points_to": ("research", "wonder")})
    assert [o.operation for o in collections.points(state, a)] == ["contribute"]
    named = a.model_copy(update={"points_to": ("Technology_A", "wonder")})
    assert [o.operation for o in collections.points(state, named)] == ["invest"]


@pytest.mark.parametrize("queue", ["cud", "badania, badania", "premium", "Technology_A; x"])
def test_wrong_queue_is_explained(auto, queue):
    with pytest.raises((Issue, ValueError)):
        type(auto).model_validate(auto.model_dump() | options({"punkty_badań": queue}))


def test_reserved_points_stay(auto, town):
    a = auto.model_copy(update={"points_to": ("wonder",), "reserves": {"research_points": 4}})
    (offer,) = collections.points(with_wonders(town[0], 8, ("Wonder_A", 0, 9)), a)
    assert offer.quantity == 1


def test_wonder_contribution_request_and_proof(auto, town):
    a = auto.model_copy(update={"points_to": ("wonder",)})
    before = with_wonders(town[0], 7, ("Wonder_B", 0, 9), ("Wonder_A", 20, 3))
    # Najpierw cud, któremu brakuje najmniej.
    (offer,) = collections.points(before, a)
    assert (offer.target, offer.quantity) == ("Wonder_A", 2)
    ts = f(1, START)
    expected = f(1, 99) + f(2, b"Wonder_A") + f(3, b"Crate_4_1") + f(4, ts) + f(5, 2)
    assert collections.body(offer, ts, None, before) == expected
    proof = collections.evidence(wrap(b"VoidResponse", b""), offer, before, None)
    for paid, good in ((22, True), (21, False)):
        after = with_wonders(town[0], 1, ("Wonder_A", paid, 23 - paid))
        assert bool(collections.verify(offer, proof, after, None)) is good
    assert not collections.verify(offer, proof, with_wonders(town[0], 1), None)
    assert "player" not in before.model_dump() and "player=" not in repr(before)


def wants(state, cost, step=1, name="Technology_New"):
    row = Research(name=name, cost=cost, step=step)
    return state.model_copy(update={"research": [row]} if step == 1 else {"research_later": [row]})


def test_shortages_cover_army_upgrades_and_research(town):
    state, _ = town
    rich = state.model_copy(update={"resources": {"coins": 10**6, "food": 10**6, "wool": 20}})
    assert shortages(rich) == {}
    now = shortages(wants(rich, {"wool": 10, "research_points": 9}))
    # Ulepszenie domu zabiera 15, badanie 10, a w magazynie jest 20.
    assert now["wool"][:2] == (1, 5) and "research_points" not in now
    later = shortages(wants(rich, {"wool": 30}, step=3))
    assert later["wool"] == (3, 25, 25 / 45, "Technology_New")


def test_upgrade_waiting_for_research_is_planned(town):
    state, _ = town
    grow = {b.uid: b for b in state.buildings}["h"]
    plan = grow.upgrade.model_copy(update={"research": ["Technology_New"]})
    rest = [b for b in state.buildings if b.uid != "h"]
    blocked = state.model_copy(
        update={"buildings": [*rest, grow.model_copy(update={"upgrade": plan})]}
    )
    assert "wool" not in shortages(blocked)
    assert shortages(wants(blocked, {}, step=2))["wool"][:2] == (3, 15)


def test_people_move_to_the_missing_good(auto, town):
    state, _ = town
    busy = wants(state, {"wool": 100}).model_copy(
        update={
            "resources": {"coins": 10**6, "food": 10**6, "wool": 0, "premium": 0},
            "production": [
                dict(
                    uid=uid,
                    name=PLANS[FARM][1].name,
                    recipe=PLANS[FARM][1].name,
                    serial=i,
                    end=None,
                    workers=4,
                )
                for i, uid in enumerate(("f1", "f2"), 1)
            ],
            "assignments": {"f1": 4, "f2": 4},
            "worker_releases": {"f1": START + 900, "f2": START + 300},
            "workers": 1,
        }
    )
    busy = Snapshot.model_validate(busy.model_dump())
    lacking = shortages(busy)
    held, wanted = handover(auto, busy, lacking, START)
    assert held == {"f2"} and wanted[1] == START + 300
    # Wolni ludzie, brak pieniędzy, limit albo zapas towaru: farmy pracują bez przerwy.
    none = (set(), None)
    assert handover(auto, busy.model_copy(update={"workers": 3}), lacking, START) == none
    poor = busy.model_copy(update={"resources": busy.resources | {"coins": 0}})
    assert handover(auto, poor, shortages(poor), START) == none
    limited = auto.model_copy(update={"spending": {"coins": 1}})
    assert handover(limited, busy, lacking, START) == none
    full = busy.model_copy(update={"resources": dict.fromkeys(busy.resources, 10**6)})
    assert handover(auto, full, shortages(full), START) == none


async def test_research_good_is_produced_until_there_is_enough(auto, town, store, monkeypatch):
    state, design = town
    rich = state.resources | {"coins": 50000, "food": 20000}
    need = wants(
        state.model_copy(update={"resources": rich, "workers": 4, "total_workers": 4}), {"wool": 90}
    )
    done = await run(auto, need, design, store, monkeypatch, START, 12)
    assert done.state.resources["wool"] >= 90
    assert any(op == "produce" and target == "food" for _, op, target, _ in done.log)


def test_later_research_has_steps_and_own_goods():
    plans = {
        "A": ((), {"coins": 1}, []),
        "B": (("A",), {"DYN|Good1": 5}, ["Region_1"]),
        "C": (("B",), {"DYN|Good1": 7}, []),
        "X": (("missing",), {"coins": 9}, []),
    }
    rows = wire.open_research({"A": 2}, {"B": {"research_points": 3}}, plans, {"DYN|Good1": "wool"})
    assert [(r["name"], r["step"], r["cost"], r["points"]) for r in rows] == [
        ("B", 1, {"wool": 5}, 3),
        ("C", 2, {"wool": 7}, 0),
    ]


def test_shortage_and_nothing_to_do_are_explained():
    def text(**row):
        return describe({"module": "ProductionManager", "details": {}} | row, None)

    rows = [
        dict(item="wool", missing=5, goal="Technology_New", made=True),
        dict(item="deben", missing=250, goal="Technology_New", made=False),
    ]
    line = text(operation="needs", result="analyzed", details={"needs": rows})
    assert "wool 5 na Technology_New," in line
    assert "deben 250 na Technology_New (miasto tego nie produkuje)" in line
    assert "ic do zrobienia" in text(operation="task", result="nothing")
    version = dict(client_version="9.9.9", supported="1.153.0", changes=["A: b"], count=3)
    stop = text(operation="game_version", result="version_changed", details=version)
    assert "9.9.9 zmienia format (A: b i 2 innych). Wstrzymuję zlecenia" in stop
    good = text(operation="game_version", result="version_compatible", details=version)
    assert "zgodna" in good and "Wstrzymuję" not in good


def farms(state, recipes, queues, bonus=None, workers=0):
    """Farmy z podanymi recepturami. queues: budynek -> receptura trwającej kolejki."""
    places = []
    for b in state.buildings:
        if b.uid in ("f1", "f2"):
            change = {"recipes": recipes, "bonus": (bonus or {}).get(b.uid, 0)}
            places.append(b.model_copy(update=change))
    jobs = [
        dict(uid=uid, name=r.name, recipe=r.name, serial=i, position=0, duration=r.duration)
        | dict(start=START - 10, end=START + r.duration, ready=False, workers=4)
        for i, (uid, r) in enumerate(queues.items(), 1)
    ]
    change = {
        "buildings": places,
        "production": jobs,
        "assignments": dict.fromkeys(queues, 4),
        "worker_releases": {uid: START + r.duration for uid, r in queues.items()},
        "workers": workers,
        "total_workers": workers + 4 * len(queues),
    }
    return Snapshot.model_validate(state.model_copy(update=change).model_dump())


TIMES = [
    recipe(FARM, "food", 120, 4, 240, {}, n=2),
    recipe(FARM, "food", 600, 4, 1000, {}, n=3),
    recipe(FARM, "food", 3600, 4, 4600, {}, n=4),
]


def test_queue_moves_to_the_most_profitable_time(auto, town):
    state, _ = town
    short, middle, long = TIMES

    def held(a=auto, **queues):
        busy = farms(state, TIMES, queues)
        return handover(a, busy, shortages(busy), START)[0]

    # 10 minut daje na godzinę więcej niż 60. Kolejka 3 x 2 minuty nie wystarcza do odczytu.
    assert held(f1=long, f2=middle) == {"f1"}
    assert held(f1=middle, f2=middle) == set() == held(f1=short, f2=middle)
    # Ręczna kolejność czasów pozostaje ważniejsza.
    chosen = auto.model_copy(update={"production_minutes": (60, 10)})
    assert held(chosen, f1=long, f2=long) == set()


def test_people_move_to_the_farm_with_a_higher_bonus(auto, town):
    state, _ = town
    middle = TIMES[1]

    def held(bonus, workers=0):
        busy = farms(state, TIMES, {"f1": middle}, bonus, workers)
        return handover(auto, busy, shortages(busy), START)

    assert held({"f2": 100}) == ({"f1"}, None)
    assert held({}) == held({"f1": 100}) == (set(), None)
    # Starczy ludzi na obie farmy, więc żadna nie musi kończyć.
    assert held({"f2": 100}, workers=4) == (set(), None)


async def test_long_queue_is_replaced_without_idle_time(auto, town, store, monkeypatch):
    state, design = town
    busy = farms(state, TIMES, {"f1": TIMES[2]})
    busy = busy.model_copy(update={"buildings": busy.buildings[:1]})
    done = await run(auto, busy, design, store, monkeypatch, START, 6)
    made = [(t, cost) for t, op, target, cost in done.log if op == "produce" and target == "food"]
    # Kolejka ruszyła 10 s przed startem testu. Nowa zaczyna się zaraz po jej końcu.
    assert START + 3590 <= made[0][0] < START + 3590 + 60
    assert {p.recipe for p in done.state.production} == {TIMES[1].name}


def test_research_waits_for_the_region_on_the_map(town):
    state, _ = town
    row = Research(name="Technology_New", cost={"research_points": 15}, points=15, regions=["R_6"])

    def offered(campaign):
        ready = state.model_copy(update={"research": [row], "campaign": campaign})
        return [o.operation for o in collections.unlocks(ready)]

    # Stan 4 to region odkryty, 5 zdobyty.
    assert offered({"R_6": 4}) == offered({}) == offered(None) == []
    assert offered({"R_6": 5}) == ["unlock"]
    details = {"target": row.name, "regions": ["R_6"]}
    line = describe(
        dict(module="ResearchManager", operation="unlock", result="region_needed", details=details),
        None,
    )
    assert "zdobądź na mapie region R_6" in line


def test_farms_work_when_there_are_people_for_the_army_too(auto, town):
    state, _ = town

    def chosen(workers):
        ready = state.model_copy(update={"workers": workers, "total_workers": workers})
        ready = ready.model_copy(update={"offers": production.offers(ready, auto, START)})
        assert staffing(auto, ready, START)[0].operation == "train"
        return {o.target for o in ProductionManager().select(auto, ready) if o.workers}

    # Wojsko potrzebuje 3 osób, farma 4, warsztat 3.
    assert chosen(3) == chosen(5) == set()
    assert chosen(6) == {"wool"} and chosen(23) == {"food", "wool"}


def test_waiting_people_do_something_short_meanwhile(auto, town, monkeypatch):
    """Farma potrzebuje 4 osób, wolne są 3. Zanim zwolni się czwarta, warsztat zdąży skończyć."""
    monkeypatch.setattr("rocbot.tasks.time", lambda: START)
    state, _ = town
    shop = next(b for b in state.buildings if b.uid == "s")
    places = [b for b in state.buildings if b.uid in ("f1", "s")]
    places.append(shop.model_copy(update={"uid": "s2"}))
    name = PLANS[SHOP][0].name

    def chosen(release):
        job = dict(uid="s", name=name, recipe=name, serial=1, position=0, duration=600)
        job |= dict(start=release - 600, end=release, ready=False, workers=3)
        rich = state.resources | {"wool": 10**4, "coins": 10**6, "food": 10**6}
        change = dict(buildings=places, production=[job], assignments={"s": 3}, workers=3)
        change |= dict(total_workers=6, worker_releases={"s": release}, resources=rich)
        busy = Snapshot.model_validate(state.model_copy(update=change).model_dump())
        busy = busy.model_copy(update={"offers": production.offers(busy, auto, START)})
        return [o.uid for o in ProductionManager().select(auto, busy)]

    # Trzy zlecenia po 10 minut. Kolejka s nie jest uzupełniana, bo jej ludzie pójdą na farmę.
    assert chosen(START + 3600) == ["s2"] and chosen(START + 500) == []
