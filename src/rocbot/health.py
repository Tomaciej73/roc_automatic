"""Kontrola działania usługi bez dostępu do sieci ani danych kont."""

import fcntl
import os
import time
from pathlib import Path


def healthy(folder):
    try:
        with (folder / "roc.lock").open() as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0 <= time.time() - (folder / "alive").stat().st_mtime < 45
    except OSError:
        return False
    return False


if __name__ == "__main__":
    data = Path(__file__).resolve().parents[2] / os.environ.get("ROC_DATA_DIR", "var/data")
    raise SystemExit(0 if healthy(data) else 1)
