"""Darmowy bonus dzienny i farmy z dekoracją. Kształt odpowiedzi z nagrań z 2 stycznia 2027."""

import time

import httpx
import pytest
from test_dynamic import FARM, TS, city, farm_design, job, roster, workplace
from test_eu import wrap
from test_state import decoration
from test_verified import EXPIRED, client, live, pass_time, results, wallet

from rocbot.accounts import Runner
from rocbot.protocol.names import DailyBonusCollectRequest
from rocbot.providers import collections, production
from rocbot.providers.wire import Fields, timestamp
from rocbot.providers.wire import field as f
from rocbot.validation import ProtocolError

assert live
RESET = 43200
NAME = b"daily_bonus.DailyBonus"


def bonus(last, count=10, entity=77, name=NAME):
    definition = f(1, name) + f(5, RESET)
    row = f(1, entity) + f(2, definition) + f(3, count) + f(4, f(1, last) + f(2, 5000))
    return wrap(b"DailyBonusPush", f(1, row))


@pytest.fixture
def daily(live):
    return live.model_copy(update={"modules": ("RewardManager",), "collect_daily": True})


def server(now, collected, answer=None, name=NAME, extra=None):
    """Serwer z bonusem odebranym dwa dni temu. Poprawne żądanie zmienia czas odbioru."""
    state = {"last": now - 2 * 86400}
    change = extra or wrap(b"InventoryUpdateDTO", wallet(30000, b"coins"))

    def handler(req):
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=city(workplace()) + bonus(state["last"], name=name))
        assert req.url.path == "/game/daily-bonus/collect"
        row = Fields(req.content)
        assert row.number(DailyBonusCollectRequest.DAILY_BONUS_ENTITY_ID) == 77
        collected.append(timestamp(row.one(DailyBonusCollectRequest.ACTION_AT)))
        if answer is not None:
            return answer
        state["last"] = collected[-1]
        return httpx.Response(200, content=bonus(state["last"], 11) + change)

    return handler


async def test_bonus_is_collected_once_and_confirmed_by_next_read(daily, store):
    sent = []
    provider = client(daily, server(int(time.time()), sent))
    runner = Runner(daily, provider, store)
    for _ in range(4):
        assert await runner.cycle()
    assert len(sent) == 1 and results(store, "reward") == ["pending", "awaiting_sync", "confirmed"]
    assert not store.failures(runner.key) and not store.stats(runner.key)
    await provider.close()


@pytest.mark.parametrize(
    "change", [{"collect_daily": False}, {"mode": "simulate"}, {"mode": "observe"}]
)
async def test_bonus_needs_permission_and_execute_mode(daily, store, change):
    sent = []
    a = daily.model_copy(update=change)
    provider = client(a, server(int(time.time()), sent))
    assert await Runner(a, provider, store).cycle()
    assert not sent and not store.unsettled(store.key_for(a))
    await provider.close()


async def test_event_bonus_is_left_alone(daily, store):
    sent = []
    provider = client(daily, server(int(time.time()), sent, name=b"daily_bonus.Event"))
    assert await Runner(daily, provider, store).cycle()
    assert not sent
    await provider.close()


async def test_lost_bonus_reply_is_not_sent_again_the_same_day(daily, store):
    sent = []
    now = (int(time.time()) - RESET) // 86400 * 86400 + RESET + 3600
    provider = client(daily, server(now, sent, httpx.Response(500)))
    runner = Runner(daily, provider, store)
    assert await runner.cycle() and store.unsettled(runner.key)
    pass_time(store, 400)
    for _ in range(3):
        assert await runner.cycle()
    assert len(sent) == 1 and results(store, "reward")[0] == "pending"
    assert not store.unsettled(runner.key)
    await provider.close()


@pytest.mark.parametrize(
    "answer",
    [
        wrap(b"VoidResponse", b""),
        bonus(5000),
        bonus(int(time.time()), entity=78),
    ],
)
async def test_reply_without_new_date_is_no_proof(daily, store, answer):
    sent = []
    provider = client(daily, server(int(time.time()), sent, httpx.Response(200, content=answer)))
    runner = Runner(daily, provider, store)
    assert await runner.cycle() and store.unsettled(runner.key)
    assert results(store, "reward") == ["pending"] and len(sent) == 1
    await provider.close()


async def test_paid_bonus_stops_account(daily, store):
    sent = []
    spent = wrap(b"InventoryUpdateDTO", wallet(3, b"premium"))
    provider = client(daily, server(int(time.time()), sent, extra=spent))
    assert await Runner(daily, provider, store).cycle() is None
    assert store.restore(daily) == (None, "overspent")
    await provider.close()


async def test_refused_session_keeps_bonus(daily, store):
    sent = []
    refused = httpx.Response(202, content=f(5, EXPIRED))
    provider = client(daily, server(int(time.time()), sent, refused))
    runner = Runner(daily, provider, store)
    assert await runner.cycle() and not store.unsettled(runner.key)
    await provider.close()


def test_bonus_waits_for_reset_with_margin(daily):
    def offers(now):
        raw = city(workplace()) + bonus(10 * 86400 + RESET + 5)
        state, _ = production.prepare(raw, None, daily, now)
        return [o.request_id for o in collections.offers(state, daily, None, now)]

    ready = 11 * 86400 + RESET
    assert not offers(ready) and not offers(ready + 59)
    first, later, next_day = offers(ready + 60), offers(ready + 7000), offers(ready + 86400)
    assert first == later and len(first) == 1 and next_day != first


def test_decorated_farm_starts_like_a_plain_one(account):
    """Dekoracja ma własny wpis produkcji, który zostaje obok kolejki."""
    a = account.model_copy(update={"empty_farms": True})
    skin = f(15, b"BuildingCustomization_Test") + decoration()
    recipe = "Production4_" + FARM
    state, people = production.prepare(city(workplace(jobs=skin)), farm_design(), a, 5000)
    assert state.buildings[0].skin and not state.production
    plain, _ = production.prepare(city(workplace()), farm_design(), a, 5000)
    assert [o.recipe for o in state.offers] == [o.recipe for o in plain.offers] != []
    offer = next(o for o in state.offers if o.recipe == recipe)
    offer = offer.model_copy(update={"copies": 1})
    started = workplace(jobs=skin + job(recipe, 0, 3600))
    reply = wrap(b"VoidResponse", b"") + wrap(b"WorkersPush", roster(2, assigned=3))
    reply += wrap(b"BuildingDTO", started)
    proof = production.evidence(reply, offer, state, TS, people=people)
    after, _ = production.prepare(city(started, 3), farm_design(), a, 5001)
    assert production.verify(offer, proof, after).outcome == "confirmed"
    # Czynna kolejka też jest uzupełniana.
    assert [(o.recipe, o.workers) for o in after.offers] == [(recipe, 0)]


def test_bonus_proof_needs_same_number_and_date(daily):
    now = 12 * 86400
    raw = city(workplace())
    state, people = production.prepare(raw + bonus(10 * 86400), None, daily, now)
    (offer,) = collections.offers(state, daily, None, now)
    assert not list(
        collections.offers(state, daily.model_copy(update={"collect_daily": False}), None, now)
    )
    ts = f(1, now) + f(2, 900)
    with pytest.raises(ProtocolError):
        collections.evidence(bonus(now, entity=78), offer, state, None, people, ts)
    proof = collections.evidence(bonus(now), offer, state, None, people, ts)
    for last, entity, confirmed in ((now, 77, True), (now - 86400, 77, False), (now, 78, False)):
        after, _ = production.prepare(raw + bonus(last, entity=entity), None, daily, now)
        assert bool(collections.verify(offer, proof, after, None)) is confirmed
