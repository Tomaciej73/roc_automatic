"""Dekoder wiadomości z nazwami pól. Służy do analizy, bot korzysta z numerów w names.py."""

import json
import struct
from collections import Counter
from datetime import UTC, datetime, timedelta
from functools import cache
from importlib.resources import files

from rocbot.protocol.protobuf import decode, unpack

VERSION = "1.153.0"
FIXED = {
    "double": "<d",
    "float": "<f",
    "fixed64": "<Q",
    "sfixed64": "<q",
    "fixed32": "<I",
    "sfixed32": "<i",
}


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
    """Pominięte pole ma w proto3 wartość domyślną: zero, pusty napis albo pierwszą z listy."""

    def __init__(self, data):
        self.client = data["client"]
        self.messages = data["messages"]
        self.enums = data["enums"]
        self.endpoints = data["endpoints"]
        self.unknown = Counter()

    def decode(self, name, raw, hide=None):
        """Pole spoza schematu dostaje klucz `?numer` i trafia do unknown."""
        if name not in self.messages:
            self.unknown[name] += 1
            return {"?": f"{len(raw)} B"}
        fields, result = self.messages[name], {}
        for key, wire, value in decode(raw):
            if str(key) not in fields:
                self.unknown[f"{name}.{key}"] += 1
                result[f"?{key}"] = value if wire == 0 else f"{len(value)} B"
                continue
            label, kind, *shape = fields[str(key)]
            if shape == ["map"]:
                index, item = self._entry(kind, value, hide)
                result.setdefault(label, {})[str(index)] = item
                continue
            found = list(self._values(kind, wire, value, hide))
            if hide:
                found = [hide(name, label, item) for item in found]
            if shape == ["repeated"]:
                result.setdefault(label, []).extend(found)
            elif found:
                result[label] = found[-1]
        return result

    def envelope(self, raw, hide=None):
        """Odpowiedź serwera: lista wiadomości i ewentualna odmowa."""
        reply = self.decode("WrappedResponse", raw, hide)
        reply.setdefault("content", [])
        if "errorType" in reply:
            reply["errorType"] = str(reply["errorType"]).removeprefix("SoftErrorType_")
        return reply

    def _entry(self, name, raw, hide):
        """Klucz i wartość mapy. Serwer pomija je, gdy są domyślne."""
        row = self.decode(name, raw, hide)
        for label, kind in self.messages[name].values():
            empty = self._values(kind, 2, b"", hide)
            yield row.get(label, next(empty, self._plain(kind, 0)))

    def _values(self, kind, wire, value, hide):
        if wire == 0:
            yield self._plain(kind, value)
        elif kind in FIXED:
            # Lista liczb może być spakowana w jednym polu.
            yield from (row[0] for row in struct.iter_unpack(FIXED[kind], value))
        elif kind == "string":
            yield bytes(value).decode("utf-8", errors="replace")
        elif kind == "bytes":
            yield f"{len(value)} B"
        elif kind == "google.protobuf.Any":
            name, body = unpack(value)
            yield {"@type": name, **self.decode(name, body, hide)}
        elif kind == "google.protobuf.Timestamp":
            yield moment(value)
        elif kind == "google.protobuf.Duration":
            yield period(value)
        elif kind.startswith("google."):
            # Struct jest tylko w telemetrii, więc wystarcza jego rozmiar.
            yield f"{len(value)} B"
        elif kind in self.messages:
            yield self.decode(kind, value, hide)
        else:
            yield from self._packed(kind, value)

    def _packed(self, kind, raw):
        number = shift = 0
        for byte in raw:
            number |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                yield self._plain(kind, number)
                number = shift = 0

    def _plain(self, kind, value):
        if kind in self.enums:
            value = varint("int64", value)
            return self.enums[kind].get(str(value), value)
        return varint(kind, value)


@cache
def schema(version=VERSION):
    path = files("rocbot.protocol") / f"schema-{version}.json"
    return Schema(json.loads(path.read_text(encoding="utf-8")))
