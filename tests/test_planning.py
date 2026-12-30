import time
from types import SimpleNamespace

import pytest

from rocbot.models import Offer, Snapshot
from rocbot.policies import next_sync, refusal
from rocbot.providers.wire import bonus
from rocbot.status import status
from rocbot.storage import identity
from rocbot.tasks import (
    AllianceManager,
    CityOptimizer,
    ProductionManager,
    TradeManager,
    WorkerManager,
)


def test_workforce(data, account):
    template = data["buildings"][0]
    data["buildings"] = [dict(template, uid=str(i)) for i in range(5)]
    data.update(
        offers=[], workers=1, total_workers=17, assignments={"0": 3, "1": 3, "2": 3, "3": 4, "4": 3}
    )
    state = Snapshot.model_validate(data)
    _, info = WorkerManager().analyze(account, state, None, None)
    assert info["usable"] == 0 and sum(info["assigned"].values()) == 16
    with pytest.raises(ValueError):
        Snapshot.model_validate(dict(data, workers=2))


def test_weighted_assignment(account, data, offer):
    data["buildings"].append(dict(data["buildings"][0], uid="extra", bonus=100))
    data["offers"].append(dict(offer, uid="extra", request_id="fast", output={"food": 40}))
    offer.update(output={"food": 40})
    state = Snapshot.model_validate(data)
    assert WorkerManager().plan(account, state) == {"extra": 3}
    assert WorkerManager().plan(account.model_copy(update={"army_workers": 1}), state) == {}
    assert (
        ProductionManager().select(account.model_copy(update={"weights": {"goods": 10}}), state)
        == []
    )


def test_reservations(account, data, offer):
    data["offers"].append(
        dict(offer, operation="research", target="writing", cost={"coins": 11}, request_id="r")
    )
    state = Snapshot.model_validate(data)
    assert refusal(account, state, state.offers[0], time.time()) == "resources"
    assert refusal(account, state, state.offers[1], time.time()) is None
    assert (
        refusal(
            account, state, state.offers[1].model_copy(update={"cost": {"premium": 1}}), time.time()
        )
        == "premium_forbidden"
    )


def test_trade_and_alliance(account, data, offer):
    a = account.model_copy(
        update={
            "goals": {"food": 20},
            "trade_rates": {"food": 1.0, "coins": 1.0},
            "trade_limits": {"accept": 1},
            "alliance_limits": {"coins": 10},
        }
    )
    data.update(alliance=["sawmill"])
    offer.update(operation="trade", trade_type="accept", output={"food": 12})
    data["offers"].append(dict(offer, request_id="donate", operation="alliance", target="sawmill"))
    state = Snapshot.model_validate(data)
    assert TradeManager().select(a, state) == [state.offers[0]]
    assert not TradeManager().select(
        a.model_copy(update={"goals": {"coins": 20, "food": 20}}), state
    )
    assert AllianceManager().select(a, state) == [state.offers[1]]
    assert refusal(a, state, state.offers[1], time.time()) is None
    assert refusal(account, state, state.offers[1], time.time()) == "requirements"


def test_army_and_combat_limits(data, account, offer):
    state = Snapshot.model_validate(
        dict(data, training={"troops": 2}, units={"troops": 8}, commanders=["c"])
    )
    train = Offer.model_validate(
        dict(offer, operation="train", target="troops", quantity=1, limit=10)
    )
    assert refusal(account, state, train, time.time()) == "requirements"
    battle = Offer.model_validate(
        dict(offer, operation="battle", battle_type="pve", attempts=1, max_losses=3, commander="c")
    )
    assert refusal(account, state, battle, time.time()) == "requirements"
    assert refusal(account, state, battle.model_copy(update={"max_losses": 2}), time.time()) is None
    assert (
        refusal(
            account,
            state,
            battle.model_copy(update={"max_losses": 2, "battle_type": "event"}),
            time.time(),
        )
        == "requirements"
    )


def test_tiles_and_culture(account, data):
    data.update(offers=[], expansions=[dict(x=0, y=0, width=5, height=1)])
    b = data["buildings"][0]
    b.update(
        x=0,
        y=0,
        width=1,
        height=1,
        swappable=True,
        thresholds=[10, 20, 30],
        full_at=30,
        name="Building_X_Farm_test",
        bonus=0,
    )
    data["buildings"].append(
        dict(
            uid="em",
            name="emitter",
            level=2,
            x=4,
            y=0,
            width=1,
            height=1,
            emission=30,
            radius=1,
            culture=0,
        )
    )
    s = Snapshot.model_validate(data)
    assert [bonus(x, b["thresholds"]) for x in (9, 10, 20, 30)] == [0, 25, 50, 100]
    opt = CityOptimizer()
    assert "(3, 0)" in opt.analyze(account, s, None, None)[1]["recommendation"]
    assert (
        "recommendation"
        not in opt.analyze(account.model_copy(update={"blocked_tiles": [(3, 0)]}), s, None, None)[1]
    )


def test_event_deadlines(account, data):
    data.update(deadlines=[1, 2000, 1100])
    data["offers"][0].update(available_at=1050)
    assert next_sync(account, Snapshot.model_validate(data), 1000) == 1050


def test_account_report(tmp_path, monkeypatch, account, store, data, capsys):
    monkeypatch.setenv("ROC_TZ", "Europe/Warsaw")
    config = tmp_path / "test.ini"
    config.write_text("[account:a]\nworld=W\nusername=Tester\npassword_secret=test\nenabled=on")
    store.save(identity(account), Snapshot.model_validate(data))
    store.db.execute("VACUUM INTO ?", (str(tmp_path / "roc.sqlite3"),))
    status(SimpleNamespace(data=tmp_path, config=config))
    output = capsys.readouterr().out
    assert "ostatnia_synchronizacja=20" in output and "następne_zadanie=20" in output
    assert "Tester" not in output


def test_premium_opt_in_is_simulation_only(account, data, offer):
    from rocbot.config import Account

    account_data = account.model_dump()
    account_data.update(allow_gems=True, spending={"premium": 1})
    with pytest.raises(ValueError):
        Account.model_validate(account_data)
    a = Account.model_validate(dict(account_data, mode="simulate"))
    o = Offer.model_validate(dict(offer, premium=True, cost={"premium": 1}))
    state = Snapshot.model_validate(dict(data, resources={"premium": 1}))
    assert refusal(a, state, o, time.time()) is None
    assert refusal(account, state, o, time.time()) == "premium_forbidden"
