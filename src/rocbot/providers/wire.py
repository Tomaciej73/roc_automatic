"""Odczyt części protokołu protobuf opisanej w docs/contract.md.

Widoki bufora pozwalają uniknąć kopiowania definicji na każdym poziomie.
Nie wykonuj wyrażeń ani nie odczytuj obiektów pickle pochodzących z serwera.
"""

import hashlib
import re
import struct
import time
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

from rocbot.models import Recipe
from rocbot.validation import ProtocolError


def _varint(data, offset):
    number = 0
    for shift in range(0, 64, 7):
        if offset >= len(data):
            raise ProtocolError("truncated_varint")
        byte = data[offset]
        offset += 1
        if shift == 63 and byte > 1:
            break
        number |= (byte & 127) << shift
        if byte < 128:
            return number, offset
    raise ProtocolError("invalid_varint")


def decode(data) -> Iterator[tuple[int, int, int | memoryview]]:
    buf = memoryview(data)
    pos = 0
    while pos < len(buf):
        tag, pos = _varint(buf, pos)
        key, wire = divmod(tag, 8)
        if not 0 < key < 2**29 or wire not in (0, 1, 2, 5):
            raise ProtocolError("invalid_wire")
        if wire == 0:
            value, pos = _varint(buf, pos)
        else:
            if wire == 2:
                length, pos = _varint(buf, pos)
            else:
                length = 8 if wire == 1 else 4
            if length > len(buf) - pos:
                raise ProtocolError("truncated_field")
            value = buf[pos : pos + length]
            pos += length
        yield key, wire, value


def encode(n):
    if not 0 <= n < 2**64:
        raise ValueError
    result = bytearray()
    while n > 127:
        result.append(128 | (n & 127))
        n >>= 7
    result.append(n)
    return bytes(result)


def field(key, value):
    if isinstance(value, int):
        return encode(key << 3) + encode(value) if value else b""
    return encode((key << 3) | 2) + encode(len(value)) + value


def city_request(city):
    seconds, ticks = divmod(round(time.time_ns() / 100), 10_000_000)
    return field(2, field(1, seconds) + field(2, ticks * 100)) + field(3, city.encode())


class Fields:
    def __init__(self, data):
        self.items = defaultdict(list)
        for count, (key, wire, value) in enumerate(decode(data)):
            if count >= 50000:
                raise ProtocolError("too_many_fields")
            self.items[key].append((wire, value))

    def many(self, key, wire=2):
        for kind, value in self.items.get(key, ()):
            if kind != wire:
                raise ProtocolError(f"wire_field_{key}")
            yield value

    def one(self, key, wire=2, default=None):
        values = list(self.many(key, wire))
        if not values and default is not None:
            return default
        if len(values) != 1:
            raise ProtocolError(f"cardinality_field_{key}")
        return values[0]

    def number(self, key):
        return self.one(key, 0, 0)

    def text(self, key, default=None):
        return bytes(self.one(key, default=default)).decode("utf-8")


def unpack(raw):
    fields = Fields(raw)
    name = fields.text(1).rsplit("/", 1)[-1]
    if not re.fullmatch(r"[\w.]{1,200}", name, re.ASCII):
        raise ProtocolError("invalid_type")
    return name, fields.one(2, default=b"")


def messages(data):
    wrapped = Fields(data)
    if 1 not in wrapped.items:
        raise ProtocolError("missing_any")
    return [unpack(v) for v in wrapped.many(1)]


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
    for asset in map(Fields, row.many(8)):
        name, amount = asset.text(1), asset.number(2)
        if name in cost or name not in {"coins", "food"} or not 2**64 - 2**31 < amount < 2**64:
            return None
        cost[name] = 2**64 - amount
    return cost if cost.keys() == {"coins", "food"} else None


def recipe_for(name, raw):
    row = Fields(raw)
    recipe = row.text(1)
    kind, worker = unpack(row.one(14))
    count = Fields(Fields(worker).one(3))
    duration = Fields(row.one(5)).number(1)
    if (
        not re.fullmatch(r"Production[1-9][0-9]*_" + re.escape(name), recipe)
        or kind != "WorkerBehaviourDTO"
        or count.number(1) != Fields(count.one(4)).number(1)
        or duration != Fields(row.one(6)).number(1)
        or any(Fields(row.one(i)).number(2) for i in (5, 6))
    ):
        raise ProtocolError("incomplete")
    if FARM.fullmatch(name) and row.number(2) == 1 and 8 not in row.items:
        output = Fields(row.one(15))
        food = Fields(output.one(2))
        if food.text(1) != "food" or 3 in output.items:
            raise ProtocolError("incomplete")
        target, quantity, cost = "food", food.number(2), {}
    elif BARRACKS.fullmatch(name) and row.number(2) == 3:
        try:
            cost = training_cost(row)
        except ProtocolError, UnicodeDecodeError:
            cost = None
        target, quantity = "units", Fields(row.one(10)).number(2)
    else:
        raise ProtocolError("incomplete")
    return Recipe(
        name=recipe,
        target=target,
        duration=duration,
        workers=count.number(1),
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
        level = definition.number(12)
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
        if key != 2:
            continue
        if wire != 2:
            raise ProtocolError("definition_wire")
        kind, body = unpack(value)
        if kind != "BuildingDefinitionDTO":
            continue
        d = Fields(body)
        name = d.text(1)
        if name in result or len(result) >= 100000:
            raise ProtocolError("definition_count")
        steps = [Fields(t).number(1) for t in d.many(11) if t]
        levels = {}
        for step in d.many(11):
            t = Fields(step)
            if 2 in t.items:
                boost = abs(struct.unpack("<d", t.one(2, 1))[0])
                if boost in (0.25, 0.5, 1.0):
                    levels[boost] = t.number(1)
        thresholds = tuple(levels[k] for k in sorted(levels)) if len(levels) == 3 else ()
        components = list(map(unpack, d.many(5)))
        emitters = [Fields(data) for kind, data in components if kind == "CultureComponentDTO"]
        radius = emission = None
        if (
            len(emitters) == 1
            and not {4, 5}.intersection(emitters[0].items)
            and d.text(2, b"") != "cityHall"
        ):
            radius, emission = emitters[0].number(2), emitters[0].number(3)
        fixed = d.text(2, b"") in ("presetIrrigation", "cityHall") or d.text(10, b"").startswith(
            "heritage"
        )
        result[name] = Definition(
            d.number(3),
            d.number(4),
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
            if any(bytes(v) == expected.encode() for k in (3, 2) for v in Fields(raw).many(k))
        ]
    if len(cities) != 1:
        raise ProtocolError("expected_one_CityDTO")
    city = Fields(cities[0])
    ids = [bytes(x).decode() for k in (3, 2) for x in city.many(k) if bytes(x[:5]) == b"City_"]
    if set(ids) != {expected}:
        raise ProtocolError("city_identity")
    buildings = []
    for raw in city.many(4):
        b = Fields(raw)
        uid = Fields(Fields(b.one(1)).one(1)).text(1)
        name = b.text(2)
        turn = b.number(9)
        if turn not in (0, 1):
            raise ProtocolError("rotation")
        culture = 0
        for entry in b.many(21):
            n = Fields(entry).number(2)
            culture += n - 2**64 if n >= 2**63 else n
        building = dict(
            uid=uid,
            name=name,
            x=b.number(4),
            y=b.number(5),
            level=b.number(18) if 18 in b.items else None,
            slots=b.number(11) if 11 in b.items else None,
            skin=b.text(15, b"") or None,
            turned=bool(turn),
            culture=culture,
        )
        if 10 in b.items:
            building["upgrading"] = True
            try:
                upgrade = Fields(b.one(10))
                start = timestamp(upgrade.one(4), ceil=True)
                end = timestamp(upgrade.one(6), ceil=True)
                if (
                    start
                    and end
                    and end > start
                    and upgrade.text(2) == "Upgrade_" + name
                    and upgrade.number(1)
                    and upgrade.number(3) == 1
                ):
                    building.update(
                        upgrade_start=start,
                        upgrade_end=end,
                        upgrade_recipe=upgrade.text(2),
                        upgrade_serial=upgrade.number(1),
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
    seconds = data.number(1)
    ns = data.number(2)
    if ns >= 10**9 or seconds >= 253402300800:
        raise ProtocolError("decode_failed")
    return seconds + int(ceil and ns > 0) if seconds else None


def inventory(raw):
    balances = {}
    seen = set()
    for entry in Fields(raw).many(1):
        row = Fields(entry)
        kind, payload = unpack(row.one(1))
        if kind != "ResourceDefinitionDTO":
            continue
        name = Fields(payload).text(1)
        if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:|-]{0,127}", name):
            # Nie przyjmujemy nazw spoza formatu identyfikatorów.
            continue
        if name in seen:
            raise ProtocolError("duplicate")
        seen.add(name)
        if 2 in row.items:
            balances[name] = row.one(2, 0)
    return balances


INCIDENT = "!incident"
WONDER = "!wonder"


def workers(city):
    return worker_roster(city)[0]


def worker_roster(city):
    """Osobny typ 1 pojawia się przy handlu. Nie przydzielamy go do farm."""
    if 5 not in city.items:
        return None, {"worker_issue": "worker_list_missing"}
    ids = {
        bytes(Fields(Fields(b).one(1)).one(1)): Fields(Fields(Fields(b).one(1)).one(1)).text(1)
        for b in city.many(4)
    }
    return worker_rows(city.many(5), ids)


def worker_rows(rows, ids):
    rows = list(rows)
    info = {"worker_rows": len(rows), "separate_workers": 0}
    seen = set()
    result = {}
    for w in rows:
        row = Fields(w)
        worker = Fields(row.one(1)).text(1)
        if not worker or worker in seen:
            raise ProtocolError("duplicate")
        seen.add(worker)
        role = row.number(2)
        if role == 1:
            info["separate_workers"] += 1
            continue
        if role != 0:
            return None, {
                **info,
                "worker_issue": "worker_role_unknown",
                "worker_fields": sorted(row.items),
            }
        if set(row.items) <= {1, 2}:
            result[worker] = None
        elif 3 in row.items:
            link = Fields(row.one(3))
            if (
                set(row.items) <= {1, 2, 3}
                and set(link.items) == {1, 3}
                and link.number(1) == 2
                and link.number(3)
            ):
                result[worker] = INCIDENT
                continue
            if (
                set(row.items) <= {1, 2, 3}
                and set(link.items) == {1, 2}
                and link.number(1) == 4
                and bytes(link.one(2)) not in ids
                and Fields(link.one(2)).text(1)
            ):
                result[worker] = WONDER
                continue
            if 2 not in link.items or bytes(link.one(2)) not in ids or link.number(1) == 4:
                return None, {
                    **info,
                    "worker_issue": "worker_binding_unknown",
                    "worker_fields": sorted(link.items),
                }
            result[worker] = ids[bytes(link.one(2))]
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
    if 6 in city.items:
        result["expansions"] = [
            dict(x=e.number(2), y=e.number(3), width=e.one(6, 0, 4), height=e.one(7, 0, 4))
            for e in map(Fields, city.many(6))
            if 5 not in e.items
        ]
    queue = []
    releases = {}
    seen = set()
    for b, raw in zip(buildings, city.many(4), strict=True):
        uid = b["uid"]
        jobs = []
        for p in map(Fields, Fields(raw).many(6)):
            serial = p.one(1, 0)
            if serial in seen:
                raise ProtocolError("duplicate")
            seen.add(serial)
            start = timestamp(p.one(3, default=b""), ceil=True)
            duration = p.number(14) or None
            end = start + duration if start and duration else None
            recipe = p.text(2)
            if p.number(7) not in (0, 1):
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
                    position=p.number(6),
                    ready=bool(p.number(7)),
                    quantity=(p.number(10) or None) if BARRACKS.fullmatch(b["name"]) else None,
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
    matches = [city for city in cities if city.text(1, b"") == expected]
    if len(matches) != 1:
        return None
    result = []
    for raw in matches[0].many(2):
        incident = Fields(raw)
        kind = incident.text(2, b"")
        if incident.text(3, b"") != expected or not re.fullmatch(
            r"Incident_[a-zA-Z0-9_]{1,119}", kind
        ):
            return None
        result.append(kind)
    return result


def squad_mark(row):
    # W historii wystarcza odcisk wpisu oddziału, bez identyfikatora gracza.
    return hashlib.sha256(
        field(1, row.one(1))
        + field(2, row.one(2, 0))
        + field(3, row.one(3))
        + field(5, row.one(5, 0))
    ).hexdigest()


STONEHENGE = "Wonder_Capital_Stonehenge"


def wonder_production(raw):
    row = Fields(raw)
    if (
        row.text(1) != STONEHENGE
        or row.text(10, b"") != "source_capital"
        or 11 in row.items
        or 6 not in row.items
    ):
        return None
    job = Fields(row.one(6))
    start = timestamp(job.one(3), ceil=True)
    duration = job.number(14)
    if (
        not start
        or not duration
        or not job.number(1)
        or job.number(7) not in (0, 1)
        or job.text(2) != "Production1_" + STONEHENGE
        or start + duration >= 253402300800
    ):
        return None
    return dict(
        uid=STONEHENGE,
        name=STONEHENGE,
        recipe=job.text(2),
        serial=job.number(1),
        ready=bool(job.number(7)),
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
        result["push_rows"] = len(Fields(by_name["WorkersPush"][0]).items.get(2, ()))
    if by_name["InventoryDTO"]:
        result["resources"] = inventory(by_name["InventoryDTO"][0])
        for raw in by_name["InventoryUpdateDTO"]:
            result["resources"].update(inventory(raw))
    if by_name["PlayerDTO"]:
        result["era"] = Fields(by_name["PlayerDTO"][0]).text(6, b"") or None
    for name, target in (
        ("ResearchStateDTO", "technologies"),
        ("CampaignStateDTO", "campaign"),
        ("QuestlinesDTO", "quests"),
    ):
        if not by_name[name]:
            continue
        rows = [Fields(r) for r in Fields(by_name[name][0]).many(1)]
        result[target] = {r.text(2): r.one(3, 0) for r in rows if 3 in r.items}
        if target == "quests":
            result["quest_progress"] = {
                task.text(1): task.one(2, 0)
                for row in rows
                for task in map(Fields, row.many(5))
                if 2 in task.items
            }
        if target == "technologies":
            result["investments"] = {
                r.text(2): {
                    cost.text(1): cost.one(2, 0)
                    for cost in map(Fields, r.many(4))
                    if 2 in cost.items
                }
                for r in rows
                if 4 in r.items
            }
    if by_name["UnitSquadDTO"]:
        totals = defaultdict(int)
        marks = []
        positions = defaultdict(dict)
        squad_types = defaultdict(dict)
        unknown = False
        barracks = {b["uid"] for b in result["buildings"] if BARRACKS.fullmatch(b["name"])}
        for squad in map(Fields, by_name["UnitSquadDTO"]):
            if 2 not in squad.items:
                unknown = True
                continue
            totals[squad.text(1)] += squad.number(2)
            if squad.number(5) and 3 in squad.items:
                marks.append(squad_mark(squad))
                try:
                    link = Fields(squad.one(3))
                    uid = Fields(Fields(link.one(2)).one(1)).text(1)
                    pos = str(link.number(3))
                    if uid in barracks:
                        if pos in positions[uid]:
                            unknown = True
                        positions[uid][pos] = squad.number(2)
                        squad_types[uid][pos] = squad.text(1)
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
            Fields(r).text(1) for r in Fields(by_name["CommandersDTO"][0]).many(1)
        ]
    if by_name["AllianceCityDTO"]:
        result["alliance_city"] = Fields(by_name["AllianceCityDTO"][0]).text(2, b"") or None
    if by_name["AllianceProductionDTO"]:
        result["alliance"] = [Fields(r).text(2) for r in by_name["AllianceProductionDTO"]]
    if by_name["DailyBonusPush"]:
        daily = Fields(Fields(by_name["DailyBonusPush"][0]).one(1))
        result.update(
            daily_index=daily.number(3) if 3 in daily.items else None,
            daily_time=timestamp(daily.one(4, default=b"")),
        )
        if result["daily_time"] and result["daily_time"] < 253402300800 - 86400:
            result["daily_next"] = result["daily_time"] + 86400
    try:
        rows = by_name["CityIncidentsDTO"] or [
            row for player in by_name["PlayerIncidentsDTO"] for row in Fields(player).many(1)
        ]
        result["incidents"] = city_incidents(rows, expected)
    except ProtocolError, UnicodeDecodeError:
        result["incidents"] = None
    events = {}
    for kind in ("ChestEventDTO", "SeasonPassEventDTO"):
        for r in map(Fields, by_name[kind]):
            label = r.text(1) if kind == "ChestEventDTO" else Fields(r.one(1)).text(1)
            if end := timestamp(r.one(3, default=b""), ceil=True):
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
                for raw in Fields(by_name["ReworkedWondersDTO"][0]).many(1)
                if (job := wonder_production(raw))
            ]
            if len(wonders) == 1:
                result["wonder"] = wonders[0]
                if not wonders[0]["ready"]:
                    result["deadlines"].append(wonders[0]["end"])
        except ProtocolError, UnicodeDecodeError:
            pass
    for name, fields in (("PlayerEncountersSeasonDTO", (3, 4)), ("TreasureHuntDTO", (5, 6))):
        for r in map(Fields, by_name[name]):
            for tag in fields:
                if stamp := timestamp(r.one(tag, default=b""), ceil=True):
                    result["deadlines"].append(stamp)
    return result


def trade_slots(data):
    slots = [Fields(raw) for name, raw in messages(data) if name == "TradeOfferSlotsDTO"]
    if len(slots) != 1:
        raise ProtocolError("incomplete")
    total = slots[0].one(2, 0)
    if total != len(list(slots[0].many(1))):
        raise ProtocolError("incomplete")
    return total
