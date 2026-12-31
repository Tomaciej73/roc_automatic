"""Odbiór rozliczonej sprzedaży i zakończonych szkoleń na podstawie bieżącego odczytu EU."""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass

from rocbot.models import Offer, Receipt
from rocbot.providers import production
from rocbot.providers.wire import (
    STONEHENGE,
    WONDER,
    Fields,
    field,
    inventory,
    messages,
    squad_mark,
    trade_slots,
    unpack,
    wonder_production,
    worker_rows,
)
from rocbot.validation import ProtocolError

INFANTRY = "Building_BronzeAge_Barracks_Infantry_1"
UPGRADED = "Building_MinoanEra_Barracks_Infantry_1"
UPGRADES = {
    INFANTRY: UPGRADED,
    "Building_BronzeAge_Farm_Rural_3": "Building_MinoanEra_Farm_Rural_1",
}

OPERATIONS = {
    "collect_wonder": ("ResourceCollector", "production/collect-any-production"),
    "finish_upgrade": ("ConstructionManager", "building/finish-upgrade"),
    "collect_sale": ("TradeManager", "trading/collect-accepted-offer"),
    "collect_units": ("ArmyManager", "production/collect-any-production"),
}
UNITS = production.UNITS


@dataclass(frozen=True)
class Sale:
    ref: bytes
    item: str
    quantity: int
    position: int

    @property
    def key(self):
        return hashlib.sha256(b"collect_sale" + self.ref).hexdigest()


@dataclass(frozen=True)
class Slots:
    total: int
    free: set[int]
    sales: dict[str, Sale]

    def summary(self):
        return dict(
            trade_slots=self.total, trade_free=len(self.free), trade_accepted=len(self.sales)
        )


def slots(raw):
    total = trade_slots(raw)
    book = next(Fields(row) for name, row in messages(raw) if name == "TradeOfferSlotsDTO")
    free = set()
    seen = set()
    sales = {}
    for entry in map(Fields, book.many(1)):
        position = entry.number(1)
        if position >= total or position in seen or set(entry.items) - {1, 2}:
            raise ProtocolError("incomplete")
        seen.add(position)
        data = entry.one(2)
        if not data:
            free.add(position)
            continue
        record = Fields(data)
        if record.number(4) != 2 or set(record.items) != {1, 2, 3, 4, 5} or not record.one(5):
            continue
        ref = bytes(record.one(1))
        item = Fields(record.one(2))
        if (
            not re.fullmatch(r"[a-fA-F0-9-]{36}", Fields(ref).text(1))
            or set(Fields(ref).items) != {1}
            or not re.fullmatch(r"[a-z0-9_]{1,100}", item.text(1))
            or not 0 < item.number(2) < 2**31
        ):
            raise ProtocolError("incomplete")
        sale = Sale(ref, item.text(1), item.number(2), position)
        if sale.key in sales:
            raise ProtocolError("duplicate")
        sales[sale.key] = sale
    return Slots(total, free, sales)


def offers(state, account, book, now):
    if (
        state.stale
        or state.city != "City_Capital"
        or not {"food", "coins", "premium"} <= (state.resources or {}).keys()
    ):
        return
    job = state.wonder
    if (
        account.collect_wonders
        and job
        and job.uid == STONEHENGE
        and job.ready
        and job.start
        and job.start <= now
        and "research_points" in state.resources
    ):
        yield Offer(
            operation="collect_wonder",
            target="research_points",
            recipe=job.recipe,
            request_id=production.request_key("collect_wonder", STONEHENGE, [job]),
            cost={},
            workers=0,
            premium=False,
            purchase=False,
        )
    if (
        account.collect_sales
        and book is not None
        and "trade_tokens" in state.resources
        and state.workers is not None
    ):
        for sale in book.sales.values():
            yield Offer(
                operation="collect_sale",
                request_id=sale.key,
                target=sale.item,
                quantity=sale.quantity,
                cost={},
                workers=0,
                premium=False,
                purchase=False,
            )
    grouped = production.jobs_by_building(state)
    for b in state.buildings:
        jobs = sorted(grouped[b.uid], key=lambda j: j.position)
        if b.upgrading:
            if (
                account.finish_upgrades
                and b.name in UPGRADES
                and b.upgrade_recipe == "Upgrade_" + b.name
                and b.upgrade_serial
                and b.upgrade_end
                and b.upgrade_end <= now
                and not jobs
                and state.production is not None
                and b.level
                and not b.skin
                and state.assignments is not None
                and not state.assignments.get(b.uid)
            ):
                key = production.request_key(
                    "finish_upgrade", (b.uid, b.upgrade_serial, b.upgrade_end), []
                )
                yield Offer(
                    operation="finish_upgrade",
                    request_id=key,
                    uid=b.uid,
                    target=UPGRADES[b.name],
                    level=b.level + 1,
                    cost={},
                    workers=0,
                    premium=False,
                    purchase=False,
                )
            continue
        if not account.collect_units:
            continue
        if not jobs or not b.level or not b.slots or len(jobs) > b.slots or b.skin:
            continue
        recipe = jobs[0].recipe
        if recipe not in UNITS or recipe.partition("_")[2] != b.name:
            continue
        done = [j for j in jobs if j.ready and j.end and j.end <= now]
        if (
            not done
            or done != jobs[: len(done)]
            or any(
                j.recipe != recipe
                or not j.serial
                or j.position != i
                or j.ready is None
                or bool(j.ready) != bool(j.end and j.end <= now)
                for i, j in enumerate(jobs)
            )
        ):
            continue
        target = UNITS[recipe]
        yield Offer(
            operation="collect_units",
            request_id=production.request_key("collect_units", target, done),
            target=target,
            uid=b.uid,
            recipe=recipe,
            level=b.level,
            cost={},
            workers=0,
            premium=False,
            purchase=False,
        )


def body(offer, ts, book):
    if offer.operation == "collect_wonder" and offer.target == "research_points":
        location = field(1, b"type.googleapis.com/WonderProductionLocationDTO") + field(
            2, field(1, STONEHENGE.encode())
        )
        return field(1, location) + field(2, ts) + field(3, 1) + field(4, b"research_points")
    if offer.operation == "finish_upgrade" and offer.target in UPGRADES.values():
        return field(1, field(1, field(1, offer.uid.encode()))) + field(2, ts)
    if offer.operation == "collect_sale" and book and offer.request_id in book.sales:
        return field(1, ts) + field(2, book.sales[offer.request_id].ref)
    if offer.operation == "collect_units" and offer.recipe in UNITS:
        return field(1, production.location(offer.uid)) + field(2, ts) + field(3, 1)
    raise ProtocolError("NOT_SUPPORTED")


def unit_rewards(raw, uid, previous=None):
    """Porównaj każdy przyznany oddział z zawartością nagrody, łącznie z powtórzeniami."""
    rewards, squads, marks = Counter(), Counter(), []
    positions = set()
    for name, payload in messages(raw):
        row = Fields(payload)
        if name == "RewardsReceivedResponse":
            if row.text(3) != "collect_production":
                raise ProtocolError("uncertain")
            for item in map(Fields, row.many(2)):
                kind, value = unpack(item.one(1))
                reward = Fields(value)
                if kind != "UnitRewardDTO" or not reward.number(3):
                    raise ProtocolError("uncertain")
                rewards[reward.text(2), reward.number(3)] += 1
        if name == "UnitSquadDTO":
            link = Fields(row.one(3))
            if (
                Fields(Fields(link.one(2)).one(1)).text(1) != uid
                or not row.number(5)
                or not row.number(2)
            ):
                raise ProtocolError("uncertain")
            position = str(link.number(3))
            gained = row.number(2) - (previous or {}).get(position, 0)
            if position in positions or gained <= 0:
                raise ProtocolError("uncertain")
            positions.add(position)
            squads[row.text(1), gained] += 1
            marks.append(squad_mark(row))
    if not marks or len(set(marks)) != len(marks) or rewards != squads:
        raise ProtocolError("uncertain")
    amounts = Counter()
    for (name, amount), count in squads.items():
        amounts[name] += amount * count
    return dict(amounts), marks


def evidence(raw, offer, state, book, people=None, ts=None):
    parts = messages(raw)
    kinds = Counter(name for name, _ in parts)
    proof = {"previous": state.resources}
    if offer.operation == "collect_wonder":
        if kinds != Counter(["VoidResponse", "ReworkedWonderDTO", "InventoryUpdateDTO"]):
            raise ProtocolError("uncertain")
        rows = dict(parts)
        job = wonder_production(rows["ReworkedWonderDTO"])
        balances = inventory(rows["InventoryUpdateDTO"])
        if (
            not job
            or not state.wonder
            or not state.wonder.ready
            or job["ready"]
            or job["serial"] != state.wonder.serial
            or job["duration"] != state.wonder.duration
            or job["start"] <= state.wonder.start
            or Fields(Fields(rows["ReworkedWonderDTO"]).one(6)).one(3) != ts
            or set(balances) != {"research_points"}
            or balances["research_points"] <= state.resources["research_points"]
        ):
            raise ProtocolError("uncertain")
        return dict(**proof, job=job, balance=balances["research_points"])
    if offer.operation == "finish_upgrade":
        if kinds != Counter(["BuildingDTO", "WorkersPush"]):
            raise ProtocolError("uncertain")
        rows = dict(parts)
        row = Fields(rows["BuildingDTO"])
        before = next(b for b in state.buildings if b.uid == offer.uid)
        targets = {field(1, b.uid.encode()): b.uid for b in state.buildings}
        roster, _ = worker_rows(Fields(rows["WorkersPush"]).many(2), targets)
        if (
            people is None
            or not roster
            or roster.keys() != people.keys()
            or any(
                roster[k] != old and not (old == WONDER and roster[k] is None)
                for k, old in people.items()
            )
            or Fields(Fields(row.one(1)).one(1)).text(1) != offer.uid
            or row.text(2) != offer.target
            or row.number(18) != offer.level
            or 10 in row.items
            or 6 in row.items
            or row.number(4) != before.x
            or row.number(5) != before.y
        ):
            raise ProtocolError("uncertain")
        return dict(**proof, x=before.x, y=before.y)
    if offer.operation == "collect_sale":
        if kinds != Counter(
            ["VoidResponse", "WorkersPush", "TradeOfferCollectedDTO", "InventoryUpdateDTO"]
        ):
            raise ProtocolError("uncertain")
        sale = book.sales[offer.request_id]
        rows = dict(parts)
        targets = {field(1, b.uid.encode()): b.uid for b in state.buildings}
        roster, _ = worker_rows(Fields(rows["WorkersPush"]).many(2), targets)
        if (
            people is None
            or roster != people
            or len(list(Fields(rows["InventoryUpdateDTO"]).many(1))) != 1
        ):
            raise ProtocolError("uncertain")
        balances = inventory(rows["InventoryUpdateDTO"])
        if (
            Fields(rows["TradeOfferCollectedDTO"]).one(1) != sale.ref
            or set(balances) != {"trade_tokens"}
            or balances["trade_tokens"] <= state.resources["trade_tokens"]
        ):
            raise ProtocolError("uncertain")
        return dict(
            **proof, position=sale.position, total=book.total, tokens=balances["trade_tokens"]
        )
    if offer.operation != "collect_units":
        raise ProtocolError("NOT_SUPPORTED")
    jobs = production.jobs_by_building(state)[offer.uid]
    remaining = sorted(j.serial for j in jobs if not j.ready)
    if kinds != Counter(
        {
            "VoidResponse": 1,
            "BuildingDTO": 1,
            "RewardsReceivedResponse": 1,
            "UnitSquadDTO": len(jobs) - len(remaining),
        }
    ):
        raise ProtocolError("uncertain")
    row = Fields(dict(parts)["BuildingDTO"])
    entries = list(map(Fields, row.many(6)))
    gains, marks = unit_rewards(raw, offer.uid, state.squad_slots.get(offer.uid))
    if (
        Fields(Fields(row.one(1)).one(1)).text(1) != offer.uid
        or row.text(2) != offer.recipe.partition("_")[2]
        or row.number(18) != offer.level
        or sorted(j.number(1) for j in entries) != remaining
        or any(j.text(2) != offer.recipe for j in entries)
        or set(gains) != {offer.target}
        or set(marks).intersection(state.squad_marks)
    ):
        raise ProtocolError("uncertain")
    return dict(**proof, remaining=remaining, marks=marks, gains=gains)


def verify(offer, proof, state, book):
    previous = proof["previous"]
    if (
        state.stale
        or not state.resources
        or state.resources.get("premium") != previous["premium"]
        or any(state.resources.get(k, -1) < v for k, v in previous.items())
    ):
        return None
    if offer.operation == "finish_upgrade":
        if not any(
            b.uid == offer.uid
            and b.name == offer.target
            and b.level == offer.level
            and not b.upgrading
            and b.x == proof["x"]
            and b.y == proof["y"]
            for b in state.buildings
        ):
            return None
        return Receipt(operation=offer.operation, request_id=offer.request_id, outcome="confirmed")
    if offer.operation == "collect_wonder":
        if (
            not state.wonder
            or any(getattr(state.wonder, k) != v for k, v in proof["job"].items())
            or state.resources.get("research_points") != proof["balance"]
        ):
            return None
        gained = {"research_points": proof["balance"] - previous["research_points"]}
    elif offer.operation == "collect_sale":
        if (
            not book
            or book.total != proof["total"]
            or proof["position"] not in book.free
            or offer.request_id in book.sales
            or state.resources.get("trade_tokens") != proof["tokens"]
        ):
            return None
        gained = {"trade_tokens": proof["tokens"] - previous["trade_tokens"]}
    else:
        if (
            state.production is None
            or not set(proof["marks"]) <= set(state.squad_marks)
            or not any(
                b.uid == offer.uid
                and b.level == offer.level
                and b.name == offer.recipe.partition("_")[2]
                for b in state.buildings
            )
            or sorted(j.serial for j in state.production if j.uid == offer.uid)
            != proof["remaining"]
        ):
            return None
        gained = proof["gains"]
    return Receipt(
        operation=offer.operation, request_id=offer.request_id, outcome="confirmed", gained=gained
    )
