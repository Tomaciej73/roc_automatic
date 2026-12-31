"""Zapis binarny protobuf: odczyt i budowa pól. Bez wiedzy o wiadomościach gry."""

import re
from collections import defaultdict
from collections.abc import Iterator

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
