"""Definicje protobuf i lista operacji odzyskane ze stałych klienta.

Kod C# wygenerowany z plików .proto zawiera ich pełny opis w base64, podzielony na fragmenty
po 60 znaków. Nieznana konstrukcja przerywa odczyt, żeby nie pominąć jej bez śladu.
"""

import base64
import re

from rocbot.protocol.protobuf import Fields
from rocbot.validation import ProtocolError

MESSAGES = "InnoGames.Generated.Protobuf"
FILE = re.compile(r"[\w-]+(/[\w-]+)*\.proto", re.ASCII)
NAME = re.compile(r"[A-Za-z_]\w*", re.ASCII)
NETWORK = "InnoGames.Generated.Network"
SCALARS = {
    1: "double",
    2: "float",
    3: "int64",
    4: "uint64",
    5: "int32",
    6: "fixed64",
    7: "fixed32",
    8: "bool",
    9: "string",
    12: "bytes",
    13: "uint32",
    15: "sfixed32",
    16: "sfixed64",
    17: "sint32",
    18: "sint64",
}
GOOGLE = {f"google.protobuf.{name}" for name in ("Any", "Duration", "Struct", "Timestamp")}
OPTIONS = {1: "java_package", 8: "java_outer_classname", 37: "csharp_namespace"}
# Pola descriptor.proto obsługiwane przy zapisie. Pozostałe oznaczają zmianę po stronie gry.
KNOWN = {
    "file": {1, 3, 4, 5, 8, 12},
    "options": set(OPTIONS),
    "message": {1, 2, 3, 4, 7, 8, 9, 10},
    "message_options": {7},
    "field": {1, 3, 4, 5, 6, 8, 9, 17},
    "field_options": {3},
    "enum": {1, 2},
    "value": {1, 2, 3},
    "value_options": {1},
}


def checked(raw, kind):
    row = Fields(raw)
    if not set(row.items) <= KNOWN[kind]:
        raise ProtocolError("descriptor_unknown")
    return row


def title(row):
    """Nazwa typu, pola lub wartości. Trafia do kodu w names.py, więc musi być identyfikatorem."""
    name = row.text(1)
    if not NAME.fullmatch(name):
        raise ProtocolError("descriptor_name")
    return name


def join(parts):
    """Ostatni fragment bywa krótszy. Pełny może sąsiadować z nazwą właściwości C#."""
    for end in range(len(parts), 0, -1):
        try:
            raw = base64.b64decode("".join(parts[:end]), validate=True)
        except ValueError:
            continue
        if raw.endswith(b"b\x06proto3"):
            return raw
    raise ProtocolError("descriptor_incomplete")


def fragments(steps):
    parts = []
    for kind, value in steps:
        if kind == "text":
            parts.append(value)
            if len(value) != 60:
                break
    return parts


def classes(client, namespace):
    for index in client.types:
        row = client.meta.type(index)
        if row["namespace"] == namespace:
            yield row


def descriptors(client):
    """Każda klasa Reflection to jeden plik .proto. Nazwa pliku trafia do ścieżki na dysku."""
    files = {}
    for row in map(client.meta.type, client.types):
        if not row["name"].endswith("Reflection"):
            continue
        starts = [m for m in map(client.meta.method, row["methods"]) if m["name"] == ".cctor"]
        if row["namespace"] != MESSAGES or len(starts) != 1:
            raise ProtocolError("descriptor_unknown")
        raw = join(fragments(client.steps(starts[0])))
        name = Fields(raw).text(1)
        if name in files or not FILE.fullmatch(name):
            raise ProtocolError("descriptor_name")
        files[name] = raw
    return dict(sorted(files.items()))


def verb(steps):
    """Numer metody HTTP jest argumentem konstruktora albo zapisem do pola obiektu."""
    steps = list(steps)
    start = next(i for i, (kind, _) in enumerate(steps) if kind == "text")
    if steps[start + 1][0] == "const":
        return steps[start + 1][1]
    for (kind, value), step in zip(steps[start:], steps[start + 1 :], strict=False):
        if kind == "const" and step == ("store", 16):
            return value & 0xFFFFFFFF
    raise ProtocolError("endpoint_method")


def endpoints(client):
    """Jedna metoda klasy RequestMapping opisuje adres oraz typy żądania i odpowiedzi."""
    mapping = next(r for r in classes(client, NETWORK) if r["name"] == "RequestMapping")
    result = {}
    for method in map(client.meta.method, mapping["methods"]):
        if method["name"] == ".cctor":
            continue
        steps = list(client.steps(method))
        path = next(value for kind, value in steps if kind == "text")
        reply = client.type_name(method["result"])
        if path in result or not reply.startswith("Network") or len(method["parameters"]) > 1:
            raise ProtocolError("endpoint_unknown")
        result[path] = dict(
            method=("GET", "POST", "DELETE", "PUT")[verb(steps)],
            request=next(map(client.type_name, method["parameters"]), None),
            response=reply.partition("<")[2].removesuffix(">") or None,
        )
    return dict(sorted(result.items()))


def signed(value):
    return value - 2**64 if value >= 2**63 else value


def option(row, key, kind):
    """Jedyna obsługiwana opcja: deprecated albo znacznik wpisu mapy."""
    return key in row.items and checked(row.one(key), kind).number(min(KNOWN[kind])) == 1


def is_map(message):
    return option(message, 7, "message_options")


def type_of(field):
    return SCALARS.get(field.number(5)) or field.text(6).removeprefix(".")


def nested(message):
    return {title(row): row for row in (checked(raw, "message") for raw in message.many(3))}


def field_line(field, maps):
    kind, label = type_of(field), ""
    entry = maps.get(kind.rpartition(".")[2]) if field.number(5) == 11 else None
    if entry:
        key, value = (type_of(checked(raw, "field")) for raw in entry.many(2))
        kind = f"map<{key}, {value}>"
    elif field.number(4) == 3:
        label = "repeated "
    elif field.number(17):
        label = "optional "
    old = " [deprecated = true]" if option(field, 8, "field_options") else ""
    return f"{label}{kind} {field.text(1)} = {field.number(3)}{old};"


def reserved(message):
    ranges = []
    for row in map(Fields, message.many(9)):
        first, last = row.number(1), row.number(2) - 1
        ranges.append(str(first) if first == last else f"{first} to {last}")
    if ranges:
        yield f"reserved {', '.join(ranges)};"
    if names := [bytes(name).decode() for name in message.many(10)]:
        yield "reserved " + ", ".join(f'"{name}"' for name in names) + ";"


def message_lines(raw):
    message = checked(raw, "message")
    maps = {name: row for name, row in nested(message).items() if is_map(row)}
    yield f"message {message.text(1)} {{"
    for line in reserved(message):
        yield "  " + line
    for item in message.many(4):
        yield from ("  " + line for line in enum_lines(item))
    for item, row in zip(message.many(3), nested(message).values(), strict=True):
        if not is_map(row):
            yield from ("  " + line for line in message_lines(item))
    fields = [checked(item, "field") for item in message.many(2)]
    groups = [Fields(item).text(1) for item in message.many(8)]
    opened = None
    for row in fields:
        # Pole optional ma w opisie techniczną grupę oneof, której nie ma w pliku źródłowym.
        group = groups[row.number(9)] if 9 in row.items and not row.number(17) else None
        if group != opened:
            if opened:
                yield "  }"
            if group:
                yield f"  oneof {group} {{"
            opened = group
        yield ("    " if group else "  ") + field_line(row, maps)
    if opened:
        yield "  }"
    yield "}"


def enum_lines(raw):
    enum = checked(raw, "enum")
    values = [checked(item, "value") for item in enum.many(2)]
    yield f"enum {enum.text(1)} {{"
    for row in values:
        old = " [deprecated = true]" if option(row, 3, "value_options") else ""
        yield f"  {row.text(1)} = {signed(row.number(2))}{old};"
    yield "}"


def render(raw, version):
    file = checked(raw, "file")
    lines = [f"// Odzyskano z klienta {version}. Nie edytuj ręcznie.", 'syntax = "proto3";', ""]
    if imports := [f'import "{bytes(name).decode()}";' for name in file.many(3)]:
        lines += [*imports, ""]
    options = checked(file.one(8), "options")
    lines += [f'option {name} = "{options.text(key)}";' for key, name in OPTIONS.items()]
    for item in file.many(5):
        lines += ["", *enum_lines(item)]
    for item in file.many(4):
        lines += ["", *message_lines(item)]
    return "\n".join(lines) + "\n"


def describe(raw):
    """Zwarty opis dla dekodera: nazwa pola, typ oraz oznaczenie listy lub mapy."""
    messages, enums = {}, {}

    def add_enum(item, prefix):
        row = Fields(item)
        enums[prefix + title(row)] = {
            str(signed(v.number(2))): title(v) for v in map(Fields, row.many(2))
        }

    def add_message(item, prefix):
        row = Fields(item)
        name = prefix + title(row)
        maps = {f"{name}.{key}" for key, entry in nested(row).items() if is_map(entry)}
        fields = {}
        for field in map(Fields, row.many(2)):
            kind = type_of(field)
            label = ["map"] if kind in maps else ["repeated"] if field.number(4) == 3 else []
            fields[str(field.number(3))] = [title(field), kind, *label]
        messages[name] = fields
        for inner in row.many(4):
            add_enum(inner, name + ".")
        for inner in row.many(3):
            add_message(inner, name + ".")

    file = Fields(raw)
    for item in file.many(5):
        add_enum(item, "")
    for item in file.many(4):
        add_message(item, "")
    return messages, enums


def schema(files, paths, version):
    messages, enums = {}, {}
    for raw in files.values():
        found, values = describe(raw)
        if messages.keys() & found.keys() or enums.keys() & values.keys():
            raise ProtocolError("duplicate")
        messages |= found
        enums |= values
    known = messages.keys() | enums.keys() | set(SCALARS.values()) | GOOGLE
    used = {field[1] for fields in messages.values() for field in fields.values()}
    used |= {row[key] for row in paths.values() for key in ("request", "response") if row[key]}
    if missing := used - known:
        raise ProtocolError("descriptor_missing_" + min(missing))
    return dict(
        client=version,
        endpoints=paths,
        enums=dict(sorted(enums.items())),
        messages=dict(sorted(messages.items())),
    )
