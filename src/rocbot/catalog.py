"""Ograniczony wyciąg z definicji gry do diagnozy kosztów i czasów. Bez danych z konta."""

import json
import re
from collections import Counter

from rocbot.config import Paths
from rocbot.protocol.names import (
    GameDesignResponse,
)
from rocbot.providers.wire import decode, messages, unpack
from rocbot.validation import ProtocolError

# Wyłącznie rodzaje obiektów widoczne w nagraniach. Nie eksportuj surowych danych.
BUILDINGS = {
    "Building_BronzeAge_Farm_Rural_3",
    "Building_MinoanEra_Farm_Rural_1",
    "Building_BronzeAge_Barracks_Ranged_1",
    "Building_BronzeAge_Farm_Domestic_3",
    "Building_BronzeAge_Barracks_Infantry_1",
    "Building_BronzeAge_Barracks_Cavalry_1",
    "Building_MinoanEra_Barracks_Infantry_1",
}
TARGETS = (
    BUILDINGS
    | {f"Production{i}_{name}" for name in BUILDINGS for i in range(1, 6)}
    | {
        "Incident_MinoanEra_Capital_Chest_2",
    }
)
LABELS = TARGETS | {"food", "coins", "premium", "research_points", "marble_bust", "iron_pendant"}
TYPES = re.compile(r"(?:type.googleapis.com/)?([A-Z][A-Za-z0-9]{0,80}DTO)")


def describe_value(wire, raw, depth, budget):
    if wire == 0:
        # Ceny są liczbami ujemnymi. Bez znaku wyglądałyby jak ogromne wartości.
        number = raw - 2**64 if raw >= 2**63 else raw
        return number if abs(number) <= 1000000 else "liczba"
    if wire != 2 or not raw or len(raw) > 65536:
        return None
    if len(raw) < 140:
        value = bytes(raw).decode("ascii", errors="replace")
        if value in LABELS:
            return value
        if match := TYPES.fullmatch(value):
            return match[1]
        if value.isprintable():
            return None
    if not depth:
        return None
    return fields(raw, depth - 1, budget)


def fields(raw, depth, budget):
    result = {}
    try:
        for index, (key, wire, value) in enumerate(decode(raw)):
            if not budget[0] or index >= 128:
                break
            budget[0] -= 1
            if key > 256:
                continue
            item = describe_value(wire, value, depth, budget)
            if item is not None:
                result.setdefault(str(key), []).append(item)
    except ProtocolError:
        return None
    return result or None


def sample(data):
    selected = []
    counts = Counter()
    for tag, wire, entry in decode(messages(data)[0][1]):
        if tag != GameDesignResponse.CONTENT or wire != 2:
            continue
        kind, body = unpack(entry)
        if not TYPES.fullmatch(kind) or not any(
            k in kind for k in ("Building", "Production", "Incident", "Trade", "Training")
        ):
            continue
        counts[kind] += 1
        if len(selected) >= 40 or len(body) > 65536:
            continue
        try:
            number, t, value = next(decode(body))
        except StopIteration, ProtocolError:
            continue
        # Definicje budynków, produkcji i handlu mają identyfikator w polu 1.
        if number != 1 or t != 2 or len(value) > 120:
            continue
        name = bytes(value).decode("ascii", errors="replace")
        if name in TARGETS:
            selected.append({"type": kind, "name": name, "fields": fields(body, 10, [600])})
    return {"types": dict(counts.most_common(60)), "definitions": selected}


def latest(path):
    report = None
    with path.open(encoding="utf-8") as src:
        for line in src:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if (
                isinstance(entry, dict)
                and entry.get("module") == "validation"
                and entry.get("operation") == "gamedesign"
                and entry.get("result") == "BuildingDefinitionDTO"
            ):
                details = entry.get("details", {})
                if isinstance(details, dict) and isinstance(details.get("catalog"), dict):
                    report = details["catalog"]
    return report


def main():
    try:
        result = latest(Paths().log / "roc.jsonl")
    except OSError:
        result = None
    if result is None:
        print(
            "Brak katalogu w bieżącym roc.jsonl. Włącz diagnostykę i poczekaj na pełne logowanie."
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
