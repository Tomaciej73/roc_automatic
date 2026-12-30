"""Zamknięty zbiór wariantów potwierdzonych w HAR 1.153.0. Bez odtwarzania identyfikatorów sesji."""

import hashlib
import math
import time
from collections import defaultdict

from rocbot.models import Offer, Receipt, Snapshot
from rocbot.providers.wire import (
    Fields,
    field,
    inventory,
    messages,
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
# Lista wskazuje obsługiwane operacje. Parametry zlecenia pochodzą z miasta.
FARMS = {DOMESTIC, "Production4_Building_BronzeAge_Farm_Rural_3"}
RECIPES = {
    "Production1_Building_MinoanEra_Home_Small_1": "coins",
    "Production1_Building_BronzeAge_Home_Average_3": "coins",
    "Production3_Building_MinoanEra_Workshop_Artisan_1": "iron_pendant",
    **dict.fromkeys(FARMS, "food"),
}


def stamp():
    seconds, ns = divmod(time.time_ns(), 10**9)
    return field(1, seconds) + field(2, ns // 100 * 100)


def location(uid):
    return field(1, b"type.googleapis.com/BuildingProductionLocationDTO") + field(
        2, field(1, field(1, field(1, uid.encode())))
    )


def crew(offer, people):
    if people is None:
        raise ProtocolError("workers")
    assigned = [person for person, building in people.items() if building == offer.uid]
    if offer.workers:
        if assigned or offer.recipe not in STARTS:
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
            b"".join(field(1, location(uid)) for uid in offer.batch)
            + field(2, ts)
            + field(3, 1)
            + field(4, offer.target.encode())
        )
    if offer.operation != "produce" or offer.recipe not in FARMS:
        raise ProtocolError("NOT_SUPPORTED")
    assigned = crew(offer, people)
    slot = (
        field(1, location(offer.uid))
        + field(2, offer.recipe.encode())
        + field(3, selected_at or ts)
    )
    slot += b"".join(field(4, field(1, w.encode())) for w in assigned) + field(5, b"")
    return field(1, ts) + field(2, slot)


def jobs_by_building(state):
    jobs = defaultdict(list)
    for job in state.production or ():
        jobs[job.uid].append(job)
    return jobs


def request_key(operation, target, jobs):
    signature = sorted((p.uid, p.serial, p.start, p.recipe) for p in jobs)
    return hashlib.sha256(repr((operation, target, signature)).encode()).hexdigest()


def start_recipe(building):
    if building.level and building.slots and not building.skin and not building.upgrading:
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
        or building.skin
        or building.upgrading
    ):
        return None
    jobs = sorted(jobs, key=lambda p: p.position)
    first = jobs[0]
    if (
        first.recipe not in FARMS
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


def queue_offers(state, account, building, jobs, active, templates):
    uid = building.uid
    if not building.slots or len(jobs) >= building.slots or state.assignments is None:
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
        for p in jobs:
            target = RECIPES.get(p.recipe)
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
            elif p.ready and p.end and p.end <= now:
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
    cities = [
        Fields(v)
        for n, v in messages(data)
        if n == "CityDTO" and Fields(v).text(3, b"") == state.city
    ]
    if len(cities) != 1:
        raise ProtocolError("city_identity")
    people = workers(cities[0])
    planned = offers(state, account, now)
    deadlines = state.deadlines + list(
        p.start + account.coin_interval
        for p in state.production or ()
        if p.start and RECIPES.get(p.recipe) == "coins"
    )
    return state.model_copy(update={"offers": planned, "deadlines": deadlines}), people


def evidence(raw, offer, state, ts, *, people=None):
    """Odpowiedź bez niezależnej synchronizacji jest tylko dowodem wstępnym."""
    changes = {}
    updates = []
    pushes = []
    voids = 0
    for name, payload in messages(raw):
        if name == "BuildingDTO":
            row = Fields(payload)
            uid = Fields(Fields(row.one(1)).one(1)).text(1)
            if uid in changes:
                raise ProtocolError("duplicate")
            changes[uid] = row
        elif name == "InventoryUpdateDTO":
            updates.append(inventory(payload))
        elif name == "WorkersPush":
            pushes.append(payload)
        elif name == "VoidResponse":
            voids += 1
        elif name not in ("PoolTaskDTO", "PlayerStatusIndicatorsDTO", "QuestlinesDTO"):
            raise ProtocolError("uncertain")
    expected = set(offer.batch or [offer.uid])
    if voids != 1 or set(changes) != expected:
        raise ProtocolError("uncertain")
    starting = offer.operation == "produce" and offer.workers > 0
    if len(pushes) != int(starting):
        raise ProtocolError("uncertain")
    if starting:
        if not state.total_workers or state.workers is None or state.workers < offer.workers:
            raise ProtocolError("workers")
        targets = {field(1, b.uid.encode()): b.uid for b in state.buildings}
        roster, _ = worker_rows(Fields(pushes[0]).many(2), targets)
        expected_roster = dict(people or {})
        expected_roster.update(dict.fromkeys(crew(offer, people), offer.uid))
        if roster != expected_roster or len(roster) != state.total_workers:
            raise ProtocolError("uncertain")
    before = jobs_by_building(state)
    proof = {}
    for uid, row in changes.items():
        building = next(b for b in state.buildings if b.uid == uid)
        if row.text(2) != building.name:
            raise ProtocolError("uncertain")
        entries = list(map(Fields, row.many(6)))
        after = {p.one(1, 0): p for p in entries}
        if len(entries) != len(after):
            raise ProtocolError("duplicate")
        previous = {p.serial: p for p in before[uid]}
        if offer.operation == "collect":
            if offer.target == "coins":
                coins = [p for p in previous.values() if RECIPES.get(p.recipe) == "coins"]
                if (
                    len(coins) != 1
                    or set(previous) != set(after)
                    or bytes(after[coins[0].serial].one(3)) != ts
                ):
                    raise ProtocolError("uncertain")
            else:
                removed = {
                    p.serial
                    for p in previous.values()
                    if p.ready and RECIPES.get(p.recipe) == offer.target
                }
                if not removed or set(after) != set(previous) - removed:
                    raise ProtocolError("uncertain")
        else:
            added = set(after) - set(previous)
            if (
                len(added) != 1
                or row.number(11) != building.slots
                or row.number(18) != building.level
                or len(after) != len(previous) + 1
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
                    current.text(2) != job.recipe
                    or current.number(6) != job.position
                    or current.number(14) != job.duration
                    or current.number(7)
                    or timestamp(current.one(3, default=b""), ceil=True) != job.start
                ):
                    raise ProtocolError("uncertain")
            last = after[added.pop()]
            if (
                last.text(2) != offer.recipe
                or last.number(6) != len(previous)
                or last.number(7) != 0
                or (starting and bytes(last.one(3)) != ts)
                or (not starting and timestamp(last.one(3, default=b"")) is not None)
                or last.number(14) != offer.duration
            ):
                raise ProtocolError("uncertain")
        proof[uid] = [
            [p.one(1, 0), p.text(2), timestamp(p.one(3, default=b""), ceil=True)] for p in entries
        ]
    if offer.operation == "collect":
        if (
            len(updates) != 1
            or set(updates[0]) != {offer.target}
            or updates[0][offer.target] <= state.resources[offer.target]
        ):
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
        "queue_slots": building.slots if offer.operation == "produce" else None,
        "total_workers": state.total_workers if starting else None,
        "queue_order": [p.one(1, 0) for p in sorted(entries, key=lambda x: x.number(6))]
        if offer.operation == "produce"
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
    if state.resources.get("premium") != previous.get("premium") or any(
        state.resources.get(k, -1) < v for k, v in previous.items()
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
    if (offer.level is not None and building.level != offer.level) or (
        proof.get("queue_slots") is not None and building.slots != proof["queue_slots"]
    ):
        return None
    if (state.assignments or {}).get(offer.uid) != proof["assigned"]:
        return None
    if proof.get("starting"):
        if (
            state.total_workers is None
            or state.total_workers != proof["total_workers"]
            or len(jobs[offer.uid]) != 1
            or jobs[offer.uid][0].start != proof["end"]
        ):
            return None
    if any(p.duration != offer.duration or p.recipe != offer.recipe for p in jobs[offer.uid]):
        return None
    if order := proof.get("queue_order"):
        if sorted((p.position, p.serial) for p in jobs[offer.uid]) != list(enumerate(order)):
            return None
    remaining = len(jobs[offer.uid]) if proof.get("starting") else len(jobs[offer.uid]) - 1
    return Receipt(
        operation="produce",
        request_id=offer.request_id,
        outcome="confirmed",
        end=proof["end"] + remaining * offer.duration,
    )
