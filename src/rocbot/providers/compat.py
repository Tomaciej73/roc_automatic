"""Zgodność nowej wersji gry. Jeden wynik na wersję, wspólny dla wszystkich kont."""

import asyncio
import json
import re
import sys
import time

from rocbot.config import ROOT, Paths

TIMEOUT = 900
RETRY = 3600
_LOCK = asyncio.Lock()
_FAILED = {}


async def measure(version, files):
    """Lista zmian z osobnego procesu albo None, gdy nie udało się jej ustalić."""
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        *("-m", "rocbot.protocol.check", version, files["data"], files["wasm"]),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
    except TimeoutError:
        return None
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    try:
        rows = json.loads(out) if not process.returncode else None
    except ValueError:
        return None
    return rows if isinstance(rows, list) and all(isinstance(r, str) for r in rows) else None


async def changes(version, files, notify=lambda: None):
    """Zmiany w formacie. Pusta lista to zgodność, None to brak wyniku i ponowienie za godzinę."""
    if not files or not re.fullmatch(r"\d+(\.\d+)*", version):
        return None
    # Zakres porównania zależy też od wydania bota.
    release = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    key = f"{release} {version} {files['data']} {files['wasm']}"
    store = Paths().data / "client-check.json"
    async with _LOCK:
        try:
            saved = json.loads(store.read_text(encoding="utf-8"))
            if saved["key"] == key:
                return saved["changes"]
        except OSError, ValueError, KeyError, TypeError:
            pass
        if time.monotonic() - _FAILED.get(key, -RETRY) < RETRY:
            return None
        notify()
        try:
            rows = await measure(version, files)
        except OSError:
            rows = None
        if rows is None:
            _FAILED[key] = time.monotonic()
            return None
        part = store.with_suffix(".part")
        part.write_text(json.dumps({"key": key, "changes": rows}), encoding="utf-8")
        part.replace(store)
        return rows
