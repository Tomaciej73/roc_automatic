import asyncio
import gzip
import os
import sqlite3
import subprocess
import sys
import time
from configparser import Error
from contextlib import closing

import pytest
from pydantic import ValidationError

from rocbot.app import serve
from rocbot.config import ROOT, password, read_config, read_file
from rocbot.health import healthy
from rocbot.logging import LOG, configure, event, failure, mask
from rocbot.storage import MIGRATIONS, Store


def test_example():
    _, accounts, errors = read_config(ROOT / "konta")
    assert not accounts and not errors
    # Sam wzór też musi być poprawnym plikiem konta.
    example = ROOT / "konta" / "przyklad.example.ini"
    assert read_file(example, "wzór", set(), set(), "przyklad")[1:] == ([], {})


def ini(alias="demo"):
    return f"[account:{alias}]\nusername = player{alias}\nworld = W\npassword_secret = a\nenabled = yes\n"


@pytest.mark.parametrize(
    "line",
    [
        "allow_gems=yes",
        "allow_purchases=true",
        "worker_reserve=-1",
        "modules=unknown",
        "spending={bad",
        'spending={"a":-1}',
        'spending={"a":true}',
        "debug=maybe",
        "id=other",
        "min_interval=0",
        "provider=mock",
        "password=oops",
    ],
)
def test_bad_account_isolated(tmp_path, line):
    file = tmp_path / "config"
    file.write_text(ini() + line + "\n" + ini("other"))
    _, accounts, errors = read_config(file)
    assert len(errors) == 1 and len(accounts) == 1 and accounts[0].id == "other"


def test_id_and_debug(tmp_path):
    file = tmp_path / "ini"
    file.write_text("[global]\ndebug=true\n" + ini() + ini("b") + "debug=off\n" + ini("!"))
    _, accounts, errors = read_config(file)
    assert [a.debug for a in accounts] == [True, False]
    assert len(errors) == 1


@pytest.mark.parametrize("bad", ["[global]\ntimeout=0", "[other]", "bad", ini() + ini()])
def test_bad_global(tmp_path, bad):
    file = tmp_path / "ini"
    file.write_text(bad)
    with pytest.raises((Error, ValidationError)):
        read_config(file)


@pytest.mark.parametrize("value", ["{}", '{"a":""}', "[]", '{"a":5}', "bad"])
def test_secret(tmp_path, account, value):
    file = tmp_path / "file"
    file.write_text(value)
    with pytest.raises(ValueError):
        password(file, account)


def test_rotation(tmp_path, account, monkeypatch):
    monkeypatch.setenv("ROC_LOG_BYTES", "256")
    monkeypatch.setenv("ROC_ARCHIVES", "2")
    old = tmp_path / "roc.log.9.gz"
    old.touch()
    os.utime(old, (1, 1))
    handler = configure(tmp_path)
    try:
        for i in range(12):
            event(account, "test", "rotate", "line", count=i)
        assert not old.exists()
        for name in ("roc.log", "roc.jsonl"):
            archives = list(tmp_path.glob(name + ".*.gz"))
            assert len(archives) == 2
            assert all(b"rotate" in gzip.open(f).read() for f in archives)
        assert "liczba=11" in (tmp_path / "roc.log").read_text()
    finally:
        LOG.removeHandler(handler)
        handler.close()


def test_exception_and_debug(tmp_path, account):
    handler = configure(tmp_path)
    mask("veryprivate")
    try:
        event(account, "test", "hidden", "line", level="DEBUG")
        a = account.model_copy(update={"debug": True})
        event(a, "test", "visible", "line", level="DEBUG", detail="veryprivate")
        try:
            raise ValueError("veryprivate")
        except ValueError as exc:
            failure(a, "test", "exception", exc)
        logs = (tmp_path / "roc.log").read_text()
        assert "ślad_stosu=" in logs and "visible" in logs and "hidden" not in logs
        assert "veryprivate" not in logs and "ValueError" in logs
    finally:
        LOG.removeHandler(handler)
        handler.close()


def env(folder):
    return dict(
        os.environ,
        PYTHONPATH=str(ROOT / "src"),
        ROC_DATA_DIR=str(folder),
        ROC_LOG_DIR=str(folder),
        ROC_CONFIG=str(folder / "ini"),
    )


def test_streams(tmp_path):
    script = """
from rocbot.logging import Streams,configure,mask
import os,sys
from pathlib import Path
configure(Path(os.environ['ROC_LOG_DIR']))
mask('passphrase')
with Streams():
    print('first-line')
    print('second-line',file=sys.stderr)
    os.write(2,b'Authorization: abc\\nCookie: xyz\\npassphrase\\n')
"""
    result = subprocess.run(
        [sys.executable, "-u", "-c", script], env=env(tmp_path), capture_output=True, check=True
    )
    assert not result.stdout and not result.stderr
    log = (tmp_path / "roc.log").read_text()
    assert log.count("first-line") == log.count("second-line") == 1
    assert "abc" not in log and "xyz" not in log and "passphrase" not in log


def test_startup_error(tmp_path):
    (tmp_path / "ini").write_text("veryprivate")
    result = subprocess.run(
        [sys.executable, "-m", "rocbot"], env=env(tmp_path), capture_output=True
    )
    assert result.returncode == 1
    log = (tmp_path / "roc.log").read_text()
    assert "BŁĄD KRYTYCZNY" in log and "veryprivate" not in log


def test_process_restart_signal_and_health(tmp_path):
    (tmp_path / "ini").write_text("[global]\ndebug=on")
    for _ in range(2):
        proc = subprocess.Popen([sys.executable, "-m", "rocbot"], env=env(tmp_path))
        try:
            for _ in range(200):
                if healthy(tmp_path) or proc.poll() is not None:
                    break
                time.sleep(0.05)
            assert healthy(tmp_path)
            os.utime(tmp_path / "alive", (1, 1))
            assert not healthy(tmp_path)
        finally:
            proc.terminate()
            assert proc.wait(timeout=10) == 0
        assert not healthy(tmp_path)
    assert (tmp_path / "roc.log").read_text().count("wynik=zatrzymano") == 2


@pytest.mark.parametrize("line", ["moduły = produkcjaa", "moduły = ALL"])
async def test_all_profiles_invalid_never_signals_healthy(tmp_path, monkeypatch, line):
    monkeypatch.setenv("ROC_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ROC_CONFIG", str(tmp_path / "ini"))
    monkeypatch.setenv("ROC_SECRETS", str(tmp_path / "keys"))
    (tmp_path / "ini").write_text(ini() + line)
    (tmp_path / "keys").write_text("{}")
    (tmp_path / "alive").touch()

    class StopAfterFirstCheck(asyncio.Event):
        async def wait(self):
            assert not healthy(tmp_path)
            self.set()

    stop = StopAfterFirstCheck()
    await serve(stop)
    assert stop.is_set() and not (tmp_path / "alive").exists()


async def test_schedule_and_recovery(tmp_path, monkeypatch, provider):
    monkeypatch.setenv("ROC_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ROC_CONFIG", str(tmp_path / "ini"))
    monkeypatch.setenv("ROC_SECRETS", str(tmp_path / "keys"))
    (tmp_path / "ini").write_text(ini() + ini("b").replace("secret = a", "secret = missing"))
    (tmp_path / "keys").write_text('{"a":"fake"}')
    stop = asyncio.Event()

    def factory(a, pwd):
        assert a.id == "demo"
        return provider

    task = asyncio.create_task(serve(stop, factory))
    await asyncio.wait_for(provider.called.wait(), 5)
    stop.set()
    await task
    assert provider.closed
    db = sqlite3.connect(tmp_path / "roc.sqlite3")
    assert {row[0] for row in db.execute("SELECT state FROM accounts")} == {"scheduled", "paused"}
    assert db.execute("SELECT due FROM pending").fetchone()[0] > time.time()
    db.close()


def test_migration(tmp_path):
    path = tmp_path / "db"
    db = sqlite3.connect(path)
    db.executescript(MIGRATIONS[0] + "PRAGMA user_version=1;")
    db.close()
    store = Store(path)
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert store.db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    store.close()


def test_secret_fix_rechecked_without_resuming_protocol_pause(store, account):
    from rocbot.storage import identity

    store.finish(identity(account), None, "configuration")
    assert store.restore(account)[0]
    store.finish(identity(account), None, "blocked")
    assert store.restore(account) == (None, "blocked")


async def test_migrated_account_uses_old_row_for_bad_and_rotated_secret(
    tmp_path, monkeypatch, provider
):
    from test_identity import old_database, renamed_config

    a, paths = renamed_config(tmp_path, monkeypatch)
    path = tmp_path / "roc.sqlite3"
    old = old_database(path, a, ["pierwsze"])
    monkeypatch.setenv("ROC_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ROC_CONFIG", str(paths.config))
    monkeypatch.setenv("ROC_SECRETS", str(tmp_path / "keys"))
    (tmp_path / "keys").write_text('{"poprzedni":"przyklad"}')

    def factory(profile, pwd):
        assert profile.id == "tomek" and pwd.get_secret_value() == "przyklad"
        return provider

    stop = asyncio.Event()
    stop.set()
    await serve(stop, factory)
    with closing(Store(path)) as store:
        assert store.key_for(a) == old
        assert store.db.execute("SELECT reason FROM accounts").fetchone()[0] == "configuration"
    assert not provider.called.is_set()
    (tmp_path / "keys").write_text('{"nowy":"przyklad"}')
    stop.clear()
    task = asyncio.create_task(serve(stop, factory))
    try:
        await asyncio.wait_for(provider.called.wait(), 5)
    finally:
        stop.set()
        await task
    with closing(Store(path)) as store:
        assert store.key_for(a) == old
        assert store.db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
        assert store.stored(old).workers == 5
