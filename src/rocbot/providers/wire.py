"""Odczyt części protokołu protobuf opisanej w docs/contract.md.

Widoki bufora pozwalają uniknąć kopiowania definicji na każdym poziomie.
Nie wykonuj wyrażeń ani nie odczytuj obiektów pickle pochodzących z serwera.
"""

import hashlib
import math
import re
import struct
import time
from collections import Counter, defaultdict
from dataclasses import dataclass

from rocbot.models import Recipe, Upgrade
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
    DailyBonusDefinitionDTO,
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
    LimitType,
    MapEntry,
    PlayerDTO,
    PlayerIncidentsDTO,
    PlayerSpecificDTO,
    PoolTaskDTO,
    PoolTaskListDTO,
    ProductionComponentDTO,
    ProductionDTO,
    ProductionSourceConstant,
    ProductionType,
    QuestlineDTO,
    RequiredWorkerDTO,
    RequiredWorkersDTO,
    ResearchRequirementDTO,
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
    UpgradeComponentDTO,
    UpgradeDTO,
    WonderContributionDTO,
    WorkerBehaviourDTO,
    WorkerDTO,
    WorkerLocationDTO,
    WorkerLocationType,
    WorkersPush,
    WorkerType,
    WrappedResponse,
)
from rocbot.protocol.protobuf import Fields, decode, field, unpack
from rocbot.protocol.schema import Schema, load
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
    upgrade: Upgrade | None = None


LABEL = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.:|-]{0,127}")
# Serwer dołącza je do odpowiedzi, gdy operacja przesunęła zadanie. Nie mówią o jej wyniku.
SIDE_MESSAGES = frozenset({"PoolTaskDTO", "PlayerStatusIndicatorsDTO", "QuestlinesDTO"})
FARM = re.compile(r"Building_[A-Za-z0-9]+_Farm_(?:Rural|Domestic)_[0-9]+")
BARRACKS = re.compile(r"Building_[A-Za-z0-9]+_Barracks_[A-Za-z]+_[0-9]+")
HOME = re.compile(r"Building_[A-Za-z0-9]+_Home_[A-Za-z]+_[0-9]+")
WORKSHOP = re.compile(r"Building_[A-Za-z0-9]+_Workshop_[A-Za-z]+_[0-9]+")


def other_costs(row):
    """Koszt startu zapisany poza resource_changes_on_start. Jego kwoty nie odczytujemy."""
    return not row.items.keys().isdisjoint(
        {
            ProductionComponentDTO.CHANGES_DYNAMIC_ACTION_CHANGE_DEFINITION_ID,
            ProductionComponentDTO.COSTS,
        }
    )


def training_cost(row):
    """Wartości ujemne zasobów w katalogu dla pełnego oddziału lub jednego zlecenia."""
    if other_costs(row):
        return None
    return price(row.many(ProductionComponentDTO.RESOURCE_CHANGES_ON_START))


def price(changes):
    cost = {}
    for asset in map(Fields, changes):
        name, amount = asset.text(ResourceDTO.DEFINITION_ID), asset.number(ResourceDTO.AMOUNT)
        # Klejnotów nie wydajemy.
        if name in cost or name == "premium" or not 2**64 - 2**31 < amount < 2**64:
            return None
        cost[name] = 2**64 - amount
    return cost or None


def home_recipe(name, recipe, row):
    """Dom nalicza monety sam, bez obsady i kosztu."""
    output = Fields(row.one(ProductionComponentDTO.PRODUCED_RESOURCES))
    if (
        recipe.partition("_")[2] != name
        or not row.number(ProductionComponentDTO.AUTO)
        or output.text(ResourceDTO.DEFINITION_ID) != "coins"
        or ProductionComponentDTO.RESOURCE_CHANGES_ON_START in row.items
        or other_costs(row)
    ):
        raise ProtocolError("incomplete")
    return Recipe(
        name=recipe,
        target="coins",
        duration=Fields(row.one(ProductionComponentDTO.DURATION)).number(Duration.SECONDS),
        workers=0,
        quantity=output.number(ResourceDTO.AMOUNT),
    )


def recipe_for(name, raw):
    row = Fields(raw)
    recipe = row.text(ProductionComponentDTO.ID)
    if HOME.fullmatch(name):
        return home_recipe(name, recipe, row)
    kind, worker = unpack(row.one(ProductionComponentDTO.BEHAVIOURS))
    count = Fields(Fields(worker).one(WorkerBehaviourDTO.REQUIRED_WORKERS))
    duration = Fields(row.one(ProductionComponentDTO.DURATION)).number(Duration.SECONDS)
    if (
        not re.fullmatch(r"Production[1-9][0-9]*_" + re.escape(name), recipe)
        or kind != "WorkerBehaviourDTO"
        or not count.number(RequiredWorkersDTO.AMOUNT)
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
    unit = None
    if (
        FARM.fullmatch(name)
        and row.number(ProductionComponentDTO.TYPE) == ProductionType.WORKER
        and ProductionComponentDTO.RESOURCE_CHANGES_ON_START not in row.items
        and not other_costs(row)
    ):
        output = Fields(row.one(ProductionComponentDTO.FINISH))
        food = Fields(output.one(ActionComponentDTO.RESOURCE_CHANGES))
        if (
            food.text(ResourceDTO.DEFINITION_ID) != "food"
            or ActionComponentDTO.REWARDS in output.items
            or ActionComponentDTO.COSTS in output.items
        ):
            raise ProtocolError("incomplete")
        target, quantity, cost = "food", food.number(ResourceDTO.AMOUNT), {}
    elif (
        WORKSHOP.fullmatch(name)
        and row.number(ProductionComponentDTO.TYPE) == ProductionType.WORKER
    ):
        goods = Fields(
            Fields(row.one(ProductionComponentDTO.FINISH)).one(ActionComponentDTO.RESOURCE_CHANGES)
        )
        target, quantity = goods.text(ResourceDTO.DEFINITION_ID), goods.number(ResourceDTO.AMOUNT)
        cost = training_cost(row)
    elif (
        BARRACKS.fullmatch(name) and row.number(ProductionComponentDTO.TYPE) == ProductionType.UNIT
    ):
        try:
            cost = training_cost(row)
        except ProtocolError, UnicodeDecodeError:
            cost = None
        produced = Fields(row.one(ProductionComponentDTO.PRODUCED_UNITS))
        target, quantity = "units", produced.number(MapEntry.VALUE)
        unit = produced.text(MapEntry.KEY, b"") or None
    else:
        raise ProtocolError("incomplete")
    return Recipe(
        name=recipe,
        target=target,
        duration=duration,
        workers=count.number(RequiredWorkersDTO.AMOUNT),
        quantity=quantity,
        cost=cost,
        unit=unit,
    )


def building_recipes(name, definition, components):
    if not any(kind.fullmatch(name) for kind in (FARM, BARRACKS, HOME, WORKSHOP)):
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


def upgrade_for(components):
    """Cel, czas, załoga, koszt i wymagania ulepszenia. Nieznane wymaganie blokuje start."""
    rows = [Fields(data) for kind, data in components if kind == "UpgradeComponentDTO"]
    if len(rows) != 1 or not (target := rows[0].text(UpgradeComponentDTO.TARGET, b"")):
        return None
    plain = Upgrade(to=target)
    try:
        row = rows[0]
        start = Fields(row.one(UpgradeComponentDTO.START))
        count = Fields(row.one(UpgradeComponentDTO.WORKERS_REQUIRED))
        needs = defaultdict(list)
        for kind, data in map(unpack, start.many(ActionComponentDTO.REQUIREMENTS)):
            needs[kind].append(Fields(data).text(ResearchRequirementDTO.ID))
        if (
            needs.keys() - {"ResearchRequirementDTO", "GoodRequirementDTO"}
            or start.items.keys()
            - {ActionComponentDTO.REQUIREMENTS, ActionComponentDTO.RESOURCE_CHANGES}
            or Fields(row.one(UpgradeComponentDTO.DURATION)).items.keys() - {Duration.SECONDS}
        ):
            return plain
        return Upgrade(
            to=target,
            duration=Fields(row.one(UpgradeComponentDTO.DURATION)).number(Duration.SECONDS),
            workers=count.number(RequiredWorkersDTO.AMOUNT),
            cost=price(start.many(ActionComponentDTO.RESOURCE_CHANGES)),
            research=needs["ResearchRequirementDTO"],
            goods=needs["GoodRequirementDTO"],
        )
    except ProtocolError, ValueError:
        return plain


class Catalog(dict):
    """Definicje budynków oraz cele zadań z puli, w postaci zadanie -> cząstka -> ilość."""

    tasks = {}
    technologies = {}
    incidents = {}
    wonders = {}


def technology(raw):
    """Nazwa, wymagane badania, koszt i regiony potrzebne do odblokowania.

    Technologia z innym rodzajem wymagań jest pomijana.
    """
    row = Schema(load()).decode("TechnologyDefinitionDTO", raw)
    (part,) = (c for c in row["components"] if c["@type"] == "ResearchComponentDTO")
    start = part.get("start", {})
    needs = start.get("requirements", [])
    places = part.get("finish", {}).get("requirements", [])
    cost = {c["definition_id"]: -c["amount"] for c in start.get("resource_changes", [])}
    if (
        start.keys() - {"requirements", "resource_changes"}
        or any(need["@type"] != "ResearchRequirementDTO" for need in needs)
        or any(place["@type"] != "RegionAcquiredRequirementDTO" for place in places)
        or "premium" in cost
        or not cost.get("research_points")
        or min(cost.values()) <= 0
    ):
        return {}
    regions = [region for place in places for region in place["regions"]]
    return {row["id"]: ([need["id"] for need in needs], cost, regions)}


# Żetony za sztukę to mnożnik z katalogu razy 10. Zgadza się z nagraną sprzedażą i zakupem.
TOKENS_PER_RATE = 10


def trade_rate(raw):
    """Cena towaru w żetonach za sztukę. Towary innych kultur nie mają ceny i nie są w handlu."""
    row = Schema(load()).decode("ResourceDefinitionDTO", raw)
    for trait in row.get("traits", ()):
        if trait["@type"] == "TradingTraitDTO" and not row["id"].startswith("DYN|"):
            price = round(trait["exchangeRate"] * TOKENS_PER_RATE)
            return {row["id"]: price} if price > 0 else {}
    return {}


def trade_limit(raw):
    row = Schema(load()).decode("DynamicLimitDefinitionDTO", raw)
    kinds = {
        "LimitTradingTokens": LimitType.LIMIT_TRADING_TOKENS,
        "LimitTradingGoods": LimitType.LIMIT_TRADING_GOODS,
    }
    kind = kinds.get(row["definition_id"])
    return {} if kind is None else {int(kind): row["max"]}


def wonder_plan(raw):
    """Skrzynia na punkty badań na każdym poziomie cudu: nazwa, cena i liczba."""
    row = Schema(load()).decode("ReworkedWonderDefinitionDTO", raw)
    (part,) = (c for c in row["components"] if c["@type"] == "WonderLevelUpComponentDTO")
    return {
        row["id"]: {
            int(level["when"]): (crate["id"], crate["cost"]["amount"], crate["crate_amount"])
            for level in part["dynamicCosts"]["mapping"]["values"]
            for crate in level["then"]["crates"]
            if crate["cost"]["definition_id"] == "research_points"
        }
    }


def own_wonders(raw, plans):
    """Skrzynia z prośbą o pomoc jest zajęta, bo opłaci ją ktoś z sojuszu."""
    result = []
    for row in map(Fields, Fields(raw).many(ReworkedWondersDTO.WONDERS)):
        name, level = row.text(ReworkedWonderDTO.DEFINITION), row.number(ReworkedWonderDTO.LEVEL)
        plan = plans.get(name, {}).get(level)
        if (
            not plan
            or not row.number(ReworkedWonderDTO.IS_ACTIVE)
            or row.number(ReworkedWonderDTO.IS_UPGRADING)
            or ReworkedWonderDTO.UPGRADE in row.items
        ):
            continue
        crate, price, count = plan
        paid = sum(
            entry.text(WonderContributionDTO.CRATE_ID, b"") == crate
            for entry in map(Fields, row.many(ReworkedWonderDTO.CONTRIBUTIONS))
        )
        row = dict(name=name, level=level, crate=crate, price=price, paid=paid)
        result.append(row | {"left": max(0, count - paid)})
    return result


def incident_plan(raw):
    """Załoga, czas rozwiązania i czas dostępności incydentu bez opłat."""
    row = Schema(load()).decode("IncidentDefinitionDTO", raw)
    (part,) = (c for c in row["components"] if c["@type"] == "SolveComponentDTO")
    if part.get("start") or not part.get("required_workers"):
        return {}
    plan = (part["required_workers"], int(part["duration"]), int(row["available_duration"]))
    return {row["id"]: plan}


def task_goals(raw):
    book = Schema(load())
    return {
        entry["id"]: {part["id"]: part["amount"] for part in entry["tasks"]}
        for entry in book.decode("TaskPoolDefinitionDTO", raw).get("task_entries", [])
        if entry.get("id")
        and entry.get("tasks")
        and not entry.get("or_condition")
        and all(isinstance(part.get("amount"), int) for part in entry["tasks"])
    }


def own_goods(buildings, goods):
    """Towary epoki mają w katalogu nazwę wspólną, a gra podaje ich odpowiedniki dla gracza."""

    def own(cost):
        return cost and {goods.get(name, name): amount for name, amount in cost.items()}

    for b in buildings:
        if b.get("recipes"):
            b["recipes"] = [r.model_copy(update={"cost": own(r.cost)}) for r in b["recipes"]]
        if b.get("upgrade"):
            b["upgrade"] = b["upgrade"].model_copy(update={"cost": own(b["upgrade"].cost)})


def definitions(data):
    _, inner = messages(data)[0]
    result = Catalog()
    result.tasks, result.technologies = {}, {}
    result.incidents, result.wonders = {}, {}
    result.rates, result.limits = {}, {}
    extra = {
        "TaskPoolDefinitionDTO": (result.tasks, task_goals),
        "TechnologyDefinitionDTO": (result.technologies, technology),
        "IncidentDefinitionDTO": (result.incidents, incident_plan),
        "ReworkedWonderDefinitionDTO": (result.wonders, wonder_plan),
        "ResourceDefinitionDTO": (result.rates, trade_rate),
        "DynamicLimitDefinitionDTO": (result.limits, trade_limit),
    }
    for key, wire, value in decode(inner):
        if key != GameDesignResponse.CONTENT:
            continue
        if wire != 2:
            raise ProtocolError("definition_wire")
        kind, body = unpack(value)
        if kind in extra:
            store, read = extra[kind]
            try:
                store.update(read(body))
            except ProtocolError, ValueError, KeyError:
                # Nieznana budowa wyklucza tylko tę jedną pozycję.
                pass
        if kind != "BuildingDefinitionDTO":
            continue
        d = Fields(body)
        name = d.text(BuildingDefinitionDTO.ID)
        if name in result or len(result) >= 100000:
            raise ProtocolError("definition_count")
        effects = [Fields(t) for t in d.many(BuildingDefinitionDTO.HAPPINESS_EFFECTS) if t]
        # Próg wyliczany skryptem Lua nie ma wartości w katalogu.
        known = all(HappinessEffectDTO.LUA_HAPPINESS_DEFINITION_ID not in t.items for t in effects)
        steps = [t.number(HappinessEffectDTO.HAPPINESS) for t in effects] if known else []
        levels = {}
        for t in effects:
            if HappinessEffectDTO.EFFECT in t.items:
                boost = abs(struct.unpack("<d", t.one(HappinessEffectDTO.EFFECT, 1))[0])
                levels[boost] = t.number(HappinessEffectDTO.HAPPINESS)
        complete = known and sorted(levels) == [0.25, 0.5, 1.0]
        thresholds = tuple(levels[k] for k in sorted(levels)) if complete else ()
        components = list(map(unpack, d.many(BuildingDefinitionDTO.COMPONENTS)))
        emitters = [Fields(data) for kind, data in components if kind == "CultureComponentDTO"]
        radius = emission = None
        if (
            len(emitters) == 1
            and not {
                CultureComponentDTO.DYNAMIC_POINTS_DEFINITION_ID,
                CultureComponentDTO.DYNAMIC_RANGE_DEFINITION_ID,
                CultureComponentDTO.LUA_POINTS_DEFINITION_ID,
                CultureComponentDTO.LUA_RANGE_DEFINITION_ID,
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
            upgrade_for(components),
        )
    if not result:
        raise ProtocolError("missing_building_definitions")
    return result


def update_workers(city, raw):
    """WorkersPush ma pełną listę robotników jednego miasta i zastępuje poprzednią."""
    push = Fields(raw)
    if (
        push.number(WorkersPush.CITY_ID) == city.number(CityDTO.ID)
        and WorkersPush.WORKERS in push.items
    ):
        city.items[CityDTO.WORKERS] = push.items[WorkersPush.WORKERS]


def find_city(data, expected):
    """Jedyne CityDTO wskazanego miasta, z załogą z ostatniego WorkersPush tego miasta.

    Serwer dopisuje WorkersPush, gdy podczas odczytu rozlicza zakończone ulepszenie, cud
    lub incydent. Lista w CityDTO pokazuje wtedy załogę sprzed tej zmiany.
    """
    parts = messages(data)
    found = [
        (i, Fields(raw))
        for i, (name, raw) in enumerate(parts)
        if name == "CityDTO"
        and any(
            bytes(v) == expected.encode()
            for k in (CityDTO.NAME, CityDTO.DEFINITION_ID)
            for v in Fields(raw).many(k)
        )
    ]
    if len(found) != 1:
        raise ProtocolError("expected_one_CityDTO")
    position, city = found[0]
    for name, raw in parts[position + 1 :]:
        if name == "WorkersPush":
            update_workers(city, raw)
    return city


def productions(building):
    """Kolejka budynku bez produkcji dekoracji, która biegnie obok i nie ma obsady."""
    return [
        p
        for p in map(Fields, building.many(BuildingDTO.PRODUCTIONS))
        if p.number(ProductionDTO.SOURCE) != ProductionSourceConstant.CUSTOMIZATION
    ]


def works(building, name):
    """Budowa albo ulepszenie. Nieczytelny stan też blokuje korzystanie z budynku."""
    kinds = (BuildingDTO.UPGRADE, BuildingDTO.CONSTRUCTION)
    kind = next((k for k in kinds if k in building.items), None)
    if kind is None:
        return {}
    result = {"upgrading": True}
    try:
        # ConstructionDTO powtarza numery pól UpgradeDTO.
        row = Fields(building.one(kind))
        start = timestamp(row.one(UpgradeDTO.STARTED_AT), ceil=True)
        end = timestamp(row.one(UpgradeDTO.COMPLETE_AT), ceil=True)
        recipe, serial = row.text(UpgradeDTO.DEFINITION_ID), row.number(UpgradeDTO.ID)
        if start and end and end > start and row.number(UpgradeDTO.STARTED) == 1:
            result.update(upgrade_start=start, upgrade_end=end)
            if kind == BuildingDTO.UPGRADE and recipe == "Upgrade_" + name and serial:
                result.update(upgrade_recipe=recipe, upgrade_serial=serial)
    except ProtocolError, UnicodeDecodeError:
        pass
    return result


def city_state(data, expected, design=None, *, complete=False):
    city = find_city(data, expected)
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
        building.update(works(b, name))
        if design is not None:
            if name not in design:
                buildings.append(building)
                continue
            d = design[name]
            if d.recipe_issue or (d.level is not None and d.level != building["level"]):
                building["recipe_issue"] = True
            elif d.recipes and not (building["skin"] and BARRACKS.fullmatch(name)):
                # Dekoracja ma osobną produkcję i nie zmienia kolejki budynku.
                building["recipes"] = list(d.recipes)
            w, h = (d.height, d.width) if turn else (d.width, d.height)
            building.update(
                width=w,
                height=h,
                full_at=d.full_at,
                upgrade=d.upgrade,
                swappable=d.swappable and not building["skin"],
                thresholds=list(d.thresholds),
                radius=d.radius,
                emission=d.emission if not building["skin"] else None,
                bonus=bonus(culture, d.thresholds) if d.thresholds else None,
            )
        buildings.append(building)
    state = {
        "city": expected,
        "buildings": buildings,
        "city_serial": city.number(CityDTO.ID) or None,
    }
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
    for entry in Fields(raw).many(InventoryDTO.ENTRIES):
        row = Fields(entry)
        kind, payload = unpack(row.one(InventoryEntryDTO.DEFINITION))
        if kind != "ResourceDefinitionDTO":
            continue
        name = Fields(payload).text(ResourceDefinitionDTO.ID)
        if not LABEL.fullmatch(name):
            # Nie przyjmujemy nazw spoza formatu identyfikatorów.
            continue
        if name in balances:
            raise ProtocolError("duplicate")
        # proto3 nie zapisuje zera, więc wpis bez liczby to saldo zerowe.
        # Długu, czyli wartości ujemnej, też nie da się wydać.
        amount = row.number(InventoryEntryDTO.AMOUNT)
        balances[name] = amount if amount < 2**63 else 0
    return balances


INCIDENT = "!incident"
WONDER = "!wonder"
AWAY = "!away"
PLACES = {
    WorkerLocationType.EXPANSION: AWAY,
    WorkerLocationType.INCIDENT: INCIDENT,
    WorkerLocationType.TRADING: AWAY,
    WorkerLocationType.WONDER: WONDER,
    WorkerLocationType.TRADINGHUB: AWAY,
}


def workers(city):
    return worker_roster(city)[0]


def worker_roster(city):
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
    """Miejsce pracy każdego robotnika miasta: budynek, znacznik z PLACES albo None.

    Klient uznaje robotnika za wolnego, gdy nie ma on ani miejsca, ani terminu powrotu.
    """
    rows = list(rows)
    info = {"worker_rows": len(rows), "separate_workers": 0}
    seen, result = set(), {}
    for w in rows:
        row = Fields(w)
        worker = Fields(row.one(WorkerDTO.ID)).text(UUID.VALUE)
        if not worker or worker in seen:
            raise ProtocolError("duplicate")
        seen.add(worker)
        role, issue = row.number(WorkerDTO.TYPE), None
        if role != WorkerType.CITY and role in WorkerType:
            # Handlarze i załogi sprzymierzonych kultur nie pracują na farmach.
            info["separate_workers"] += 1
            continue
        if role != WorkerType.CITY:
            issue = "worker_role_unknown"
        elif not set(row.items) <= {
            WorkerDTO.ID,
            WorkerDTO.TYPE,
            WorkerDTO.LOCATION,
            WorkerDTO.RELEASE_AT,
        }:
            issue = "worker_row_unknown"
        elif WorkerDTO.LOCATION not in row.items:
            result[worker] = AWAY if WorkerDTO.RELEASE_AT in row.items else None
        else:
            row = Fields(row.one(WorkerDTO.LOCATION))
            place = row.number(WorkerLocationDTO.TYPE)
            result[worker] = (
                ids.get(bytes(row.one(WorkerLocationDTO.ID, default=b"")))
                if place == WorkerLocationType.BUILDING
                else PLACES.get(place)
            )
            if not result[worker]:
                issue = "worker_binding_unknown"
        if issue:
            return None, {**info, "worker_issue": issue, "worker_fields": sorted(row.items)}
    return result, info


def batch_time(duration, amount, full):
    """Prawdziwy czas szkolenia. Pole duration podaje zawsze czas pełnego oddziału.

    Klient liczy Ceiling(czas × (float)liczba / (float)pełny oddział).
    """
    if not amount or not full or amount >= full:
        return duration
    share = struct.unpack("<f", struct.pack("<f", amount / full))[0]
    return math.ceil(duration * share)


def city_details(city, buildings):
    people, result = worker_roster(city)
    assigned = None
    if people is not None:
        assigned = Counter(people.values())
        result.update(
            workers=assigned.pop(None, 0),
            incident_workers=assigned.pop(INCIDENT, 0),
            wonder_workers=assigned.pop(WONDER, 0),
            away_workers=assigned.pop(AWAY, 0),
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
        full = {r.name: r.quantity for r in b.get("recipes", ()) if r.target == "units"}
        jobs = []
        times = {}
        for p in productions(Fields(raw)):
            serial = p.one(ProductionDTO.ID, 0)
            if serial in seen:
                raise ProtocolError("duplicate")
            seen.add(serial)
            start = timestamp(p.one(ProductionDTO.STARTED_AT, default=b""), ceil=True)
            duration = p.number(ProductionDTO.DURATION) or None
            recipe = p.text(ProductionDTO.DEFINITION_ID)
            amount = p.number(ProductionDTO.AMOUNT) or None
            times[serial] = batch_time(duration, amount, full.get(recipe)) if duration else None
            end = start + times[serial] if start and duration else None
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
                    quantity=amount if BARRACKS.fullmatch(b["name"]) else None,
                    workers=assigned[uid] if assigned is not None else None,
                )
            )
        queue.extend(jobs)
        if jobs and assigned and assigned[uid]:
            expected = None
            for j in sorted(jobs, key=lambda p: p["position"]):
                if j["end"]:
                    expected = j["end"]
                elif expected and times[j["serial"]]:
                    expected += times[j["serial"]]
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


def incident_rows(rows, expected, plans):
    """Incydenty miasta ze stanem i załogą z katalogu oraz początek odliczania do następnego."""
    result, timer = [], None
    for city in map(Fields, rows):
        if city.text(CityIncidentsDTO.CITY_DEFINITION_ID, b"") != expected:
            continue
        timer = timestamp(city.one(CityIncidentsDTO.SPAWN_TIMER_STARTED_AT, default=b""))
        for row in map(Fields, city.many(CityIncidentsDTO.INCIDENTS)):
            name = row.text(IncidentDTO.DEFINITION_ID)
            workers, duration, available = plans.get(name, (0, None, None))
            spawned = timestamp(row.one(IncidentDTO.SPAWNED_AT, default=b""))
            gone = timestamp(row.one(IncidentDTO.DESPAWN_AT_OVERRIDE, default=b""))
            result.append(
                dict(
                    serial=row.number(IncidentDTO.ID),
                    name=name,
                    state=row.number(IncidentDTO.STATE),
                    spawned=spawned,
                    started=timestamp(
                        row.one(IncidentDTO.SOLVING_STARTED_AT, default=b""), ceil=True
                    ),
                    gone=gone or (spawned + available if spawned and available else None),
                    duration=duration,
                    workers=workers,
                )
            )
    return {"incident_rows": result, "spawn_timer": timer}


# Tak daleko w drzewku bot szuka przyszłych kosztów.
RESEARCH_STEPS = 4


def open_research(technologies, investments, plans, goods):
    """Badania, na które pozwala drzewko, z towarami nazwanymi jak w magazynie gracza."""
    known = {name for name, state in technologies.items() if state == 2}
    result = []
    for step in range(1, RESEARCH_STEPS + 1):
        found = [
            n for n, (needs, *_) in plans.items() if n not in known and known.issuperset(needs)
        ]
        for name in found:
            cost = {goods.get(k, k): v for k, v in plans[name][1].items()}
            paid = investments.get(name, {}).get("research_points", 0)
            regions = plans[name][2]
            result.append(dict(name=name, cost=cost, points=paid, step=step, regions=regions))
        known.update(found)
    return result


def squad_mark(row):
    # W historii wystarcza odcisk wpisu oddziału, bez identyfikatora gracza.
    return hashlib.sha256(
        field(UnitSquadDTO.UNIT_DEFINITION_ID, row.one(UnitSquadDTO.UNIT_DEFINITION_ID))
        + field(UnitSquadDTO.AMOUNT, row.one(UnitSquadDTO.AMOUNT, 0))
        + field(UnitSquadDTO.STATIONED_BUILDING, row.one(UnitSquadDTO.STATIONED_BUILDING))
        + field(UnitSquadDTO.UNIT_ID, row.one(UnitSquadDTO.UNIT_ID, 0))
    ).hexdigest()


def squads(rows, buildings):
    """Liczebność oddziałów, razem i na stanowiskach koszar.

    Klient rozpoznaje oddział po budynku i stanowisku, więc liczy się ostatni wiersz pary.
    Oddział bez żołnierzy nie ma wiersza albo ma wiersz bez liczby. Takie stanowisko jest puste.
    """
    stationed, others, known = {}, [], True
    for squad in map(Fields, rows):
        try:
            link = Fields(squad.one(UnitSquadDTO.STATIONED_BUILDING, default=b""))
            if not link.items:
                others.append(squad)
                continue
            uid = Fields(
                Fields(link.one(UnitStationedBuildingDTO.BUILDING_ID)).one(BuildingIdDTO.ID)
            ).text(UUID.VALUE)
            stationed[uid, str(link.number(UnitStationedBuildingDTO.SLOT))] = squad
        except ProtocolError, UnicodeDecodeError:
            others.append(squad)
            known = False
    totals = Counter()
    for squad in (*stationed.values(), *others):
        if amount := squad.number(UnitSquadDTO.AMOUNT):
            totals[squad.text(UnitSquadDTO.UNIT_DEFINITION_ID)] += amount
    sizes = {b["uid"]: {} for b in buildings if BARRACKS.fullmatch(b["name"])}
    types = {uid: {} for uid in sizes}
    marks = []
    for (uid, position), squad in stationed.items():
        if not (amount := squad.number(UnitSquadDTO.AMOUNT)):
            continue
        if squad.number(UnitSquadDTO.UNIT_ID):
            marks.append(squad_mark(squad))
        if uid in sizes:
            sizes[uid][position] = amount
            types[uid][position] = squad.text(UnitSquadDTO.UNIT_DEFINITION_ID)
    result = {"squad_values": dict(+totals), "squad_marks": marks}
    return result | {"squad_slots": sizes, "squad_types": types} if known else result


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


DAILY_BONUS = "daily_bonus.DailyBonus"


def daily_bonus(raw):
    """Stan codziennego bonusu. Gdy bonusów jest kilka, liczy się tylko podstawowy."""
    bonuses = [Fields(row) for row in Fields(raw).many(DailyBonusPush.BONUSES)]
    if len(bonuses) > 1:
        bonuses = [
            row
            for row in bonuses
            if Fields(row.one(DailyBonusDTO.DEFINITION, default=b"")).text(
                DailyBonusDefinitionDTO.DEFINITION_ID, b""
            )
            == DAILY_BONUS
        ]
    if not bonuses:
        return {}
    daily = bonuses[-1]
    definition = Fields(daily.one(DailyBonusDTO.DEFINITION, default=b""))
    last = timestamp(daily.one(DailyBonusDTO.LAST_COLLECT, default=b""))
    result = {"daily_index": daily.number(DailyBonusDTO.COLLECTED), "daily_time": last}
    if definition.text(DailyBonusDefinitionDTO.DEFINITION_ID, b"") == DAILY_BONUS:
        result["daily_id"] = daily.number(DailyBonusDTO.ENTITY_ID) or None
    if last and last < 253402300800 - 86400 and DailyBonusDTO.DEFINITION in daily.items:
        # Klient odblokowuje bonus o pierwszej godzinie resetu (UTC) po ostatnim odbiorze.
        reset = definition.number(DailyBonusDefinitionDTO.RESET_TIME_IN_SECONDS)
        result["daily_next"] = last + 86400 - (last - reset) % 86400
    return result


# Wydarzenia mają koniec w polu 3. Nazwa jest w polu 1: wprost albo w zagnieżdżonej definicji.
EVENTS = {
    "ChestEventDTO": False,
    "PiggyBankEventDTO": False,
    "PlayerEncountersEventDTO": False,
    "QuestlineEventDTO": False,
    "BoardGameEventDTO": True,
    "MergeEventDTO": True,
    "SeasonPassEventDTO": True,
}


def event_ends(by_name):
    result = {}
    for kind, nested in EVENTS.items():
        for raw in by_name[kind]:
            try:
                row = Fields(raw)
                if nested:
                    definition = Fields(row.one(SeasonPassEventDTO.DEFINITION))
                    label = definition.text(SeasonPassDefinitionDTO.ID)
                else:
                    label = row.text(ChestEventDTO.EVENT_DEFINITION_ID)
                end = timestamp(row.one(ChestEventDTO.END_AT, default=b""), ceil=True)
            except ProtocolError, UnicodeDecodeError:
                # Termin wydarzenia tylko przyspiesza następny odczyt.
                continue
            if end and LABEL.fullmatch(label):
                result[label] = end
    return result


def finished_tasks(raw, goals):
    """Zadania, w których każda cząstka osiągnęła cel z katalogu."""
    result = {}
    for task in map(Fields, Fields(raw).many(PoolTaskListDTO.POOL_TASKS)):
        name = task.text(PoolTaskDTO.TASK_POOL_ENTRY_ID)
        progress = {
            row.text(MapEntry.KEY): row.number(MapEntry.VALUE)
            for row in map(Fields, task.many(PoolTaskDTO.PROGRESS))
        }
        goal = goals.get(name)
        if goal and all(progress.get(part, 0) >= amount for part, amount in goal.items()):
            result[name] = goal
    return result


def startup(data, expected, design=None, *, fallback_city=None):
    """Pełna odpowiedź startowa. Nigdy nie zapisujemy surowych DTO ani danych sesji.

    Serwer może dopisać nowszy komunikat tego samego typu, więc obowiązuje kolejność odpowiedzi.
    """
    parts = messages(data)
    by_name = defaultdict(list)
    for name, payload in parts:
        by_name[name].append(payload)
    if fallback_city is None:
        result = city_state(data, expected, design, complete=True)
    else:
        result = city_state(fallback_city, expected, design)
        details = city_details(find_city(fallback_city, expected), result["buildings"])
        # W częściowym mieście brak wpisów nie potwierdza pustej kolejki.
        if not details["production"]:
            details["production"] = None
        result.update(details)
    result["dto_counts"] = {name: len(rows) for name, rows in by_name.items() if len(name) <= 128}
    if by_name["WorkersPush"]:
        result["push_rows"] = len(
            Fields(by_name["WorkersPush"][-1]).items.get(WorkersPush.WORKERS, ())
        )
    for name, payload in parts:
        if name == "InventoryDTO":
            result["resources"] = inventory(payload)
        elif name == "InventoryUpdateDTO" and "resources" in result:
            result["resources"].update(inventory(payload))
    goods = {}
    if by_name["PlayerDTO"]:
        player = Fields(by_name["PlayerDTO"][-1])
        result["player"] = player.number(PlayerDTO.ID) or None
        result["era"] = player.text(PlayerDTO.CURRENT_AGE, b"") or None
        try:
            own = Fields(player.one(PlayerDTO.PLAYER_SPECIFIC, default=b""))
            goods = {
                row.text(MapEntry.KEY): row.text(MapEntry.VALUE)
                for row in map(Fields, own.many(PlayerSpecificDTO.GOODS))
            }
            result["unlocked_goods"] = [
                goods[name]
                for raw in own.many(PlayerSpecificDTO.UNLOCKED_GOODS)
                if (name := bytes(raw).decode()) in goods
            ]
            own_goods(result["buildings"], goods)
        except ProtocolError, UnicodeDecodeError:
            pass
    if by_name["PoolTaskListDTO"] and getattr(design, "tasks", None):
        result["tasks_ready"] = finished_tasks(by_name["PoolTaskListDTO"][-1], design.tasks)
    for name, target in (
        ("ResearchStateDTO", "technologies"),
        ("CampaignStateDTO", "campaign"),
        ("QuestlinesDTO", "quests"),
    ):
        if not by_name[name]:
            continue
        # Badania, regiony i zadania mają tę samą budowę: lista w polu 1, nazwa w 2, stan w 3.
        rows = {
            row.text(TechnologyDTO.DEFINITION_ID): row
            for payload in by_name[name]
            for row in map(Fields, Fields(payload).many(ResearchStateDTO.TECHNOLOGIES))
        }
        result[target] = {key: row.number(TechnologyDTO.STATE) for key, row in rows.items()}
        if target == "quests":
            result["quest_progress"] = {
                task.text(MapEntry.KEY): task.one(MapEntry.VALUE, 0)
                for row in rows.values()
                for task in map(Fields, row.many(QuestlineDTO.PROGRESS))
                if MapEntry.VALUE in task.items
            }
        if target == "technologies":
            result["investments"] = {
                key: {
                    cost.text(ResourceDTO.DEFINITION_ID): cost.one(ResourceDTO.AMOUNT, 0)
                    for cost in map(Fields, row.many(TechnologyDTO.RESOURCES))
                    if ResourceDTO.AMOUNT in cost.items
                }
                for key, row in rows.items()
                if TechnologyDTO.RESOURCES in row.items
            }
    if result.get("technologies") and design is not None:
        plans = getattr(design, "technologies", {})
        tree = open_research(result["technologies"], result["investments"], plans, goods)
        result["research"] = [row for row in tree if row["step"] == 1]
        result["research_later"] = [row for row in tree if row["step"] > 1]
    if fallback_city is None or by_name["UnitSquadDTO"]:
        result.update(squads(by_name["UnitSquadDTO"], result["buildings"]))
    if by_name["CommandersDTO"]:
        result["commanders"] = [
            Fields(r).text(CommanderDTO.DEFINITION_ID)
            for r in Fields(by_name["CommandersDTO"][-1]).many(CommandersDTO.UNLOCKED)
        ]
    if by_name["AllianceCityDTO"]:
        result["alliance_city"] = (
            Fields(by_name["AllianceCityDTO"][-1]).text(AllianceCityDTO.DEFINITION_ID, b"") or None
        )
    if by_name["AllianceProductionDTO"]:
        result["alliance"] = [
            Fields(r).text(AllianceProductionDTO.DEFINITION_ID)
            for r in by_name["AllianceProductionDTO"]
        ]
    if by_name["DailyBonusPush"]:
        result.update(daily_bonus(by_name["DailyBonusPush"][-1]))
    try:
        rows = by_name["CityIncidentsDTO"] or [
            row
            for player in by_name["PlayerIncidentsDTO"]
            for row in Fields(player).many(PlayerIncidentsDTO.CITY_INCIDENTS)
        ]
        result["incidents"] = city_incidents(rows, expected)
        result.update(incident_rows(rows, expected, getattr(design, "incidents", {})))
    except ProtocolError, UnicodeDecodeError:
        result["incidents"] = None
    events = event_ends(by_name)
    if events:
        result["events"] = events
    result["deadlines"] = list(events.values()) + [
        b["upgrade_end"] for b in result["buildings"] if b.get("upgrade_end")
    ]
    if by_name["ReworkedWondersDTO"]:
        try:
            plans = getattr(design, "wonders", {})
            result["wonders"] = own_wonders(by_name["ReworkedWondersDTO"][-1], plans)
        except ProtocolError, UnicodeDecodeError:
            pass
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
    for hunt in map(Fields, by_name["TreasureHuntDTO"]):
        for tag in (TreasureHuntDTO.NEXT_HUNT_PHASE_AT, TreasureHuntDTO.NEXT_REST_PHASE_AT):
            if stamp := timestamp(hunt.one(tag, default=b""), ceil=True):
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
