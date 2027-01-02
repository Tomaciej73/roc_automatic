"""Jedna pętla zdarzeń i krótkie transakcje kończone przed każdym await."""

import hashlib
import json
import sqlite3
import time
from pathlib import Path

from rocbot.logging import event
from rocbot.models import Offer, Snapshot
from rocbot.validation import SessionExpired

MIGRATIONS = (
    """
    CREATE TABLE accounts (
        account TEXT PRIMARY KEY, alias TEXT NOT NULL, world TEXT NOT NULL,
        state TEXT NOT NULL, reason TEXT, generation INTEGER NOT NULL, failures INTEGER NOT NULL DEFAULT 0,
        updated REAL NOT NULL, snapshot TEXT
    );
    CREATE TABLE pending (
        account TEXT PRIMARY KEY REFERENCES accounts, due REAL NOT NULL
    );
    CREATE TABLE history (
        account TEXT NOT NULL REFERENCES accounts, at REAL NOT NULL,
        operation TEXT NOT NULL, result TEXT NOT NULL, detail TEXT
    );
    CREATE INDEX history_time ON history(account,at);
    CREATE TABLE errors (
        account TEXT NOT NULL REFERENCES accounts, at REAL NOT NULL, reason TEXT NOT NULL
    );
    CREATE TABLE production (
        account TEXT NOT NULL REFERENCES accounts, building TEXT NOT NULL,
        end INTEGER NOT NULL, details TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE intents (
        account TEXT NOT NULL REFERENCES accounts, request TEXT NOT NULL,
        offer TEXT NOT NULL, result TEXT, PRIMARY KEY(account,request)
    );
    CREATE TABLE codes (
        account TEXT NOT NULL REFERENCES accounts, code TEXT NOT NULL,
        outcome TEXT NOT NULL, PRIMARY KEY(account,code)
    );
    CREATE TABLE battles (
        account TEXT NOT NULL REFERENCES accounts, request TEXT NOT NULL,
        receipt TEXT NOT NULL, PRIMARY KEY(account,request)
    );
    CREATE TABLE collected (
        account TEXT NOT NULL REFERENCES accounts, resource TEXT NOT NULL,
        quantity INTEGER NOT NULL, PRIMARY KEY(account,resource)
    );
    """,
    """
    ALTER TABLE accounts ADD COLUMN synced REAL;
    ALTER TABLE intents ADD COLUMN proof TEXT;
    CREATE TABLE logins(account TEXT NOT NULL REFERENCES accounts, at REAL NOT NULL);
    CREATE INDEX login_time ON logins(account,at);
    CREATE TABLE earnings(account TEXT NOT NULL REFERENCES accounts, at REAL NOT NULL, resource TEXT NOT NULL, quantity INTEGER NOT NULL);
    CREATE INDEX earnings_time ON earnings(account,at);
    CREATE INDEX operation_time ON history(account,operation,result,at);
    """,
    """
    CREATE INDEX legacy_profile ON accounts(substr(account, instr(account, '/') + 1));
    """,
)


class AmbiguousAccount(Exception):
    """Kilka historii jednego profilu. Żadna nie ma pierwszeństwa."""


def identity(a):
    """Stała tożsamość profilu. Nazwy sekcji i sekretów mogą się zmieniać."""
    login = hashlib.sha256(a.username.casefold().encode()).hexdigest()
    return f"{a.world}/{a.city}/{login}"


def account_key(db, a):
    """W schematach 1–3 klucz zawierał dodatkowy prefiks 'sekcja/'.

    Zachowujemy fizyczny klucz, także w tabelach z historią i dowodami.
    Pola profilu nie dopuszczają '/', więc oba formaty są rozłączne.
    """
    profile = identity(a)
    rows = db.execute(
        """SELECT account FROM accounts
           WHERE account=? OR substr(account, instr(account, '/') + 1)=? LIMIT 2""",
        (profile, profile),
    ).fetchall()
    if len(rows) > 1:
        raise AmbiguousAccount()
    return rows[0][0] if rows else None


class Store:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("PRAGMA foreign_keys=ON")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError("Baza danych wymaga nowszej wersji programu")
        for i, migration in enumerate(MIGRATIONS[version:], version + 1):
            self.db.executescript(f"BEGIN IMMEDIATE;{migration} PRAGMA user_version={i}; COMMIT;")

    def close(self):
        self.db.close()

    def key_for(self, a):
        key = account_key(self.db, a)
        if key is None:
            raise RuntimeError("Brak konta w bazie po odtworzeniu")
        return key

    def restore(self, a):
        try:
            existing = account_key(self.db, a)
        except AmbiguousAccount:
            return None, "ambiguous_account"
        result = self._restore(a, existing or identity(a))
        event(a, "storage", "restore", "found" if existing else "created", level="DEBUG")
        return result

    def _restore(self, a, key):
        now = time.time()
        with self.db:
            self.db.execute(
                """INSERT INTO accounts(account,alias,world,state,generation,updated)
                   VALUES(?,?,?,'ready',?,?)
                   ON CONFLICT(account) DO UPDATE SET alias=excluded.alias""",
                (key, a.id, a.world, a.resume_generation, now),
            )
            row = self.db.execute("SELECT * FROM accounts WHERE account=?", (key,)).fetchone()
            if (
                row["state"] in {"paused", "backoff"}
                and row["reason"] in SessionExpired.recoverable
                and row["generation"] >= a.resume_generation
            ):
                if not a.renewal_delay:
                    self.db.execute("DELETE FROM pending WHERE account=?", (key,))
                    self.db.execute("UPDATE accounts SET state='paused' WHERE account=?", (key,))
                    return None, row["reason"]
                # Starsze wersje kasowały termin po konflikcie sesji. Zachowaj
                # pierwotny czas zdarzenia również po kolejnym restarcie.
                due = max(now, row["updated"] + max(a.renewal_delay, a.min_interval))
                self.db.execute("INSERT OR REPLACE INTO pending VALUES(?,?)", (key, due))
                self.db.execute(
                    "UPDATE accounts SET state='backoff',failures=0 WHERE account=?", (key,)
                )
                event(a, "accounts", "restore", "backoff", reason=row["reason"], next_sync=due)
                return due, None
            if (
                row["state"] == "paused"
                # Po aktualizacji bota sprawdź wersję gry od nowa przy starcie usługi.
                and row["reason"] not in {"configuration", "game_version"}
                and row["generation"] >= a.resume_generation
            ):
                # W 0.6.0 błędy dekodowania odbioru wojska zatrzymywały konto
                # przed zapisaniem dowodu. Wznów tylko sprawdzenie tego odbioru.
                if row["reason"] != "uncertain" or a.provider != "eu_verified":
                    return None, row["reason"]
                pending = self.unsettled(key)
                if (
                    len(pending) != 1
                    or pending[0].operation != "collect_units"
                    or self.proof(key, pending[0]) is not None
                ):
                    return None, row["reason"]
                self.db.execute("UPDATE accounts SET failures=0 WHERE account=?", (key,))
                event(a, "storage", "restore", "check_units", level="WARNING")
            if a.resume_generation > row["generation"]:
                self.db.execute("DELETE FROM logins WHERE account=?", (key,))
            self.db.execute(
                "UPDATE accounts SET failures=CASE WHEN generation<? THEN 0 ELSE failures END, generation=max(generation,?),state='ready',reason=NULL WHERE account=?",
                (a.resume_generation, a.resume_generation, key),
            )
            self.db.execute("INSERT OR IGNORE INTO pending VALUES(?,?)", (key, now))
            return self.db.execute("SELECT due FROM pending WHERE account=?", (key,)).fetchone()[
                0
            ], None

    def begin(self, key, interval):
        # Po awarii w trakcie cyklu zachowaj odstęp przed kolejnym odczytem.
        with self.db:
            now = time.time()
            self.db.execute("UPDATE pending SET due=? WHERE account=?", (now + interval, key))
            self.db.execute(
                "UPDATE accounts SET state='running',updated=? WHERE account=?", (now, key)
            )

    def failures(self, key):
        return self.db.execute("SELECT failures FROM accounts WHERE account=?", (key,)).fetchone()[
            0
        ]

    def _history(self, key, op, result, detail=None):
        self.db.execute(
            "INSERT INTO history VALUES(?,?,?,?,?)", (key, time.time(), op, result, detail)
        )

    def next_login(self, key, limit):
        row = self.db.execute(
            "SELECT at FROM logins WHERE account=? ORDER BY at DESC LIMIT 1 OFFSET ?",
            (key, limit - 1),
        ).fetchone()
        return row[0] + 3600 if row else 0

    def login(self, key, limit):
        with self.db:
            now = time.time()
            self.db.execute("DELETE FROM logins WHERE account=? AND at<=?", (key, now - 3600))
            if self.next_login(key, limit) > now:
                return False
            self.db.execute("INSERT INTO logins VALUES(?,?)", (key, now))
            return True

    def stored(self, key):
        row = self.db.execute("SELECT snapshot FROM accounts WHERE account=?", (key,)).fetchone()
        return Snapshot.model_validate_json(row[0]) if row and row[0] else None

    def save(self, key, state):
        # Łączenie tylko dla historii. Decyzje otrzymują wyłącznie bieżący odczyt.
        old = self.stored(key)
        retained = {}
        stale = []
        if old:
            for field in (
                "resources",
                "workers",
                "total_workers",
                "assignments",
                "worker_available_at",
                "production",
                "expansions",
                "technologies",
                "campaign",
                "investments",
                "units",
                "training",
                "quests",
                "squad_values",
                "events",
                "commanders",
                "alliance",
                "alliance_city",
                "quest_progress",
                "trade_slots",
                "worker_releases",
                "era",
                "daily_index",
                "daily_time",
                "incidents",
            ):
                current = getattr(state, field)
                previous = getattr(old, field)
                if previous is None:
                    continue
                if current is None:
                    retained[field] = previous
                    stale.append(field)
                elif (
                    isinstance(previous, dict)
                    and field == "resources"
                    and (missing := previous.keys() - current.keys())
                ):
                    retained[field] = previous | current
                    stale.extend("resources." + k for k in sorted(missing))
        ids = {b.uid for b in state.buildings}
        if "production" in retained:
            retained["production"] = [p for p in retained["production"] if p.uid in ids]
        if "assignments" in retained:
            if retained["assignments"].keys() <= ids and state.workers is None:
                for field in ("incident_workers", "wonder_workers", "away_workers"):
                    retained[field] = getattr(old, field)
            else:
                retained.pop("assignments")
                retained.pop("total_workers", None)
        if state.production is not None:
            retained.pop("worker_available_at", None)
        saved = state.model_copy(update={**retained, "stale": stale, "offers": []})
        Snapshot.model_validate(saved.model_dump())
        with self.db:
            self.db.execute(
                "UPDATE accounts SET snapshot=?,updated=?,synced=? WHERE account=?",
                (saved.model_dump_json(), time.time(), time.time(), key),
            )
            if state.production is None:
                self._history(key, "sync", "validated", str(len(state.buildings)))
                return old
            self.db.execute("DELETE FROM production WHERE account=?", (key,))
            self.db.executemany(
                "INSERT INTO production VALUES(?,?,?,?)",
                [
                    (key, p.uid, p.end, p.model_dump_json())
                    for p in state.production
                    if p.end is not None
                ],
            )
            self._history(key, "sync", "validated", str(len(state.buildings)))
        return old

    def finish(self, key, due, reason=None):
        status = ("backoff" if due is not None else "paused") if reason else "scheduled"
        with self.db:
            count = self.failures(key) + 1 if reason else 0
            if reason in SessionExpired.recoverable:
                count = 0
            elif reason == "login_window":
                count = self.failures(key)
            self.db.execute(
                "UPDATE accounts SET state=?,reason=?,failures=?,updated=? WHERE account=?",
                (status, reason, count, time.time(), key),
            )
            if due is None:
                self.db.execute("DELETE FROM pending WHERE account=?", (key,))
            else:
                self.db.execute("INSERT OR REPLACE INTO pending VALUES(?,?)", (key, due))
            if reason:
                self.db.execute("INSERT INTO errors VALUES(?,?,?)", (key, time.time(), reason))
            self._history(key, "cycle", status, reason)

    def unsettled(self, key):
        return [
            Offer.model_validate_json(row[0])
            for row in self.db.execute(
                "SELECT offer FROM intents WHERE account=? AND result IS NULL", (key,)
            )
        ]

    def reserve(self, key, offer):
        with self.db:
            if (
                offer.operation == "bonus"
                and self.db.execute(
                    "SELECT 1 FROM codes WHERE account=? AND code=?", (key, offer.target)
                ).fetchone()
            ):
                return False
            inserted = self.db.execute(
                "INSERT OR IGNORE INTO intents(account,request,offer,result) VALUES(?,?,?,NULL)",
                (key, offer.request_id, offer.model_dump_json()),
            ).rowcount
            if inserted:
                self._history(key, offer.operation, "pending", offer.request_id)
            return bool(inserted)

    def stage(self, key, offer, proof):
        with self.db:
            changed = self.db.execute(
                "UPDATE intents SET proof=? WHERE account=? AND request=? AND result IS NULL AND proof IS NULL",
                (json.dumps(proof), key, offer.request_id),
            ).rowcount
            if changed != 1:
                raise RuntimeError("brak oczekującej operacji")
            self._history(key, offer.operation, "awaiting_sync", offer.request_id)

    def sent(self, key, offer):
        """Kiedy ostatnio zapisano zamiar tego zlecenia."""
        row = self.db.execute(
            """SELECT MAX(at) FROM history
               WHERE account=? AND operation=? AND result='pending' AND detail=?""",
            (key, offer.operation, offer.request_id),
        ).fetchone()
        return row[0] or 0

    def release(self, key, offer, result="released"):
        """Serwer nie wykonał zlecenia, więc po nowym odczycie wolno je zaplanować ponownie."""
        with self.db:
            changed = self.db.execute(
                "DELETE FROM intents WHERE account=? AND request=? AND result IS NULL AND proof IS NULL",
                (key, offer.request_id),
            ).rowcount
            if changed != 1:
                raise RuntimeError("brak oczekującej operacji")
            self._history(key, offer.operation, result, offer.request_id)

    def declined(self, key, offer):
        """Zapisz jawną odmowę serwera. Zwraca liczbę odmów z ostatniej doby."""
        with self.db:
            self._history(key, offer.operation, "declined", f"{offer.uid}|{offer.target}")
        return self.db.execute(
            "SELECT COUNT(*) FROM history WHERE account=? AND result='declined' AND at>=?",
            (key, time.time() - 86400),
        ).fetchone()[0]

    def unexplained(self, key, offer):
        """Odmowa bez przyczyny. Zlecenie czeka tak jak po odmowie, ale nie liczy się do serii."""
        with self.db:
            self._history(key, offer.operation, "unexplained", f"{offer.uid}|{offer.target}")

    def refused_before(self, key, offer, seconds):
        row = self.db.execute(
            """SELECT 1 FROM history WHERE account=? AND operation=?
               AND result IN ('declined','unexplained') AND detail=? AND at>=?""",
            (key, offer.operation, f"{offer.uid}|{offer.target}", time.time() - seconds),
        ).fetchone()
        return bool(row)

    def session_refusals(self, key):
        """Ile ostatnich zapisów z rzędu serwer odrzucił razem z sesją."""
        return self.db.execute(
            """SELECT COUNT(*) FROM history WHERE account=:key AND result='session_refused'
               AND rowid>(SELECT COALESCE(MAX(rowid),0) FROM history WHERE account=:key
                          AND result IN ('confirmed','rejected','unknown'))""",
            {"key": key},
        ).fetchone()[0]

    def proof(self, key, offer):
        raw = self.db.execute(
            "SELECT proof FROM intents WHERE account=? AND request=?", (key, offer.request_id)
        ).fetchone()[0]
        return json.loads(raw) if raw else None

    def confirm(self, key, offer, result):
        with self.db:
            if offer not in self.unsettled(key):
                raise RuntimeError("brak pasującego zamiaru")
            changed = self.db.execute(
                "UPDATE intents SET result=?,proof=NULL WHERE account=? AND request=? AND result IS NULL",
                (result.model_dump_json(), key, offer.request_id),
            ).rowcount
            if changed != 1:
                raise RuntimeError("Potwierdzenie nie pasuje do zapisanej operacji")
            self._history(key, offer.operation, result.outcome, result.model_dump_json())
            if result.outcome != "confirmed":
                self.db.execute(
                    "INSERT INTO errors VALUES(?,?,?)",
                    (key, time.time(), offer.operation + "_" + result.outcome),
                )
            if offer.operation == "bonus" and result.outcome != "rejected":
                self.db.execute(
                    "INSERT INTO codes VALUES(?,?,?)", (key, offer.target, result.outcome)
                )
            if result.outcome == "confirmed":
                if offer.operation == "battle":
                    self.db.execute(
                        "INSERT INTO battles VALUES(?,?,?)",
                        (key, offer.request_id, result.model_dump_json()),
                    )
                if offer.operation in (
                    "collect",
                    "collect_units",
                    "collect_sale",
                    "collect_wonder",
                ):
                    self.db.executemany(
                        "INSERT INTO earnings VALUES(?,?,?,?)",
                        [(key, time.time(), k, v) for k, v in result.gained.items()],
                    )
                    self.db.executemany(
                        """INSERT INTO collected VALUES(?,?,?)
                        ON CONFLICT(account,resource) DO UPDATE SET quantity=quantity+excluded.quantity""",
                        [(key, k, v) for k, v in result.gained.items()],
                    )

    def period(self, key, seconds):
        return dict(
            self.db.execute(
                "SELECT resource,SUM(quantity) FROM earnings WHERE account=? AND at>=? GROUP BY resource",
                (key, time.time() - seconds),
            )
        )

    def battles(self, key):
        return dict(
            self.db.execute(
                "SELECT json_extract(receipt,'$.battle'),COUNT(*) FROM battles WHERE account=? GROUP BY 1",
                (key,),
            )
        )

    def count_trade(self, key, kind):
        return self.db.execute(
            """SELECT COUNT(*) FROM intents JOIN history ON intents.account=history.account
          AND intents.request=history.detail WHERE intents.account=? AND history.result='pending' AND history.at>=?
          AND json_extract(offer,'$.trade_type')=?""",
            (key, time.time() - 86400, kind),
        ).fetchone()[0]

    def stats(self, key):
        return dict(
            self.db.execute("SELECT resource,quantity FROM collected WHERE account=?", (key,))
        )
