"""Zmiana konfiguracji i odtwarzanie baz sprzed rozdzielenia nazwy i profilu."""

import hashlib
import sqlite3
import time
from contextlib import closing
from types import SimpleNamespace

import pytest

from rocbot.accounts import Runner
from rocbot.config import password, read_config
from rocbot.models import Offer, Snapshot
from rocbot.status import status
from rocbot.storage import MIGRATIONS, AmbiguousAccount, Store, identity


def old_database(path, account, aliases, version=3):
    digest = hashlib.sha256(account.username.casefold().encode()).hexdigest()
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("".join(MIGRATIONS[:version]) + f"PRAGMA user_version={version};")
        for alias in aliases:
            key = f"{alias}/{account.world}/{account.city}/{digest}"
            db.execute(
                """INSERT INTO accounts(account,alias,world,state,generation,updated)
                   VALUES (?,?,?,'scheduled',0,1)""",
                (key, alias, account.world),
            )
            db.execute("INSERT INTO pending VALUES (?,12345)", (key,))
            db.execute("INSERT INTO history VALUES (?,1,'sync','validated','40')", (key,))
    return key


def renamed_config(tmp_path, monkeypatch):
    monkeypatch.setenv("ROC_TZ", "UTC")
    paths = SimpleNamespace(data=tmp_path, config=tmp_path / "ACC.ini")
    paths.config.write_text(
        """[konto:tomek]
włączone = TAK
użytkownik = tESTER
świat = W
klucz_hasła = nowy
diagnostyka = TAK
""",
        encoding="utf-8",
    )
    a = read_config(paths.config)[1][0]
    return a, paths


@pytest.mark.parametrize("version", [1, 2, 3])
def test_restore_old_database_after_move(tmp_path, account, version, monkeypatch, capsys, provider):
    path = tmp_path / "roc.sqlite3"
    old_key = old_database(path, account, ["pierwsze"], version)
    a, paths = renamed_config(tmp_path, monkeypatch)
    with closing(Store(path)) as store:
        assert store.restore(a) == (12345, None)
        assert Runner(a, provider, store).key == old_key
        assert store.db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
        assert not store.db.execute("PRAGMA foreign_key_check").fetchall()
        assert store.db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
        assert store.db.execute("SELECT alias FROM accounts").fetchone()[0] == "tomek"
        assert (
            store.db.execute("SELECT detail FROM history WHERE account=?", (old_key,)).fetchone()[0]
            == "40"
        )
    status(paths)
    printed = capsys.readouterr().out
    assert "tomek" in printed and "nierozliczone=0" in printed
    assert all(
        value not in printed for value in (old_key, "pierwsze", a.username, a.password_secret)
    )


async def test_old_proof_and_limits_survive_rename(tmp_path, account, offer, data, provider):
    path = tmp_path / "db"
    key = old_database(path, account, ["stare"])
    action = Offer.model_validate(offer)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO logins VALUES (?,?)", (key, time.time()))
        db.execute("INSERT INTO collected VALUES (?,'food',13)", (key,))
        db.execute(
            "INSERT INTO intents VALUES (?,?,?,NULL,NULL)",
            (key, action.request_id, action.model_dump_json()),
        )
        db.execute(
            "INSERT INTO history VALUES (?,?,'produce','pending',?)",
            (key, time.time(), action.request_id),
        )
        db.execute(
            "UPDATE accounts SET snapshot=?", (Snapshot.model_validate(data).model_dump_json(),)
        )
    a = account.model_copy(update={"id": "inne", "password_secret": "nowy"})
    with closing(Store(path)) as store:
        assert store.restore(a) == (12345, None)
        assert not store.login(store.key_for(a), 1)
        assert store.stats(store.key_for(a)) == {"food": 13}
        assert store.stored(key).workers == 5
        assert store.unsettled(key) == [action]
        assert await Runner(a, provider, store).cycle()
        assert provider.reconciled == [action.request_id] and not provider.executed
        store.stage(key, action, {"evidence": 1})
        store.finish(key, None, "blocked")
    with closing(Store(path)) as store:
        assert store.restore(account) == (None, "blocked")
        assert store.proof(store.key_for(account), action) == {"evidence": 1}
        assert not store.db.execute("PRAGMA foreign_key_check").fetchall()


def test_conflicting_histories_skip_only_affected_account(tmp_path, account, monkeypatch, capsys):
    path = tmp_path / "roc.sqlite3"
    old_database(path, account, ["tomek", "pierwsze"])
    a, paths = renamed_config(tmp_path, monkeypatch)
    with closing(Store(path)) as store:
        for generation in (0, 100):
            assert store.restore(a.model_copy(update={"resume_generation": generation})) == (
                None,
                "ambiguous_account",
            )
        with pytest.raises(AmbiguousAccount):
            store.key_for(a)
        assert store.db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 2
        assert store.db.execute("SELECT COUNT(*) FROM pending").fetchone()[0] == 2
        assert store.restore(a.model_copy(update={"username": "other"}))[0]
    status(paths)
    assert "kilka historii" in capsys.readouterr().out


def test_new_profile_secret_rotation_and_separation(tmp_path, account, store):
    old_key = identity(account)
    store.finish(old_key, 12345)
    a = account.model_copy(update={"id": "tomek", "log_alias": "T", "password_secret": "new"})
    keys = tmp_path / "secret.json"
    keys.write_text('{"new": "replacement"}')
    assert password(keys, a).get_secret_value() == "replacement"
    assert identity(a) == old_key
    assert store.restore(a) == (12345, None)
    for change in ({"world": "W2"}, {"city": "City_Egypt"}, {"username": "someone_else"}):
        other = a.model_copy(update=change)
        assert identity(other) != old_key and store.restore(other)[0] != 12345
    assert store.db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 4
