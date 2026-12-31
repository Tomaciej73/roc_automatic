"""Odbiór 12 + 11 żołnierzy, z jedną osobą w oddziale przed odbiorem."""

import asyncio

import httpx
import pytest
from test_eu import wrap
from test_verified import capture, client, wallet

from rocbot.accounts import Runner
from rocbot.logging.messages import describe
from rocbot.models import Snapshot
from rocbot.providers import collections, production, wire
from rocbot.providers.wire import field as f
from rocbot.storage import Store
from rocbot.tasks import run_modules

RECIPE = "Production2_Building_MinoanEra_Barracks_Infantry_1"
UNIT = production.UNITS[RECIPE]
LOCATION = f(1, f(1, b"home"))


def barracks(ready):
    b = f(1, LOCATION) + f(2, RECIPE.partition("_")[2].encode()) + f(11, 2) + f(18, 3)
    if ready:
        for i, count in enumerate((12, 11)):
            b += f(
                6,
                f(1, 50 + i)
                + f(2, RECIPE.encode())
                + f(3, f(1, 100 + 300 * i))
                + f(6, i)
                + f(7, 1)
                + f(10, count)
                + f(14, 300),
            )
    return b


def squad(position, quantity):
    return wrap(
        b"UnitSquadDTO",
        f(1, UNIT.encode())
        + f(2, quantity)
        + f(3, f(2, LOCATION) + f(3, position))
        + f(5, 20 + position),
    )


def packet(ready, amount=12):
    city = f(3, b"City_Capital") + f(4, barracks(ready))
    inventory = wallet(1500) + wallet(900, b"coins") + wallet(33, b"premium")
    return (
        wrap(b"CityDTO", city)
        + wrap(b"InventoryDTO", inventory)
        + (squad(0, 1) if ready else squad(0, 12) + squad(1, amount))
    )


def reply():
    reward = f(1, b"type.googleapis.com/UnitRewardDTO") + f(2, f(2, UNIT.encode()) + f(3, 23))
    return (
        wrap(b"VoidResponse", b"")
        + wrap(b"BuildingDTO", barracks(False))
        + wrap(b"RewardsReceivedResponse", f(2, f(1, reward)) + f(3, b"collect_production"))
        + squad(0, 12)
        + squad(1, 12)
        + wrap(b"PoolTaskDTO", b"")
        + wrap(b"PlayerStatusIndicatorsDTO", b"")
    )


@pytest.fixture
def army(account, monkeypatch):
    async def immediate(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", immediate)
    return account.model_copy(
        update={"collect_units": True, "modules": ("ArmyManager",), "min_interval": 1}
    )


def initial(a):
    s = Snapshot.model_validate(wire.startup(packet(True), a.city))
    (offer,) = collections.offers(s, a, None, 1000)
    assert offer.quantity == 23
    return s, offer


def test_metadata_and_combined_reward(army):
    before, offer = initial(army)
    proof = collections.evidence(reply(), offer, before, None)
    assert proof["gains"] == {UNIT: 23}
    after = Snapshot.model_validate(wire.startup(packet(False), army.city))
    assert collections.verify(offer, proof, after, None).gained == {UNIT: 23}
    assert not collections.verify(offer, proof, before, None)
    assert collections.reply_counts(reply() + wrap(b"PrivateDataDTO", b"details"))["other"] == 1
    assert "Private" not in repr(collections.reply_counts(wrap(b"PrivateDataDTO", b"details")))


@pytest.mark.parametrize(
    "change",
    [
        "same",
        "short",
        "other",
        "wrong_type",
        "premium",
        "foreign",
        "still_queued",
        "level",
        "invalid_request",
    ],
)
def test_no_confirmation_without_exact_delta(army, change):
    before, offer = initial(army)
    if change == "invalid_request":
        offer = offer.model_copy(update={"request_id": "other"})
    proof = collections.unit_checkpoint(offer, before)
    after = Snapshot.model_validate(
        wire.startup(packet(False, 11 if change == "short" else 12), army.city)
    )
    if change == "same":
        after = before
    if change == "premium":
        after.resources["premium"] -= 1
    if change == "other":
        after.squad_slots["other"] = after.squad_slots.pop("home")
    if change == "wrong_type":
        after.squad_types["home"]["1"] = "other"
    if change == "foreign":
        after.squad_values[UNIT] += 1
    if change == "still_queued":
        after = after.model_copy(update={"production": before.production})
    if change == "level":
        after.buildings[0] = after.buildings[0].model_copy(update={"level": 4})
    assert collections.verify(offer, proof, after, None) is None


async def test_paused_060_restores_without_replaying_or_losing_baseline(army, tmp_path):
    path = tmp_path / "old.db"
    db = Store(path)
    db.restore(army)
    key = db.key_for(army)
    before, offer = initial(army)
    # 0.6.0 nie zapisywał ilości w ofercie ani typów na poszczególnych pozycjach.
    before = before.model_copy(update={"squad_types": {}})
    offer = offer.model_copy(update={"quantity": None})
    db.save(key, before)
    db.reserve(key, offer)
    db.finish(key, None, "uncertain")
    db.close()
    calls = []

    def handler(req):
        calls.append(req.url.path)
        assert req.url.path == "/game/startup"
        return httpx.Response(200, content=packet(False, 11 if len(calls) == 1 else 12))

    p = client(army, handler)
    try:
        for i in range(2):
            db = Store(path)
            try:
                assert db.restore(army)[0] is not None
                assert await Runner(army, p, db).cycle()
                assert not db.failures(key)
                if i == 0:
                    assert db.unsettled(key) == [offer]
                    assert db.proof(key, offer)["squads"] == {"0": 1}
                    assert not db.stats(key)
                else:
                    assert not db.unsettled(key)
                    assert db.stats(key) == {UNIT: 23}
                    assert await Runner(army, p, db).cycle()
                    assert db.stats(key) == {UNIT: 23}
            finally:
                db.close()
        assert calls == ["/game/startup"] * 3
    finally:
        await p.close()


@pytest.mark.parametrize("why", ["blocked", "version", "uncertain"])
def test_other_pauses_stay_paused(army, store, why):
    before, offer = initial(army)
    key = store.key_for(army)
    store.save(key, before)
    if why == "uncertain":
        offer = offer.model_copy(update={"operation": "collect"})
    store.reserve(key, offer)
    store.finish(key, None, why)
    assert store.restore(army) == (None, why)


async def test_unexpected_200_rechecks_without_writes(army, store, monkeypatch):
    writes = []
    fresh = False

    def handler(req):
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(not fresh))
        writes.append(req.url.path)
        return httpx.Response(200, content=reply() + wrap(b"NewMessageDTO", b"redacted"))

    seen = capture(monkeypatch, "check_units")
    p = client(army, handler)
    runner = Runner(army, p, store)
    try:
        assert await runner.cycle()
        (row,) = seen
        assert row["module"] == "ArmyManager" and row["details"]["expected"] == 23
        assert "Sprawdzę odbiór wojska" in describe(row, None) and "other=1" in describe(row, None)
        (intent,) = store.unsettled(runner.key)
        assert store.proof(runner.key, intent)["expected"] == 23
        for _ in range(army.login_limit + 1):
            assert await runner.cycle()
            assert not store.stats(runner.key)
            assert not store.failures(runner.key)
        fresh = True
        assert await runner.cycle()
        assert not store.unsettled(runner.key)
        assert store.stats(runner.key) == {UNIT: 23}
        assert writes == ["/game/production/collect-any-production"]
    finally:
        await p.close()


async def test_units_without_match_do_not_block_forever(army, store, monkeypatch):
    before, offer = initial(army)
    key = store.key_for(army)
    store.save(key, before)
    store.reserve(key, offer)
    with store.db:
        store.db.execute("UPDATE history SET at=at-400 WHERE result='pending'")
    seen = []

    def capture(a, module, operation, result, **details):
        if operation == "collect_units":
            row = dict(module=module, operation=operation, result=result, details=details)
            seen.append(describe(row, None))

    monkeypatch.setattr("rocbot.tasks.event", capture)
    # Jednostki zniknęły z kolejki, ale przybyło ich o jedną mniej, niż powinno.
    p = client(army, lambda _: httpx.Response(200, content=packet(False, 11)))
    try:
        assert await Runner(army, p, store).cycle()
        assert not store.unsettled(key) and not store.stats(key)
        assert len(seen) == 1 and "wynik nieznany" in seen[0]
        assert "oczekiwano 23, przed 1, po 23, pozycje 0" in seen[0]
    finally:
        await p.close()


async def test_worker_skips_summarized_once(account, store, provider, data, offer, monkeypatch):
    a = account.model_copy(update={"modules": ("ProductionManager",)})
    buildings = [dict(data["buildings"][0], uid=f"farm{i}") for i in range(4)]
    offers = [
        dict(offer, uid=b["uid"], request_id=f"job{i}-{j}", duration=d, workers=4, cost={})
        for i, b in enumerate(buildings)
        for j, d in enumerate((120, 600, 3600))
    ]
    state = Snapshot.model_validate(dict(data, workers=4, buildings=buildings, offers=offers))
    skipped = []

    def capture(a, module, operation, result, **details):
        if result == "skipped":
            skipped.append(
                describe(
                    dict(module=module, operation=operation, result=result, details=details), None
                )
            )

    monkeypatch.setattr("rocbot.tasks.event", capture)
    await run_modules(a, store.key_for(a), provider, state, store, 0)
    assert len(skipped) == 1 and "warianty 12" in skipped[0] and "farmy 4" in skipped[0]
    assert not provider.executed
