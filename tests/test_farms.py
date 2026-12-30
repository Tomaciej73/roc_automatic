"""Syntetyczny cykl farmy domowej. Żadnych identyfikatorów ani sesji z nagrania."""

import asyncio
import time

import httpx
import pytest
from test_eu import wrap
from test_verified import client, wallet

from rocbot.accounts import Runner
from rocbot.logging import diagnostics
from rocbot.logging.messages import queue
from rocbot.policies import refusal
from rocbot.providers.production import DOMESTIC, body, evidence, offers, prepare, verify
from rocbot.providers.wire import Fields, startup
from rocbot.providers.wire import field as f
from rocbot.validation import Pause, ProtocolError, SessionExpired


def farm(size, start, level=6, *, uid=b"farm", duration=7200, slots=3, offset=0):
    row = (
        f(1, f(1, f(1, uid)))
        + f(2, b"Building_BronzeAge_Farm_Domestic_3")
        + f(11, slots)
        + f(18, level)
    )
    for pos in range(size):
        row += f(
            6,
            f(1, offset + pos + 1)
            + f(2, DOMESTIC.encode())
            + f(3, start if not pos else b"")
            + f(6, pos)
            + f(14, duration),
        )
    return row


def crew(tag, count, assigned, sample_workers=4):
    return b"".join(
        f(tag, f(1, f(1, f"s{i}".encode())) + f(3, f(2, f(1, b"source"))))
        for i in range(sample_workers)
    ) + b"".join(
        f(tag, f(1, f(1, str(i).encode())) + (f(3, f(2, f(1, b"farm"))) if i < assigned else b""))
        for i in range(count)
    )


def city(
    size=0,
    start=b"",
    count=6,
    level=6,
    *,
    sample_level=6,
    sample_workers=4,
    duration=7200,
    slots=3,
    now=5000,
    food=20,
):
    data = f(3, b"City_Capital") + f(4, farm(size, start, level, slots=slots, duration=duration))
    if sample_workers:
        sample = farm(3, f(1, now - 60), sample_level, uid=b"source", duration=duration, offset=50)
        data += f(4, sample)
    data += crew(5, count, sample_workers if size else 0, sample_workers)
    inventory = wallet(food) + wallet(10, b"coins") + wallet(1, b"premium")
    return wrap(b"CityDTO", data) + wrap(b"InventoryDTO", inventory)


def reply(size, start, *, assigned=4):
    raw = wrap(b"VoidResponse", b"") + wrap(b"BuildingDTO", farm(size, start))
    return raw + (wrap(b"WorkersPush", crew(2, 6, assigned)) if size == 1 else b"")


@pytest.fixture
def live(account, monkeypatch):
    async def skip(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", skip)
    return account.model_copy(update={"modules": ("ProductionManager",), "min_interval": 1})


@pytest.fixture
def enabled(live):
    return live.model_copy(update={"empty_farms": True})


async def test_empty_to_full_queue_requires_fresh_read_after_each_step(enabled, store):
    selected = []
    start = b""

    def handle(request):
        nonlocal start
        if request.url.path == "/game/startup":
            return httpx.Response(200, content=city(len(selected), start, now=int(time.time())))
        assert request.url.path == "/game/production/queue"
        request_body = Fields(request.content)
        slot = Fields(request_body.one(2))
        assert slot.text(2) == DOMESTIC and not slot.one(5)
        if not selected:
            start = bytes(request_body.one(1))
        selected.append([Fields(person).text(1) for person in slot.many(4)])
        return httpx.Response(200, content=reply(len(selected), start))

    provider = client(enabled, handle)
    runner = Runner(enabled, provider, store)
    try:
        for step in range(4):
            assert await runner.cycle()
            assert len(selected) == min(step + 1, 3)
            assert len(store.unsettled(runner.key)) == int(step < 3)
            assert not store.stats(runner.key)
    finally:
        await provider.close()
    assert selected == [["0", "1", "2", "3"]] * 3
    assert store.stored(runner.key).workers == 2
    assert (
        store.db.execute("SELECT COUNT(*) FROM intents WHERE result IS NOT NULL").fetchone()[0] == 3
    )


def test_empty_farm_constraints(enabled, live):
    assert not prepare(city(), None, live, 5000)[0].offers
    assert not prepare(city(level=5), None, enabled, 5000)[0].offers
    assert not prepare(city(count=3), None, enabled, 5000)[0].offers
    state, people = prepare(city(count=5), None, enabled, 5000)
    offer = state.offers[0]
    assert (offer.duration, offer.workers) == (7200, 4)
    assert refusal(enabled, state, offer, 5000) == "workers"
    assert (
        refusal(enabled.model_copy(update={"production_minutes": (2, 10, 60)}), state, offer, 5000)
        == "workers"
    )
    with pytest.raises(ProtocolError):
        body(offer, {"busy": "farm"}, f(1, 5000))
    assert len(people) == 9


@pytest.mark.parametrize(
    ("options", "reason", "message"),
    [
        ({}, "workers", "wolni 1, potrzeba 4 + rezerwa 2"),
        ({"empty_farms": False}, "farm_disabled", "start_pustych_farm = NIE"),
        ({"production_minutes": (60,)}, "farm_duration", "120 min poza listą"),
        ({"production_priority": ()}, "food_disabled", "priorytety_produkcji"),
    ],
)
def test_empty_farm_log_explains_missing_offer(enabled, monkeypatch, options, reason, message):
    a = enabled.model_copy(update={"debug": True, **options})
    state, _ = prepare(city(count=1, now=int(time.time())), None, a, time.time())
    rows = []

    def capture(account, module, op, result, **details):
        if op == "queue" and not details["jobs"]:
            rows.append(details)

    monkeypatch.setattr(diagnostics, "event", capture)
    diagnostics.snapshot_events(a, state)
    assert len(rows) == 1 and rows[0]["reason"] == reason
    assert message in queue(rows[0], None)


def test_start_rejects_bad_roster_cost_or_clock(enabled):
    state, people = prepare(city(), None, enabled, 5000)
    offer = state.offers[0]
    ts = f(1, 5000)
    for invalid in (
        reply(1, ts, assigned=3),
        reply(1, f(1, 5001)),
        reply(1, ts) + wrap(b"InventoryUpdateDTO", wallet(5)),
        wrap(b"VoidResponse", b"") + wrap(b"BuildingDTO", farm(1, ts)),
    ):
        with pytest.raises(ProtocolError):
            evidence(invalid, offer, state, ts, people=people)
    proof = evidence(reply(1, ts), offer, state, ts, people=people)
    assert not verify(offer, proof, state)
    fresh = prepare(city(1, ts), None, enabled, 5001)[0]
    assert verify(offer, proof, fresh).end == 12200
    assert not verify(
        offer, proof, fresh.model_copy(update={"resources": dict(fresh.resources, premium=0)})
    )
    assert fresh.offers[0].workers == 0
    assert (
        refusal(
            enabled.model_copy(update={"production_minutes": (60,)}), fresh, fresh.offers[0], 5001
        )
        == "requirements"
    )
    assert not prepare(city(3, ts), None, enabled, 5001)[0].offers


def test_personal_incidents_and_daily_are_observations_only(enabled):
    incident = f(2, b"Incident_BronzeAge_Capital_Event_Winter_2") + f(3, b"City_Capital")
    raw = city() + wrap(b"PlayerIncidentsDTO", f(1, f(1, b"City_Capital") + f(2, incident)))
    raw += wrap(b"DailyBonusPush", f(1, f(3, 7) + f(4, f(1, 200))))
    raw += wrap(b"AllianceCityIncidentDTO", f(2, b"other"))
    state, _ = prepare(raw, None, enabled, 5000)
    assert state.incidents == ["Incident_BronzeAge_Capital_Event_Winter_2"]
    assert state.daily_index == 7 and state.daily_time == 200
    assert {o.operation for o in state.offers} == {"produce"}
    assert startup(city(), enabled.city)["incidents"] is None


async def test_login_refreshes_all_reads_even_with_modules_disabled(enabled):
    a = enabled.model_copy(update={"modules": ()})
    calls = []
    now = int(time.time())
    snapshots = iter(
        [
            city(now=now),
            city(
                now=now, level=7, sample_level=7, count=9, sample_workers=5, duration=5601, food=51
            ),
            None,
            city(
                now=now,
                level=8,
                sample_level=8,
                count=11,
                sample_workers=6,
                duration=4900,
                food=103,
            ),
        ]
    )

    def handle(request):
        path = request.url.path
        calls.append(path)
        if path == "/game/startup":
            raw = next(snapshots)
            return httpx.Response(200, content=raw) if raw else httpx.Response(401)
        if path == "/game/gamedesign":
            width = 2 if calls.count(path) == 1 else 3
            definition = f(1, b"Building_BronzeAge_Farm_Domestic_3") + f(3, width) + f(4, 4)
            entry = Fields(wrap(b"BuildingDefinitionDTO", definition)).one(1)
            return httpx.Response(200, content=wrap(b"GameDesignResponse", f(2, entry)))
        assert path == "/game/trading/slots"
        count = calls.count(path)
        return httpx.Response(
            200, content=wrap(b"TradeOfferSlotsDTO", f(1, f(2, b"")) * count + f(2, count))
        )

    p = client(a, handle, handle_all=True)
    try:
        first = await p.sync()
        assert (first.total_workers, first.trade_slots, first.buildings[0].width) == (10, 1, 2)
        assert (first.offers[0].duration, first.offers[0].workers) == (7200, 4)
        second = await p.sync()
        assert (second.total_workers, second.workers, second.resources["food"]) == (14, 9, 51)
        assert (second.offers[0].level, second.offers[0].duration, second.offers[0].workers) == (
            7,
            5601,
            5,
        )
        with pytest.raises(SessionExpired):
            await p.sync()
        assert p.current is None and p.people is None and p.design is None
        third = await p.sync()
        assert (third.total_workers, third.workers, third.resources["food"]) == (17, 11, 103)
        assert (third.trade_slots, third.buildings[0].width) == (2, 3)
        assert (third.offers[0].level, third.offers[0].duration, third.offers[0].workers) == (
            8,
            4900,
            6,
        )
        with pytest.raises(Pause):
            await p.execute(third.offers[0])
        assert calls.count("/game/startup") == 4
        assert calls.count("/game/gamedesign") == calls.count("/game/trading/slots") == 2
    finally:
        await p.close()


def test_farm_parameters_require_current_consistent_evidence(enabled):
    for data in (city(sample_workers=0), city(sample_level=7), city(now=1000, duration=100)):
        assert not prepare(data, None, enabled, 5000)[0].offers
    state, _ = prepare(city(), None, enabled, 5000)
    source = next(b for b in state.buildings if b.uid == "source")
    extra = source.model_copy(update={"uid": "other"})
    other_jobs = [
        j.model_copy(update={"uid": extra.uid, "duration": 1000, "serial": j.serial + 100})
        for j in state.production
    ]
    conflict = state.model_copy(
        update={
            "buildings": [*state.buildings, extra],
            "production": [*state.production, *other_jobs],
            "assignments": {"source": 4, "other": 4},
            "total_workers": 14,
        }
    )
    assert not offers(conflict, enabled, 5000)


def test_top_up_uses_actual_duration_slot_limit_and_assigned_workers(enabled):
    raw = city(1, f(1, 4900), level=8, sample_workers=5, duration=5678, slots=2)
    state, roster = prepare(raw, None, enabled, 5000)
    (offer,) = state.offers
    assert (offer.duration, offer.workers, offer.expires_at) == (5678, 0, 10578)
    request = Fields(body(offer, roster, f(1, 5000)))
    assert len(list(Fields(request.one(2)).many(4))) == 5
    full = city(2, f(1, 4900), level=8, sample_workers=5, duration=5678, slots=2)
    assert not prepare(full, None, enabled, 5000)[0].offers


def test_changes_use_only_recent_values_without_reusing_history(enabled, store):
    a, _ = prepare(city(), None, enabled, 5000)
    b, _ = prepare(city(level=7, slots=4, count=9, food=40), None, enabled, 5000)
    key = store.key_for(enabled)
    assert store.save(key, a) is None
    before = store.save(key, b)
    assert diagnostics.changes(before, b) == {
        "worker_change": [10, 13],
        "level_changes": 1,
        "slots_changes": 1,
        "balance_changes": 1,
    }
    assert not b.offers
    partial = b.model_copy(
        update={"total_workers": None, "assignments": None, "workers": None, "resources": None}
    )
    store.save(key, partial)
    stale = store.save(key, a)
    assert diagnostics.changes(stale, a) == {"level_changes": 1, "slots_changes": 1}


def test_fallback_keeps_fresh_account_data_and_current_city_only():
    inventory = wrap(b"InventoryDTO", wallet(23))
    result = startup(inventory, "City_Capital", fallback_city=city(now=5000))
    assert result["resources"] == {"food": 23}
    assert result["workers"] == 6 and len(result["production"]) == 3
    no_jobs = startup(inventory, "City_Capital", fallback_city=city(sample_workers=0))
    assert no_jobs["production"] is None
