import json
import logging
import os
import re
import subprocess
import sys
from datetime import UTC

import pytest
from test_verified import packet

from rocbot.config import ROOT, password, read_config
from rocbot.logging import LOG, Console, LocalTime, configure, event, mask
from rocbot.logging.diagnostics import snapshot_events
from rocbot.models import Snapshot
from rocbot.providers.wire import Fields, startup
from rocbot.providers.wire import field as f
from rocbot.storage import identity


@pytest.fixture
def journal(tmp_path, monkeypatch):
    monkeypatch.setenv("ROC_CONSOLE", "0")
    root = logging.getLogger()
    saved = root.handlers.copy()
    handler = configure(tmp_path)
    try:
        yield tmp_path / "roc.jsonl"
    finally:
        LOG.removeHandler(handler)
        handler.close()
        root.handlers = saved


def test_key_alias_and_identity(tmp_path, journal):
    conf = tmp_path / "ACC.ini"
    conf.write_text("""[konto:pierwsze]
włączone = tak
diagnostyka = TAK
użytkownik = user@example.com
świat = 2
klucz_hasła = oddzielny_klucz
""")
    account = read_config(conf)[1][0]
    assert account.display_name == "pierwsze"
    conf.write_text(conf.read_text() + "alias_logów = tomek\n")
    _, accounts, errors = read_config(conf)
    assert not errors
    a = accounts[0]
    assert a.display_name == "tomek" and identity(a) == identity(account)
    keys = tmp_path / "keys"
    keys.write_text('{"oddzielny_klucz":"niewidoczne"}')
    assert password(keys, a).get_secret_value() == "niewidoczne"
    event(a, "http", "login", "response", level="DEBUG", status=200, elapsed=0.15)
    payload = json.loads(journal.read_text())
    assert payload["account"] == "tomek" and payload["details"] == {"status": 200, "ms": 150.0}
    assert payload["level"] == "DEBUG" and payload["channel"] == "technical"
    assert "tomek" in (tmp_path / "roc.log").read_text()
    for path in (journal, tmp_path / "roc.log"):
        assert not any(
            word in path.read_text()
            for word in ("pierwsze", "oddzielny_klucz", "niewidoczne", "user@example.com")
        )


def test_json_types_masking_and_channel(account, journal):
    mask("tajna-wartosc")
    event(account, "http", "city", "response", level="DEBUG", status=200)
    event(
        account,
        "tasks",
        "bonus",
        "confirmed",
        target="NIEWIDOCZNY",
        available=0,
        workers=None,
        gained={"food": 50},
        nested={"authorization": "ABC", "data": ["tajna-wartosc", "p\nq"]},
    )
    raw = journal.read_text()
    assert len(raw.splitlines()) == 1
    row = json.loads(raw)
    assert (
        row["channel"] == "business"
        and row["details"]["available"] == 0
        and row["details"]["workers"] is None
    )
    assert row["details"]["gained"] == {"food": 50} and row["details"]["nested"]["data"][1] == "p q"
    for value in ("NIEWIDOCZNY", "ABC", "tajna-wartosc", "\x1b"):
        assert value not in raw and value not in journal.with_name("roc.log").read_text()


@pytest.mark.parametrize("mode", ["1", "plain", "json", "0", "debug"])
def test_console_modes_and_streams(tmp_path, mode):
    script = """
from pathlib import Path
import os
from rocbot.logging import configure,Streams,event
from rocbot.config import Account
a=Account(id="pierwsze",log_alias="tomek",world="2",username="test",password_secret="hidden",debug=True)
configure(Path(os.environ["OUTPUT"]))
with Streams():
    event(a,"http","login","response",level="DEBUG",method="POST",status=200,elapsed=.025)
    event(a,"tasks","collect","confirmed",gained={"food":2})
    event(a,"accounts","pause","paused",level="ERROR",reason="session_taken")
"""
    env = dict(
        os.environ,
        PYTHONPATH=str(ROOT / "src"),
        ROC_CONSOLE=mode,
        OUTPUT=str(tmp_path),
        PYTHONUTF8="1",
    )
    proc = subprocess.run(
        [sys.executable, "-u", "-c", script], env=env, capture_output=True, check=True, timeout=10
    )
    out, err = proc.stdout.decode(), proc.stderr.decode()
    raw = (tmp_path / "roc.jsonl").read_text()
    assert (
        len(raw.splitlines()) == 3
        and "\x1b" not in raw
        and "\x1b" not in (tmp_path / "roc.log").read_text()
    )
    if mode == "0":
        assert not out and not err
    elif mode == "json":
        assert (out + err).splitlines() == raw.splitlines()
        assert json.loads(err)["level"] == "ERROR"
    else:
        assert ("\x1b[" in out) == (mode in ("1", "debug"))
        assert "[tomek@EU2]" in out and "[DEBUG]" in out and "[ERROR]" in err
        assert len(out.splitlines()) == (1 if mode == "debug" else 2)


def with_workers(*workers):
    raw = packet(5000)
    parts = list(Fields(raw).many(1))
    first = Fields(parts[0])
    city = bytes(first.one(2)) + b"".join(f(5, w) for w in workers)
    return f(1, f(1, first.one(1)) + f(2, city)) + f(1, bytes(parts[1]))


def test_trade_workers_do_not_hide_farm_workers_or_inflate_free(account, journal):
    other = [f(1, f(1, f"extra{n}".encode())) + f(2, 1) for n in range(4)]
    other[0] += f(3, f(1, 8)) + f(4, f(1, 100))
    state = Snapshot.model_validate(startup(with_workers(*other), account.city))
    assert (state.worker_rows, state.separate_workers, state.workers, state.total_workers) == (
        8,
        4,
        1,
        4,
    )
    assert state.assignments == {"unit": 3}
    snapshot_events(account.model_copy(update={"debug": True}), state)
    by_op = {
        r["operation"]: r["details"] for r in map(json.loads, journal.read_text().splitlines())
    }
    assert by_op["roster"]["free"] == 1 and by_op["queue"]["durations"] == [3600] * 3
    assert by_op["queue"]["jobs"] == 3 and by_op["queue"]["ready_count"] == 1
    assert "worker0" not in journal.read_text()


def test_workers_away_do_not_block_planning(account, journal, store):
    """Rozbudowa, port handlowy i odpoczynek zajmują robotnika, ale przydział pozostaje znany."""
    place = f(2, f(1, b"inny-budynek"))
    away = [
        f(3, f(1, 1) + place) + f(4, f(1, 100)),
        f(3, f(1, 3) + f(3, 7)),
        f(3, f(1, 5) + place),
        f(4, f(1, 100)),
    ]
    crews = [f(2, role) + f(3, f(1, 5) + place) for role in (2, 3, 4, 5)]
    rows = [f(1, f(1, f"extra{n}".encode())) + row for n, row in enumerate(away + crews)]
    state = Snapshot.model_validate(startup(with_workers(*rows), account.city))
    assert (state.workers, state.total_workers, state.away_workers) == (1, 8, 4)
    assert state.assignments == {"unit": 3} and state.separate_workers == 4
    snapshot_events(account.model_copy(update={"debug": True}), state)
    messages = [json.loads(row)["message"] for row in journal.read_text().splitlines()]
    assert "Pracownicy: 1 wolny - 7 zajętych, poza budynkami miasta 4" in messages
    key = store.key_for(account)
    store.save(key, state)
    unknown = dict(workers=None, total_workers=None, assignments=None, away_workers=0)
    store.save(key, state.model_copy(update=unknown))
    assert (store.stored(key).away_workers, store.stored(key).total_workers) == (4, 8)


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        (f(2, 99), "worker_role_unknown"),
        (f(5, 1), "worker_row_unknown"),
        (f(3, f(1, 6)), "worker_binding_unknown"),
        (f(3, f(2, f(1, b"nieznany"))), "worker_binding_unknown"),
        (f(3, b""), "worker_binding_unknown"),
    ],
)
def test_unrecognized_worker_diagnostic(account, journal, extra, reason):
    state = Snapshot.model_validate(
        startup(with_workers(f(1, f(1, b"privateid")) + extra), account.city)
    )
    assert state.workers is None and state.assignments is None and state.worker_issue == reason
    snapshot_events(account.model_copy(update={"debug": True}), state)
    row = next(
        row
        for row in map(json.loads, journal.read_text().splitlines())
        if row["operation"] == "roster"
    )
    assert row["details"]["reason"] == reason
    assert row["message"].startswith("Pracownicy: brak danych (")
    assert "privateid" not in journal.read_text()


@pytest.mark.parametrize(
    ("free", "total", "message"),
    [
        (1, 17, "1 wolny - 16 zajętych"),
        (0, 1, "0 wolnych - 1 zajęty"),
        (17, 17, "17 wolnych - 0 zajętych"),
        (3, None, "3 wolnych - brak danych o zajętych"),
    ],
)
def test_readable_console_and_json(account, data, journal, monkeypatch, free, total, message):
    monkeypatch.setattr(LocalTime, "zone", UTC)
    a = account.model_copy(update={"debug": True, "log_alias": "tomek", "world": "2"})
    state = Snapshot.model_validate({**data, "workers": free, "total_workers": total})
    snapshot_events(a, state)
    row = next(
        r for r in map(json.loads, journal.read_text().splitlines()) if r["operation"] == "roster"
    )
    assert row["world"] == "2" and row["account"] == "tomek"
    assert row["message"] == f"Pracownicy: {message}"
    assert row["details"]["free"] == free
    record = logging.makeLogRecord(
        {"created": 13 * 3600 + 29 * 60 + 28, "levelname": "DEBUG", "payload": row}
    )
    line = Console(False).format(record)
    assert line == f"13:29:28  [DEBUG]  [tomek@EU2]  [Dane]       Pracownicy: {message}"
    colored = Console(True).format(record)
    assert "\x1b[" in colored and re.sub(r"\x1b\[\d+m", "", colored) == line


def test_farm_queue_description_and_no_double_prefix(account, journal):
    a = account.model_copy(update={"debug": True, "id": "tomek", "world": "EU2"})
    state = Snapshot.model_validate(startup(with_workers(), account.city))
    snapshot_events(a, state)
    row = next(
        r for r in map(json.loads, journal.read_text().splitlines()) if r["operation"] == "queue"
    )
    assert "kolejka 3/3, gotowe 1, w toku 1, czeka 1" in row["message"]
    record = logging.makeLogRecord({"levelname": "DEBUG", "payload": row})
    assert "[tomek@EU2]" in Console(False).format(record)


def test_trade_tokens_are_shown_and_secrets_are_not():
    from rocbot.logging import _safe, clean

    assert _safe("gained", {"trade_tokens": 1500, "food": 2}) == {"trade_tokens": 1500, "food": 2}
    assert clean("Kupuję wool, najwyżej trade_tokens=1500") == (
        "Kupuję wool, najwyżej trade_tokens=1500"
    )
    for name in ("secretary", "event_winter_tokens", "EvolutionToken|Building_EventAztec_1"):
        assert clean(name) == name and _safe("gained", {name: 3}) == {name: 3}
    for text in (
        "secret=abc",
        "event_tokens=abc",
        "token=abc",
        "my_trade_tokens=1",
        "trade_tokens=1 token=abc",
        "access_token",
    ):
        assert clean(text) == "[UKRYTO]"
    hidden = _safe("headers2", {"x-auth-token": "abc", "trade_token": "abc"})
    assert set(hidden.values()) == {"[UKRYTO]"}
