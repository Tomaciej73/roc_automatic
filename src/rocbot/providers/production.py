"""Zamknięty zbiór wariantów potwierdzonych w HAR 1.153.0. Bez odtwarzania identyfikatorów sesji."""

import hashlib
import time
from collections import defaultdict

from rocbot.models import Offer, Receipt, Snapshot
from rocbot.providers.wire import Fields, field, inventory, messages, startup, timestamp, workers
from rocbot.validation import ProtocolError

VERSION = "1.153.0"
PATHS = {"collect": "production/collect-any-production", "produce": "production/queue"}
# Tylko wznowienia identycznej, już działającej kolejki. Parametry z żądań i odpowiedzi.
FARMS = {
    "Production4_Building_BronzeAge_Farm_Rural_3": (3600, 3),
    "Production2_Building_BronzeAge_Farm_Domestic_3": (7200, 4),
}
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


def body(offer, people, ts):
    if offer.operation == "collect":
        return (
            b"".join(field(1, location(uid)) for uid in offer.batch)
            + field(2, ts)
            + field(3, 1)
            + field(4, offer.target.encode())
        )
    if offer.operation != "produce" or offer.recipe not in FARMS:
        raise ProtocolError("NOT_SUPPORTED")
    assigned = [uid for uid, building in people.items() if building == offer.uid]
    if len(assigned) != FARMS[offer.recipe][1]:
        raise ProtocolError("workers")
    slot = field(1, location(offer.uid)) + field(2, offer.recipe.encode()) + field(3, ts)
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


def offers(state, account, now):
    if (
        state.city != "City_Capital"
        or not {"premium", "food", "coins"} <= (state.resources or {}).keys()
        or state.stale
    ):
        return []
    groups = defaultdict(list)
    queues = []
    buildings = {b.uid: b for b in state.buildings}
    for uid, jobs in jobs_by_building(state).items():
        b = buildings[uid]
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
        if b.slots != 3 or len(jobs) != 2 or not state.assignments:
            continue
        first, second = sorted(jobs, key=lambda p: p.position)
        if first.recipe not in FARMS or not first.recipe.endswith("_" + b.name):
            continue
        duration, count = FARMS[first.recipe]
        if (
            (first.position, second.position) != (0, 1)
            or second.recipe != first.recipe
            or any(p.ready or not p.serial or p.duration != duration for p in jobs)
        ):
            continue
        if not first.end or first.end <= now or second.start or state.assignments.get(uid) != count:
            continue
        queues.append(
            Offer(
                operation="produce",
                target="food",
                uid=uid,
                recipe=first.recipe,
                request_id=request_key("produce", "food", jobs),
                cost={},
                workers=0,
                duration=duration,
                expires_at=first.end,
                premium=False,
                purchase=False,
            )
        )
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


def evidence(raw, offer, state, ts):
    """Odpowiedź bez niezależnej synchronizacji jest tylko dowodem wstępnym."""
    changes = {}
    updates = []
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
        elif name == "VoidResponse":
            voids += 1
        elif name not in ("PoolTaskDTO", "PlayerStatusIndicatorsDTO", "QuestlinesDTO"):
            raise ProtocolError("uncertain")
    expected = set(offer.batch or [offer.uid])
    if voids != 1 or set(changes) != expected:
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
            if len(added) != 1 or len(after) != 3 or not previous.keys() <= after.keys():
                raise ProtocolError("uncertain")
            last = after[added.pop()]
            if (
                last.text(2) != offer.recipe
                or last.number(6) != 2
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
        "assigned": (state.assignments or {}).get(offer.uid),
        "end": offer.expires_at,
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
    if (state.assignments or {}).get(offer.uid) != proof["assigned"]:
        return None
    # Koniec dodanego zlecenia jest prognozą z końca pierwszego i dwóch dalszych odcinków.
    return Receipt(
        operation="produce",
        request_id=offer.request_id,
        outcome="confirmed",
        end=proof["end"] + 2 * offer.duration,
    )
