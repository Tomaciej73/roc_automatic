"""Dekoder wiadomości z nazwami pól. Służy do analizy, bot korzysta z numerów w names.py."""

import json
import struct
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import cache
from importlib.resources import files

from rocbot.protocol.protobuf import _varint, decode, unpack

VERSION = "1.153.0"
# Rodzaj zapisu pola: 0 to liczba o zmiennej długości, 1 i 5 to 8 i 4 bajty, 2 to treść z długością.
NUMBERS = {"bool", "int32", "int64", "sint32", "sint64", "uint32", "uint64"}
FIXED = {
    "double": ("<d", 1),
    "float": ("<f", 5),
    "fixed64": ("<Q", 1),
    "sfixed64": ("<q", 1),
    "fixed32": ("<I", 5),
    "sfixed32": ("<i", 5),
}


@cache
def load(version=VERSION):
    """Schemat podanej wersji klienta albo None, gdy jeszcze go nie odtworzono."""
    path = files("rocbot.protocol") / f"schema-{version}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def varint(kind, value):
    if kind in ("int32", "int64"):
        return value - 2**64 if value >= 2**63 else value
    if kind in ("sint32", "sint64"):
        return value >> 1 ^ -(value & 1)
    return bool(value) if kind == "bool" else value


def moment(raw):
    """Czas UTC w ISO 8601. Ułamek sekundy zostaje, bo serwer porównuje pełny znacznik."""
    row = {key: value for key, _, value in decode(raw)}
    base = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=varint("int64", row.get(1, 0)))
    nanos = f"{row.get(2, 0):09}".rstrip("0")
    return base.strftime("%Y-%m-%dT%H:%M:%S") + (f".{nanos}" if nanos else "") + "Z"


def period(raw):
    row = {key: varint("int64", value) for key, _, value in decode(raw)}
    return row.get(1, 0) + row.get(2, 0) / 10**9 if row.get(2) else row.get(1, 0)


class Schema:
    """Pominięte pole ma w proto3 wartość domyślną: zero, pusty napis albo pierwszą z listy.

    hide dostaje nazwę wiadomości, nazwę pola i wartość. Zwraca to, co wolno pokazać.
    Wszystko, czego schemat nie zna, zlicza unknown.
    """

    def __init__(self, data, hide=lambda message, label, value: value):
        self.client, self.endpoints = data["client"], data["endpoints"]
        self.messages, self.enums = data["messages"], data["enums"]
        self.hide, self.unknown = hide, Counter()

    def decode(self, name, raw):
        """Pole nieznane albo zapisane inaczej, niż wynika z typu, dostaje klucz `?numer`."""
        if name not in self.messages:
            self.unknown[name] += 1
            return {"?": f"{len(raw)} B"}
        result = {}
        for key, wire, value in decode(raw):
            label, kind, *shape = self.messages[name].get(str(key), [None, None])
            if not label or not self._fits(wire, kind, shape):
                self.unknown[f"{name}.{key}"] += 1
                result.setdefault(f"?{key}", []).append(value if wire == 0 else f"{len(value)} B")
            elif shape == ["map"]:
                index, item = self._entry(kind, value)
                result.setdefault(label, {})[str(index)] = item
            else:
                found = [self.hide(name, label, item) for item in self._values(kind, wire, value)]
                if shape == ["repeated"]:
                    result.setdefault(label, []).extend(found)
                else:
                    result[label] = found[-1]
        return result

    def _fits(self, wire, kind, shape):
        """Lista liczb może być spakowana w jednym polu, więc ma też zapis z długością."""
        plain = 0 if kind in NUMBERS or kind in self.enums else FIXED.get(kind, (None, 2))[1]
        return wire == plain or wire == 2 and shape == ["repeated"]

    def _entry(self, name, raw):
        """Klucz i wartość mapy. Serwer pomija je, gdy są domyślne."""
        row = self.decode(name, raw)
        for label, kind in self.messages[name].values():
            empty = self._values(kind, 2, b"")
            yield row.get(label, next(empty, self._plain(kind, 0)))

    def _values(self, kind, wire, value):
        if wire == 0:
            yield self._plain(kind, value)
        elif kind in FIXED:
            yield from (row[0] for row in struct.iter_unpack(FIXED[kind][0], value))
        elif kind in NUMBERS or kind in self.enums:
            pos = 0
            while pos < len(value):
                number, pos = _varint(value, pos)
                yield self._plain(kind, number)
        elif kind == "string":
            yield bytes(value).decode("utf-8", errors="replace")
        elif kind == "google.protobuf.Any":
            name, body = unpack(value) if value else ("", b"")
            yield {"@type": name, **(self.decode(name, body) if name else {})}
        elif kind == "google.protobuf.Timestamp":
            yield moment(value)
        elif kind == "google.protobuf.Duration":
            yield period(value)
        elif kind in self.messages:
            yield self.decode(kind, value)
        else:
            # Pole bytes oraz Struct, który występuje tylko w telemetrii.
            yield f"{len(value)} B"

    def _plain(self, kind, value):
        if kind not in self.enums:
            return varint(kind, value)
        value = varint("int64", value)
        if str(value) not in self.enums[kind]:
            self.unknown[f"{kind} {value}"] += 1
        return self.enums[kind].get(str(value), value)
