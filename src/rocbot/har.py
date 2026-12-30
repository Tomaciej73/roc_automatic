"""Raport zgodności lokalnego HAR. Brak klienta HTTP i zapisu stanu usługi."""

import argparse
import base64
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from rocbot.models import Snapshot
from rocbot.providers import production, wire
from rocbot.validation import ProtocolError


def read_content(entry):
    content = entry["response"]["content"]
    if content["mimeType"].split(";")[0].strip().lower() != "application/x-protobuf":
        raise ProtocolError("decode_failed")
    if content.get("encoding") == "base64":
        return base64.b64decode(content["text"], validate=True)
    return content["text"].encode("latin1")


def normalize(raw, collect):
    """Porównanie pól z pominięciem kolejności zbioru lokacji lub pracowników."""
    row = wire.Fields(raw)
    if collect and set(row.items) == {1, 2, 3, 4}:
        return (sorted(bytes(v) for v in row.many(1)), row.one(2), row.one(3, 0), row.one(4))
    if not collect and set(row.items) == {1, 2}:
        slot = wire.Fields(row.one(2))
        if set(slot.items) == {1, 2, 3, 4, 5}:
            return (
                row.one(1),
                slot.one(1),
                slot.one(2),
                slot.one(3),
                sorted(bytes(v) for v in slot.many(4)),
                slot.one(5),
            )
    raise ProtocolError("incomplete")


def check(path):
    with path.open(encoding="utf-8-sig") as src:
        entries = json.load(src)["log"]["entries"]
    account = SimpleNamespace(city="City_Capital", coin_interval=600)
    results = Counter()
    state = None
    for entry in entries:
        req = entry["request"]
        url = urlsplit(req["url"])
        if (
            url.scheme != "https"
            or not (url.hostname or "").endswith(".riseofcultures.com")
            or req["method"] != "POST"
            or entry["response"]["status"] != 200
            or not url.path.startswith("/game/")
        ):
            continue
        endpoint = url.path[6:]
        if endpoint == "startup":
            data = read_content(entry)
            state, people = production.prepare(data, None, account, 0)
            city = next(
                wire.Fields(raw)
                for name, raw in wire.messages(data)
                if name == "CityDTO" and wire.Fields(raw).text(3, b"") == account.city
            )
            buildings = {bytes(wire.Fields(b).one(1)): b for b in city.many(4)}
            balances = state.resources.copy()
            results.update(
                synchronizacje=1,
                budynki=len(state.buildings),
                produkcje=len(state.production),
                zasoby=len(balances),
                pracownicy=state.total_workers or 0,
                technologie=len(state.technologies or {}),
            )
            results["zgodna_wersja"] += int(
                any(
                    h["name"].lower() == "x-clientversion" and h["value"] == production.VERSION
                    for h in req["headers"]
                )
            )
            continue
        if state is None:
            continue
        if endpoint == "trading/slots":
            results["odczyty_handlu"] += 1
            results["miejsca_handlowe"] = wire.trade_slots(read_content(entry))
        if endpoint not in production.PATHS.values():
            continue
        collect = endpoint == production.PATHS["collect"]
        request = req["postData"]["text"].encode("latin1")
        ts = bytes(wire.Fields(request).one(2 if collect else 1))
        response = read_content(entry)
        matches = []
        if collect or len(list(wire.Fields(request).many(2))) == 1:
            for offer in production.offers(state, account, wire.timestamp(ts)):
                if endpoint != production.PATHS[offer.operation]:
                    continue
                rebuilt = production.body(offer, people, ts)
                if normalize(request, collect) == normalize(rebuilt, collect):
                    production.evidence(response, offer, state, ts)
                    matches.append(offer)
        if len(matches) == 1:
            results["odbiory" if collect else "uzupełnienia"] += 1
        else:
            results["nieobsługiwane_operacje_produkcji"] += 1
        # Przejście do następnego stanu z przyrostowych odpowiedzi HAR.
        for name, raw in wire.messages(response):
            if name == "BuildingDTO":
                buildings[bytes(wire.Fields(raw).one(1))] = raw
            elif name == "InventoryUpdateDTO":
                balances.update(wire.inventory(raw))
            elif name == "WorkersPush":
                city.items[5] = wire.Fields(raw).items[2]
        city.items[4] = [(2, b) for b in buildings.values()]
        people = wire.workers(city)
        updated = b"".join(
            wire.field(k, bytes(v) if w == 2 else v)
            for k, items in city.items.items()
            for w, v in items
            if k in (3, 4, 5)
        )
        packet = wire.field(1, wire.field(1, b"CityDTO") + wire.field(2, updated))
        state = Snapshot.model_validate(
            dict(**wire.city_state(packet, account.city, complete=True), resources=balances)
        )
    if state is None:
        raise ProtocolError("incomplete")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("har", type=Path)
    try:
        result = check(parser.parse_args().har)
    except (
        ProtocolError,
        ValueError,
        TypeError,
        AttributeError,
        KeyError,
        OSError,
        StopIteration,
        RecursionError,
    ):
        print("Brak pełnego odczytu stolicy lub format niezgodny z obsługiwaną wersją.")
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
