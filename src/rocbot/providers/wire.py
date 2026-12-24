"""Narrow protobuf reader for the subset documented in docs/contract.md.

Length-delimited views keep the design download from being copied for each layer.
Never evaluate expressions or load pickle data supplied by a server.
"""

import re
import time
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from rocbot.validation import ProtocolError


def _varint(data, offset):
    number = 0
    for shift in range(0, 64, 7):
        if offset >= len(data):
            raise ProtocolError("truncated_varint")
        byte = data[offset]
        offset += 1
        if shift == 63 and byte > 1:
            break
        number |= (byte & 127) << shift
        if byte < 128:
            return number, offset
    raise ProtocolError("invalid_varint")


def decode(data) -> Iterator[tuple[int, int, int | memoryview]]:
    buf = memoryview(data)
    pos = 0
    while pos < len(buf):
        tag, pos = _varint(buf, pos)
        key, wire = divmod(tag, 8)
        if not 0 < key < 2**29 or wire not in (0, 1, 2, 5):
            raise ProtocolError("invalid_wire")
        if wire == 0:
            value, pos = _varint(buf, pos)
        else:
            if wire == 2:
                length, pos = _varint(buf, pos)
            else:
                length = 8 if wire == 1 else 4
            if length > len(buf) - pos:
                raise ProtocolError("truncated_field")
            value = buf[pos : pos + length]
            pos += length
        yield key, wire, value


def encode(n):
    if not 0 <= n < 2**64:
        raise ValueError
    result = bytearray()
    while n > 127:
        result.append(128 | (n & 127))
        n >>= 7
    result.append(n)
    return bytes(result)


def field(key, value):
    if isinstance(value, int):
        return encode(key << 3) + encode(value) if value else b""
    return encode((key << 3) | 2) + encode(len(value)) + value


def city_request(city):
    seconds, ticks = divmod(round(time.time_ns() / 100), 10_000_000)
    return field(2, field(1, seconds) + field(2, ticks * 100)) + field(3, city.encode())


class Fields:
    def __init__(self, data):
        self.items = defaultdict(list)
        for count, (key, wire, value) in enumerate(decode(data)):
            if count >= 50000:
                raise ProtocolError("too_many_fields")
            self.items[key].append((wire, value))

    def many(self, key, wire=2):
        for kind, value in self.items.get(key, ()):
            if kind != wire:
                raise ProtocolError(f"wire_field_{key}")
            yield value

    def one(self, key, wire=2, default=None):
        values = list(self.many(key, wire))
        if not values and default is not None:
            return default
        if len(values) != 1:
            raise ProtocolError(f"cardinality_field_{key}")
        return values[0]

    def number(self, key):
        return self.one(key, 0, 0)

    def text(self, key, default=None):
        return bytes(self.one(key, default=default)).decode("utf-8")


def unpack(raw):
    fields = Fields(raw)
    name = fields.text(1).rsplit("/", 1)[-1]
    if not re.fullmatch(r"[\w.]{1,200}", name, re.ASCII):
        raise ProtocolError("invalid_type")
    return name, fields.one(2, default=b"")


def messages(data):
    wrapped = Fields(data)
    if 1 not in wrapped.items:
        raise ProtocolError("missing_any")
    return [unpack(v) for v in wrapped.many(1)]


@dataclass(frozen=True, slots=True)
class Definition:
    width: int
    height: int
    full_at: int | None
    swappable: bool


def definitions(data):
    _, inner = messages(data)[0]
    result = {}
    for key, wire, value in decode(inner):
        if key != 2:
            continue
        if wire != 2:
            raise ProtocolError("definition_wire")
        kind, body = unpack(value)
        if kind != "BuildingDefinitionDTO":
            continue
        d = Fields(body)
        name = d.text(1)
        if name in result or len(result) >= 100000:
            raise ProtocolError("definition_count")
        steps = [Fields(t).number(1) for t in d.many(11) if t]
        emitter = any(unpack(c)[0] == "CultureComponentDTO" for c in d.many(5))
        fixed = d.text(2, b"") in ("presetIrrigation", "cityHall") or d.text(10, b"").startswith(
            "heritage"
        )
        result[name] = Definition(
            d.number(3), d.number(4), max(steps, default=None), not emitter and not fixed
        )
    if not result:
        raise ProtocolError("missing_building_definitions")
    return result


def city_state(data, expected, design=None):
    cities = [body for name, body in messages(data) if name == "CityDTO"]
    if len(cities) != 1:
        raise ProtocolError("expected_one_CityDTO")
    city = Fields(cities[0])
    ids = [bytes(x).decode() for k in (3, 2) for x in city.many(k) if bytes(x[:5]) == b"City_"]
    if set(ids) != {expected}:
        raise ProtocolError("city_identity")
    buildings = []
    for raw in city.many(4):
        b = Fields(raw)
        uid = Fields(Fields(b.one(1)).one(1)).text(1)
        name = b.text(2)
        turn = b.number(9)
        if turn not in (0, 1):
            raise ProtocolError("rotation")
        culture = 0
        for entry in b.many(21):
            n = Fields(entry).number(2)
            culture += n - 2**64 if n >= 2**63 else n
        building = dict(
            uid=uid,
            name=name,
            x=b.number(4),
            y=b.number(5),
            level=b.number(18),
            turned=bool(turn),
            culture=culture,
        )
        if design is not None:
            if name not in design:
                raise ProtocolError("unknown_definition")
            d = design[name]
            w, h = (d.height, d.width) if turn else (d.width, d.height)
            building.update(
                width=w, height=h, full_at=d.full_at, swappable=d.swappable and not b.text(15, b"")
            )
        buildings.append(building)
    return {"city": expected, "buildings": buildings}
