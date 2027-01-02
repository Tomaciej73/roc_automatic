"""Produkcja EU z bieżącego katalogu i miasta. Bez odtwarzania sesji z HAR."""

import hashlib
import math
import re
import time
from collections import defaultdict

from rocbot.models import Offer, Receipt, Snapshot
from rocbot.policies import expected_yield
from rocbot.protocol.names import (
    UUID,
    Any,
    BuildingDTO,
    BuildingIdDTO,
    BuildingProductionLocationDTO,
    ProductionCollectRequest,
    ProductionCollectType,
    ProductionDTO,
    ProductionQueueMultipleRequest,
    ProductionQueueRequest,
    Timestamp,
    WorkersPush,
)
from rocbot.providers.wire import (
    AWAY,
    BARRACKS,
    FARM,
    INCIDENT,
    SIDE_MESSAGES,
    WONDER,
    WORKSHOP,
    Fields,
    field,
    find_city,
    inventory,
    messages,
    productions,
    startup,
    timestamp,
    worker_rows,
    workers,
)
from rocbot.validation import ProtocolError

VERSION = "1.153.0"
PATHS = {"collect": "production/collect-any-production", "produce": "production/queue"}
# Rozdzielamy potwierdzone rozpoczynanie od uzupełniania czynnej kolejki.
DOMESTIC = "Production2_Building_BronzeAge_Farm_Domestic_3"
STARTS = {DOMESTIC}
# Nazwy poniżej są zapasem na czas bez katalogu. Zwykle receptury i jednostki podaje katalog gry.
FARMS = {DOMESTIC, "Production4_Building_BronzeAge_Farm_Rural_3"}
RECIPES = {
    "Production1_Building_MinoanEra_Home_Small_1": "coins",
    "Production1_Building_BronzeAge_Home_Average_3": "coins",
    "Production3_Building_MinoanEra_Workshop_Artisan_1": "iron_pendant",
    "Production2_Building_MinoanEra_Workshop_Artisan_1": "bronze_bracelet",
    **dict.fromkeys(FARMS, "food"),
}
UNITS = {
    "Production2_Building_BronzeAge_Barracks_Infantry_1": "Unit_BronzeAge_Player_Swordsmen",
    "Production2_Building_BronzeAge_Barracks_Cavalry_1": "Unit_BronzeAge_Player_CavalrySpearmen",
    "Production2_Building_BronzeAge_Barracks_Ranged_1": "Unit_BronzeAge_Player_Archers",
    "Production2_Building_MinoanEra_Barracks_Infantry_1": "Unit_MinoanEra_Player_CopisWarriors",
}


def food_variants(building):
    if (
        not FARM.fullmatch(building.name)
        or building.upgrading
        or not building.level
        or not building.slots
        or building.recipe_issue
    ):
        return []
    return [
        r
        for r in building.recipes
        if r.target == "food" and r.cost == {} and r.name.partition("_")[2] == building.name
    ]


def work_variants(building):
    """Zlecenia, które bot umie wysłać: farmy i warsztaty, z kosztem z katalogu."""
    if (
        not WORKSHOP.fullmatch(building.name)
        or building.upgrading
        or not building.level
        or not building.slots
        or building.recipe_issue
    ):
        return food_variants(building)
    return [
        r
        for r in building.recipes
        if r.cost and r.workers and r.name.partition("_")[2] == building.name
    ]


def asset_for(building, recipe):
    """Zasób z receptury według katalogu bieżącego poziomu budynku."""
    known = next((r for r in building.recipes if r.name == recipe), None)
    if known:
        return None if known.target == "units" else known.target
    return RECIPES.get(recipe)


def unit_for(building, recipe):
    known = next((r for r in building.recipes if r.name == recipe), None)
    return known.unit if known else UNITS.get(recipe)


def trains(recipe):
    return bool(recipe and BARRACKS.fullmatch(recipe.partition("_")[2]))


def catalog_order(offer):
    return bool(
        "premium" not in offer.cost
        and offer.level
        and offer.duration
        and offer.output.get(offer.target)
        and offer.recipe
        and re.fullmatch(r"Production[1-9][0-9]*", offer.recipe.partition("_")[0])
        and (FARM if offer.target == "food" else WORKSHOP).fullmatch(offer.recipe.partition("_")[2])
        and bool(offer.cost) == (offer.target != "food")
    )


def stamp():
    seconds, ns = divmod(time.time_ns(), 10**9)
    return field(Timestamp.SECONDS, seconds) + field(Timestamp.NANOS, ns // 100 * 100)


def location(uid):
    return field(Any.TYPE_URL, b"type.googleapis.com/BuildingProductionLocationDTO") + field(
        Any.VALUE,
        field(
            BuildingProductionLocationDTO.BUILDING_ID,
            field(BuildingIdDTO.ID, field(UUID.VALUE, uid.encode())),
        ),
    )


def idle(offer, people):
    """Wolni pracownicy do nowego zadania, zawsze w tej samej kolejności."""
    free = [person for person, building in (people or {}).items() if building is None]
    if not offer.workers or len(free) < offer.workers:
        raise ProtocolError("workers")
    return free[: offer.workers]


def crew(offer, people):
    if people is None:
        raise ProtocolError("workers")
    assigned = [person for person, building in people.items() if building == offer.uid]
    if offer.workers:
        if assigned or (
            offer.recipe not in STARTS
            and not catalog_order(offer)
            and not (offer.operation == "train" and trains(offer.recipe))
        ):
            raise ProtocolError("workers")
        assigned = [person for person, building in people.items() if building is None][
            : offer.workers
        ]
    if not assigned or (offer.workers and len(assigned) != offer.workers):
        raise ProtocolError("workers")
    return assigned


def body(offer, people, ts, *, selected_at=None):
    if offer.operation == "collect":
        return (
            b"".join(
                field(ProductionCollectRequest.LOCATIONS, location(uid)) for uid in offer.batch
            )
            + field(ProductionCollectRequest.COLLECTED_AT, ts)
            + field(ProductionCollectRequest.TYPE, ProductionCollectType.BUILDING)
            + field(ProductionCollectRequest.RESOURCE_DEFINITION_IDS, offer.target.encode())
        )
    if offer.operation == "train":
        if (
            not trains(offer.recipe)
            or not offer.training_sizes
            or not offer.workers
            or sum(offer.training_sizes) != offer.quantity
            or not offer.cost
            or "premium" in offer.cost
        ):
            raise ProtocolError("NOT_SUPPORTED")
    elif offer.operation != "produce" or (offer.recipe not in FARMS and not catalog_order(offer)):
        raise ProtocolError("NOT_SUPPORTED")
    assigned = crew(offer, people)
    count = len(offer.training_sizes) if offer.operation == "train" else offer.copies
    stamps = selected_at if isinstance(selected_at, list) else [selected_at or ts] * count
    if len(stamps) != count:
        raise ProtocolError("incomplete")
    location_and_recipe = field(ProductionQueueRequest.LOCATION, location(offer.uid)) + field(
        ProductionQueueRequest.DEFINITION_ID, offer.recipe.encode()
    )
    team = b"".join(
        field(ProductionQueueRequest.RESERVED_WORKER_IDS, field(UUID.VALUE, w.encode()))
        for w in assigned
    ) + field(ProductionQueueRequest.INVESTED_PREMIUM, b"")
    return field(ProductionQueueMultipleRequest.STARTED_AT, ts) + b"".join(
        field(
            ProductionQueueMultipleRequest.QUEUED_PRODUCTIONS,
            location_and_recipe + field(ProductionQueueRequest.STARTED_AT, selected) + team,
        )
        for selected in stamps
    )


def jobs_by_building(state):
    jobs = defaultdict(list)
    for job in state.production or ():
        jobs[job.uid].append(job)
    return jobs


# Zapas na drogę żądania i różnicę zegarów.
MARGIN = 5


def closes(jobs):
    """Do kiedy wysłać odbiór. Serwer oddaje wszystko, co skończy się przed jego dotarciem."""
    return min((p.end - MARGIN for p in jobs if not p.ready and p.end), default=None)


def same_crew(roster, people, releases):
    """Czy operacja nie zmieniła załogi.

    Wolne mogły się w tym czasie zrobić osoby spoza budynków miasta oraz załoga budynku,
    którego kolejka właśnie się skończyła.
    """
    if not roster or not people or roster.keys() != people.keys():
        return False
    now = time.time() + MARGIN
    done = {AWAY, INCIDENT, WONDER} | {uid for uid, end in (releases or {}).items() if end <= now}
    return all(
        roster[person] == place or (roster[person] is None and place in done)
        for person, place in people.items()
    )


def request_key(operation, target, jobs):
    signature = sorted((p.uid, p.serial, p.start, p.recipe) for p in jobs)
    return hashlib.sha256(repr((operation, target, signature)).encode()).hexdigest()


def start_recipe(building):
    if building.level and building.slots and not building.upgrading:
        return next((r for r in STARTS if r.partition("_")[2] == building.name), None)
    return None


def active_farm(building, jobs, assigned, now):
    """Obsada i czas wyłącznie z jednej, spójnej kolejki z bieżącego odczytu."""
    if (
        not jobs
        or not assigned
        or not building.level
        or not building.slots
        or len(jobs) > building.slots
        or building.upgrading
    ):
        return None
    jobs = sorted(jobs, key=lambda p: p.position)
    first = jobs[0]
    if (
        (
            first.recipe not in FARMS
            and not any(r.name == first.recipe for r in work_variants(building))
        )
        or first.recipe.partition("_")[2] != building.name
        or not first.duration
        or first.duration > 31536000
        or not first.start
        or first.start > math.ceil(now)
        or not first.end
        or first.end <= now
        or any(
            p.position != i
            or p.ready is not False
            or not p.serial
            or p.recipe != first.recipe
            or p.duration != first.duration
            or p.workers != assigned
            or (i and p.start is not None)
            for i, p in enumerate(jobs)
        )
    ):
        return None
    return first.recipe, first.duration, assigned, first.end


def farm_profiles(state, by_building, now):
    """Obserwacje z tego samego miasta, typu i poziomu. Bez pamięci między cyklami."""
    active = {}
    samples = defaultdict(set)
    if state.assignments is None or state.production is None or state.stale:
        return active, {}
    for b in state.buildings:
        jobs = by_building.get(b.uid)
        if not jobs:
            continue
        row = active_farm(b, jobs, state.assignments.get(b.uid), now)
        if row:
            active[b.uid] = row
        recipe = start_recipe(b)
        if recipe and any(p.recipe == recipe for p in jobs):
            # Sprzeczne parametry lub mieszana kolejka nie są wzorcem startu.
            samples[b.name, b.level].add(row[:3] if row else None)
    templates = {
        key: next(iter(values))
        for key, values in samples.items()
        if len(values) == 1 and None not in values
    }
    return active, templates


def copies(state, account, cost, free):
    """Ile wolnych miejsc kolejki zapełnić. Ograniczają to saldo, rezerwy i limity wydatków."""
    for name, amount in cost.items():
        money = state.resources[name] - account.reserves.get(name, 0)
        if account.spending != "AUTO":
            money = min(money, account.spending.get(name, 0))
        free = min(free, money // amount)
    return max(1, free)


def catalog_offers(state, account, building, jobs, active):
    uid = building.uid
    workshop = bool(WORKSHOP.fullmatch(building.name))
    if workshop and not account.workshops:
        return
    if jobs:
        profile = active.get(uid)
        if not profile:
            return
        expires = profile[3]
    else:
        if (
            not (workshop or account.empty_farms)
            or state.assignments.get(uid)
            or state.workers is None
        ):
            return
        expires = None
    for recipe in work_variants(building):
        if jobs and (recipe.name, recipe.duration, recipe.workers) != profile[:3]:
            continue
        if (not jobs and recipe.workers > state.workers) or expected_yield(
            building, recipe.quantity
        ) >= 2**31:
            continue
        cost = recipe.cost or {}
        if not cost.keys() <= state.resources.keys():
            continue
        count = copies(state, account, cost, building.slots - len(jobs))
        target = recipe.target if jobs else (uid, recipe.name, state.resources["food"])
        yield Offer(
            operation="produce",
            target=recipe.target,
            uid=uid,
            recipe=recipe.name,
            request_id=request_key("produce", target, jobs),
            cost={name: amount * count for name, amount in cost.items()},
            copies=count,
            workers=0 if jobs else recipe.workers,
            duration=recipe.duration,
            level=building.level,
            expires_at=expires,
            premium=False,
            purchase=False,
            output={recipe.target: recipe.quantity},
            quantity=expected_yield(building, recipe.quantity),
        )


def queue_offers(state, account, building, jobs, active, templates):
    uid = building.uid
    if (
        not building.slots
        or len(jobs) >= building.slots
        or state.assignments is None
        or state.production is None
        or building.recipe_issue
    ):
        return
    if building.recipes:
        yield from catalog_offers(state, account, building, jobs, active)
        return
    if jobs:
        profile = active.get(uid)
        if not profile:
            return
        recipe, duration, people, expires = profile
        # Tylko zaobserwowane pozycje, bez dokupowania miejsc.
        if len(jobs) != 2 and not (len(jobs) == 1 and recipe in STARTS):
            return
    else:
        if not account.empty_farms or state.assignments.get(uid) or state.workers is None:
            return
        template = templates.get((building.name, building.level))
        if not template or template[0] != start_recipe(building):
            return
        recipe, duration, people = template
        if state.workers < people:
            return
        expires = None
    target = "food" if jobs else (uid, recipe, state.resources["food"])
    yield Offer(
        operation="produce",
        target="food",
        uid=uid,
        recipe=recipe,
        request_id=request_key("produce", target, jobs),
        cost={},
        workers=0 if jobs else people,
        duration=duration,
        level=building.level,
        expires_at=expires,
        premium=False,
        purchase=False,
    )


def training_sizes(state, b, recipe):
    """Liczebność na stanowisku odczytujemy oddzielnie dla każdych koszar."""
    troops = state.squad_slots.get(b.uid)
    if troops is None or not b.slots or b.slots > 100 or not b.level or b.skin or b.upgrading:
        return []
    positions = [str(i) for i in range(b.slots)]
    if not troops.keys() <= set(positions) or any(v > recipe.quantity for v in troops.values()):
        return []
    return sorted(
        (
            recipe.quantity - troops.get(i, 0)
            for i in positions
            if troops.get(i, 0) < recipe.quantity
        ),
        reverse=True,
    )


def training_offer(state, account, b):
    if (
        not account.empty_barracks
        or len(b.recipes) != 1
        or b.recipe_issue
        or state.production is None
        or state.assignments is None
        or state.assignments.get(b.uid)
        or state.workers is None
    ):
        return None
    r = b.recipes[0]
    if (
        r.target != "units"
        or not r.unit
        or not r.cost
        or not r.cost.keys() <= state.resources.keys()
        or r.name.partition("_")[2] != b.name
    ):
        return None
    sizes = training_sizes(state, b, r)
    if not sizes or sum(sizes) >= 2**31:
        return None
    # Uzupełnienie kosztuje proporcjonalnie do brakujących jednostek, z zaokrągleniem w górę.
    cost = {
        asset: sum((amount * n + r.quantity - 1) // r.quantity for n in sizes)
        for asset, amount in r.cost.items()
    }
    key = (b.uid, r.name, b.level, sizes, *(state.resources[k] for k in sorted(cost, reverse=True)))
    return Offer(
        operation="train",
        target=r.unit,
        recipe=r.name,
        level=b.level,
        uid=b.uid,
        duration=r.duration,
        workers=r.workers,
        quantity=sum(sizes),
        training_sizes=sizes,
        limit=b.slots * r.quantity,
        cost=cost,
        premium=False,
        purchase=False,
        request_id=request_key("train", key, []),
    )


def offers(state, account, now):
    if (
        state.city != "City_Capital"
        or not {"premium", "food", "coins"} <= (state.resources or {}).keys()
        or state.stale
    ):
        return []
    groups = defaultdict(list)
    queues = []
    by_building = jobs_by_building(state)
    active, templates = farm_profiles(state, by_building, now)
    for b in state.buildings:
        if b.upgrading:
            continue
        jobs = by_building[b.uid]
        if not jobs and (training := training_offer(state, account, b)):
            queues.append(training)
        for p in jobs:
            target = asset_for(b, p.recipe)
            if (
                not target
                or target not in state.resources
                or not p.recipe.endswith("_" + b.name)
                or not p.serial
            ):
                continue
            if target == "coins":
                if p.start and p.start + account.coin_interval <= now:
                    groups[target].append(p)
            elif p.ready:
                groups[target].append(p)
        queues.extend(queue_offers(state, account, b, jobs, active, templates))
    result = []
    for target, jobs in sorted(groups.items()):
        batch = sorted({p.uid for p in jobs})
        result.append(
            Offer(
                operation="collect",
                target=target,
                uid=batch[0],
                batch=batch,
                request_id=request_key("collect", target, jobs),
                expires_at=None
                if target == "coins"
                else closes(p for uid in batch for p in by_building[uid]),
                cost={},
                workers=0,
                premium=False,
                purchase=False,
            )
        )
    return result + queues


def prepare(data, design, account, now):
    state = Snapshot.model_validate(startup(data, account.city, design))
    if state.city != "City_Capital":
        raise ProtocolError("version")
    people = workers(find_city(data, state.city))
    planned = offers(state, account, now)
    places = {b.uid: b for b in state.buildings}
    deadlines = state.deadlines + list(
        p.start + account.coin_interval
        for p in state.production or ()
        if p.start and asset_for(places[p.uid], p.recipe) == "coins"
    )
    return state.model_copy(update={"offers": planned, "deadlines": deadlines}), people


def overspent(raw, offer, state):
    """Ile zasobów ubyło ponad koszt zlecenia według sald z odpowiedzi."""
    balances = {}
    try:
        for name, payload in messages(raw):
            if name in ("InventoryDTO", "InventoryUpdateDTO"):
                balances.update(inventory(payload))
    except ProtocolError, UnicodeDecodeError:
        return {}
    least = {k: state.resources.get(k, 0) - offer.cost.get(k, 0) for k in balances}
    return {k: least[k] - balance for k, balance in balances.items() if balance < least[k]}


def evidence(raw, offer, state, ts, *, people=None):
    """Odpowiedź bez niezależnej synchronizacji jest tylko dowodem wstępnym."""
    changes = {}
    updates = []
    pushes = []
    voids = 0
    for name, payload in messages(raw):
        if name == "BuildingDTO":
            row = Fields(payload)
            uid = Fields(Fields(row.one(BuildingDTO.ID)).one(BuildingIdDTO.ID)).text(UUID.VALUE)
            if uid in changes:
                raise ProtocolError("duplicate")
            changes[uid] = row
        elif name == "InventoryUpdateDTO":
            updates.append(inventory(payload))
        elif name == "WorkersPush":
            pushes.append(payload)
        elif name == "VoidResponse":
            voids += 1
        elif name not in SIDE_MESSAGES:
            raise ProtocolError("uncertain")
    expected = set(offer.batch or [offer.uid])
    if voids != 1 or set(changes) != expected:
        raise ProtocolError("uncertain")
    starting = offer.operation in ("produce", "train") and offer.workers > 0
    if starting:
        if not state.total_workers or state.workers is None or state.workers < offer.workers:
            raise ProtocolError("workers")
        if len(pushes) != 1:
            raise ProtocolError("uncertain")
        targets = {field(UUID.VALUE, b.uid.encode()): b.uid for b in state.buildings}
        roster, _ = worker_rows(Fields(pushes[0]).many(WorkersPush.WORKERS), targets)
        started = dict.fromkeys(crew(offer, people), offer.uid)
        if not same_crew(roster, people | started, state.worker_releases):
            raise ProtocolError("uncertain")
    before = jobs_by_building(state)
    proof = {}
    for uid, row in changes.items():
        building = next(b for b in state.buildings if b.uid == uid)
        if row.text(BuildingDTO.DEFINITION_ID) != building.name:
            raise ProtocolError("uncertain")
        entries = productions(row)
        after = {p.one(ProductionDTO.ID, 0): p for p in entries}
        if len(entries) != len(after):
            raise ProtocolError("duplicate")
        previous = {p.serial: p for p in before[uid]}
        if offer.operation == "collect":
            if offer.target == "coins":
                coins = [p for p in previous.values() if asset_for(building, p.recipe) == "coins"]
                if (
                    len(coins) != 1
                    or set(previous) != set(after)
                    or bytes(after[coins[0].serial].one(ProductionDTO.STARTED_AT)) != ts
                ):
                    raise ProtocolError("uncertain")
            else:
                removed = {
                    p.serial
                    for p in previous.values()
                    if p.ready and asset_for(building, p.recipe) == offer.target
                }
                if not removed or set(after) != set(previous) - removed:
                    raise ProtocolError("uncertain")
        elif offer.operation == "train":
            ordered = sorted(entries, key=lambda p: p.number(ProductionDTO.SLOT))
            if (
                previous
                or 0 in after
                or not starting
                or row.number(BuildingDTO.SLOTS) != building.slots
                or row.number(BuildingDTO.LEVEL) != building.level
                or len(ordered) != len(offer.training_sizes)
                or len(ordered) > building.slots
                or any(
                    p.number(ProductionDTO.SLOT) != i
                    or p.text(ProductionDTO.DEFINITION_ID) != offer.recipe
                    or p.number(ProductionDTO.IS_COMPLETE)
                    or p.number(ProductionDTO.AMOUNT) != offer.training_sizes[i]
                    or p.number(ProductionDTO.DURATION) != offer.duration
                    or (not i and bytes(p.one(ProductionDTO.STARTED_AT)) != ts)
                    or (i and timestamp(p.one(ProductionDTO.STARTED_AT, default=b"")) is not None)
                    for i, p in enumerate(ordered)
                )
            ):
                raise ProtocolError("uncertain")
        else:
            added = set(after) - set(previous)
            if (
                len(added) != offer.copies
                or row.number(BuildingDTO.SLOTS) != building.slots
                or row.number(BuildingDTO.LEVEL) != building.level
                or len(after) != len(previous) + offer.copies
                or not building.slots
                or len(after) > building.slots
                or starting != (not previous)
                or not previous.keys() <= after.keys()
                or 0 in added
            ):
                raise ProtocolError("uncertain")
            for serial, job in previous.items():
                current = after[serial]
                if (
                    current.text(ProductionDTO.DEFINITION_ID) != job.recipe
                    or current.number(ProductionDTO.SLOT) != job.position
                    or current.number(ProductionDTO.DURATION) != job.duration
                    or current.number(ProductionDTO.IS_COMPLETE)
                    or timestamp(current.one(ProductionDTO.STARTED_AT, default=b""), ceil=True)
                    != job.start
                ):
                    raise ProtocolError("uncertain")
            fresh = sorted((after[i] for i in added), key=lambda p: p.number(ProductionDTO.SLOT))
            for place, job in enumerate(fresh, len(previous)):
                begin = job.one(ProductionDTO.STARTED_AT, default=b"")
                if (
                    job.text(ProductionDTO.DEFINITION_ID) != offer.recipe
                    or job.number(ProductionDTO.SLOT) != place
                    or job.number(ProductionDTO.IS_COMPLETE) != 0
                    or (bytes(begin) != ts if not place else timestamp(begin) is not None)
                    or job.number(ProductionDTO.DURATION) != offer.duration
                ):
                    raise ProtocolError("uncertain")
        proof[uid] = [
            [
                p.one(ProductionDTO.ID, 0),
                p.text(ProductionDTO.DEFINITION_ID),
                timestamp(p.one(ProductionDTO.STARTED_AT, default=b""), ceil=True),
            ]
            for p in entries
        ]
    if offer.operation == "collect":
        if (
            len(updates) != 1
            or set(updates[0]) != {offer.target}
            or updates[0][offer.target] <= state.resources[offer.target]
        ):
            raise ProtocolError("uncertain")
    elif offer.cost:
        if updates != [{k: state.resources[k] - v for k, v in offer.cost.items()}]:
            raise ProtocolError("uncertain")
    elif updates:
        raise ProtocolError("uncertain")
    return {
        "buildings": proof,
        "balances": updates[0] if updates else {},
        "previous": state.resources,
        "assigned": offer.workers or (state.assignments or {}).get(offer.uid),
        "end": timestamp(ts, ceil=True) if starting else offer.expires_at,
        "starting": starting,
        "queue_slots": building.slots if offer.operation in ("produce", "train") else None,
        "total_workers": state.total_workers if starting else None,
        "queue_order": [
            p.one(ProductionDTO.ID, 0)
            for p in sorted(entries, key=lambda x: x.number(ProductionDTO.SLOT))
        ]
        if offer.operation in ("produce", "train")
        else None,
    }


def verify(offer, proof, state):
    if (
        state.production is None
        or not state.resources
        or state.stale
        or not set(proof["buildings"]) <= {b.uid for b in state.buildings}
    ):
        return None
    jobs = jobs_by_building(state)
    for uid, rows in proof["buildings"].items():
        actual = {p.serial: (p.recipe, p.start) for p in jobs[uid]}
        if set(actual) != {r[0] for r in rows} or any(
            actual[i][0] != recipe or (start and actual[i][1] != start) for i, recipe, start in rows
        ):
            return None
    previous = proof["previous"]
    cost = offer.cost
    if state.resources.get("premium") != previous.get("premium") or any(
        state.resources.get(k, 0) < v - cost.get(k, 0) for k, v in previous.items()
    ):
        return None
    if offer.operation == "collect":
        balance = proof["balances"][offer.target]
        if state.resources.get(offer.target) != balance:
            return None
        gained = {offer.target: balance - previous[offer.target]}
        return Receipt(
            operation="collect", request_id=offer.request_id, outcome="confirmed", gained=gained
        )
    building = next(b for b in state.buildings if b.uid == offer.uid)
    if (
        (offer.level is not None and building.level != offer.level)
        or (proof.get("queue_slots") is not None and building.slots != proof["queue_slots"])
        or not offer.recipe
        or offer.recipe.partition("_")[2] != building.name
    ):
        return None
    if (state.assignments or {}).get(offer.uid) != proof["assigned"]:
        return None
    if cost and any(state.resources.get(k) != v for k, v in proof["balances"].items()):
        return None
    if proof.get("starting"):
        ordered = sorted(jobs[offer.uid], key=lambda j: j.position)
        if (
            state.total_workers is None
            or state.total_workers != proof["total_workers"]
            or len(ordered) != (len(offer.training_sizes) or offer.copies)
            or ordered[0].start != proof["end"]
        ):
            return None
        if offer.operation == "train" and [j.quantity for j in ordered] != offer.training_sizes:
            return None
    if any(p.duration != offer.duration or p.recipe != offer.recipe for p in jobs[offer.uid]):
        return None
    if order := proof.get("queue_order"):
        if sorted((p.position, p.serial) for p in jobs[offer.uid]) != list(enumerate(order)):
            return None
    remaining = len(jobs[offer.uid]) if proof.get("starting") else len(jobs[offer.uid]) - 1
    return Receipt(
        operation=offer.operation,
        request_id=offer.request_id,
        outcome="confirmed",
        end=proof["end"] + remaining * offer.duration,
    )
