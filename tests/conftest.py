import asyncio
import time

import pytest

from rocbot.config import MODULES, Account
from rocbot.storage import Store


@pytest.fixture
def account():
    return Account(
        id="a",
        mode="execute",
        provider="eu_verified",
        username="Tester",
        world="W",
        enabled=True,
        password_secret="a",
        modules=MODULES,
        production_priority=("food",),
        worker_reserve=2,
        spending={"coins": 40},
        construction_priority=("farm",),
        research_priority=("writing",),
        army_priority=("troops",),
        battle_priority=("pve",),
        battle_limits={"pve": 2},
        rewards=True,
        bonus_codes=("TEST",),
        cycle_pause=(0, 0),
    )


@pytest.fixture
def store(tmp_path, account):
    db = Store(tmp_path / "test.db")
    db.restore(account)
    yield db
    db.close()


@pytest.fixture
def offer():
    return dict(
        request_id="test1",
        operation="produce",
        target="food",
        workers=3,
        uid="b",
        duration=300,
        cost={"coins": 10},
        premium=False,
        purchase=False,
    )


@pytest.fixture
def data(offer):
    return dict(
        city="City_Capital",
        buildings=[dict(uid="b", name="farm", level=1, x=0, y=1, culture=0)],
        resources={"coins": 20},
        workers=5,
        production=[],
        offers=[offer],
    )


class MockGameProvider:
    capabilities = frozenset(
        ("collect", "produce", "build", "upgrade", "research", "train", "battle", "reward", "bonus")
    )

    def __init__(self, data):
        self.data = data
        self.executed = []
        self.reconciled = []
        self.answer = dict(
            operation="produce", request_id="test1", outcome="confirmed", end=int(time.time()) + 300
        )
        self.resolved = None
        self.closed = False
        self.called = asyncio.Event()

    async def sync(self):
        self.called.set()
        await asyncio.sleep(0)
        if isinstance(self.data, Exception):
            raise self.data
        return self.data

    async def execute(self, offer):
        self.executed.append(offer)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    async def reconcile(self, request_id):
        self.reconciled.append(request_id)
        return self.resolved

    async def close(self):
        self.closed = True


@pytest.fixture
def provider(data):
    return MockGameProvider(data)
