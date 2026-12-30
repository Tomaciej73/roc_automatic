"""Raport dla init.d bez wyświetlania danych logowania."""

import os
import sqlite3
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo

from rocbot import pl
from rocbot.config import Paths, read_config
from rocbot.storage import AmbiguousAccount, account_key


def status(paths):
    _, accounts, errors = read_config(paths.config)
    zone = ZoneInfo(os.environ["ROC_TZ"])

    def local(value):
        return datetime.fromtimestamp(value, zone).isoformat(timespec="seconds") if value else "-"

    for section in errors:
        print(f"Sekcja {section} ma błędną konfigurację.")
    if not accounts:
        print("Brak aktywnych kont")
        return
    uri = (paths.data / "roc.sqlite3").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        for a in accounts:
            label = pl.account_label(a.display_name, a.world)
            try:
                key = account_key(db, a)
            except AmbiguousAccount:
                print(f"{label} wstrzymano – {pl.reason('ambiguous_account')}")
                continue
            row = db.execute(
                """SELECT state,reason,synced,due,
            (SELECT COUNT(*) FROM intents i WHERE i.account=a.account AND result IS NULL)
            FROM accounts a LEFT JOIN pending USING(account) WHERE a.account=?""",
                (key,),
            ).fetchone()
            if row:
                state, reason, synced, due, count = row
                state_label = pl.RESULTS.get(state, "w toku")
                print(
                    f"{label} stan={state_label} powód={pl.reason(reason) if reason else '-'} "
                    f"ostatnia_synchronizacja={local(synced)} następne_zadanie={local(due)} nierozliczone={count}"
                )
            else:
                print(f"{label} oczekuje na uruchomienie")


if __name__ == "__main__":
    status(Paths())
