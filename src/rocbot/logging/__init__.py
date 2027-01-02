"""Wspólny dziennik zdarzeń i obu strumieni wyjściowych procesu."""

import gzip
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
import traceback
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo

from rocbot import pl
from rocbot.logging.messages import describe, value

LOG = logging.getLogger("rocbot")
LOG.propagate = False
LOG.setLevel(logging.DEBUG)
SENSITIVE = re.compile(
    r"hasł[oae]\s*[=:]|sekret\s*[=:]|autoryzacja\s*[=:]|passw|secret|token|cookie|authorization|bearer|session[ _-]?(?:id|key|=)|api[-_]?key|https?://|private key|pwd\s*[=:]",
    re.I,
)
# Surowce z katalogu gry, których nazwy przypominają sekrety: żetony handlu, eventów
# i ewolucji budynków oraz towar secretary.
RESOURCE = re.compile(
    r"(?<!\w)(?:trade_tokens|event_[a-z0-9]+_tokens|secretary"
    r"|EvolutionToken\|Building_\w+)(?!\w)"
)
_masks = set()


def sensitive(text):
    return bool(SENSITIVE.search(RESOURCE.sub("", text)))


def mask(value):
    if value:
        _masks.add(str(value))


def clean(value):
    text = str(value)
    if sensitive(text):
        return "[UKRYTO]"
    for secret in tuple(_masks):
        text = text.replace(secret, "[UKRYTO]")
    return "".join(c if c.isprintable() else " " for c in text[:4096])


def _safe(key, value):
    if sensitive(key) or key.casefold() in {
        "username",
        "login",
        "hasło",
        "klucz_hasła",
        "pwd",
        "bonus_codes",
        "authorization",
        "session",
        "headers",
        "body",
    }:
        return "[UKRYTO]"
    if isinstance(value, dict):
        return {clean(k): _safe(str(k), v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_safe(key, v) for v in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return clean(value)


def event(account, module, op, result, *, level="INFO", elapsed=None, **details):
    if level == "DEBUG" and not getattr(account, "debug", False):
        return
    aid = getattr(account, "display_name", getattr(account, "id", None))
    world = getattr(account, "world", None)
    if elapsed is not None:
        details["ms"] = round(elapsed * 1000, 1)
    if op == "bonus" and "target" in details:
        details["target"] = "[UKRYTO]"
    if "reason" in details and (
        not isinstance(details["reason"], str)
        or pl.reason(details["reason"]) == "nieznana przyczyna"
    ):
        details["reason"] = "unknown"
    safe = {k: _safe(k, v) for k, v in details.items()}
    component = pl.COMPONENTS.get(module, module)
    operation = pl.OPERATIONS.get(op, op)
    outcome = pl.RESULTS.get(result, result)
    data = dict(
        channel="business" if module in pl.MODULES or module == "tasks" else "technical",
        account=aid,
        world=world,
        module=module,
        operation=op,
        result=result,
        details=safe,
    )
    fields = " ".join(
        f"{pl.FIELDS.get(k, k)}={clean(value(k, v, LocalTime.zone))}" for k, v in safe.items()
    )
    LOG.log(
        getattr(logging, level),
        f"[{aid or '-'}] [{component}] świat={world or '-'} operacja={operation} wynik={outcome} {fields}".rstrip(),
        extra={"payload": data},
    )


def failure(account, module, op, error, level="ERROR", **details):
    if getattr(account, "debug", False) or level == "CRITICAL":
        details["trace"] = " > ".join(
            f"{Path(x.filename).name}:{x.lineno}:{x.name}"
            for x in traceback.extract_tb(error.__traceback__)
        )
    event(account, module, op, pl.error_name(type(error).__name__), level=level, **details)


class Archive(RotatingFileHandler):
    def __init__(self, folder, filename):
        self.filename = filename
        self.days = max(1, int(os.environ.get("ROC_RETENTION_DAYS", "30")))
        super().__init__(
            folder / filename,
            maxBytes=max(128, int(os.environ.get("ROC_LOG_BYTES", "5242880"))),
            backupCount=max(1, int(os.environ.get("ROC_ARCHIVES", "10"))),
            encoding="utf-8",
        )
        self.namer = lambda n: n + ".gz"
        self.expire()

    def emit(self, record):
        if time.monotonic() >= self.next_check:
            self.expire()
        super().emit(record)

    def rotate(self, source, dest):
        with open(source, "rb") as src, gzip.open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
        os.remove(source)

    def expire(self):
        self.next_check = time.monotonic() + 3600
        folder = Path(self.baseFilename).parent
        for f in folder.glob(self.filename + ".*.gz"):
            if time.time() - f.stat().st_mtime > 86400 * self.days:
                f.unlink(missing_ok=True)

    def doRollover(self):
        super().doRollover()
        self.expire()


class LocalTime(logging.Formatter):
    zone = UTC

    def format(self, record):
        record.poziom = pl.LEVELS.get(record.levelname, "KOMUNIKAT")
        return super().format(record)

    def formatTime(self, record, datefmt=None):
        return datetime.fromtimestamp(record.created, self.zone).strftime("%Y-%m-%d %H:%M:%S")


class Framework(logging.Handler):
    """Nie przekazujemy treści z bibliotek, które mogą dołączać nagłówki i adresy URL."""

    def emit(self, record):
        source = record.name.partition(".")[0]
        module = {
            "apscheduler": "harmonogram APScheduler",
            "asyncio": "asyncio",
            "httpx": "HTTPX",
            "httpcore": "HTTP",
        }.get(source, "biblioteka zewnętrzna")
        level = "ERROR" if record.levelno >= logging.ERROR else "WARNING"
        if record.exc_info and record.exc_info[1]:
            failure(None, module, "obsługa zdarzenia", record.exc_info[1], level=level)
        else:
            event(
                None,
                module,
                "obsługa zdarzenia",
                "błąd biblioteki" if level == "ERROR" else "ostrzeżenie biblioteki",
                level=level,
            )


class JsonLine(logging.Formatter):
    def format(self, record):
        stamp = datetime.fromtimestamp(record.created, LocalTime.zone).isoformat(
            timespec="milliseconds"
        )
        data = record.payload
        message = describe(data, LocalTime.zone)
        return json.dumps(
            dict(timestamp=stamp, level=record.levelname, **data, message=message),
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )


class Console(logging.Formatter):
    COLORS = {"DEBUG": 36, "INFO": 32, "WARNING": 33, "ERROR": 31, "CRITICAL": 91}
    SHORT = {
        "http": "HTTP",
        "ResourceCollector": "Zbiory",
        "ProductionManager": "Produkcja",
        "WorkerManager": "Pracownicy",
        "StatisticsManager": "Statystyki",
        "CityOptimizer": "Miasto",
        "accounts": "Konto",
        "config": "Ustawienia",
        "validation": "Dane",
        "scheduler": "Plan",
        "service": "Usługa",
        "tasks": "Zadania",
        "storage": "Baza",
        "ConstructionManager": "Budowa",
        "ResearchManager": "Badania",
        "ArmyManager": "Wojsko",
        "CombatManager": "Bitwy",
        "RewardManager": "Nagrody",
        "TradeManager": "Handel",
        "AllianceManager": "Sojusz",
        "BonusCodeManager": "Kody",
        "IncidentManager": "Incydenty",
    }

    def __init__(self, color):
        super().__init__()
        self.color = color

    def paint(self, text, code):
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def format(self, record):
        p = record.payload
        module = p["module"]
        stamp = datetime.fromtimestamp(record.created, LocalTime.zone).strftime("%H:%M:%S")
        level = self.paint(f"[{record.levelname}]".ljust(7), self.COLORS.get(record.levelname, 37))
        tag = pl.account_label(p["account"], p["world"]) if p["account"] else "system"
        account = self.paint(f"[{tag}]", 35)
        name = self.SHORT.get(module, pl.COMPONENTS.get(module, module))
        component = self.paint(f"[{name}]".ljust(11), 94 if p["channel"] == "technical" else 93)
        body = describe(p, LocalTime.zone)
        if len(body) > 115 and record.levelno < logging.WARNING:
            body = body[:113] + " …"
        return f"{stamp}  {level}  {account}  {component}  {body}"


class Outputs(logging.Handler):
    """Jeden punkt obsługi zdarzenia. Każdy format ma własny strumień i rotację."""

    def __init__(self, folder, mode):
        super().__init__()
        self.outputs = []
        self.streams = []
        try:
            for name, fmt in (
                ("roc.log", LocalTime("%(asctime)s [%(poziom)s] %(message)s")),
                ("roc.jsonl", JsonLine()),
            ):
                archive = Archive(folder, name)
                archive.setFormatter(fmt)
                self.outputs.append(archive)
            if mode != "0":
                # Kopie deskryptorów sprzed Streams zapobiegają pętli logowania.
                fmt = JsonLine() if mode == "json" else Console(mode in ("1", "color", "debug"))
                for fd in (1, 2):
                    stream = os.fdopen(os.dup(fd), "w", encoding="utf-8")
                    self.streams.append(stream)
                    sink = logging.StreamHandler(stream)
                    sink.addFilter(
                        lambda record, err=fd == 2: (record.levelno >= logging.ERROR) == err
                    )
                    if mode == "debug":
                        sink.addFilter(lambda record: record.levelno != logging.INFO)
                    sink.setFormatter(fmt)
                    self.outputs.append(sink)
        except Exception:
            self.close()
            raise

    def emit(self, record):
        for sink in self.outputs:
            sink.handle(record)

    def close(self):
        for sink in self.outputs:
            sink.close()
        for stream in self.streams:
            stream.close()
        self.outputs.clear()
        self.streams.clear()
        super().close()


def configure(folder):
    folder.mkdir(parents=True, exist_ok=True)
    logging.raiseExceptions = False
    logging.basicConfig(handlers=[Framework(logging.WARNING)], force=True)
    for existing in list(LOG.handlers):
        if isinstance(existing, Outputs):
            LOG.removeHandler(existing)
            existing.close()
    fallback = logging.FileHandler(folder / "roc.log", encoding="utf-8")
    fallback.setFormatter(LocalTime("%(asctime)s [%(poziom)s] %(message)s"))
    LOG.addHandler(fallback)
    LocalTime.zone = ZoneInfo(os.environ.get("ROC_TZ", "UTC"))
    mode = os.environ.get("ROC_CONSOLE", "0").lower()
    if mode not in {"0", "1", "color", "plain", "json", "debug"}:
        raise ValueError("ROC_CONSOLE")
    handler = Outputs(folder, mode)
    LOG.removeHandler(fallback)
    fallback.close()
    LOG.addHandler(handler)
    return handler


def _read(fd, name, level):
    with os.fdopen(fd, "rb") as stream:
        while line := stream.readline(8192):
            if len(line) == 8192:
                while len(line) == 8192 and not line.endswith(b"\n"):
                    line = stream.readline(8192)
                text = "[SKRÓCONO]"
            else:
                text = line.decode("utf-8", "replace").rstrip()
            event(None, "process", name, "captured", level=level, text=text)


class Streams:
    def __enter__(self):
        self.pipes = []
        for fd, name, level in [(1, "stdout", "INFO"), (2, "stderr", "ERROR")]:
            reader, writer = os.pipe()
            saved = os.dup(fd)
            os.dup2(writer, fd)
            os.close(writer)
            thread = threading.Thread(target=_read, args=(reader, name, level), daemon=True)
            thread.start()
            self.pipes.append((fd, saved, thread))
        return self

    def __exit__(self, *args):
        sys.stdout.flush()
        sys.stderr.flush()
        for fd, saved, thread in self.pipes:
            os.dup2(saved, fd)
            os.close(saved)
            thread.join(timeout=2)
