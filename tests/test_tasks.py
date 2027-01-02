import asyncio
import time

import pytest

from rocbot.accounts import Runner
from rocbot.models import Snapshot
from rocbot.policies import next_sync
from rocbot.storage import Store, identity
from rocbot.tasks import CityOptimizer
from rocbot.validation import Pause, SessionExpired, Temporary


@pytest.mark.parametrize(
    "change",
    [
        {"workers": -1},
        {"workers": True},
        {"resources": {"x": "3"}},
        {"production": [{}]},
        {"buildings": []},
        {"city": "City_Egypt"},
        {"buildings": [{"uid": "!"}]},
        {"wrong": "data"},
    ],
)
async def test_invalid_state(account, provider, store, change):
    provider.data.update(change)
    runner = Runner(account, provider, store)
    # Nieczytelny stan nie kończy pracy. Bot próbuje coraz rzadziej i niczego nie wysyła.
    first = await runner.cycle() - time.time()
    second = await runner.cycle() - time.time()
    assert 290 < first <= 300 and 590 < second <= 600
    assert not provider.executed and store.restore(account)[0]


@pytest.mark.parametrize(
    "change",
    [
        {"workers": 4},
        {"workers": None},
        {"resources": {}},
        {"resources": {"coins": 9}},
        {"production": None},
        {"production": [{"uid": "b", "end": 1, "workers": 1, "name": "food"}]},
    ],
)
async def test_insufficient_or_occupied(account, provider, store, change):
    provider.data.update(change)
    assert await Runner(account, provider, store).cycle()
    assert not provider.executed


@pytest.mark.parametrize(
    "change",
    [
        {"cost": {"coins": -1}},
        {"uid": "unknown"},
        {"workers": -1},
        {"duration": 0},
        {"cost": {"coins": 41}},
        {"purchase": True},
        {"premium": True},
        {"cost": {"gems": 1}},
        {"target": "other"},
    ],
)
async def test_bad_or_unsafe_offer(account, provider, store, offer, change):
    offer.update(change)
    await Runner(account, provider, store).cycle()
    assert not provider.executed


async def test_ledger_and_scheduling(account, provider, store):
    runner = Runner(account, provider, store)
    first, second = await asyncio.gather(runner.cycle(), runner.cycle())
    assert first == provider.answer["end"] and second is None
    assert store.restore(account)[0] == first
    await runner.cycle()
    assert len(provider.executed) == 1
    assert not store.unsettled(runner.key)


async def test_ambiguous_restart_and_reconcile(account, provider, tmp_path):
    provider.answer = Temporary()
    path = tmp_path / "ledger.db"
    db = Store(path)
    db.restore(account)
    before = await Runner(account, provider, db).cycle()
    db.close()
    db = Store(path)
    assert db.restore(account)[0] == before
    runner = Runner(account, provider, db)
    assert len(db.unsettled(runner.key)) == 1
    await runner.cycle()
    provider.resolved = dict(
        operation="produce", request_id="test1", outcome="confirmed", end=int(time.time()) + 60
    )
    await runner.cycle()
    await runner.cycle()
    assert provider.reconciled == ["test1", "test1"]
    assert not db.unsettled(runner.key)
    assert len(provider.executed) == 1
    db.close()


@pytest.mark.parametrize(
    "answer",
    [
        {},
        dict(outcome="confirmed", operation="produce", request_id="test1"),
        dict(outcome="rejected", operation="produce", request_id="other"),
    ],
)
async def test_no_fake_success(account, provider, store, answer):
    provider.answer = answer
    assert await Runner(account, provider, store).cycle() > time.time() + 290
    assert store.unsettled(identity(account))
    assert not store.db.execute("SELECT 1 FROM history WHERE result='confirmed'").fetchall()


async def test_rejection(account, provider, store):
    provider.answer = dict(outcome="rejected", operation="produce", request_id="test1")
    runner = Runner(account, provider, store)
    await runner.cycle()
    await runner.cycle()
    assert len(provider.executed) == 1
    assert store.db.execute("SELECT reason FROM errors").fetchone()[0] == "produce_rejected"


@pytest.mark.parametrize("problem", [SessionExpired("expired"), Pause("blocked")])
async def test_account_isolation(account, provider, store, problem):
    second = account.model_copy(update={"id": "b", "username": "different"})
    store.restore(second)
    bad = Runner(account, type(provider)(problem), store)
    good = Runner(second, provider, store)
    paused, scheduled = await asyncio.gather(bad.cycle(), good.cycle())
    assert paused is None and scheduled and len(provider.executed) == 1
    assert store.restore(account)[0] is None


async def test_program_error_does_not_end_work(account, provider, store):
    bad = Runner(account, type(provider)(RuntimeError()), store)
    assert await bad.cycle() > time.time() + 290 and store.restore(account)[0]
    assert await Runner(account, provider, store).cycle() and len(provider.executed) == 1
    assert store.failures(bad.key) == 0


async def test_backoff(account, provider, store):
    provider.data = Temporary()
    runner = Runner(account, provider, store)
    due = await runner.cycle()
    assert await runner.cycle() >= due + 59
    provider.data = Temporary(600)
    assert await runner.cycle() >= time.time() + 599


async def test_collection_and_completion(account, provider, store, offer):
    now = int(time.time())
    provider.data["production"] = [dict(uid="b", name="food", workers=3, end=now + 90)]
    offer.update(operation="collect", workers=0, cost={})
    provider.answer = dict(
        operation="collect", outcome="confirmed", request_id="test1", gained={"food": 30}
    )
    runner = Runner(account, provider, store)
    assert await runner.cycle() == now + 90
    assert not provider.executed
    assert store.db.execute("SELECT end FROM production").fetchone()[0] == now + 90
    provider.data["production"][0]["end"] = now - 1
    await runner.cycle()
    await runner.cycle()
    assert store.stats(runner.key) == {"food": 30}


def test_workers_and_limits(data, account):
    data.update(worker_available_at=102)
    assert next_sync(account, Snapshot.model_validate(data), 100) == 110


@pytest.mark.parametrize(
    ("op", "target"),
    [
        ("train", "troops"),
        ("upgrade", "farm"),
        ("build", "farm"),
        ("research", "writing"),
        ("reward", "daily"),
        ("battle", "pve"),
        ("bonus", "TEST"),
    ],
)
async def test_managers(account, provider, store, offer, op, target):
    offer.update(operation=op, target=target, workers=0, cost={}, level=2, quantity=1)
    if op == "build":
        provider.data["buildings"][0].update(width=1, height=1)
        provider.data.update(expansions=[dict(x=0, y=0, width=4, height=4)])
        offer.update(site=dict(x=1, y=1, width=2, height=2))
    if op == "train":
        provider.data.update(units={"troops": 2}, training={"troops": 0})
        offer.update(limit=3)
    if op == "battle":
        provider.data.update(commanders=["test"])
        offer.update(battle_type="pve", attempts=1, commander="test", max_losses=2)
    provider.answer = dict(
        operation=op,
        outcome="confirmed",
        request_id="test1",
        gained={"food": 3},
        end=int(time.time()) + 60,
        losses=2,
        battle="won",
    )
    runner = Runner(account, provider, store)
    await runner.cycle()
    assert len(provider.executed) == 1
    assert not store.unsettled(runner.key)
    if op == "battle":
        assert store.db.execute("SELECT COUNT(*) FROM battles").fetchone()[0] == 1
    if op == "bonus":
        offer["request_id"] = "x"
        await runner.cycle()
        assert len(provider.executed) == 1
        assert store.db.execute("SELECT code FROM codes").fetchone()[0] == "TEST"


async def test_read_only_and_disabled_modules(account, provider, store):
    runner = Runner(account.model_copy(update={"modules": ()}), provider, store)
    await runner.cycle()
    provider.capabilities = frozenset()
    await Runner(account, provider, store).cycle()
    assert not provider.executed


def test_swap(data):
    first = data["buildings"][0]
    first.update(width=2, height=2, swappable=True, culture=20, full_at=10)
    data["buildings"].append(dict(first, uid="b2", culture=10, full_at=20, x=4))
    result, info = CityOptimizer().analyze(None, Snapshot.model_validate(data), None, None)
    assert result == "estimate" and info["estimated_gain"] == 1


async def test_timeout_is_reconciled_and_never_reissued(account, provider, store):
    provider.answer = TimeoutError()
    runner = Runner(account, provider, store)
    assert await runner.cycle()
    assert await runner.cycle()
    assert len(provider.executed) == 1 and provider.reconciled == ["test1"]


@pytest.mark.parametrize("missing", [None, "capabilities", "production", "resources"])
async def test_incomplete_read_does_not_settle_write(account, provider, store, data, missing):
    provider.answer = TimeoutError()
    runner = Runner(account, provider, store)
    assert await runner.cycle()
    with store.db:
        store.db.execute("UPDATE history SET at=at-3600 WHERE result='pending'")
    if missing == "capabilities":
        provider.capabilities = frozenset()
    elif missing:
        data[missing] = None
    for _ in range(account.login_limit + 1):
        due = await runner.cycle()
        assert due and not store.failures(runner.key)
        assert bool(store.unsettled(runner.key)) is bool(missing)
        if missing:
            # Częstsze odczyty niczego już nie wyjaśnią.
            assert due > time.time() + account.sync_interval - 60
    assert len(provider.executed) == 1


@pytest.mark.parametrize("outcome", ["expired", "already_used"])
async def test_code_history(account, provider, store, offer, outcome):
    offer.update(operation="bonus", target="TEST", workers=0, cost={})
    provider.answer = dict(operation="bonus", request_id="test1", outcome=outcome)
    runner = Runner(account, provider, store)
    await runner.cycle()
    assert store.db.execute("SELECT outcome FROM codes").fetchone()[0] == outcome
    offer.update(request_id="test2")
    await runner.cycle()
    assert len(provider.executed) == 1
