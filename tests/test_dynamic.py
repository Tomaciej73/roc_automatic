"""Parametry i przejścia zanonimizowane, bez połączenia z grą."""

import asyncio
import struct
import time
from collections import Counter

import httpx
import pytest
from test_collections import ORDER, WORKER, packet, payment
from test_eu import wrap
from test_verified import client, wallet

from rocbot.accounts import Runner
from rocbot.har_events import Observations
from rocbot.logging import diagnostics
from rocbot.logging.messages import describe
from rocbot.models import Snapshot
from rocbot.policies import next_sync, refusal
from rocbot.providers import collections, production, wire
from rocbot.providers.wire import Fields
from rocbot.providers.wire import field as f
from rocbot.tasks import ProductionManager
from rocbot.validation import ProtocolError

FARM = "Building_BronzeAge_Farm_Rural_3"
NEXT = "Building_MinoanEra_Farm_Rural_1"
ARMY = "Building_MinoanEra_Barracks_Infantry_1"
LOCATION = f(1, f(1, b"unit"))
TS = f(1, 5000)


def any_dto(kind, raw):
    return Fields(wrap(kind, raw)).one(1)


def component(building, n, seconds, quantity, people, *, cost=b"", other=None):
    team = f(1, people) + f(4, f(1, people))
    data = (
        f(1, f"Production{n}_{building}".encode())
        + f(2, 3 if "Barracks" in building else 1)
        + f(5, f(1, seconds))
        + f(6, f(1, other or seconds))
        + f(14, any_dto(b"WorkerBehaviourDTO", f(3, team)))
        + cost
    )
    if "Barracks" in building:
        data += f(10, f(1, b"Unit_MinoanEra_Player_CopisWarriors") + f(2, quantity))
    else:
        data += f(15, f(2, f(1, b"food") + f(2, quantity)))
    return f(5, any_dto(b"ProductionComponentDTO", data))


def design_bytes(building, level, *variants):
    th = b"".join(
        f(11, f(1, t) + b"\x11" + struct.pack("<d", boost))
        for t, boost in [(140, 0.25), (270, 0.5), (540, 1.0)]
    )
    row = f(1, building.encode()) + f(3, 4) + f(4, 4) + b"".join(variants) + th + f(12, level)
    return wrap(b"GameDesignResponse", f(2, any_dto(b"BuildingDefinitionDTO", row)))


def design(*args):
    return wire.definitions(design_bytes(*args))


def workplace(name=FARM, level=6, slots=3, jobs=b"", culture=270):
    return (
        f(1, LOCATION)
        + f(2, name.encode())
        + f(11, slots)
        + f(18, level)
        + f(21, f(2, culture))
        + jobs
    )


def roster(tag, count=6, assigned=0):
    return b"".join(
        f(tag, f(1, f(1, str(i).encode())) + (f(3, f(2, f(1, b"unit"))) if i < assigned else b""))
        for i in range(count)
    )


def city(b, assigned=0, count=6, food=10000, coins=20000):
    return wrap(b"CityDTO", f(3, b"City_Capital") + f(4, b) + roster(5, count, assigned)) + wrap(
        b"InventoryDTO", wallet(food) + wallet(coins, b"coins") + wallet(10, b"premium")
    )


def job(recipe, i, seconds, units=0):
    return f(
        6,
        f(1, i + 1)
        + f(2, recipe.encode())
        + f(3, TS if i == 0 else b"")
        + f(6, i)
        + f(10, units)
        + f(14, seconds),
    )


@pytest.fixture
def enabled(account):
    return account.model_copy(
        update={
            "empty_farms": True,
            "debug": True,
            "collect_wonders": True,
            "empty_barracks": True,
            "army_priority": ("AUTO",),
            "spending": {"coins": 5000, "food": 2500},
        }
    )


def farm_design():
    return design(
        FARM,
        6,
        component(FARM, 2, 120, 200, 3),
        component(FARM, 3, 600, 810, 3),
        component(FARM, 4, 3600, 3200, 3),
    )


def test_rural_catalog_priorities_bonus_reserve_and_diagnostics(enabled, monkeypatch):
    s, people = production.prepare(city(workplace()), farm_design(), enabled, 5000)
    assert [(o.duration, o.quantity, o.workers) for o in s.offers] == [
        (120, 300, 3),
        (600, 1215, 3),
        (3600, 4800, 3),
    ]
    manager = ProductionManager()
    assert manager.select(enabled, s)[0].duration == 120
    choice = enabled.model_copy(update={"production_minutes": (60, 10)})
    assert [o.duration for o in manager.select(choice, s)] == [3600, 600]
    assert len({o.request_id for o in s.offers}) == 3
    offer = s.offers[1]
    assert refusal(enabled, s, offer, 5000) is None
    assert refusal(enabled.model_copy(update={"worker_reserve": 4}), s, offer, 5000) == "workers"
    assert refusal(choice, s, s.offers[0], 5000) == "requirements"
    (first, *_) = Fields(production.body(offer, people, TS)).many(2)
    assert len(list(Fields(first).many(4))) == 3
    lines = []

    def capture(a, module, operation, result, **details):
        if operation == "farm_variants":
            lines.append(
                describe(
                    dict(module=module, operation=operation, result=result, details=details), None
                )
            )

    monkeypatch.setattr(diagnostics, "event", capture)
    diagnostics.snapshot_events(enabled, s)
    assert "10m ≈ 1215" in lines[0]
    assert not production.offers(s, enabled.model_copy(update={"empty_farms": False}), 5000)


def test_rural_start_refill_and_confirmation(enabled):
    catalog = farm_design()
    before, people = production.prepare(city(workplace()), catalog, enabled, 5000)
    offer = before.offers[0]
    assert offer.copies == 3
    offer = offer.model_copy(update={"copies": 1})
    unit = workplace(jobs=job(offer.recipe, 0, 120))
    response = (
        wrap(b"VoidResponse", b"")
        + wrap(b"BuildingDTO", unit)
        + wrap(b"WorkersPush", roster(2, assigned=3))
    )
    proof = production.evidence(response, offer, before, TS, people=people)
    after, crew = production.prepare(city(unit, 3), catalog, enabled, 5001)
    assert production.verify(offer, proof, after).end == 5120
    (extra,) = after.offers
    assert extra.recipe == offer.recipe and extra.workers == 0 and extra.quantity == 300
    # Dwa wolne miejsca zapełnia jedno żądanie.
    entries = [Fields(x) for x in Fields(production.body(extra, crew, TS)).many(2)]
    assert extra.copies == 2 and [len(list(x.many(4))) for x in entries] == [3, 3]
    full = workplace(jobs=b"".join(job(offer.recipe, i, 120) for i in range(3)))
    reply = wrap(b"VoidResponse", b"") + wrap(b"BuildingDTO", full)
    assert production.evidence(reply, extra, after, TS, people=crew)
    with pytest.raises(ProtocolError):
        production.evidence(response, extra, after, TS, people=crew)
    assert not production.prepare(city(unit, 2), catalog, enabled, 5001)[0].offers
    assert not production.prepare(city(unit, 3), catalog, enabled, 5120)[0].offers
    finished = workplace(
        jobs=f(6, f(1, 1) + f(2, offer.recipe.encode()) + f(3, TS) + f(7, 1) + f(14, 120))
    )
    ready, _ = production.prepare(city(finished), catalog, enabled, 5121)
    (collect,) = ready.offers
    assert collect.operation == "collect" and refusal(enabled, ready, collect, 5121) is None


def test_changed_level_time_workers_yield_and_capacity(enabled):
    design7 = design(NEXT, 7, component(NEXT, 5, 721, 1300, 4))
    state, _ = production.prepare(city(workplace(NEXT, 7, 4, culture=540)), design7, enabled, 5000)
    (o,) = state.offers
    assert (o.level, o.duration, o.workers, o.quantity, state.buildings[0].slots) == (
        7,
        721,
        4,
        2600,
        4,
    )
    bad = workplace(NEXT, 6)
    assert not production.prepare(city(bad), design7, enabled, 5000)[0].offers
    assert not production.prepare(city(workplace(NEXT, 7), count=3), design7, enabled, 5000)[
        0
    ].offers


@pytest.mark.parametrize("error", ["time", "cost", "foreign", "workers", "duplicate"])
def test_no_guessing_from_invalid_components(error, enabled):
    component1 = component(
        NEXT if error == "foreign" else FARM,
        2,
        120,
        200,
        0 if error == "workers" else 3,
        cost=f(8, f(1, b"premium") + f(2, 1)) if error == "cost" else b"",
        other=600 if error == "time" else 120,
    )
    catalog = design(FARM, 6, component1 * (2 if error == "duplicate" else 1))
    s, _ = production.prepare(city(workplace()), catalog, enabled, 5000)
    assert s.buildings[0].recipe_issue and not s.offers


@pytest.mark.parametrize(
    "last, ready", [(100, 43200), (43199, 43200), (43200, 129600), (47000, 129600)]
)
def test_daily_bonus_returns_at_reset_hour(enabled, last, ready):
    """Bonus wraca o stałej godzinie UTC, a nie 24 godziny po odbiorze."""
    row = f(2, f(5, 43200)) + f(3, 8) + f(4, f(1, last))
    raw = packet() + wrap(b"DailyBonusPush", f(1, row))
    state, _ = production.prepare(raw, None, enabled, ready - 5000)
    assert state.daily_next == ready
    assert next_sync(enabled, state, ready - 100) == ready + 60
    assert next_sync(enabled, state, ready + 61) == ready + 61 + enabled.sync_interval


def test_daily_bonus_without_definition_has_no_date(enabled):
    raw = packet() + wrap(b"DailyBonusPush", f(1, f(3, 8) + f(4, f(1, 100))))
    state, _ = production.prepare(raw, None, enabled, 86000)
    assert (state.daily_time, state.daily_next) == (100, None)


def test_wonder_workers(enabled, store):
    busy = WORKER + f(3, f(1, 4) + f(2, f(1, b"wonder")))
    s, _ = production.prepare(packet(worker=busy), None, enabled, 86000)
    assert (s.workers, s.total_workers, s.wonder_workers) == (0, 1, 1)
    key = store.key_for(enabled)
    store.save(key, s)
    assert store.stored(key).wonder_workers == 1


def wonder(start, ready):
    job = (
        f(1, 10)
        + f(2, ("Production1_" + wire.STONEHENGE).encode())
        + f(3, f(1, start))
        + f(7, int(ready))
        + f(14, 86400)
    )
    return f(1, wire.STONEHENGE.encode()) + f(6, job) + f(10, b"source_capital")


def wonder_snapshot(start, ready, points):
    return Snapshot.model_validate(
        wire.startup(
            packet()
            + wrap(b"InventoryUpdateDTO", wallet(points, b"research_points"))
            + wrap(b"ReworkedWondersDTO", f(1, wonder(start, ready))),
            "City_Capital",
        )
    )


def test_wonder_collect_must_match_reset_and_inventory(account, enabled):
    before = wonder_snapshot(4900, True, 3)
    assert not list(collections.offers(before, account, None, 5000))
    (offer,) = collections.offers(before, enabled, None, 5000)
    request = Fields(collections.body(offer, TS, None))
    assert wire.unpack(request.one(1))[0] == "WonderProductionLocationDTO"
    reply = (
        wrap(b"VoidResponse", b"")
        + wrap(b"InventoryUpdateDTO", wallet(4, b"research_points"))
        + wrap(b"ReworkedWonderDTO", wonder(5000, False))
        + wrap(b"PlayerStatusIndicatorsDTO", b"")
    )
    proof = collections.evidence(reply, offer, before, None, ts=TS)
    assert not collections.verify(offer, proof, before, None)
    # Punkty odnawiają się co godzinę, więc późniejszy odczyt może pokazać więcej.
    for points in (4, 5):
        fresh = wonder_snapshot(5000, False, points)
        assert collections.verify(offer, proof, fresh, None).gained == {"research_points": 1}
    assert not collections.verify(offer, proof, wonder_snapshot(5000, False, 3), None)
    with pytest.raises(ProtocolError):
        collections.evidence(reply, offer, before, None, ts=f(1, 4999))


def training_catalog():
    cost = f(8, f(1, b"food") + f(2, 2**64 - 1100)) + f(8, f(1, b"coins") + f(2, 2**64 - 1900))
    return design(ARMY, 3, component(ARMY, 2, 300, 12, 3, cost=cost))


def squad(amount, location):
    return wrap(
        b"UnitSquadDTO",
        f(1, b"Unit_MinoanEra_Player_CopisWarriors")
        + f(2, amount)
        + f(3, f(2, location))
        + f(5, 888),
    )


def test_partial_training_estimate_and_budget(enabled):
    data = city(workplace(ARMY, 3, 2)) + squad(2, LOCATION)
    a = enabled
    s, _ = production.prepare(data, training_catalog(), a, 5000)
    (o,) = s.offers
    assert o.training_sizes == [12, 10] and o.quantity == 22 and o.workers == 3
    assert o.cost == {"coins": 3484, "food": 2017}
    assert refusal(a, s, o, 5000) is None
    assert refusal(a.model_copy(update={"spending": {}}), s, o, 5000) == "budget"
    # AUTO bierze koszt z katalogu. Chroni saldo, rezerwy i klejnoty.
    auto = a.model_copy(update={"spending": "AUTO"})
    assert refusal(auto, s, o, 5000) is None
    assert refusal(auto.model_copy(update={"reserves": {"food": 8000}}), s, o, 5000) == "resources"
    gems = o.model_copy(update={"cost": {"premium": 1}})
    assert refusal(auto, s, gems, 5000) == "premium_forbidden"


def test_full_training_verifies_crew_quantity_and_price(enabled):
    catalog = training_catalog()
    other = squad(2, f(1, f(1, b"other")))
    before, people = production.prepare(city(workplace(ARMY, 3, 2)) + other, catalog, enabled, 5000)
    (o,) = before.offers
    assert o.cost == {"coins": 3800, "food": 2200} and o.quantity == 24
    assert refusal(enabled, before, o, 5000) is None
    request = Fields(production.body(o, people, TS))
    assert [len(list(Fields(x).many(4))) for x in request.many(2)] == [3, 3]
    b = workplace(ARMY, 3, 2, job(o.recipe, 0, 300, 12) + job(o.recipe, 1, 300, 12))
    reply = (
        wrap(b"VoidResponse", b"")
        + wrap(b"WorkersPush", roster(2, assigned=3))
        + wrap(b"BuildingDTO", b)
    )
    with pytest.raises(ProtocolError):
        production.evidence(reply, o, before, TS, people=people)
    reply += wrap(b"InventoryUpdateDTO", wallet(7800) + wallet(16200, b"coins"))
    proof = production.evidence(reply, o, before, TS, people=people)
    after, _ = production.prepare(
        city(b, 3, food=7800, coins=16200) + other, catalog, enabled, 5001
    )
    assert production.verify(o, proof, after).end == 5600
    after.resources["coins"] -= 1
    assert not production.verify(o, proof, after)


def test_second_sale_is_correlated_and_never_duplicated():
    state = Snapshot.model_validate(wire.startup(packet(), "City_Capital"))
    report = Counter()
    obs = Observations(report)
    ref2 = f(1, b"00000000-0000-0000-0000-000000000002")
    orders = [ORDER, ref2]
    slots = b""
    for i, ref in enumerate(orders):
        listing = (
            f(1, ref) + f(2, f(1, b"iron_pendant") + f(2, 20)) + f(3, TS) + f(4, 2) + f(5, b"buyer")
        )
        slots += f(1, f(1, i) + f(2, listing))
    obs.observe("trading/slots", b"", wrap(b"TradeOfferSlotsDTO", slots + f(2, 2)), state)
    for i, ref in enumerate(orders):
        obs.observe("trading/collect-accepted-offer", f(2, ref), payment(310 + i * 300, ref), state)
        state.resources["trade_tokens"] += 300
        obs.observe("trading/collect-accepted-offer", f(2, ref), payment(610 + i * 300, ref), state)
    assert report["sprzedaże_odebrane"] == 2 and report["sprzedaż_żetony"] == 600


async def test_conflict_after_farm_write_reloads_catalog_and_reconciles_once(
    enabled, store, monkeypatch
):
    async def immediate(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", immediate)
    a = enabled.model_copy(update={"modules": ("ProductionManager",), "min_interval": 1})
    calls = []
    building = workplace(slots=1)

    def handle(req):
        nonlocal building
        path = req.url.path
        calls.append(path)
        if path == "/game/startup":
            n = calls.count(path)
            if n == 2:
                return httpx.Response(202, content=f(5, 555876709))
            return httpx.Response(200, content=city(building, assigned=0 if n == 1 else 3))
        if path == "/game/gamedesign":
            return httpx.Response(
                200, content=design_bytes(FARM, 6, component(FARM, 2, 120, 200, 3))
            )
        if path == "/game/trading/slots":
            return httpx.Response(200, content=wrap(b"TradeOfferSlotsDTO", b"\x10\x00"))
        assert path == "/game/production/queue"
        request = Fields(req.content)
        recipe = Fields(request.one(2)).text(2)
        assert recipe == "Production2_" + FARM
        building = workplace(
            slots=1, jobs=f(6, f(1, 9) + f(2, recipe.encode()) + f(3, request.one(1)) + f(14, 120))
        )
        return httpx.Response(
            200,
            content=wrap(b"VoidResponse", b"")
            + wrap(b"BuildingDTO", building)
            + wrap(b"WorkersPush", roster(2, assigned=3)),
        )

    provider = client(a, handle, handle_all=True)
    runner = Runner(a, provider, store)
    try:
        assert await runner.cycle()
        assert len(store.unsettled(runner.key)) == 1
        assert await runner.cycle() >= time.time() + a.renewal_delay - 2
        assert provider.design is None and provider.current is None and provider.needs_login
        assert len(store.unsettled(runner.key)) == 1
        assert await runner.cycle()
        assert calls.count("/game/gamedesign") == 2 and calls.count("/game/production/queue") == 1
        assert not store.unsettled(runner.key)
    finally:
        await provider.close()


def test_archer_reward_compares_against_existing_squad():
    unit = b"Unit_BronzeAge_Player_Archers"
    reward = any_dto(b"UnitRewardDTO", f(2, unit) + f(3, 1))
    data = wrap(b"RewardsReceivedResponse", f(2, f(1, reward)) + f(3, b"collect_production"))
    data += wrap(b"UnitSquadDTO", f(1, unit) + f(2, 8) + f(3, f(2, LOCATION) + f(3, 1)) + f(5, 88))
    assert collections.unit_rewards(data, "unit", {"0": 8, "1": 7})[0] == {unit.decode(): 1}
    with pytest.raises(ProtocolError):
        collections.unit_rewards(data, "unit", {"1": 6})
