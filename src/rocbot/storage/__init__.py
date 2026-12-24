"""Jedna pętla zdarzeń i krótkie transakcje kończone przed każdym await."""

import hashlib
import sqlite3
import time
from pathlib import Path

from rocbot.models import Offer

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
)


def identity(a):
    login = hashlib.sha256(a.username.casefold().encode()).hexdigest()
    return f"{a.id}/{a.world}/{a.city}/{login}"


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

    def restore(self, a):
        key = identity(a)
        now = time.time()
        with self.db:
            self.db.execute(
                """INSERT OR IGNORE INTO accounts(account,alias,world,state,generation,updated)
                             VALUES(?,?,?,'ready',?,?)""",
                (key, a.id, a.world, a.resume_generation, now),
            )
            row = self.db.execute("SELECT * FROM accounts WHERE account=?", (key,)).fetchone()
            if (
                row["state"] == "paused"
                and row["reason"] != "configuration"
                and row["generation"] >= a.resume_generation
            ):
                return None, row["reason"]
            self.db.execute(
                "UPDATE accounts SET generation=max(generation,?),state='ready',reason=NULL WHERE account=?",
                (a.resume_generation, key),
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

    def save(self, key, state):
        with self.db:
            self.db.execute(
                "UPDATE accounts SET snapshot=?,updated=? WHERE account=?",
                (state.model_dump_json(), time.time(), key),
            )
            self.db.execute("DELETE FROM production WHERE account=?", (key,))
            self.db.executemany(
                "INSERT INTO production VALUES(?,?,?,?)",
                [(key, p.uid, p.end, p.model_dump_json()) for p in state.production or ()],
            )
            self._history(key, "sync", "validated", str(len(state.buildings)))

    def finish(self, key, due, reason=None):
        status = ("backoff" if due is not None else "paused") if reason else "scheduled"
        with self.db:
            count = self.failures(key) + 1 if reason else 0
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
                "INSERT OR IGNORE INTO intents VALUES(?,?,?,NULL)",
                (key, offer.request_id, offer.model_dump_json()),
            ).rowcount
            if inserted:
                self._history(key, offer.operation, "pending", offer.request_id)
            return bool(inserted)

    def confirm(self, key, offer, result):
        with self.db:
            changed = self.db.execute(
                "UPDATE intents SET result=? WHERE account=? AND request=? AND result IS NULL AND offer=?",
                (result.model_dump_json(), key, offer.request_id, offer.model_dump_json()),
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
                if offer.operation == "collect":
                    self.db.executemany(
                        """INSERT INTO collected VALUES(?,?,?)
                        ON CONFLICT(account,resource) DO UPDATE SET quantity=quantity+excluded.quantity""",
                        [(key, k, v) for k, v in result.gained.items()],
                    )

    def stats(self, key):
        return dict(
            self.db.execute("SELECT resource,quantity FROM collected WHERE account=?", (key,))
        )
