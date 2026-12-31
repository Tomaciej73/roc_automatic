"""Odczyt części protokołu protobuf opisanej w docs/contract.md.

Widoki bufora pozwalają uniknąć kopiowania definicji na każdym poziomie.
Nie wykonuj wyrażeń ani nie odczytuj obiektów pickle pochodzących z serwera.
"""

import hashlib
import re
import struct
import time
from collections import defaultdict
from dataclasses import dataclass

from rocbot.models import Recipe
from rocbot.protocol.names import (
    UUID,
    ActionComponentDTO,
    AllianceCityDTO,
    AllianceProductionDTO,
    BuildingDefinitionDTO,
    BuildingDTO,
    BuildingIdDTO,
    ChestEventDTO,
    CityDTO,
    CityIncidentsDTO,
    CommanderDTO,
    CommandersDTO,
    CultureComponentDTO,
    DailyBonusDTO,
    DailyBonusPush,
    Duration,
    GameDesignResponse,
    GetCityRequest,
    GridAreaDTO,
    HappinessChangeDTO,
    HappinessEffectDTO,
    IncidentDTO,
    InventoryDTO,
    InventoryEntryDTO,
    MapEntry,
    PlayerDTO,
    PlayerEncountersSeasonDTO,
    PlayerIncidentsDTO,
    ProductionComponentDTO,
    ProductionDTO,
    ProductionType,
    QuestlineDTO,
    RequiredWorkerDTO,
    RequiredWorkersDTO,
    ResearchStateDTO,
    ResourceDefinitionDTO,
    ResourceDTO,
    ReworkedWonderDTO,
    ReworkedWondersDTO,
    SeasonPassDefinitionDTO,
    SeasonPassEventDTO,
    TechnologyDTO,
    Timestamp,
    TradeOfferSlotsDTO,
    TreasureHuntDTO,
    UnitSquadDTO,
    UnitStationedBuildingDTO,
    UpgradeDTO,
    WorkerBehaviourDTO,
    WorkerDTO,
    WorkerLocationDTO,
    WorkerLocationType,
    WorkersPush,
    WorkerType,
    WrappedResponse,
)
from rocbot.protocol.protobuf import Fields, decode, field, unpack
from rocbot.validation import ProtocolError


def city_request(city):
    seconds, ticks = divmod(round(time.time_ns() / 100), 10_000_000)
    return field(
        GetCityRequest.GET_AT,
        field(Timestamp.SECONDS, seconds) + field(Timestamp.NANOS, ticks * 100),
    ) + field(GetCityRequest.CITY_DEFINITION_ID, city.encode())


def messages(data):
    wrapped = Fields(data)
    if WrappedResponse.CONTENT not in wrapped.items:
        raise ProtocolError("missing_any")
    return [unpack(v) for v in wrapped.many(WrappedResponse.CONTENT)]


@dataclass(frozen=True, slots=True)
class Definition:
    width: int
    height: int
    full_at: int | None
    swappable: bool
    thresholds: tuple[int, ...] = ()
    radius: int | None = None
    emission: int | None = None
    level: int | None = None
    recipes: tuple[Recipe, ...] = ()
    recipe_issue: bool = False


FARM = re.compile(r"Building_[A-Za-z0-9]+_Farm_(?:Rural|Domestic)_[0-9]+")
BARRACKS = re.compile(r"Building_[A-Za-z0-9]+_Barracks_(?:Infantry|Cavalry|Ranged)_[0-9]+")


def training_cost(row):
    """Wartości ujemne zasobów w katalogu dla pełnego oddziału."""
    cost = {}
    for asset in map(Fields, row.many(ProductionComponentDTO.RESOURCE_CHANGES_ON_START)):
        name, amount = asset.text(ResourceDTO.DEFINITION_ID), asset.number(ResourceDTO.AMOUNT)
        if name in cost or name not in {"coins", "food"} or not 2**64 - 2**31 < amount < 2**64:
            return None
        cost[name] = 2**64 - amount
    return cost if cost.keys() == {"coins", "food"} else None


def recipe_for(name, raw):
    row = Fields(raw)
    recipe = row.text(ProductionComponentDTO.ID)
    kind, worker = unpack(row.one(ProductionComponentDTO.BEHAVIOURS))
    count = Fields(Fields(worker).one(WorkerBehaviourDTO.REQUIRED_WORKERS))
    duration = Fields(row.one(ProductionComponentDTO.DURATION)).number(Duration.SECONDS)
    if (
        not re.fullmatch(r"Production[1-9][0-9]*_" + re.escape(name), recipe)
        or kind != "WorkerBehaviourDTO"
        or count.number(RequiredWorkersDTO.AMOUNT)
        != Fields(count.one(RequiredWorkersDTO.REQUIRED_WORKERS)).number(RequiredWorkerDTO.AMOUNT)
        or duration
        != Fields(row.one(ProductionComponentDTO.MIN_COLLECTION_PERIOD)).number(Duration.SECONDS)
        or any(
            Fields(row.one(i)).number(Duration.NANOS)
            for i in (ProductionComponentDTO.DURATION, ProductionComponentDTO.MIN_COLLECTION_PERIOD)
        )
    ):
        raise ProtocolError("incomplete")
    if (
        FARM.fullmatch(name)
        and row.number(ProductionComponentDTO.TYPE) == ProductionType.WORKER
        and ProductionComponentDTO.RESOURCE_CHANGES_ON_START not in row.items
    ):
        output = Fields(row.one(ProductionComponentDTO.FINISH))
        food = Fields(output.one(ActionComponentDTO.RESOURCE_CHANGES))
        if (
            food.text(ResourceDTO.DEFINITION_ID) != "food"
            or ActionComponentDTO.REWARDS in output.items
        ):
            raise ProtocolError("incomplete")
        target, quantity, cost = "food", food.number(ResourceDTO.AMOUNT), {}
    elif (
        BARRACKS.fullmatch(name) and row.number(ProductionComponentDTO.TYPE) == ProductionType.UNIT
    ):
        try:
            cost = training_cost(row)
        except ProtocolError, UnicodeDecodeError:
            cost = None
        target, quantity = (
            "units",
            Fields(row.one(ProductionComponentDTO.PRODUCED_UNITS)).number(MapEntry.VALUE),
        )
    else:
        raise ProtocolError("incomplete")
    return Recipe(
        name=recipe,
        target=target,
        duration=duration,
        workers=count.number(RequiredWorkersDTO.AMOUNT),
        quantity=quantity,
        cost=cost,
    )


def building_recipes(name, definition, components):
    if not (FARM.fullmatch(name) or BARRACKS.fullmatch(name)):
        return None, (), False
    raw = [data for kind, data in components if kind == "ProductionComponentDTO"]
    if not raw:
        return None, (), False
    try:
        level = definition.number(BuildingDefinitionDTO.LEVEL)
        recipes = tuple(recipe_for(name, data) for data in raw)
        if not level or len(set(r.name for r in recipes)) != len(recipes):
            raise ProtocolError("incomplete")
        return level, recipes, False
    except ProtocolError, ValueError:
        # Nie wykorzystuj wzorca z sąsiedniej farmy wbrew definicji tej farmy.
        return None, (), True


def definitions(data):
    _, inner = messages(data)[0]
    result = {}
    for key, wire, value in decode(inner):
        if key != GameDesignResponse.CONTENT:
            continue
        if wire != 2:
            raise ProtocolError("definition_wire")
        kind, body = unpack(value)
        if kind != "BuildingDefinitionDTO":
            continue
        d = Fields(body)
        name = d.text(BuildingDefinitionDTO.ID)
        if name in result or len(result) >= 100000:
            raise ProtocolError("definition_count")
        steps = [
            Fields(t).number(HappinessEffectDTO.HAPPINESS)
            for t in d.many(BuildingDefinitionDTO.HAPPINESS_EFFECTS)
            if t
        ]
        levels = {}
        for step in d.many(BuildingDefinitionDTO.HAPPINESS_EFFECTS):
            t = Fields(step)
            if HappinessEffectDTO.EFFECT in t.items:
                boost = abs(struct.unpack("<d", t.one(HappinessEffectDTO.EFFECT, 1))[0])
                if boost in (0.25, 0.5, 1.0):
                    levels[boost] = t.number(HappinessEffectDTO.HAPPINESS)
        thresholds = tuple(levels[k] for k in sorted(levels)) if len(levels) == 3 else ()
        components = list(map(unpack, d.many(BuildingDefinitionDTO.COMPONENTS)))
        emitters = [Fields(data) for kind, data in components if kind == "CultureComponentDTO"]
        radius = emission = None
        if (
            len(emitters) == 1
            and not {
                CultureComponentDTO.DYNAMIC_POINTS_DEFINITION_ID,
                CultureComponentDTO.DYNAMIC_RANGE_DEFINITION_ID,
            }.intersection(emitters[0].items)
            and d.text(BuildingDefinitionDTO.TYPE, b"") != "cityHall"
        ):
            radius, emission = (
                emitters[0].number(CultureComponentDTO.RANGE),
                emitters[0].number(CultureComponentDTO.POINTS),
            )
        fixed = d.text(BuildingDefinitionDTO.TYPE, b"") in (
            "presetIrrigation",
            "cityHall",
        ) or d.text(BuildingDefinitionDTO.GROUP, b"").startswith("heritage")
        result[name] = Definition(
            d.number(BuildingDefinitionDTO.WIDTH),
            d.number(BuildingDefinitionDTO.HEIGHT),
            max(steps, default=None),
            not emitters and not fixed,
            thresholds,
            radius,
            emission,
            *building_recipes(name, d, components),
        )
    if not result:
        raise ProtocolError("missing_building_definitions")
    return result


def city_state(data, expected, design=None, *, complete=False):
    cities = [body for name, body in messages(data) if name == "CityDTO"]
    if complete:
        cities = [
            raw
            for raw in cities
            if any(
                bytes(v) == expected.encode()
                for k in (CityDTO.NAME, CityDTO.DEFINITION_ID)
                for v in Fields(raw).many(k)
            )
        ]
    if len(cities) != 1:
        raise ProtocolError("expected_one_CityDTO")
    city = Fields(cities[0])
    ids = [
        bytes(x).decode()
        for k in (CityDTO.NAME, CityDTO.DEFINITION_ID)
        for x in city.many(k)
        if bytes(x[:5]) == b"City_"
    ]
    if set(ids) != {expected}:
        raise ProtocolError("city_identity")
    buildings = []
    for raw in city.many(CityDTO.BUILDINGS):
        b = Fields(raw)
        uid = Fields(Fields(b.one(BuildingDTO.ID)).one(BuildingIdDTO.ID)).text(UUID.VALUE)
        name = b.text(BuildingDTO.DEFINITION_ID)
        turn = b.number(BuildingDTO.ROTATION)
        if turn not in (0, 1):
            raise ProtocolError("rotation")
        culture = 0
        for entry in b.many(BuildingDTO.HAPPINESS_CHANGES):
            n = Fields(entry).number(HappinessChangeDTO.CHANGE)
            culture += n - 2**64 if n >= 2**63 else n
        building = dict(
            uid=uid,
            name=name,
            x=b.number(BuildingDTO.X),
            y=b.number(BuildingDTO.Y),
            level=b.number(BuildingDTO.LEVEL) if BuildingDTO.LEVEL in b.items else None,
            slots=b.number(BuildingDTO.SLOTS) if BuildingDTO.SLOTS in b.items else None,
            skin=b.text(BuildingDTO.CUSTOMIZATION_DEFINITION_ID, b"") or None,
            turned=bool(turn),
            culture=culture,
        )
        if BuildingDTO.UPGRADE in b.items:
            building["upgrading"] = True
            try:
                upgrade = Fields(b.one(BuildingDTO.UPGRADE))
                start = timestamp(upgrade.one(UpgradeDTO.STARTED_AT), ceil=True)
                end = timestamp(upgrade.one(UpgradeDTO.COMPLETE_AT), ceil=True)
                if (
                    start
                    and end
                    and end > start
                    and upgrade.text(UpgradeDTO.DEFINITION_ID) == "Upgrade_" + name
                    and upgrade.number(UpgradeDTO.ID)
                    and upgrade.number(UpgradeDTO.STARTED) == 1
                ):
                    building.update(
                        upgrade_start=start,
                        upgrade_end=end,
                        upgrade_recipe=upgrade.text(UpgradeDTO.DEFINITION_ID),
                        upgrade_serial=upgrade.number(UpgradeDTO.ID),
                    )
            except ProtocolError, UnicodeDecodeError:
                # Stan nieznanego ulepszenia blokuje korzystanie z budynku.
                pass
        if design is not None:
            if name not in design:
                buildings.append(building)
                continue
            d = design[name]
            if d.recipe_issue or (d.level is not None and d.level != building["level"]):
                building["recipe_issue"] = True
            elif d.recipes and not building["skin"]:
                building["recipes"] = list(d.recipes)
            w, h = (d.height, d.width) if turn else (d.width, d.height)
            building.update(
                width=w,
                height=h,
                full_at=d.full_at,
                swappable=d.swappable and not building["skin"],
                thresholds=list(d.thresholds),
                radius=d.radius,
                emission=d.emission if not building["skin"] else None,
                bonus=bonus(culture, d.thresholds) if d.thresholds else None,
            )
        buildings.append(building)
    state = {"city": expected, "buildings": buildings}
    if complete:
        state.update(city_details(city, buildings))
    return state


def bonus(culture, thresholds):
    return (0, 25, 50, 100)[sum(culture >= t for t in thresholds)]


def timestamp(raw, *, ceil=False):
    data = Fields(raw)
    seconds = data.number(Timestamp.SECONDS)
    ns = data.number(Timestamp.NANOS)
    if ns >= 10**9 or seconds >= 253402300800:
        raise ProtocolError("decode_failed")
    return seconds + int(ceil and ns > 0) if seconds else None


def inventory(raw):
    # InventoryDTO i InventoryUpdateDTO mają tę samą listę wpisów.
    balances = {}
    seen = set()
    for entry in Fields(raw).many(InventoryDTO.ENTRIES):
        row = Fields(entry)
        kind, payload = unpack(row.one(InventoryEntryDTO.DEFINITION))
        if kind != "ResourceDefinitionDTO":
            continue
        name = Fields(payload).text(ResourceDefinitionDTO.ID)
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:|-]{0,127}", name):
            # Nie przyjmujemy nazw spoza formatu identyfikatorów.
            continue
        if name in seen:
            raise ProtocolError("duplicate")
        seen.add(name)
        if InventoryEntryDTO.AMOUNT in row.items:
            balances[name] = row.one(InventoryEntryDTO.AMOUNT, 0)
    return balances


INCIDENT = "!incident"
WONDER = "!wonder"


def workers(city):
    return worker_roster(city)[0]


def worker_roster(city):
    """Osobny typ 1 pojawia się przy handlu. Nie przydzielamy go do farm."""
    if CityDTO.WORKERS not in city.items:
        return None, {"worker_issue": "worker_list_missing"}
    ids = {
        bytes(Fields(Fields(b).one(BuildingDTO.ID)).one(BuildingIdDTO.ID)): Fields(
            Fields(Fields(b).one(BuildingDTO.ID)).one(BuildingIdDTO.ID)
        ).text(UUID.VALUE)
        for b in city.many(CityDTO.BUILDINGS)
    }
    return worker_rows(city.many(CityDTO.WORKERS), ids)


def worker_rows(rows, ids):
    rows = list(rows)
    info = {"worker_rows": len(rows), "separate_workers": 0}
    seen = set()
    result = {}
    for w in rows:
        row = Fields(w)
        worker = Fields(row.one(WorkerDTO.ID)).text(UUID.VALUE)
        if not worker or worker in seen:
            raise ProtocolError("duplicate")
        seen.add(worker)
        role = row.number(WorkerDTO.TYPE)
        if role == WorkerType.TRADING:
            info["separate_workers"] += 1
            continue
        if role != WorkerType.CITY:
            return None, {
                **info,
                "worker_issue": "worker_role_unknown",
                "worker_fields": sorted(row.items),
            }
        if set(row.items) <= {WorkerDTO.ID, WorkerDTO.TYPE}:
            result[worker] = None
        elif WorkerDTO.LOCATION in row.items:
            link = Fields(row.one(WorkerDTO.LOCATION))
            if (
                set(row.items) <= {WorkerDTO.ID, WorkerDTO.TYPE, WorkerDTO.LOCATION}
                and set(link.items) == {WorkerLocationDTO.TYPE, WorkerLocationDTO.NUMERIC_ID}
                and link.number(WorkerLocationDTO.TYPE) == WorkerLocationType.INCIDENT
                and link.number(WorkerLocationDTO.NUMERIC_ID)
            ):
                result[worker] = INCIDENT
                continue
            if (
                set(row.items) <= {WorkerDTO.ID, WorkerDTO.TYPE, WorkerDTO.LOCATION}
                and set(link.items) == {WorkerLocationDTO.TYPE, WorkerLocationDTO.ID}
                and link.number(WorkerLocationDTO.TYPE) == WorkerLocationType.WONDER
                and bytes(link.one(WorkerLocationDTO.ID)) not in ids
                and Fields(link.one(WorkerLocationDTO.ID)).text(UUID.VALUE)
            ):
                result[worker] = WONDER
                continue
            if (
                WorkerLocationDTO.ID not in link.items
                or bytes(link.one(WorkerLocationDTO.ID)) not in ids
                or link.number(WorkerLocationDTO.TYPE) == WorkerLocationType.WONDER
            ):
                return None, {
                    **info,
                    "worker_issue": "worker_binding_unknown",
                    "worker_fields": sorted(link.items),
                }
            result[worker] = ids[bytes(link.one(WorkerLocationDTO.ID))]
        else:
            return None, {
                **info,
                "worker_issue": "worker_row_unknown",
                "worker_fields": sorted(row.items),
            }
    return result, info


def city_details(city, buildings):
    from collections import Counter

    people, result = worker_roster(city)
    assigned = None
    if people is not None:
        assigned = Counter(uid for uid in people.values() if uid and uid not in (INCIDENT, WONDER))
        result.update(
            workers=sum(uid is None for uid in people.values()),
            incident_workers=sum(uid == INCIDENT for uid in people.values()),
            wonder_workers=sum(uid == WONDER for uid in people.values()),
            total_workers=len(people),
            assignments=dict(assigned),
        )
    if CityDTO.GRID in city.items:
        result["expansions"] = [
            dict(
                x=e.number(GridAreaDTO.X),
                y=e.number(GridAreaDTO.Y),
                width=e.one(GridAreaDTO.WIDTH, 0, 4),
                height=e.one(GridAreaDTO.HEIGHT, 0, 4),
            )
            for e in map(Fields, city.many(CityDTO.GRID))
            if GridAreaDTO.CONSTRUCTION not in e.items
        ]
    queue = []
    releases = {}
    seen = set()
    for b, raw in zip(buildings, city.many(CityDTO.BUILDINGS), strict=True):
        uid = b["uid"]
        jobs = []
        for p in map(Fields, Fields(raw).many(BuildingDTO.PRODUCTIONS)):
            serial = p.one(ProductionDTO.ID, 0)
            if serial in seen:
                raise ProtocolError("duplicate")
            seen.add(serial)
            start = timestamp(p.one(ProductionDTO.STARTED_AT, default=b""), ceil=True)
            duration = p.number(ProductionDTO.DURATION) or None
            end = start + duration if start and duration else None
            recipe = p.text(ProductionDTO.DEFINITION_ID)
            if p.number(ProductionDTO.IS_COMPLETE) not in (0, 1):
                raise ProtocolError("decode_failed")
            jobs.append(
                dict(
                    uid=uid,
                    recipe=recipe,
                    name=recipe,
                    serial=serial,
                    start=start,
                    end=end,
                    duration=duration,
                    position=p.number(ProductionDTO.SLOT),
                    ready=bool(p.number(ProductionDTO.IS_COMPLETE)),
                    quantity=(p.number(ProductionDTO.AMOUNT) or None)
                    if BARRACKS.fullmatch(b["name"])
                    else None,
                    workers=assigned[uid] if assigned is not None else None,
                )
            )
        queue.extend(jobs)
        if jobs and assigned and assigned[uid]:
            expected = None
            for j in sorted(jobs, key=lambda p: p["position"]):
                if j["end"]:
                    expected = j["end"]
                elif expected and j["duration"]:
                    expected += j["duration"]
                else:
                    expected = None
                    break
            if expected:
                releases[uid] = expected
    result.update(
        production=queue,
        worker_releases=releases if people is not None else None,
        worker_available_at=min(releases.values(), default=None),
    )
    return result


def city_incidents(rows, expected):
    """Rozpoznane typy incydentów miasta. Bez identyfikatorów gracza i sojuszu."""
    cities = [Fields(row) for row in rows]
    matches = [
        city for city in cities if city.text(CityIncidentsDTO.CITY_DEFINITION_ID, b"") == expected
    ]
    if len(matches) != 1:
        return None
    result = []
    for raw in matches[0].many(CityIncidentsDTO.INCIDENTS):
        incident = Fields(raw)
        kind = incident.text(IncidentDTO.DEFINITION_ID, b"")
        if incident.text(IncidentDTO.CITY_DEFINITION_ID, b"") != expected or not re.fullmatch(
            r"Incident_[a-zA-Z0-9_]{1,119}", kind
        ):
            return None
        result.append(kind)
    return result


def squad_mark(row):
    # W historii wystarcza odcisk wpisu oddziału, bez identyfikatora gracza.
    return hashlib.sha256(
        field(UnitSquadDTO.UNIT_DEFINITION_ID, row.one(UnitSquadDTO.UNIT_DEFINITION_ID))
        + field(UnitSquadDTO.AMOUNT, row.one(UnitSquadDTO.AMOUNT, 0))
        + field(UnitSquadDTO.STATIONED_BUILDING, row.one(UnitSquadDTO.STATIONED_BUILDING))
        + field(UnitSquadDTO.UNIT_ID, row.one(UnitSquadDTO.UNIT_ID, 0))
    ).hexdigest()


STONEHENGE = "Wonder_Capital_Stonehenge"


def wonder_production(raw):
    row = Fields(raw)
    if (
        row.text(ReworkedWonderDTO.DEFINITION) != STONEHENGE
        or row.text(ReworkedWonderDTO.SOURCE, b"") != "source_capital"
        or ReworkedWonderDTO.UPGRADE in row.items
        or ReworkedWonderDTO.PRODUCTIONS not in row.items
    ):
        return None
    job = Fields(row.one(ReworkedWonderDTO.PRODUCTIONS))
    start = timestamp(job.one(ProductionDTO.STARTED_AT), ceil=True)
    duration = job.number(ProductionDTO.DURATION)
    if (
        not start
        or not duration
        or not job.number(ProductionDTO.ID)
        or job.number(ProductionDTO.IS_COMPLETE) not in (0, 1)
        or job.text(ProductionDTO.DEFINITION_ID) != "Production1_" + STONEHENGE
        or start + duration >= 253402300800
    ):
        return None
    return dict(
        uid=STONEHENGE,
        name=STONEHENGE,
        recipe=job.text(ProductionDTO.DEFINITION_ID),
        serial=job.number(ProductionDTO.ID),
        ready=bool(job.number(ProductionDTO.IS_COMPLETE)),
        start=start,
        duration=duration,
        end=start + duration,
        workers=0,
    )


def startup(data, expected, design=None, *, fallback_city=None):
    """Pełna odpowiedź startowa. Nigdy nie zapisujemy surowych DTO ani danych sesji."""
    by_name = defaultdict(list)
    for name, payload in messages(data):
        by_name[name].append(payload)
    if fallback_city is None:
        result = city_state(data, expected, design, complete=True)
    else:
        result = city_state(fallback_city, expected, design)
        raw = next(raw for name, raw in messages(fallback_city) if name == "CityDTO")
        details = city_details(Fields(raw), result["buildings"])
        # W częściowym mieście brak wpisów nie potwierdza pustej kolejki.
        if not details["production"]:
            details["production"] = None
        result.update(details)
    result["dto_counts"] = {name: len(rows) for name, rows in by_name.items() if len(name) <= 128}
    for key in (
        "InventoryDTO",
        "PlayerDTO",
        "ResearchStateDTO",
        "CampaignStateDTO",
        "QuestlinesDTO",
        "CommandersDTO",
        "DailyBonusPush",
        "AllianceCityDTO",
    ):
        if len(by_name.get(key, ())) > 1:
            raise ProtocolError("duplicate")
    if len(by_name["WorkersPush"]) == 1:
        result["push_rows"] = len(
            Fields(by_name["WorkersPush"][0]).items.get(WorkersPush.WORKERS, ())
        )
    if by_name["InventoryDTO"]:
        result["resources"] = inventory(by_name["InventoryDTO"][0])
        for raw in by_name["InventoryUpdateDTO"]:
            result["resources"].update(inventory(raw))
    if by_name["PlayerDTO"]:
        result["era"] = Fields(by_name["PlayerDTO"][0]).text(PlayerDTO.CURRENT_AGE, b"") or None
    for name, target in (
        ("ResearchStateDTO", "technologies"),
        ("CampaignStateDTO", "campaign"),
        ("QuestlinesDTO", "quests"),
    ):
        if not by_name[name]:
            continue
        # Badania, regiony i zadania mają tę samą budowę: lista w polu 1, nazwa w 2, stan w 3.
        rows = [Fields(r) for r in Fields(by_name[name][0]).many(ResearchStateDTO.TECHNOLOGIES)]
        result[target] = {
            r.text(TechnologyDTO.DEFINITION_ID): r.one(TechnologyDTO.STATE, 0)
            for r in rows
            if TechnologyDTO.STATE in r.items
        }
        if target == "quests":
            result["quest_progress"] = {
                task.text(MapEntry.KEY): task.one(MapEntry.VALUE, 0)
                for row in rows
                for task in map(Fields, row.many(QuestlineDTO.PROGRESS))
                if MapEntry.VALUE in task.items
            }
        if target == "technologies":
            result["investments"] = {
                r.text(TechnologyDTO.DEFINITION_ID): {
                    cost.text(ResourceDTO.DEFINITION_ID): cost.one(ResourceDTO.AMOUNT, 0)
                    for cost in map(Fields, r.many(TechnologyDTO.RESOURCES))
                    if ResourceDTO.AMOUNT in cost.items
                }
                for r in rows
                if TechnologyDTO.RESOURCES in r.items
            }
    if by_name["UnitSquadDTO"]:
        totals = defaultdict(int)
        marks = []
        positions = defaultdict(dict)
        squad_types = defaultdict(dict)
        unknown = False
        barracks = {b["uid"] for b in result["buildings"] if BARRACKS.fullmatch(b["name"])}
        for squad in map(Fields, by_name["UnitSquadDTO"]):
            if UnitSquadDTO.AMOUNT not in squad.items:
                unknown = True
                continue
            totals[squad.text(UnitSquadDTO.UNIT_DEFINITION_ID)] += squad.number(UnitSquadDTO.AMOUNT)
            if (
                squad.number(UnitSquadDTO.UNIT_ID)
                and UnitSquadDTO.STATIONED_BUILDING in squad.items
            ):
                marks.append(squad_mark(squad))
                try:
                    link = Fields(squad.one(UnitSquadDTO.STATIONED_BUILDING))
                    uid = Fields(
                        Fields(link.one(UnitStationedBuildingDTO.BUILDING_ID)).one(BuildingIdDTO.ID)
                    ).text(UUID.VALUE)
                    pos = str(link.number(UnitStationedBuildingDTO.SLOT))
                    if uid in barracks:
                        if pos in positions[uid]:
                            unknown = True
                        positions[uid][pos] = squad.number(UnitSquadDTO.AMOUNT)
                        squad_types[uid][pos] = squad.text(UnitSquadDTO.UNIT_DEFINITION_ID)
                except ProtocolError, UnicodeDecodeError:
                    unknown = True
            else:
                unknown = True
        if not unknown:
            result["squad_slots"] = {k: positions[k] for k in barracks}
            result["squad_types"] = {k: squad_types[k] for k in barracks}
        if len(marks) != len(set(marks)):
            raise ProtocolError("duplicate")
        result["squad_values"] = dict(totals)
        result["squad_marks"] = marks
    if by_name["CommandersDTO"]:
        result["commanders"] = [
            Fields(r).text(CommanderDTO.DEFINITION_ID)
            for r in Fields(by_name["CommandersDTO"][0]).many(CommandersDTO.UNLOCKED)
        ]
    if by_name["AllianceCityDTO"]:
        result["alliance_city"] = (
            Fields(by_name["AllianceCityDTO"][0]).text(AllianceCityDTO.DEFINITION_ID, b"") or None
        )
    if by_name["AllianceProductionDTO"]:
        result["alliance"] = [
            Fields(r).text(AllianceProductionDTO.DEFINITION_ID)
            for r in by_name["AllianceProductionDTO"]
        ]
    if by_name["DailyBonusPush"]:
        daily = Fields(Fields(by_name["DailyBonusPush"][0]).one(DailyBonusPush.BONUSES))
        result.update(
            daily_index=daily.number(DailyBonusDTO.COLLECTED)
            if DailyBonusDTO.COLLECTED in daily.items
            else None,
            daily_time=timestamp(daily.one(DailyBonusDTO.LAST_COLLECT, default=b"")),
        )
        if result["daily_time"] and result["daily_time"] < 253402300800 - 86400:
            result["daily_next"] = result["daily_time"] + 86400
    try:
        rows = by_name["CityIncidentsDTO"] or [
            row
            for player in by_name["PlayerIncidentsDTO"]
            for row in Fields(player).many(PlayerIncidentsDTO.CITY_INCIDENTS)
        ]
        result["incidents"] = city_incidents(rows, expected)
    except ProtocolError, UnicodeDecodeError:
        result["incidents"] = None
    events = {}
    for kind in ("ChestEventDTO", "SeasonPassEventDTO"):
        for r in map(Fields, by_name[kind]):
            label = (
                r.text(ChestEventDTO.EVENT_DEFINITION_ID)
                if kind == "ChestEventDTO"
                else Fields(r.one(SeasonPassEventDTO.DEFINITION)).text(SeasonPassDefinitionDTO.ID)
            )
            # W SeasonPassEventDTO koniec ma ten sam numer pola.
            if end := timestamp(r.one(ChestEventDTO.END_AT, default=b""), ceil=True):
                events[label] = end
    if events:
        result["events"] = events
    result["deadlines"] = list(events.values()) + [
        b["upgrade_end"] for b in result["buildings"] if b.get("upgrade_end")
    ]
    if expected == "City_Capital" and len(by_name["ReworkedWondersDTO"]) == 1:
        try:
            wonders = [
                job
                for raw in Fields(by_name["ReworkedWondersDTO"][0]).many(ReworkedWondersDTO.WONDERS)
                if (job := wonder_production(raw))
            ]
            if len(wonders) == 1:
                result["wonder"] = wonders[0]
                if not wonders[0]["ready"]:
                    result["deadlines"].append(wonders[0]["end"])
        except ProtocolError, UnicodeDecodeError:
            pass
    for name, fields in (
        (
            "PlayerEncountersSeasonDTO",
            (PlayerEncountersSeasonDTO.START_AT, PlayerEncountersSeasonDTO.END_AT),
        ),
        (
            "TreasureHuntDTO",
            (TreasureHuntDTO.NEXT_HUNT_PHASE_AT, TreasureHuntDTO.NEXT_REST_PHASE_AT),
        ),
    ):
        for r in map(Fields, by_name[name]):
            for tag in fields:
                if stamp := timestamp(r.one(tag, default=b""), ceil=True):
                    result["deadlines"].append(stamp)
    return result


def trade_slots(data):
    slots = [Fields(raw) for name, raw in messages(data) if name == "TradeOfferSlotsDTO"]
    if len(slots) != 1:
        raise ProtocolError("incomplete")
    total = slots[0].one(TradeOfferSlotsDTO.AVAILABLE_SLOTS, 0)
    if total != len(list(slots[0].many(TradeOfferSlotsDTO.SLOTS))):
        raise ProtocolError("incomplete")
    return total
