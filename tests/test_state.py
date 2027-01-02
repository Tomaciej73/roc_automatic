"""Odczyt stanu z odpowiedzi startowej: zera, powtórzenia, dekoracje, załoga i terminy."""

import struct
import time

import pytest
from test_collections import LOCATION, RECIPE, WORKER, barracks, city_with_building
from test_collections import packet as army_packet
from test_dynamic import (
    ARMY,
    FARM,
    TS,
    any_dto,
    city,
    component,
    design,
    farm_design,
    job,
    roster,
    training_catalog,
    workplace,
)
from test_eu import wrap
from test_verified import packet, response, wallet

from rocbot.models import Snapshot
from rocbot.policies import refusal
from rocbot.providers import collections, production, wire
from rocbot.providers.wire import field as f

COPIS = b"Unit_MinoanEra_Player_CopisWarriors"


@pytest.fixture
def enabled(account):
    return account.model_copy(
        update={
            "mode": "simulate",
            "empty_farms": True,
            "empty_barracks": True,
            "collect_units": True,
            "army_priority": ("AUTO",),
            "spending": {"coins": 5000, "food": 2500},
        }
    )


def read(data, catalog=None):
    return Snapshot.model_validate(wire.startup(data, "City_Capital", catalog))


def push(workers, city_id=0):
    return wrap(b"WorkersPush", f(1, city_id) + workers)


def test_last_roster_of_this_city_wins(enabled):
    """Serwer dopisuje nowszą listę robotników, gdy podczas odczytu rozlicza ulepszenie."""
    data = (
        push(roster(2, 6, 6))
        + city(workplace(), assigned=3)
        + push(roster(2, 6, 5))
        + push(roster(2, 6, 1))
        + push(roster(2, 6, 4), city_id=7)
    )
    state, people = production.prepare(data, farm_design(), enabled, 5000)
    assert (state.workers, state.assignments) == (5, {"unit": 1})
    assert list(people.values()).count("unit") == 1


@pytest.mark.parametrize("amount", [b"", b"\x10" + b"\xff" * 9 + b"\x01"], ids=["zero", "dług"])
def test_empty_premium_balance_does_not_hide_offers(enabled, amount):
    """proto3 pomija zero, a saldo diamentów może być ujemne."""
    definition = f(1, b"ResourceDefinitionDTO") + f(2, f(1, b"premium"))
    data = city(workplace()) + wrap(b"InventoryUpdateDTO", f(1, f(1, definition) + amount))
    state, _ = production.prepare(data, farm_design(), enabled, 5000)
    assert state.resources["premium"] == 0 and state.offers


def test_repeated_messages_apply_in_order():
    def row(name, status, extra=b""):
        return f(1, f(2, name) + f(3, status) + extra)

    paid = f(4, f(1, b"food") + f(2, 5))
    data = (
        wrap(b"InventoryUpdateDTO", wallet(1))
        + city(workplace(), food=20)
        + wrap(b"InventoryUpdateDTO", wallet(30))
        + wrap(b"QuestlinesDTO", row(b"a", 1) + row(b"b", 1))
        + wrap(b"QuestlinesDTO", row(b"b", 3))
        + wrap(b"ResearchStateDTO", row(b"t", 1, paid) + row(b"u", 0))
        + wrap(b"ResearchStateDTO", row(b"t", 2))
        + wrap(b"PlayerDTO", f(6, b"BronzeAge"))
        + wrap(b"PlayerDTO", f(6, b"MinoanEra"))
    )
    state = read(data)
    assert state.resources["food"] == 30 and state.era == "MinoanEra"
    assert state.quests == {"a": 1, "b": 3}
    assert state.technologies == {"t": 2, "u": 0} and state.investments == {}
    # Sama zmiana salda nie jest pełnym stanem zasobów.
    only_change = wrap(b"CityDTO", f(3, b"City_Capital") + f(4, workplace()))
    assert read(only_change + wrap(b"InventoryUpdateDTO", wallet(30))).resources is None


def test_daily_bonus_among_others():
    def bonus(name, collected):
        definition = f(1, name) + f(5, 43200)
        return f(1, f(2, definition) + f(3, collected) + f(4, f(1, 100)))

    daily, other = bonus(b"daily_bonus.DailyBonus", 4), bonus(b"daily_bonus.Event", 9)
    for rows, index in ((daily, 4), (other, 9), (other + daily, 4), (other * 2, None), (b"", None)):
        state = read(city(workplace()) + wrap(b"DailyBonusPush", rows))
        assert state.daily_index == index and bool(state.daily_next) == (index is not None)


def test_events_give_deadlines():
    end = f(3, f(1, 9000))
    data = (
        city(workplace())
        + wrap(b"PiggyBankEventDTO", f(1, b"piggy") + end)
        + wrap(b"PlayerEncountersEventDTO", f(1, b"encounters") + end)
        + wrap(b"MergeEventDTO", f(1, f(1, b"merge")) + end)
        + wrap(b"BoardGameEventDTO", end)
        + wrap(b"QuestlineEventDTO", f(1, "zła nazwa".encode()) + end)
        + wrap(b"PlayerEncountersSeasonDTO", f(3, f(1, 7000)) + f(4, f(1, 8000)))
    )
    state = read(data)
    assert state.events == dict.fromkeys(("piggy", "encounters", "merge"), 9000)
    assert state.deadlines == [9000] * 3


def soldiers(amount, position=0, station=LOCATION):
    place = f(3, f(2, station) + f(3, position)) if station else b""
    return wrap(b"UnitSquadDTO", f(1, COPIS) + f(2, amount) + place + f(5, 888))


@pytest.mark.parametrize(
    "rows, total, sizes",
    [
        (b"", None, [12, 12]),
        (soldiers(0), None, [12, 12]),
        (wrap(b"UnitSquadDTO", f(3, f(2, LOCATION))) + soldiers(5, 1), 5, [12, 7]),
        (soldiers(5, station=None), 5, [12, 12]),
        (soldiers(3) + soldiers(12), 12, [12]),
        (soldiers(12, 1) + soldiers(2), 14, [10]),
        (wrap(b"UnitSquadDTO", f(1, COPIS) + f(2, 4) + f(3, f(3, 1))), 4, None),
    ],
    ids=[
        "brak",
        "zero",
        "bez_nazwy_i_liczby",
        "bez_koszar",
        "nowszy_wiersz",
        "dwa_stanowiska",
        "nieczytelne_miejsce",
    ],
)
def test_empty_barracks_are_known(enabled, rows, total, sizes):
    data = city(workplace(ARMY, 3, 2)) + rows
    state, _ = production.prepare(data, training_catalog(), enabled, 5000)
    assert state.squad_values == ({COPIS.decode(): total} if total else {})
    assert [o.training_sizes for o in state.offers] == ([sizes] if sizes else [])


def decoration(serial=90):
    row = f(1, serial) + f(2, b"Production1_Customization") + f(3, TS) + f(13, 1) + f(14, 86400)
    return f(6, row)


def test_decoration_entry_is_not_part_of_the_queue(enabled):
    recipe = "Production4_" + FARM
    active = workplace(jobs=job(recipe, 0, 3600) + decoration())
    state, people = production.prepare(city(active, 3), farm_design(), enabled, 5000)
    assert [p.recipe for p in state.production] == [recipe]
    assert state.worker_releases == {"unit": 8600}
    (offer,) = state.offers
    offer = offer.model_copy(update={"copies": 1})
    queued = job(recipe, 0, 3600) + job(recipe, 1, 3600)
    reply = wrap(b"VoidResponse", b"") + wrap(b"BuildingDTO", workplace(jobs=queued + decoration()))
    proof = production.evidence(reply, offer, state, TS, people=people)
    after, _ = production.prepare(
        city(workplace(jobs=queued + decoration()), 3), farm_design(), enabled, 5001
    )
    assert production.verify(offer, proof, after).outcome == "confirmed"


@pytest.mark.parametrize("work", [7, 10], ids=["budowa", "ulepszenie"])
def test_building_under_construction_is_busy(enabled, work):
    row = f(1, 5) + f(2, ("Upgrade_" + FARM).encode()) + f(3, 1) + f(4, TS) + f(6, f(1, 6000))
    state, _ = production.prepare(city(workplace() + f(work, row)), farm_design(), enabled, 5000)
    (building,) = state.buildings
    assert building.upgrading and building.upgrade_end == 6000 and not state.offers
    assert 6000 in state.deadlines and bool(building.upgrade_serial) == (work == 10)


def test_partial_batch_ends_before_catalogue_time(enabled):
    recipe = "Production2_" + ARMY
    jobs = job(recipe, 0, 300, 6) + job(recipe, 1, 300, 3)
    state = read(city(workplace(ARMY, 3, 2, jobs), 3), training_catalog())
    assert [(p.end, p.duration) for p in state.production] == [(5150, 300), (None, 300)]
    assert state.worker_releases == {"unit": 5225}
    # Klient liczy udział jako float, dlatego 1/12 z 300 s daje 26, a nie 25 s.
    assert [wire.batch_time(300, n, 8) for n in (1, 8, None)] == [38, 300, 300]
    assert wire.batch_time(300, 1, 12) == 26 and wire.batch_time(300, 1, None) == 300


def test_collection_must_arrive_before_next_entry_ends(live_account):
    state, _ = production.prepare(packet(5000), None, live_account, 5000)
    (offer, *_) = state.offers
    assert offer.operation == "collect" and offer.expires_at == 8500 - production.MARGIN
    assert refusal(live_account, state, offer, 8494) is None
    assert refusal(live_account, state, offer, 8495) == "expired_offer"


@pytest.fixture
def live_account(account):
    return account.model_copy(update={"modules": ("ResourceCollector",)})


def test_server_flag_decides_about_finished_work(enabled, live_account):
    """Praca bywa gotowa przed czasem z katalogu lub zegarem bota, a czas nie zastępuje flagi."""
    food, _ = production.prepare(packet(5000), None, live_account, 4000)
    assert food.production[0].end == 4900
    (offer, *_) = food.offers
    assert offer.operation == "collect" and refusal(live_account, food, offer, 4000) is None
    row = f(1, 60) + f(2, RECIPE.encode()) + f(3, TS) + f(6, 1) + f(14, 120)
    state, _ = production.prepare(city_with_building(barracks(1) + f(6, row)), None, enabled, 150)
    (offer,) = collections.offers(state, enabled, None, 150)
    assert offer.expires_at == 5120 - production.MARGIN
    unfinished, _ = production.prepare(army_packet(n=2, ready=False), None, enabled, 9000)
    assert not list(collections.offers(unfinished, enabled, None, 9000))


def test_only_expected_people_may_become_free():
    people = {"a": "farma", "b": "koszary", "c": None, "d": wire.WONDER}
    now = time.time()
    ends = {"farma": now, "koszary": now + 60}
    assert production.same_crew(people, people, None)
    assert production.same_crew({**people, "a": None, "d": None}, people, ends)
    assert not production.same_crew({**people, "a": None}, people, None)
    assert not production.same_crew({**people, "b": None}, people, ends)
    assert not production.same_crew({**people, "c": "farma"}, people, ends)
    assert not production.same_crew({"a": "farma"}, people, ends)
    assert not production.same_crew(None, people, ends)
    assert not production.same_crew(people, None, ends)


def test_roster_in_collection_reply_changes_nothing(live_account):
    state, people = production.prepare(packet(5000), None, live_account, 5000)
    offer = state.offers[0]
    reply = response(5000, (2, 3), 12) + push(f(2, WORKER))
    proof = production.evidence(reply, offer, state, f(1, 5000), people=people)
    assert proof["balances"] == {"food": 12}


def test_script_and_unknown_culture_steps_give_no_forecast():
    def catalog(*effects):
        steps = b"".join(
            f(11, f(1, t) + b"\x11" + struct.pack("<d", boost) + extra)
            for t, boost, extra in effects
        )
        row = f(1, FARM.encode()) + f(3, 4) + f(4, 4) + steps + f(12, 6)
        return wire.definitions(
            wrap(b"GameDesignResponse", f(2, any_dto(b"BuildingDefinitionDTO", row)))
        )[FARM].thresholds

    known = [(140, 0.25, b""), (270, 0.5, b""), (540, 1.0, b"")]
    assert catalog(*known) == (140, 270, 540)
    assert catalog(*known[:2]) == ()
    assert catalog(*known, (400, 0.75, b"")) == ()
    assert catalog(*known[:2], (540, 1.0, f(3, b"lua"))) == ()


@pytest.mark.parametrize("key", [8, 13, 16])
def test_recipe_with_any_start_cost_is_not_free(enabled, key):
    price = b"dynamic" if key == 13 else f(1, b"premium") + f(2, 1)
    recipe = component(FARM, 2, 120, 200, 3, cost=f(key, price))
    state, _ = production.prepare(city(workplace()), design(FARM, 6, recipe), enabled, 5000)
    assert state.buildings[0].recipe_issue and not state.offers
    cost = f(8, f(1, b"food") + f(2, 2**64 - 1100)) + f(8, f(1, b"coins") + f(2, 2**64 - 1900))
    catalog = design(ARMY, 3, component(ARMY, 2, 300, 12, 3, cost=cost + f(key, price)))
    state, _ = production.prepare(city(workplace(ARMY, 3, 2)), catalog, enabled, 5000)
    assert not state.offers
