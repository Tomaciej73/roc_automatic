"""Czy nowa wersja gry zmieniła format, którego używa bot. Osobny proces, bo zajmuje pamięć.

Pobiera dwa publiczne pliki klienta, bez ciasteczek i logowania. Niczego nie zapisuje na dysku.
Wynik to JSON z listą zmian istotnych dla zleceń.
"""

import ast
import json
import re
import sys
from importlib.resources import files
from pathlib import Path

import httpx

from rocbot.protocol import proto
from rocbot.protocol.client import Client
from rocbot.protocol.extract import CDN, STANDARD, used
from rocbot.protocol.schema import load

FILES = re.compile(r"/([0-9a-f]{32})\.(data|wasm)\b")
# Dziś to około 40 i 110 MB.
LIMIT = 400 << 20


def client_files(page):
    """Nazwy plików klienta ze strony gry albo None, gdy strona ma inny układ."""
    found = {kind: name for name, kind in FILES.findall(page)}
    return found if found.keys() == {"data", "wasm"} else None


def spoken(source, schema):
    """Typy, które bot importuje albo rozpoznaje po nazwie w odpowiedziach serwera."""
    found = used(source)
    for path in source.rglob("*.py"):
        if path.parent.name == "protocol":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Constant) and isinstance(node.value, str | bytes):
                text = node.value
                text = text.decode("latin-1") if isinstance(text, bytes) else text
                if text in schema["messages"]:
                    found.add(text)
    return found - STANDARD.keys()


def paths():
    """Adresy, pod które bot wysyła żądania."""
    from rocbot.providers.eu import OPERATIONS, READS

    return {"/game/" + row[1] for row in OPERATIONS.values()} | {"/game/" + p for p in READS}


def differences(old, new, types, endpoints):
    """Zmiany, po których zlecenia nie są bezpieczne. Nowe pola w odpowiedziach nie przeszkadzają."""
    result, sent = [], set()
    for path in sorted(endpoints & old["endpoints"].keys()):
        before, after = old["endpoints"][path], new["endpoints"].get(path)
        if after != before:
            result.append(f"operacja {path}" + ("" if after else " usunięta"))
        sent.add(before["request"])
    # Żądanie z nowym polem może wymagać od klienta czegoś, czego bot nie wysyła.
    queue = list(sent)
    while queue:
        for row in old["messages"].get(queue.pop(), {}).values():
            if row[1] in old["messages"] and row[1] not in sent:
                sent.add(row[1])
                queue.append(row[1])
    for name in sorted((types | sent) - {None} - STANDARD.keys()):
        kind = "enums" if name in old["enums"] else "messages"
        before, after = old[kind].get(name), new[kind].get(name)
        if before is None:
            continue
        if after is None:
            result.append(f"{name} usunięty")
            continue
        keys = [k for k in before if after.get(k) != before[k]]
        if name in sent and kind == "messages":
            keys += [k for k in after if k not in before]
        if keys:
            labels = (before.get(k) or after[k] for k in keys)
            shown = (row if isinstance(row, str) else row[0] for row in labels)
            result.append(f"{name}: {', '.join(shown)}")
    return result


def download(name, kind):
    data = bytearray()
    url = f"https://{CDN}/Build/{name}.{kind}"
    with httpx.stream("GET", url, timeout=60, trust_env=False) as reply:
        reply.raise_for_status()
        for chunk in reply.iter_bytes(1 << 20):
            data += chunk
            if len(data) > LIMIT:
                raise ValueError("size_limit")
    return bytes(data)


def main(version, data, wasm):
    client = Client(download(data, "data"), download(wasm, "wasm"))
    new = proto.schema(proto.descriptors(client), proto.endpoints(client), version)
    old = load()
    types = spoken(Path(str(files("rocbot"))), old)
    print(json.dumps(differences(old, new, types, paths())))


if __name__ == "__main__":
    main(*sys.argv[1:4])
