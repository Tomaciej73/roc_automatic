"""Raport zgodności lokalnego HAR. Brak klienta HTTP i zapisu stanu usługi."""

import argparse
import base64
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from rocbot.har_events import TRACKED, Observations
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


def describe_queue(request, response, results):
    """Raportuj obserwowane czasy także dla receptur, których bot nie wysyła."""
    for raw in wire.Fields(request).many(2):
        recipe = wire.Fields(raw).text(2, b"")
        kind = (
            "wiejska"
            if "_Farm_Rural_" in recipe
            else "domowa"
            if "_Farm_Domestic_" in recipe
            else None
        )
        if not kind:
            continue
        durations = {
            entry.number(14)
            for name, row in wire.messages(response)
            if name == "BuildingDTO"
            for entry in map(wire.Fields, wire.Fields(row).many(6))
            if entry.text(2, b"") == recipe and entry.number(14)
        }
        if len(durations) == 1:
            duration = durations.pop()
            period = f"{duration // 60}_min" if duration % 60 == 0 else f"{duration}_s"
            results[f"farma_{kind}_{period}"] += 1


def check(path):
    with path.open(encoding="utf-8-sig") as src:
        entries = json.load(src)["log"]["entries"]
    account = SimpleNamespace(
        city="City_Capital", coin_interval=600, empty_farms=True, empty_barracks=False
    )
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
        if endpoint in {
            "daily-bonus/collect",
            "incident/spawn",
            "incident/seen",
            "incident/solve",
            "incident/sync",
            "incident/collect",
        }:
            results[endpoint] += 1
        if endpoint == "startup":
            observations = Observations(results)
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
                wolni=state.workers or 0,
                przy_cudzie=state.wonder_workers,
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
        if endpoint not in TRACKED:
            continue
        response = read_content(entry)
        request = req.get("postData", {}).get("text", "").encode("latin1")
        try:
            observations.observe(endpoint, request, response, state)
        except ProtocolError, KeyError, ValueError:
            results["niepełne_dane_operacji"] += 1
        if endpoint in production.PATHS.values():
            collect = endpoint == production.PATHS["collect"]
            ts = bytes(wire.Fields(request).one(2 if collect else 1))
            if not collect:
                describe_queue(request, response, results)
            elif wire.Fields(request).text(4, b"") in {
                "food",
                "coins",
                "iron_pendant",
                "bronze_bracelet",
            }:
                results["odbiór_" + wire.Fields(request).text(4)] += 1
            matches = []
            if (collect and 4 in wire.Fields(request).items) or (
                not collect and len(list(wire.Fields(request).many(2))) == 1
            ):
                for offer in production.offers(
                    state, account, wire.timestamp(ts, ceil=not collect)
                ):
                    if endpoint != production.PATHS[offer.operation]:
                        continue
                    selected = (
                        wire.Fields(wire.Fields(request).one(2)).one(3) if offer.workers else None
                    )
                    rebuilt = production.body(
                        offer, people, ts, selected_at=bytes(selected) if selected else None
                    )
                    try:
                        if normalize(request, collect) == normalize(rebuilt, collect):
                            production.evidence(response, offer, state, ts, people=people)
                            matches.append(offer)
                    except ProtocolError:
                        continue
            if len(matches) == 1:
                action = (
                    "odbiory"
                    if collect
                    else "starty_farm"
                    if matches[0].workers
                    else "uzupełnienia"
                )
                results[action] += 1
            else:
                results["poza_odbiorem_zasobów_i_zleceniami_farm"] += 1
        # Przejście do następnego stanu z przyrostowych odpowiedzi HAR.
        parts = wire.messages(response)
        if not any(
            n in {"BuildingDTO", "InventoryUpdateDTO", "InventoryDTO", "WorkersPush"}
            for n, _ in parts
        ):
            continue
        for name, raw in parts:
            if name == "BuildingDTO":
                buildings[bytes(wire.Fields(raw).one(1))] = raw
            elif name in {"InventoryDTO", "InventoryUpdateDTO"}:
                # sync-resources zwraca jedynie wybrane salda.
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
        squads = {uid: dict(slots) for uid, slots in state.squad_slots.items()}
        for name, raw in parts:
            if name == "UnitSquadDTO":
                squad = wire.Fields(raw)
                link = wire.Fields(squad.one(3))
                uid = wire.Fields(wire.Fields(link.one(2)).one(1)).text(1)
                squads.setdefault(uid, {})[str(link.number(3))] = squad.number(2)
        state = Snapshot.model_validate(
            dict(
                **wire.city_state(packet, account.city, complete=True),
                resources=balances,
                squad_slots=squads,
            )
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
