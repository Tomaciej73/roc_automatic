"""Raport zgodności lokalnego HAR. Brak klienta HTTP i zapisu stanu usługi."""

import argparse
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from rocbot.har_events import TRACKED, Observations
from rocbot.models import Snapshot
from rocbot.protocol.har import read_content
from rocbot.protocol.names import (
    UUID,
    Any,
    BuildingDTO,
    BuildingIdDTO,
    CityDTO,
    ProductionCollectRequest,
    ProductionDTO,
    ProductionQueueMultipleRequest,
    ProductionQueueRequest,
    SoftErrorType,
    UnitSquadDTO,
    UnitStationedBuildingDTO,
    WrappedResponse,
)
from rocbot.providers import production, wire
from rocbot.validation import ProtocolError


def normalize(raw, collect):
    """Porównanie pól z pominięciem kolejności zbioru lokacji lub pracowników."""
    row = wire.Fields(raw)
    if collect and set(row.items) == {
        ProductionCollectRequest.LOCATIONS,
        ProductionCollectRequest.COLLECTED_AT,
        ProductionCollectRequest.TYPE,
        ProductionCollectRequest.RESOURCE_DEFINITION_IDS,
    }:
        return (
            sorted(bytes(v) for v in row.many(ProductionCollectRequest.LOCATIONS)),
            row.one(ProductionCollectRequest.COLLECTED_AT),
            row.one(ProductionCollectRequest.TYPE, 0),
            row.one(ProductionCollectRequest.RESOURCE_DEFINITION_IDS),
        )
    if not collect and set(row.items) == {
        ProductionQueueMultipleRequest.STARTED_AT,
        ProductionQueueMultipleRequest.QUEUED_PRODUCTIONS,
    }:
        slot = wire.Fields(row.one(ProductionQueueMultipleRequest.QUEUED_PRODUCTIONS))
        if set(slot.items) == {
            ProductionQueueRequest.LOCATION,
            ProductionQueueRequest.DEFINITION_ID,
            ProductionQueueRequest.STARTED_AT,
            ProductionQueueRequest.RESERVED_WORKER_IDS,
            ProductionQueueRequest.INVESTED_PREMIUM,
        }:
            return (
                row.one(ProductionQueueMultipleRequest.STARTED_AT),
                slot.one(ProductionQueueRequest.LOCATION),
                slot.one(ProductionQueueRequest.DEFINITION_ID),
                slot.one(ProductionQueueRequest.STARTED_AT),
                sorted(bytes(v) for v in slot.many(ProductionQueueRequest.RESERVED_WORKER_IDS)),
                slot.one(ProductionQueueRequest.INVESTED_PREMIUM),
            )
    raise ProtocolError("incomplete")


def describe_queue(request, response, results):
    """Raportuj obserwowane czasy także dla receptur, których bot nie wysyła."""
    for raw in wire.Fields(request).many(ProductionQueueMultipleRequest.QUEUED_PRODUCTIONS):
        recipe = wire.Fields(raw).text(ProductionQueueRequest.DEFINITION_ID, b"")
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
            entry.number(ProductionDTO.DURATION)
            for name, row in wire.messages(response)
            if name == "BuildingDTO"
            for entry in wire.productions(wire.Fields(row))
            if entry.text(ProductionDTO.DEFINITION_ID, b"") == recipe
            and entry.number(ProductionDTO.DURATION)
        }
        if len(durations) == 1:
            duration = durations.pop()
            period = f"{duration // 60}_min" if duration % 60 == 0 else f"{duration}_s"
            results[f"farma_{kind}_{period}"] += 1


def refusal(entry):
    """Status lub nazwa kodu odmowy. Tekstów z serwera nie pokazujemy."""
    status = entry["response"]["status"]
    if status not in (200, 202):
        return f"HTTP {status}"
    try:
        code = wire.Fields(read_content(entry)).number(WrappedResponse.ERROR_TYPE)
    except ProtocolError, KeyError, ValueError, AttributeError, TypeError:
        return "HTTP 202, treść nieczytelna" if status == 202 else None
    if status == 200 and not code:
        return None
    return SoftErrorType(code).name if code in SoftErrorType else f"kod {code}"


def check(path):
    with path.open(encoding="utf-8-sig") as src:
        entries = json.load(src)["log"]["entries"]
    account = SimpleNamespace(
        city="City_Capital",
        coin_interval=600,
        empty_farms=True,
        empty_barracks=False,
        workshops=False,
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
            or not url.path.startswith("/game/")
        ):
            continue
        endpoint = url.path[6:]
        if declined := refusal(entry):
            results[f"odmowa {endpoint}: {declined}"] += 1
            continue
        if endpoint in {
            "daily-bonus/collect",
            "incident/spawn",
            "incident/seen",
            "incident/solve",
            "incident/sync",
            "incident/collect",
        }:
            results[endpoint] += 1
        if entry["response"]["content"].get("text") is None:
            # Przeglądarka usuwa treść wcześniejszych odpowiedzi po odświeżeniu strony.
            results["odpowiedzi_bez_treści"] += 1
            continue
        if endpoint == "startup":
            observations = Observations(results)
            data = read_content(entry)
            state, people = production.prepare(data, None, account, 0)
            city = wire.find_city(data, account.city)
            buildings = {
                bytes(wire.Fields(b).one(BuildingDTO.ID)): b for b in city.many(CityDTO.BUILDINGS)
            }
            balances = state.resources.copy()
            results["synchronizacje"] += 1
            # Stan miasta pochodzi z ostatniego odczytu. Kolejne nie mogą się sumować.
            latest = dict(
                budynki=len(state.buildings),
                produkcje=len(state.production),
                zasoby=len(balances),
                pracownicy=state.total_workers or 0,
                wolni=state.workers or 0,
                przy_cudzie=state.wonder_workers,
                technologie=len(state.technologies or {}),
            )
            for name, count in latest.items():
                results[name] = count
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
            ts = bytes(
                wire.Fields(request).one(
                    ProductionCollectRequest.COLLECTED_AT
                    if collect
                    else ProductionQueueMultipleRequest.STARTED_AT
                )
            )
            if not collect:
                describe_queue(request, response, results)
            elif wire.Fields(request).text(
                ProductionCollectRequest.RESOURCE_DEFINITION_IDS, b""
            ) in {
                "food",
                "coins",
                "iron_pendant",
                "bronze_bracelet",
            }:
                results[
                    "odbiór_"
                    + wire.Fields(request).text(ProductionCollectRequest.RESOURCE_DEFINITION_IDS)
                ] += 1
            matches = []
            if (
                collect
                and ProductionCollectRequest.RESOURCE_DEFINITION_IDS in wire.Fields(request).items
            ) or (
                not collect
                and len(
                    list(
                        wire.Fields(request).many(ProductionQueueMultipleRequest.QUEUED_PRODUCTIONS)
                    )
                )
                == 1
            ):
                for offer in production.offers(
                    state, account, wire.timestamp(ts, ceil=not collect)
                ):
                    if endpoint != production.PATHS[offer.operation]:
                        continue
                    selected = (
                        wire.Fields(
                            wire.Fields(request).one(
                                ProductionQueueMultipleRequest.QUEUED_PRODUCTIONS
                            )
                        ).one(ProductionQueueRequest.STARTED_AT)
                        if offer.workers
                        else None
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
                buildings[bytes(wire.Fields(raw).one(BuildingDTO.ID))] = raw
            elif name in {"InventoryDTO", "InventoryUpdateDTO"}:
                # sync-resources zwraca jedynie wybrane salda.
                balances.update(wire.inventory(raw))
            elif name == "WorkersPush":
                wire.update_workers(city, raw)
        city.items[CityDTO.BUILDINGS] = [(2, b) for b in buildings.values()]
        people = wire.workers(city)
        updated = b"".join(
            wire.field(k, bytes(v) if w == 2 else v)
            for k, items in city.items.items()
            for w, v in items
            if k in (CityDTO.NAME, CityDTO.BUILDINGS, CityDTO.WORKERS)
        )
        packet = wire.field(
            WrappedResponse.CONTENT,
            wire.field(Any.TYPE_URL, b"CityDTO") + wire.field(Any.VALUE, updated),
        )
        squads = {uid: dict(slots) for uid, slots in state.squad_slots.items()}
        for name, raw in parts:
            if name == "UnitSquadDTO":
                squad = wire.Fields(raw)
                link = wire.Fields(squad.one(UnitSquadDTO.STATIONED_BUILDING))
                uid = wire.Fields(
                    wire.Fields(link.one(UnitStationedBuildingDTO.BUILDING_ID)).one(
                        BuildingIdDTO.ID
                    )
                ).text(UUID.VALUE)
                squads.setdefault(uid, {})[str(link.number(UnitStationedBuildingDTO.SLOT))] = (
                    squad.number(UnitSquadDTO.AMOUNT)
                )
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
