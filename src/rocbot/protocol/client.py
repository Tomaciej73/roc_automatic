"""Odczyt publicznych plików klienta Unity WebGL. Bez sieci i bez uruchamiania kodu gry.

Klient to kod C# przetłumaczony przez IL2CPP na WebAssembly. Nazwy typów, metod i napisy są
w global-metadata.dat, a tabele łączące je z kodem w segmentach danych pliku .wasm.
"""

import struct

from rocbot.validation import ProtocolError

METADATA_VERSION = 31
TABLES = (
    "literals",
    "literal_data",
    "strings",
    "events",
    "properties",
    "methods",
    "parameter_defaults",
    "field_defaults",
    "default_data",
    "marshaled_sizes",
    "parameters",
    "fields",
    "generic_parameters",
    "generic_constraints",
    "generic_containers",
    "nested_types",
    "interfaces",
    "vtables",
    "interface_offsets",
    "types",
    "images",
)
PRIMITIVES = {1: "void", 2: "bool", 8: "int", 9: "uint", 10: "long", 11: "ulong", 14: "string"}


def archive(data):
    """Zawartość UnityWebData1.0. Wpis nagłówka to położenie, długość i nazwa pliku."""
    view = memoryview(data)
    if bytes(view[:16]) != b"UnityWebData1.0\0":
        raise ProtocolError("client_archive")
    (end,) = struct.unpack_from("<I", view, 16)
    files, pos = {}, 20
    while pos < end:
        offset, size, length = struct.unpack_from("<3I", view, pos)
        pos += 12
        files[bytes(view[pos : pos + length]).decode()] = view[offset : offset + size]
        pos += length
    return files


class Metadata:
    """Tabele global-metadata.dat w wersji 31. Zaszyfrowanego pliku nie próbujemy otwierać."""

    def __init__(self, raw):
        self.raw = bytes(raw)
        magic, version = struct.unpack_from("<Ii", self.raw)
        if magic != 0xFAB11BAF:
            raise ProtocolError("metadata_unreadable")
        if version != METADATA_VERSION:
            raise ProtocolError("metadata_version")
        header = struct.unpack_from(f"<{2 * len(TABLES)}i", self.raw, 8)
        self.start = dict(zip(TABLES, header[::2], strict=True))
        self.size = dict(zip(TABLES, header[1::2], strict=True))

    def row(self, table, index, layout):
        return struct.unpack_from(
            layout, self.raw, self.start[table] + struct.calcsize(layout) * index
        )

    def count(self, table, width):
        return self.size[table] // width

    def string(self, index):
        start = self.start["strings"] + index
        return self.raw[start : self.raw.index(0, start)].decode()

    def literal(self, index):
        length, offset = self.row("literals", index, "<2I")
        start = self.start["literal_data"] + offset
        return self.raw[start : start + length].decode()

    def method(self, index):
        name, _, result, _, parameters, _, token, _, _, _, count = self.row(
            "methods", index, "<7I4H"
        )
        return dict(
            name=self.string(name),
            result=result,
            token=token & 0xFFFFFF,
            parameters=[self.row("parameters", parameters + i, "<3I")[2] for i in range(count)],
        )

    def type(self, index):
        row = self.row("types", index, "<8i8i8H2I")
        return dict(
            name=self.string(row[0]),
            namespace=self.string(row[1]),
            methods=range(row[9], row[9] + row[16]),
        )

    def image(self, name):
        for index in range(self.count("images", 40)):
            row = self.row("images", index, "<10i")
            if self.string(row[0]) == name:
                return range(row[2], row[2] + row[3])
        raise ProtocolError("client_image")


class Module:
    """Sekcje WASM potrzebne do odczytania stałych. Instrukcje tylko rozpoznajemy."""

    def __init__(self, raw):
        self.raw = raw
        if raw[:8] != b"\0asm\1\0\0\0":
            raise ProtocolError("client_module")
        sections, pos = {}, 8
        while pos < len(raw):
            kind = raw[pos]
            size, pos = self.unsigned(pos + 1)
            sections[kind] = pos
            pos += size
        self.imports = self._imports(sections[2])
        self.table = self._table(sections[9])
        self.code = self._code(sections[10])
        self.memory = self._memory(sections[11])

    def unsigned(self, pos):
        value = shift = 0
        while True:
            byte = self.raw[pos]
            pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value, pos
            shift += 7

    def signed(self, pos):
        """Stałe instrukcji mają znak w najstarszym bicie ostatniego bajtu."""
        value, end = self.unsigned(pos)
        return value - (1 << 7 * (end - pos)) if self.raw[end - 1] & 64 else value, end

    def constant(self, pos):
        """Wyrażenie początkowe segmentu ma postać i32.const i end."""
        if self.raw[pos] != 0x41:
            raise ProtocolError("client_module")
        value, pos = self.signed(pos + 1)
        return value & 0xFFFFFFFF, pos + 1

    def _imports(self, pos):
        functions = 0
        count, pos = self.unsigned(pos)
        for _ in range(count):
            for _ in range(2):
                length, pos = self.unsigned(pos)
                pos += length
            kind = self.raw[pos]
            pos += 1
            if kind == 0:
                functions += 1
                _, pos = self.unsigned(pos)
            elif kind == 3:
                pos += 2
            else:
                flags, pos = self.unsigned(pos + (kind == 1))
                for _ in range(1 + (flags & 1)):
                    _, pos = self.unsigned(pos)
        return functions

    def _table(self, pos):
        table = {}
        count, pos = self.unsigned(pos)
        for _ in range(count):
            if self.raw[pos] != 0:
                raise ProtocolError("client_module")
            slot, pos = self.constant(pos + 1)
            length, pos = self.unsigned(pos)
            for index in range(slot, slot + length):
                table[index], pos = self.unsigned(pos)
        return table

    def _code(self, pos):
        bodies = []
        count, pos = self.unsigned(pos)
        for _ in range(count):
            size, pos = self.unsigned(pos)
            bodies.append((pos, pos + size))
            pos += size
        return bodies

    def _memory(self, pos):
        segments = []
        count, pos = self.unsigned(pos)
        for _ in range(count):
            if self.raw[pos] != 0:
                raise ProtocolError("client_module")
            address, pos = self.constant(pos + 1)
            size, pos = self.unsigned(pos)
            segments.append((address, pos, size))
            pos += size
        memory = bytearray(max(address + size for address, _, size in segments) + 16)
        for address, start, size in segments:
            memory[address : address + size] = self.raw[start : start + size]
        return bytes(memory)

    def word(self, address):
        return struct.unpack_from("<I", self.memory, address)[0]

    def steps(self, function):
        """Stałe, odczyty, zapisy i wywołania w kolejności instrukcji funkcji."""
        pos, end = self.code[function - self.imports]
        groups, pos = self.unsigned(pos)
        for _ in range(groups):
            _, pos = self.unsigned(pos)
            pos += 1
        while pos < end:
            code = self.raw[pos]
            pos += 1
            if code == 0x41 or code == 0x42:
                value, pos = self.signed(pos)
                yield "const", value & (0xFFFFFFFF if code == 0x41 else 0xFFFFFFFFFFFFFFFF)
            elif 0x28 <= code <= 0x3E:
                _, pos = self.unsigned(pos)
                offset, pos = self.unsigned(pos)
                if code == 0x28:
                    yield "load", offset
                elif code in (0x36, 0x37):
                    yield "store", offset
            elif code == 0x10:
                target, pos = self.unsigned(pos)
                yield "call", target
            elif code in (0x43, 0x44):
                pos += 4 if code == 0x43 else 8
            elif code in (0x02, 0x03, 0x04, 0x0C, 0x0D, 0x3F, 0x40) or 0x20 <= code <= 0x26:
                _, pos = self.unsigned(pos)
                yield "other", None
            elif code == 0x11:
                _, pos = self.unsigned(pos)
                _, pos = self.unsigned(pos)
                yield "other", None
            elif code == 0x0E:
                count, pos = self.unsigned(pos)
                for _ in range(count + 1):
                    _, pos = self.unsigned(pos)
            elif code in (0x00, 0x01, 0x05, 0x0B, 0x0F, 0x1A, 0x1B) or 0x45 <= code <= 0xC4:
                yield "other", None
            else:
                raise ProtocolError("client_instruction")


class Client:
    """Powiązanie metadanych z kodem w zakresie potrzebnym do odczytu protokołu."""

    IMAGE = "InnoGames.Generated.dll"

    def __init__(self, data, wasm):
        name = "Il2CppData/Metadata/global-metadata.dat"
        self.meta = Metadata(archive(data)[name])
        self.module = Module(wasm)
        self.types = self.meta.image(self.IMAGE)
        self._type_table = self._find_type_table()
        self._pointers = self._find_pointers()

    def _find_type_table(self):
        """Liczba typów występuje w tabeli rejestracji dwa razy, co drugie pole."""
        memory, count = self.module.memory, self.meta.count("types", 88)
        needle, pos = struct.pack("<I", count), -1
        while (pos := memory.find(needle, pos + 1)) >= 0:
            if pos % 4 == 0 and self.module.word(pos + 8) == count:
                return self.module.word(pos - 12)
        raise ProtocolError("client_registration")

    def _find_pointers(self):
        """Tabela wskaźników metod modułu jest obok jego nazwy i liczby metod."""
        memory = self.module.memory
        total = sum(len(self.meta.type(t)["methods"]) for t in self.types)
        text = memory.find(b"\0" + self.IMAGE.encode() + b"\0") + 1
        needle, pos = struct.pack("<I", text), -1
        while text and (pos := memory.find(needle, pos + 1)) >= 0:
            if pos % 4 == 0 and self.module.word(pos + 4) == total:
                return self.module.word(pos + 8)
        raise ProtocolError("client_registration")

    def function(self, method):
        slot = self.module.word(self._pointers + 4 * (method["token"] - 1))
        return self.module.table[slot]

    def type_name(self, index):
        return self._type_at(self.module.word(self._type_table + 4 * index))

    def _type_at(self, address):
        data, bits = struct.unpack_from("<2I", self.module.memory, address)
        kind = bits >> 16 & 255
        if kind in (0x11, 0x12):
            return self.meta.type(data)["name"].partition("`")[0]
        if kind == 0x15:
            generic, context = struct.unpack_from("<2I", self.module.memory, data)
            count, items = struct.unpack_from("<2I", self.module.memory, context)
            inner = (self._type_at(self.module.word(items + 4 * i)) for i in range(count))
            return f"{self._type_at(generic)}<{', '.join(inner)}>"
        return PRIMITIVES.get(kind, f"?{kind}")

    def literal_at(self, address):
        """Adres stałego napisu zawiera w pliku znacznik rodzaju 5 i numer literału."""
        if address % 4 or address + 4 > len(self.module.memory):
            return None
        token = self.module.word(address)
        index = (token & 0x1FFFFFFE) >> 1
        if token >> 29 != 5 or not token & 1 or index >= self.meta.count("literals", 8):
            return None
        return self.meta.literal(index)

    def steps(self, method):
        """Instrukcje metody, w których odczyt napisu zastąpiono jego treścią."""
        base = None
        for kind, value in self.module.steps(self.function(method)):
            if kind == "load" and (text := self.literal_at(value + (base or 0))) is not None:
                yield "text", text
            else:
                yield kind, value
            base = value if kind == "const" else None
