"""Odtworzenie schematu po aktualizacji gry. Uruchamiane ręcznie, poza usługą.

Nazwy plików klienta pochodzą ze stosów wywołań w nagraniu HAR. Pobieramy dwa publiczne
pliki z CDN, bez ciasteczek i logowania. Kod gry jest tylko czytany.
"""

import argparse
import ast
import json
import re
import struct
from collections import defaultdict
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from rocbot.protocol import proto
from rocbot.protocol.client import Client
from rocbot.protocol.har import entries, versions
from rocbot.protocol.schema import VERSION, load
from rocbot.validation import ProtocolError

CDN = "moceu.innogamescdn.com"
REASONS = {
    "client_files_missing": "Nagranie nie obejmuje ładowania gry. Włącz zapis, odśwież stronę i"
    " wyeksportuj HAR jeszcze raz.",
    "metadata_version": "Gra używa nowszego formatu metadanych Unity. Trzeba dostosować client.py.",
    "metadata_unreadable": "Metadane klienta nie są już jawne. Odczyt przerwano.",
    "descriptor_unknown": "Definicje używają konstrukcji, której proto.py jeszcze nie zapisuje.",
}
LAYOUT = (
    "Nagranie albo pliki klienta mają nieznany układ. Pliki klienta czytają client.py i proto.py."
)
# Typy standardowe protobuf. Klient ich nie zawiera, bo są w bibliotece Google.
# MapEntry to budowa każdego wpisu mapy.
STANDARD = {
    "Any": {"1": ["type_url"], "2": ["value"]},
    "Duration": {"1": ["seconds"], "2": ["nanos"]},
    "MapEntry": {"1": ["key"], "2": ["value"]},
    "Timestamp": {"1": ["seconds"], "2": ["nanos"]},
}
BUILD = re.compile(r"/Build/[0-9a-f]{32}\.(data|wasm)")


def addresses(path):
    """Wersja klienta oraz adresy plików .data i .wasm użytych w nagraniu."""
    content, found = entries(path), {}
    for entry in content:
        frames = ((entry.get("_initiator") or {}).get("stack") or {}).get("callFrames", [])
        for url in [entry["request"]["url"], *(frame.get("url", "") for frame in frames)]:
            parts = urlsplit(url)
            if parts.netloc == CDN and (match := BUILD.fullmatch(parts.path)):
                found[match[1]] = f"https://{CDN}{parts.path}"
    used = versions(content)
    if found.keys() != {"data", "wasm"} or len(used) != 1:
        raise ProtocolError("client_files_missing")
    return used.pop(), found


def download(urls, target):
    target.mkdir(parents=True, exist_ok=True)
    result = {}
    for kind, url in urls.items():
        path = target / urlsplit(url).path.rpartition("/")[2]
        if not path.exists():
            print(f"Pobieram {path.name}")
            reply = httpx.get(url, timeout=120, trust_env=False)
            reply.raise_for_status()
            # Przerwany zapis nie może zostać uznany za gotowy plik.
            part = path.with_suffix(".part")
            part.write_bytes(reply.content)
            part.replace(path)
        result[kind] = path.read_bytes()
    return result


def constant(name):
    """Nazwa stałej: errorType i error_type dają ERROR_TYPE, WorkerType_CITY daje CITY."""
    name = re.sub(r"^[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*_(?=[A-Z])", "", name)
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).upper()


def used(source):
    """Wiadomości i listy wartości, które bot importuje z names.py."""
    trees = [ast.parse(path.read_text(encoding="utf-8")) for path in source.rglob("*.py")]
    return {
        alias.name
        for tree in trees
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "rocbot.protocol.names"
        for alias in node.names
    }


def names(data, wanted):
    """Moduł z numerami pól i wartościami list. Zawiera tylko typy potrzebne botowi."""
    lines = [f'"""Numery z klienta {data["client"]}. Plik tworzy rocbot.protocol.extract."""']
    if wanted & data["enums"].keys():
        lines += ["", "from enum import IntEnum"]
    fields = data["messages"] | STANDARD
    for name in sorted(wanted):
        if name in data["enums"]:
            rows = {constant(label): number for number, label in data["enums"][name].items()}
            lines += ["", "", f"class {name}(IntEnum):"]
        elif name in fields:
            rows = {constant(row[0]): number for number, row in fields[name].items()}
            lines += ["", "", f"class {name}:"]
        else:
            raise ProtocolError(f"descriptor_missing_{name}")
        lines += [f"    {label} = {number}" for label, number in rows.items()] or ["    pass"]
    return "\n".join(lines) + "\n"


def dump(data):
    """Jeden wiersz na wiadomość, żeby zmiany między wersjami były czytelne w Git."""
    parts = [f' "client": {json.dumps(data["client"])}']
    for key in ("endpoints", "enums", "messages"):
        rows = (
            f"  {json.dumps(name)}: {json.dumps(row, ensure_ascii=False)}"
            for name, row in data[key].items()
        )
        parts.append(f' "{key}": {{\n' + ",\n".join(rows) + "\n }")
    return "{\n" + ",\n".join(parts) + "\n}\n"


def changes(old, new):
    """Różnice istotne dla bota i dokumentacji. Kolejność pól nie ma znaczenia."""
    for title, key in (("Operacja", "endpoints"), ("Typ", "messages"), ("Lista", "enums")):
        before, after = old[key], new[key]
        for name in sorted(before.keys() | after.keys()):
            if name not in after:
                yield f"- {title} {name}"
            elif name not in before:
                yield f"+ {title} {name}"
            elif before[name] != after[name]:
                keys = [
                    k
                    for k in sorted(before[name].keys() | after[name].keys())
                    if before[name].get(k) != after[name].get(k)
                ]
                yield f"~ {title} {name}: {', '.join(keys)}"


def endpoint_table(data):
    """Lista operacji pogrupowana według pierwszego członu adresu."""
    groups = defaultdict(list)
    for path, row in data["endpoints"].items():
        groups[path.split("/")[2] if path.count("/") > 1 else "inne"].append((path, row))
    lines = [f"# Operacje klienta {data['client']}", ""]
    lines += [
        "Lista pochodzi z klasy `RequestMapping` w kodzie gry. Obecność adresu nie oznacza, że bot",
        "może go używać. Dozwolone zapisy opisuje [kontrakt](../../contract.md). Każda odpowiedź",
        "ma kopertę `WrappedResponse` i może zawierać dodatkowe wiadomości. Kreska w kolumnie",
        "odpowiedzi oznacza samo potwierdzenie `VoidResponse`.",
        "",
        "Adresy z członem `cheat` to narzędzia deweloperskie. Nie wywołuj ich.",
    ]
    for group, rows in sorted(groups.items()):
        lines += ["", f"## {group}", "", "| Adres | Żądanie | Odpowiedź |", "|---|---|---|"]
        for path, row in rows:
            method = "" if row["method"] == "POST" else f" ({row['method']})"
            sent, reply = (f"`{row[k]}`" if row[k] else "—" for k in ("request", "response"))
            lines.append(f"| `{path}`{method} | {sent} | {reply} |")
    return "\n".join(lines) + "\n"


def save(content):
    for path, text in content.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


def bindings(data, package):
    return {package / "names.py": names(data, used(package.parent))}


def write(client, version, docs, package):
    """Pliki .proto, tabela operacji, schemat dekodera i numery pól. Zapis po całym odczycie."""
    descriptors = proto.descriptors(client)
    data = proto.schema(descriptors, proto.endpoints(client), version)
    target = docs / version
    save(
        {target / name: proto.render(raw, version) for name, raw in descriptors.items()}
        | {target / "endpoints.md": endpoint_table(data)}
        | {package / f"schema-{version}.json": dump(data)}
        | bindings(data, package)
    )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "har",
        type=Path,
        nargs="?",
        help="nagranie zapisane po aktualizacji gry. Bez niego odświeżany jest tylko names.py",
    )
    parser.add_argument("--pliki", type=Path, default=Path("var/client"), help="katalog pobierania")
    parser.add_argument("--dokumentacja", type=Path, default=Path("docs/protocol"))
    args = parser.parse_args()
    package = Path(str(files("rocbot.protocol")))
    if args.har is None:
        save(bindings(load(), package))
        print(f"Odświeżono names.py ze schematu {VERSION}.")
        return 0
    try:
        version, urls = addresses(args.har)
        content = download(urls, args.pliki / version)
        data = write(Client(content["data"], content["wasm"]), version, args.dokumentacja, package)
    except (LookupError, StopIteration, TypeError, struct.error) as exc:
        print(f"Nie odtworzono schematu. {LAYOUT} ({type(exc).__name__})")
        return 2
    except (OSError, ValueError, httpx.HTTPError, ProtocolError) as exc:
        reason = REASONS.get(str(exc)) or f"{type(exc).__name__}: {exc}"
        print(f"Nie odtworzono schematu. {reason}")
        return 2
    print(
        f"Klient {version}: {len(data['messages'])} wiadomości, {len(data['enums'])} list wartości,"
        f" {len(data['endpoints'])} operacji."
    )
    if version != VERSION:
        print(f"Zmiany względem {VERSION}:")
        print("\n".join(changes(load(), data)) or "brak")
        print(f'Sprawdź je, a potem ustaw VERSION = "{version}" w schema.py i uruchom testy.')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
