"""Budynki, jednostki i towary spoza listy w kodzie. Wszystko pochodzi z katalogu gry."""

import pytest
from test_dynamic import LOCATION, TS, any_dto, city, design, job, roster, workplace
from test_eu import wrap
from test_verified import wallet

from rocbot import config
from rocbot.providers import collections, production
from rocbot.providers.wire import field as f
from rocbot.validation import ProtocolError

HOME = "Building_NewEra_Home_Average_7"
TAILOR = "Building_NewEra_Workshop_Tailor_2"
ARCHERS = "Building_NewEra_Barracks_HeavyInfantry_4"
UNIT = b"Unit_NewEra_Player_Guards"


@pytest.fixture
def enabled(account):
    return account.model_copy(
        update={
            "empty_barracks": True,
            "collect_units": True,
            "finish_upgrades": True,
            "spending": "AUTO",
            "army_priority": ("AUTO",),
        }
    )


def goods(name, amount):
    return f(1, name) + f(2, amount % 2**64)


def part(building, kind, extra, n=1):
    team = f(14, any_dto(b"WorkerBehaviourDTO", f(3, f(1, 2) + f(4, f(1, 2))))) if kind else b""
    data = f(1, f"Production{n}_{building}".encode()) + f(2, kind) + f(5, f(1, 600))
    return f(5, any_dto(b"ProductionComponentDTO", data + f(6, f(1, 600)) + team + extra))


def upgrade(target):
    return f(5, any_dto(b"UpgradeComponentDTO", f(1, b"Upgrade_x") + f(2, target.encode())))


def barracks_design(*cost):
    price = b"".join(f(8, goods(name, -amount)) for name, amount in cost)
    return design(ARCHERS, 5, part(ARCHERS, 3, f(10, f(1, UNIT) + f(2, 8)) + price))


def squad(amount, position=0):
    place = f(2, LOCATION) + f(3, position)
    return wrap(b"UnitSquadDTO", f(1, UNIT) + f(2, amount) + f(3, place) + f(5, 800 + position))


def test_new_home_gives_coins(enabled):
    from rocbot.protocol.names import ProductionComponentDTO as P

    extra = f(P.AUTO, 1) + f(P.PRODUCED_RESOURCES, goods(b"coins", 8130))
    catalog = design(HOME, 8, part(HOME, 0, extra))
    started = job(f"Production1_{HOME}", 0, 21600)
    state, people = production.prepare(
        city(workplace(HOME, 8, 1, started)), catalog, enabled, 50000
    )
    (offer,) = state.offers
    assert (offer.operation, offer.target, offer.workers) == ("collect", "coins", 0)
    now = f(1, 50000)
    row = f(1, 1) + f(2, f"Production1_{HOME}".encode()) + f(3, now) + f(14, 21600)
    reply = wrap(b"VoidResponse", b"") + wrap(b"BuildingDTO", workplace(HOME, 8, 1, f(6, row)))
    reply += wrap(b"InventoryUpdateDTO", wallet(20500, b"coins"))
    assert production.evidence(reply, offer, state, now, people=people)


def test_new_workshop_goods_are_collected_but_not_ordered(enabled):
    extra = f(8, goods(b"coins", -1000)) + f(15, f(2, goods(b"wool", 10)))
    catalog = design(TAILOR, 3, part(TAILOR, 1, extra))
    done = f(1, 9) + f(2, f"Production1_{TAILOR}".encode()) + f(3, TS) + f(7, 1) + f(14, 600)
    stock = wrap(b"InventoryUpdateDTO", wallet(3, b"wool"))
    state, _ = production.prepare(
        city(workplace(TAILOR, 3, 2, f(6, done))) + stock, catalog, enabled, 9000
    )
    assert [(o.operation, o.target) for o in state.offers] == [("collect", "wool")]
    empty, _ = production.prepare(city(workplace(TAILOR, 3, 2)) + stock, catalog, enabled, 9000)
    assert not empty.offers


@pytest.mark.parametrize(
    "squads, sizes, coins",
    [(b"", [8, 8], 2000), (squad(8) + squad(7, 1), [1], 125), (squad(3), [8, 5], 1625)],
    ids=["od_zera", "uzupełnienie", "oba_rodzaje"],
)
def test_new_unit_is_trained_and_refilled(enabled, squads, sizes, coins):
    catalog = barracks_design((b"coins", 1000), (b"food", 600))
    data = city(workplace(ARCHERS, 5, 2)) + squads
    state, people = production.prepare(data, catalog, enabled, 5000)
    (offer,) = state.offers
    assert (offer.target, offer.training_sizes) == (UNIT.decode(), sizes)
    assert offer.cost["coins"] == coins
    assert production.body(offer, people, TS)
    jobs = b"".join(job(offer.recipe, i, 600, n) for i, n in enumerate(sizes))
    building = workplace(ARCHERS, 5, 2, jobs)
    food = 10000 - offer.cost["food"]
    reply = wrap(b"VoidResponse", b"") + wrap(b"WorkersPush", roster(2, assigned=2))
    reply += wrap(b"BuildingDTO", building)
    reply += wrap(b"InventoryUpdateDTO", wallet(food) + wallet(20000 - coins, b"coins"))
    proof = production.evidence(reply, offer, state, TS, people=people)
    after, _ = production.prepare(
        city(building, 2, food=food, coins=20000 - coins) + squads, catalog, enabled, 5001
    )
    assert production.verify(offer, proof, after).outcome == "confirmed"
    # Gotowe jednostki też są rozpoznawane bez wpisu w kodzie.
    ready = f(6, f(1, 5) + f(2, offer.recipe.encode()) + f(3, TS) + f(7, 1) + f(10, 1) + f(14, 600))
    done, _ = production.prepare(
        city(workplace(ARCHERS, 5, 2, ready)) + squads, catalog, enabled, 9000
    )
    (collect,) = collections.offers(done, enabled, None, 9000)
    assert (collect.operation, collect.target) == ("collect_units", UNIT.decode())
    assert collections.body(collect, TS, None)


@pytest.mark.parametrize(
    "cost",
    [
        [(b"coins", 1000), (b"premium", 5)],
        [(b"coins", 1000), (b"DYN|NewEra_Good1", 5)],
        [(b"coins", 1000), (b"silk", 5)],
        [],
    ],
    ids=["klejnoty", "towar_zależny", "brak_salda", "bez_ceny"],
)
def test_training_needs_a_known_payable_price(enabled, cost):
    data = city(workplace(ARCHERS, 5, 2))
    assert not production.prepare(data, barracks_design(*cost), enabled, 5000)[0].offers


def test_training_can_cost_other_goods(enabled):
    catalog = barracks_design((b"coins", 1000), (b"silk", 5))
    data = city(workplace(ARCHERS, 5, 1)) + wrap(b"InventoryUpdateDTO", wallet(50, b"silk"))
    (offer,) = production.prepare(data, catalog, enabled, 5000)[0].offers
    assert offer.cost == {"coins": 1000, "silk": 5}


def test_upgrade_target_comes_from_catalogue(enabled):
    after = HOME[:-1] + "8"
    catalog = design(HOME, 8, upgrade(after))
    row = f(1, 5) + f(2, f"Upgrade_{HOME}".encode()) + f(3, 1) + f(4, TS) + f(6, f(1, 6000))
    data = city(workplace(HOME, 8, 1) + f(10, row))
    state, people = production.prepare(data, catalog, enabled, 7000)
    (offer,) = collections.offers(state, enabled, None, 7000)
    assert (offer.operation, offer.target, offer.level) == ("finish_upgrade", after, 9)
    push = wrap(b"WorkersPush", roster(2))
    fresh = workplace(after, 9, 1, job(f"Production1_{after}", 0, 600))
    assert collections.evidence(push + wrap(b"BuildingDTO", fresh), offer, state, None, people)
    other = workplace(after, 9, 1, job("Production1_Inny", 0, 600))
    with pytest.raises(ProtocolError):
        collections.evidence(push + wrap(b"BuildingDTO", other), offer, state, None, people)


@pytest.mark.parametrize(
    "raw, expected", [("AUTO", "AUTO"), (" auto ", "AUTO"), ('{"a":5}', {"a": 5})]
)
def test_spending_setting(account, raw, expected):
    values = account.model_dump() | {"spending": raw}
    assert config.Account.model_validate(values).spending == expected
