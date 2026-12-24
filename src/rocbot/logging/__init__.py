"""One writer for structured events and the two process file descriptors."""

import gzip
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

LOG = logging.getLogger("rocbot")
LOG.propagate = False
LOG.setLevel(logging.DEBUG)
SENSITIVE = re.compile(
    r"passw|secret|token|cookie|authorization|bearer|session[ _-]?(?:id|key|=)|api[-_]?key|https?://|private key|pwd\s*[=:]",
    re.I,
)
_masks = set()


def mask(value):
    if value:
        _masks.add(str(value))


def clean(value):
    text = str(value)
    if SENSITIVE.search(text):
        return "[REDACTED]"
    for secret in tuple(_masks):
        text = text.replace(secret, "[REDACTED]")
    return "".join(c if c.isprintable() else " " for c in text[:4096])


def event(account, module, op, result, *, level="INFO", elapsed=None, **details):
    if level == "DEBUG" and not getattr(account, "debug", False):
        return
    aid = getattr(account, "id", "-")
    world = getattr(account, "world", "-")
    if elapsed is not None:
        details["ms"] = round(elapsed * 1000, 1)
    fields = " ".join(f"{name}={clean(value)}" for name, value in details.items())
    LOG.log(
        getattr(logging, level),
        f"[{aid}] [{module}] world={world} operation={op} result={result} {fields}".rstrip(),
    )


def failure(account, module, op, error, level="ERROR", **details):
    if getattr(account, "debug", False) or level == "CRITICAL":
        details["trace"] = " > ".join(
            f"{Path(x.filename).name}:{x.lineno}:{x.name}"
            for x in traceback.extract_tb(error.__traceback__)
        )
    event(account, module, op, type(error).__name__, level=level, **details)


class Archive(RotatingFileHandler):
    def __init__(self, folder):
        self.days = max(1, int(os.environ.get("ROC_RETENTION_DAYS", "30")))
        super().__init__(
            folder / "roc.log",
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
        for f in folder.glob("roc.log.*.gz"):
            if time.time() - f.stat().st_mtime > 86400 * self.days:
                f.unlink(missing_ok=True)

    def doRollover(self):
        super().doRollover()
        self.expire()


class LocalTime(logging.Formatter):
    zone = UTC

    def formatTime(self, record, datefmt=None):
        return datetime.fromtimestamp(record.created, self.zone).strftime("%Y-%m-%d %H:%M:%S")


def configure(folder):
    folder.mkdir(parents=True, exist_ok=True)
    logging.raiseExceptions = False
    logging.basicConfig(handlers=[logging.NullHandler()], force=True)
    fallback = logging.FileHandler(folder / "roc.log", encoding="utf-8")
    fmt = LocalTime("%(asctime)s [%(levelname)s] %(message)s")
    fallback.setFormatter(fmt)
    LOG.addHandler(fallback)
    fmt.zone = ZoneInfo(os.environ.get("ROC_TZ", "UTC"))
    handler = Archive(folder)
    handler.setFormatter(fmt)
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
                text = "[TRUNCATED]"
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
