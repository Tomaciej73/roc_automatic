"""Odbiór rozliczonej sprzedaży i zakończonych szkoleń na podstawie bieżącego odczytu EU."""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from dataclasses import field as field_of

from rocbot.models import Offer, Receipt
from rocbot.policies import DAILY_MARGIN, priority_rank
from rocbot.protocol.names import (
    UUID,
    Any,
    BuildingDTO,
    BuildingIdDTO,
    CollectAcceptedTradeOfferRequest,
    CollectIncidentRequest,
    CollectTaskRequest,
    ContributeRequest,
    DailyBonusCollectRequest,
    ExpectedTaskProgressionDTO,
    FinishUpgradeRequest,
    InventoryUpdateDTO,
    InvestOnTechnologyRequest,
    MapEntry,
    ProductionCollectRequest,
    ProductionCollectType,
    ProductionDTO,
    ReceivedRewardDTO,
    RegionState,
    ResourceDTO,
    RewardsReceivedResponse,
    ReworkedWonderDTO,
    SolveIncidentRequest,
    SpawnIncidentInCityRequest,
    StartUpgradeRequest,
    TradeOfferCollectedDTO,
    TradeOfferDTO,
    TradeOfferSlotDTO,
    TradeOfferSlotsDTO,
    TradeOfferState,
    UnitRewardDTO,
    UnitSquadDTO,
    UnitStationedBuildingDTO,
    UnlockTechnologyRequest,
    UpgradeDTO,
    WonderProductionLocationDTO,
    WorkersPush,
)
from rocbot.protocol.schema import load
from rocbot.providers import market, production
from rocbot.providers.wire import (
    BARRACKS,
    FARM,
    HOME,
    SIDE_MESSAGES,
    STONEHENGE,
    WORKSHOP,
    Fields,
    daily_bonus,
    field,
    inventory,
    messages,
    productions,
    squad_mark,
    timestamp,
    trade_slots,
    unpack,
    wonder_production,
    worker_rows,
)
from rocbot.validation import ProtocolError

INFANTRY = "Building_BronzeAge_Barracks_Infantry_1"
UPGRADED = "Building_MinoanEra_Barracks_Infantry_1"
# Zapas na czas bez katalogu. Zwykle nazwę po ulepszeniu podaje katalog gry.
UPGRADES = {
    INFANTRY: UPGRADED,
    "Building_BronzeAge_Farm_Rural_3": "Building_MinoanEra_Farm_Rural_1",
}

OPERATIONS = {
    "collect_wonder": ("ResourceCollector", "production/collect-any-production"),
    "finish_upgrade": ("ConstructionManager", "building/finish-upgrade"),
    "reward": ("RewardManager", "daily-bonus/collect"),
    "collect_task": ("RewardManager", "taskpool/collect"),
    "upgrade": ("ConstructionManager", "building/start-upgrade"),
    "invest": ("ResearchManager", "technology/invest-on-technology"),
    "contribute": ("ResearchManager", "wonder/contribute"),
    "unlock": ("ResearchManager", "technology/unlock-technology"),
    "spawn_incident": ("IncidentManager", "incident/spawn"),
    "solve_incident": ("IncidentManager", "incident/solve"),
    "collect_incident": ("IncidentManager", "incident/collect"),
    "collect_sale": ("TradeManager", "trading/collect-accepted-offer"),
    "collect_units": ("ArmyManager", "production/collect-any-production"),
    "sell": ("TradeManager", "trading/create-offer"),
    "buy": ("TradeManager", "trading/accept-offer"),
}
UNITS = production.UNITS
# Operacje, których wynik widać wprost w stanie konta.
STATE_PROVES = frozenset(
    {"invest", "contribute", "unlock", "spawn_incident", "solve_incident", "collect_incident"}
    | {"sell", "buy"}
)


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
    # Własne oferty, także czekające na kupca: identyfikator -> (towar, ilość).
    posted: dict[str, tuple[str, int]] = field_of(default_factory=dict)
    # Uzupełnia market.prepare z katalogu i odczytu miasta.
    traders: tuple[str, ...] = ()
    # Puste miejsca, które już odpoczęły po poprzedniej sprzedaży.
    open: frozenset[int] = frozenset()
    rates: dict[str, int] = field_of(default_factory=dict)
    most: int = 0
    purse: int = 0
    listings: dict[str, market.Listing] = field_of(default_factory=dict)

    def summary(self):
        return dict(
            trade_slots=self.total, trade_free=len(self.free), trade_accepted=len(self.sales)
        )


def slots(raw):
    total = trade_slots(raw)
    book = next(Fields(row) for name, row in messages(raw) if name == "TradeOfferSlotsDTO")
    free = set()
    seen = set()
    sales, posted = {}, {}
    for entry in map(Fields, book.many(TradeOfferSlotsDTO.SLOTS)):
        position = entry.number(TradeOfferSlotDTO.SLOT)
        if (
            position >= total
            or position in seen
            or set(entry.items) - {TradeOfferSlotDTO.SLOT, TradeOfferSlotDTO.OFFER}
        ):
            raise ProtocolError("incomplete")
        seen.add(position)
        data = entry.one(TradeOfferSlotDTO.OFFER)
        if not data:
            free.add(position)
            continue
        record = Fields(data)
        goods = Fields(record.one(TradeOfferDTO.RESOURCE, default=b""))
        name = Fields(record.one(TradeOfferDTO.OFFER_ID, default=b"")).text(UUID.VALUE, b"")
        posted[name] = (
            goods.text(ResourceDTO.DEFINITION_ID, b""),
            goods.number(ResourceDTO.AMOUNT),
        )
        if (
            record.number(TradeOfferDTO.STATE) != TradeOfferState.ACCEPTED
            # Oferta widoczna tylko dla sojuszu ma dodatkowy znacznik.
            or set(record.items) - {TradeOfferDTO.IS_ALLIANCE_ONLY}
            != {
                TradeOfferDTO.OFFER_ID,
                TradeOfferDTO.RESOURCE,
                TradeOfferDTO.CREATED_AT,
                TradeOfferDTO.STATE,
                TradeOfferDTO.ACCEPTED_PLAYER,
            }
            or not record.one(TradeOfferDTO.ACCEPTED_PLAYER)
        ):
            continue
        ref = bytes(record.one(TradeOfferDTO.OFFER_ID))
        item = Fields(record.one(TradeOfferDTO.RESOURCE))
        if (
            not re.fullmatch(r"[a-fA-F0-9-]{36}", Fields(ref).text(UUID.VALUE))
            or set(Fields(ref).items) != {UUID.VALUE}
            or not re.fullmatch(r"[a-z0-9_]{1,100}", item.text(ResourceDTO.DEFINITION_ID))
            or not 0 < item.number(ResourceDTO.AMOUNT) < 2**31
        ):
            raise ProtocolError("incomplete")
        sale = Sale(
            ref, item.text(ResourceDTO.DEFINITION_ID), item.number(ResourceDTO.AMOUNT), position
        )
        if sale.key in sales:
            raise ProtocolError("duplicate")
        sales[sale.key] = sale
    return Slots(total, free, sales, posted)


def plain(operation, target, key, **extra):
    """Propozycja bez budynku. Klucz opisuje stan, w którym wolno ją wysłać raz."""
    digest = hashlib.sha256(":".join(map(str, (operation, target, *key))).encode()).hexdigest()
    values = dict(cost={}, workers=0, premium=False, purchase=False) | extra
    return Offer(operation=operation, target=target, request_id=digest, **values)


def points(state, account):
    """Punkty badań idą do pierwszego celu z kolejki, który jeszcze ich potrzebuje.

    Gdy na skrzynię cudu brakuje punktów, bot na nie czeka zamiast oddawać je dalszym celom.
    """
    have = state.resources.get("research_points", 0)
    have = max(0, have - account.reserves.get("research_points", 0))
    for target in account.points_to:
        wonders = [w for w in state.wonders if w.left and target in ("wonder", w.name)]
        if wonders and state.player:
            # Najpierw cud, któremu brakuje najmniej.
            row = min(wonders, key=lambda w: (w.left * w.price, w.name))
            if count := min(row.left, have // row.price):
                yield plain(
                    "contribute",
                    row.name,
                    (row.level, row.paid),
                    cost={"research_points": count * row.price},
                    quantity=count,
                )
            return
        open_studies = [
            s
            for s in state.research
            if s.points < s.cost.get("research_points", 0)
            and (
                target == s.name
                or target == "research"
                and priority_rank(account.research_priority, s.name) is not None
            )
        ]
        if open_studies and account.do_research:
            for study in open_studies if have else ():
                amount = min(have, study.cost.get("research_points", 0) - study.points)
                yield plain(
                    "invest",
                    study.name,
                    (study.points,),
                    cost={"research_points": amount},
                    quantity=amount,
                )
            return


def missing_regions(state, study):
    """Regiony, których gracz jeszcze nie zdobył. Bot nie walczy, więc musi to zrobić sam gracz."""
    known = state.campaign or {}
    return [name for name in study.regions if known.get(name) != RegionState.ACQUIRED]


def unlocks(state):
    """Odblokowanie badania, które ma już komplet punktów, za resztę kosztu."""
    for study in state.research:
        if study.points < study.cost.get("research_points", 0) or missing_regions(state, study):
            continue
        cost = {k: v for k, v in study.cost.items() if k != "research_points"}
        if cost.keys() <= state.resources.keys():
            balances = [state.resources[k] for k in sorted(cost)]
            yield plain("unlock", study.name, balances, cost=cost)


# Tyle trwa odliczanie do kolejnego incydentu w nagraniach. Katalog tej liczby nie podaje.
SPAWN_PERIOD = 5400


def incidents(state, now):
    waiting = False
    for row in state.incident_rows:
        done = row.started and row.duration and row.started + row.duration <= now
        if row.state == 2 or row.state == 1 and done:
            yield plain("collect_incident", row.name, (row.serial,), quantity=row.serial)
        elif row.state == 0 and (not row.gone or row.gone > now + 30):
            waiting = True
            if row.workers and row.duration:
                yield plain(
                    "solve_incident",
                    row.name,
                    (row.serial,),
                    quantity=row.serial,
                    workers=row.workers,
                    duration=row.duration,
                )
    if state.spawn_timer and state.city_serial and not waiting:
        periods = int(now - state.spawn_timer) // SPAWN_PERIOD
        if periods > 0:
            yield plain("spawn_incident", "incident", (state.spawn_timer, periods))


def upgrades(state, now):
    """Ulepszenia, na które pozwalają badania i odblokowane towary. Koszt sprawdzają reguły."""
    if state.production is None or state.assignments is None or state.workers is None:
        return
    grouped = production.jobs_by_building(state)
    for b in state.buildings:
        plan = b.upgrade
        if (
            not plan
            or not plan.cost
            or not plan.workers
            or not plan.duration
            or not b.level
            or b.upgrading
            or b.skin
            or not any(kind.fullmatch(b.name) for kind in (FARM, HOME, WORKSHOP, BARRACKS))
            or any((state.technologies or {}).get(name) != 2 for name in plan.research)
            or not set(plan.goods) <= set(state.unlocked_goods)
            or not plan.cost.keys() <= state.resources.keys()
        ):
            continue
        # Dom oddaje naliczone monety przy starcie. Pozostałe budynki najpierw kończą kolejkę.
        busy = grouped[b.uid] and not HOME.fullmatch(b.name)
        free_at = (state.worker_releases or {}).get(b.uid) if busy else None
        if busy and (not free_at or free_at <= now):
            continue
        key = (b.uid, b.name, b.level, *(state.resources[k] for k in sorted(plan.cost)))
        yield Offer(
            operation="upgrade",
            target=plan.to,
            uid=b.uid,
            recipe="Upgrade_" + b.name,
            level=b.level + 1,
            duration=plan.duration,
            workers=plan.workers,
            cost=plan.cost,
            available_at=free_at,
            request_id=production.request_key("upgrade", key, []),
            premium=False,
            purchase=False,
        )


def offers(state, account, book, now):
    if (
        state.stale
        or state.city != "City_Capital"
        or not {"food", "coins", "premium"} <= (state.resources or {}).keys()
    ):
        return
    if (
        account.collect_daily
        and state.daily_id
        and state.daily_next
        and now >= state.daily_next + DAILY_MARGIN
    ):
        # Nieudany odbiór można powtórzyć dopiero w następnym dniu bonusu.
        day = int(now - state.daily_next) // 86400
        key = f"daily:{state.daily_id}:{state.daily_time}:{day}".encode()
        yield Offer(
            operation="reward",
            target="daily_bonus",
            request_id=hashlib.sha256(key).hexdigest(),
            cost={},
            workers=0,
            premium=False,
            purchase=False,
        )
    if account.collect_tasks:
        for name, goal in (state.tasks_ready or {}).items():
            # Zadania wracają w kolejnych dniach z tym samym postępem.
            key = f"task:{name}:{int(now) // 86400}".encode()
            yield Offer(
                operation="collect_task",
                target=name,
                output=goal,
                request_id=hashlib.sha256(key).hexdigest(),
                cost={},
                workers=0,
                premium=False,
                purchase=False,
            )
    if account.start_upgrades:
        yield from upgrades(state, now)
    yield from points(state, account)
    if account.do_research:
        yield from unlocks(state)
    if account.solve_incidents:
        yield from incidents(state, now)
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
    yield from market.offers(state, account, book)
    grouped = production.jobs_by_building(state)
    for b in state.buildings:
        jobs = sorted(grouped[b.uid], key=lambda j: j.position)
        if b.upgrading:
            if (
                account.finish_upgrades
                and (after := (b.upgrade.to if b.upgrade else None) or UPGRADES.get(b.name))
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
                    target=after,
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
        target = production.unit_for(b, recipe)
        if not target or recipe.partition("_")[2] != b.name:
            continue
        # O gotowości mówi serwer. Niepełny oddział kończy się przed czasem z katalogu.
        done = [j for j in jobs if j.ready]
        if (
            not done
            or done != jobs[: len(done)]
            or any(
                j.recipe != recipe or not j.serial or j.position != i or j.ready is None
                for i, j in enumerate(jobs)
            )
        ):
            continue
        quantity = sum(j.quantity for j in done) if all(j.quantity for j in done) else None
        if quantity is not None and quantity >= 2**31:
            continue
        yield Offer(
            operation="collect_units",
            quantity=quantity,
            request_id=production.request_key("collect_units", target, done),
            target=target,
            uid=b.uid,
            recipe=recipe,
            level=b.level,
            expires_at=production.closes(jobs),
            cost={},
            workers=0,
            premium=False,
            purchase=False,
        )


def body(offer, ts, book, state=None, people=None):
    if offer.operation == "invest":
        # Pominięte invested_premium to zero klejnotów.
        return (
            field(InvestOnTechnologyRequest.TECHNOLOGY_DEFINITION_ID, offer.target.encode())
            + field(InvestOnTechnologyRequest.INVEST_AT, ts)
            + field(InvestOnTechnologyRequest.INVESTED_RESEARCH_POINTS, offer.quantity)
        )
    if offer.operation == "contribute":
        (row,) = (w for w in state.wonders if w.name == offer.target)
        return (
            field(ContributeRequest.OWNER_ID, state.player)
            + field(ContributeRequest.WONDER_DEFINITION_ID, row.name.encode())
            + field(ContributeRequest.CRATE_ID, row.crate.encode())
            + field(ContributeRequest.REQUESTED_AT, ts)
            + field(ContributeRequest.AMOUNT, offer.quantity)
        )
    if offer.operation == "unlock":
        return field(
            UnlockTechnologyRequest.TECHNOLOGY_DEFINITION_ID, offer.target.encode()
        ) + field(UnlockTechnologyRequest.UNLOCK_AT, ts)
    if offer.operation == "spawn_incident":
        return (
            field(SpawnIncidentInCityRequest.CITY_ID, state.city_serial)
            + field(SpawnIncidentInCityRequest.AMOUNT, 1)
            + field(SpawnIncidentInCityRequest.GET_AT, ts)
        )
    if offer.operation == "solve_incident":
        return (
            field(SolveIncidentRequest.ID, offer.quantity)
            + field(SolveIncidentRequest.STARTED_AT, ts)
            + b"".join(
                field(SolveIncidentRequest.RESERVED_WORKER_IDS, field(UUID.VALUE, w.encode()))
                for w in production.idle(offer, people)
            )
        )
    if offer.operation == "collect_incident":
        return field(CollectIncidentRequest.ID, offer.quantity) + field(
            CollectIncidentRequest.COLLECTED_AT, ts
        )
    if offer.operation == "collect_task":
        goal = b"".join(
            field(
                ExpectedTaskProgressionDTO.PROGRESS,
                field(MapEntry.KEY, part.encode()) + field(MapEntry.VALUE, amount),
            )
            for part, amount in offer.output.items()
        )
        return (
            field(CollectTaskRequest.ID, offer.target.encode())
            + field(CollectTaskRequest.COMPLETED_AT, ts)
            + field(CollectTaskRequest.EXPECTED_PROGRESS, goal)
        )
    if offer.operation == "upgrade":
        return (
            field(
                StartUpgradeRequest.BUILDING_ID,
                field(BuildingIdDTO.ID, field(UUID.VALUE, offer.uid.encode())),
            )
            + field(StartUpgradeRequest.STARTED_AT, ts)
            + b"".join(
                field(StartUpgradeRequest.RESERVED_WORKER_IDS, field(UUID.VALUE, w.encode()))
                for w in production.idle(offer, people)
            )
        )
    if offer.operation == "reward" and offer.target == "daily_bonus" and state and state.daily_id:
        return field(DailyBonusCollectRequest.DAILY_BONUS_ENTITY_ID, state.daily_id) + field(
            DailyBonusCollectRequest.ACTION_AT, ts
        )
    if offer.operation == "collect_wonder" and offer.target == "research_points":
        location = field(Any.TYPE_URL, b"type.googleapis.com/WonderProductionLocationDTO") + field(
            Any.VALUE, field(WonderProductionLocationDTO.DEFINITION_ID, STONEHENGE.encode())
        )
        return (
            field(ProductionCollectRequest.LOCATIONS, location)
            + field(ProductionCollectRequest.COLLECTED_AT, ts)
            + field(ProductionCollectRequest.TYPE, ProductionCollectType.BUILDING)
            + field(ProductionCollectRequest.RESOURCE_DEFINITION_IDS, b"research_points")
        )
    if offer.operation == "finish_upgrade" and offer.uid:
        return field(
            FinishUpgradeRequest.BUILDING_ID,
            field(BuildingIdDTO.ID, field(UUID.VALUE, offer.uid.encode())),
        ) + field(FinishUpgradeRequest.STARTED_AT, ts)
    if offer.operation == "collect_sale" and book and offer.request_id in book.sales:
        return field(CollectAcceptedTradeOfferRequest.COLLECTED_AT, ts) + field(
            CollectAcceptedTradeOfferRequest.OFFER_ID, book.sales[offer.request_id].ref
        )
    if offer.operation in ("sell", "buy"):
        return market.body(offer, ts, book)
    if offer.operation == "collect_units" and production.trains(offer.recipe):
        return (
            field(ProductionCollectRequest.LOCATIONS, production.location(offer.uid))
            + field(ProductionCollectRequest.COLLECTED_AT, ts)
            + field(ProductionCollectRequest.TYPE, ProductionCollectType.BUILDING)
        )
    raise ProtocolError("NOT_SUPPORTED")


def unit_rewards(raw, uid, previous=None):
    """Nagroda może łączyć przyrosty z kilku pozycji tego samego typu."""
    rewards, squads, marks = Counter(), Counter(), []
    positions = set()
    for name, payload in messages(raw):
        row = Fields(payload)
        if name == "RewardsReceivedResponse":
            if row.text(RewardsReceivedResponse.FEATURE) != "collect_production":
                raise ProtocolError("uncertain")
            for item in map(Fields, row.many(RewardsReceivedResponse.REWARDS)):
                kind, value = unpack(item.one(ReceivedRewardDTO.REWARD))
                reward = Fields(value)
                if kind != "UnitRewardDTO" or not reward.number(UnitRewardDTO.AMOUNT):
                    raise ProtocolError("uncertain")
                rewards[reward.text(UnitRewardDTO.UNIT)] += reward.number(UnitRewardDTO.AMOUNT)
        if name == "UnitSquadDTO":
            link = Fields(row.one(UnitSquadDTO.STATIONED_BUILDING))
            if (
                Fields(
                    Fields(link.one(UnitStationedBuildingDTO.BUILDING_ID)).one(BuildingIdDTO.ID)
                ).text(UUID.VALUE)
                != uid
                or not row.number(UnitSquadDTO.UNIT_ID)
                or not row.number(UnitSquadDTO.AMOUNT)
            ):
                raise ProtocolError("uncertain")
            position = str(link.number(UnitStationedBuildingDTO.SLOT))
            gained = row.number(UnitSquadDTO.AMOUNT) - (previous or {}).get(position, 0)
            if position in positions or gained <= 0:
                raise ProtocolError("uncertain")
            positions.add(position)
            squads[row.text(UnitSquadDTO.UNIT_DEFINITION_ID)] += gained
            marks.append(squad_mark(row))
    if not marks or len(set(marks)) != len(marks) or rewards != squads:
        raise ProtocolError("uncertain")
    return dict(squads), marks


def unit_checkpoint(offer, state):
    """Zachowaj stan sprzed wysłania. To punkt odniesienia, nie potwierdzenie."""
    missing = {"unit_check": True, "expected": None}
    if (
        state is None
        or state.city != "City_Capital"
        or state.production is None
        or {"squad_values", "production", "resources", "resources.premium"}.intersection(
            state.stale
        )
        or "premium" not in (state.resources or {})
        or state.squad_values is None
        or offer.uid not in state.squad_slots
    ):
        return missing
    b = next((b for b in state.buildings if b.uid == offer.uid), None)
    jobs = production.jobs_by_building(state)[offer.uid]
    ready = [j for j in jobs if j.ready]
    if (
        not b
        or production.unit_for(b, offer.recipe) != offer.target
        or not b.slots
        or b.upgrading
        or b.skin
        or b.level != offer.level
        or b.name != offer.recipe.partition("_")[2]
        or not ready
        or len(jobs) > b.slots
        or any(kind != offer.target for kind in state.squad_types.get(offer.uid, {}).values())
        or any(j.recipe != offer.recipe or not j.serial for j in jobs)
        or any(not j.quantity for j in ready)
        or production.request_key("collect_units", offer.target, ready) != offer.request_id
    ):
        return missing
    expected = sum(j.quantity for j in ready)
    if expected >= 2**31 or (offer.quantity is not None and expected != offer.quantity):
        return missing
    return dict(
        unit_check=True,
        expected=expected,
        slots=b.slots,
        remaining=sorted(j.serial for j in jobs if not j.ready),
        squads=state.squad_slots[offer.uid],
        previous_total=state.squad_values.get(offer.target, 0),
        premium=state.resources["premium"],
    )


def verify_unit_change(offer, proof, state):
    """Porównaj zlecenia i zmianę składu dokładnie tych samych koszar po nowym startup."""
    uid = offer.uid
    expected = proof.get("expected")
    if (
        not expected
        or state.stale
        or state.city != "City_Capital"
        or state.production is None
        or state.squad_values is None
        or (state.resources or {}).get("premium") != proof["premium"]
        or state.squad_values.get(offer.target, 0) - proof["previous_total"] != expected
    ):
        return None
    b = next((b for b in state.buildings if b.uid == uid), None)
    jobs = production.jobs_by_building(state)[uid]
    before = proof["squads"]
    after = state.squad_slots.get(uid)
    types = state.squad_types.get(uid, {})
    if (
        not b
        or production.unit_for(b, offer.recipe) != offer.target
        or b.upgrading
        or b.skin
        or b.name != offer.recipe.partition("_")[2]
        or b.level != offer.level
        or b.slots != proof["slots"]
        or any(not j.serial or j.recipe != offer.recipe for j in jobs)
        or sorted(j.serial for j in jobs) != proof["remaining"]
        or not after
        or len(after) > b.slots
        or not before.keys() <= after.keys()
        or any(
            types.get(pos) != offer.target or qty < before.get(pos, 0) for pos, qty in after.items()
        )
        or sum(after.values()) - sum(before.values()) != expected
    ):
        return None
    return Receipt(
        operation="collect_units",
        request_id=offer.request_id,
        outcome="confirmed",
        gained={offer.target: expected},
    )


def reply_counts(raw):
    """Liczby komunikatów o typach znanych ze schematu, bez treści i identyfikatorów."""
    try:
        counts = Counter(name for name, _ in messages(raw))
    except ProtocolError, UnicodeDecodeError:
        return {"undecodable": 1}
    known = load()["messages"]
    result = {key: value for key, value in counts.items() if key in known}
    if len(result) != len(counts):
        result["other"] = sum(counts.values()) - sum(result.values())
    return result


def evidence(raw, offer, state, book, people=None, ts=None):
    parts = [(name, payload) for name, payload in messages(raw) if name not in SIDE_MESSAGES]
    kinds = Counter(name for name, _ in parts)
    proof = {"previous": state.resources}
    if offer.operation in STATE_PROVES:
        # Skład tych odpowiedzi bywa różny. Nie może ubyć więcej niż koszt, a resztę
        # rozstrzyga następny pełny odczyt.
        if not parts or "premium" not in state.resources or production.overspent(raw, offer, state):
            raise ProtocolError("uncertain")
        points = next((s.points for s in state.research if s.name == offer.target), 0)
        wonder = next(((w.level, w.paid) for w in state.wonders if w.name == offer.target), None)
        return dict(**proof, points=points, wonder=wonder)
    if offer.operation == "collect_task":
        balances = {}
        for name, payload in parts:
            if name in ("InventoryDTO", "InventoryUpdateDTO"):
                balances.update(inventory(payload))
        if (
            not {"VoidResponse", "RewardsReceivedResponse"} <= kinds.keys()
            or "premium" not in state.resources
            or any(v < state.resources.get(k, 0) for k, v in balances.items())
        ):
            raise ProtocolError("uncertain")
        return proof
    if offer.operation == "upgrade":
        if kinds != Counter(["BuildingDTO", "WorkersPush", "InventoryUpdateDTO"]):
            raise ProtocolError("uncertain")
        rows = dict(parts)
        row = Fields(rows["BuildingDTO"])
        work = Fields(row.one(BuildingDTO.UPGRADE))
        targets = {field(UUID.VALUE, b.uid.encode()): b.uid for b in state.buildings}
        roster, _ = worker_rows(Fields(rows["WorkersPush"]).many(WorkersPush.WORKERS), targets)
        started = dict.fromkeys(production.idle(offer, people), offer.uid)
        balances = inventory(rows["InventoryUpdateDTO"])
        begin = timestamp(ts, ceil=True)
        if (
            not production.same_crew(roster, people | started, state.worker_releases)
            or Fields(Fields(row.one(BuildingDTO.ID)).one(BuildingIdDTO.ID)).text(UUID.VALUE)
            != offer.uid
            or work.text(UpgradeDTO.DEFINITION_ID) != offer.recipe
            or bytes(work.one(UpgradeDTO.STARTED_AT)) != ts
            or timestamp(work.one(UpgradeDTO.COMPLETE_AT), ceil=True) != begin + offer.duration
            or balances.keys() != offer.cost.keys()
            or any(
                not 0
                <= v - (state.resources[k] - offer.cost[k])
                <= (offer.cost[k] - 1 if k == "coins" else 0)
                for k, v in balances.items()
            )
        ):
            raise ProtocolError("uncertain")
        return dict(**proof, end=begin + offer.duration)
    if offer.operation == "reward":
        pushes = [payload for name, payload in parts if name == "DailyBonusPush"]
        daily = daily_bonus(pushes[0]) if len(pushes) == 1 else {}
        balances = {}
        for name, payload in parts:
            if name in ("InventoryDTO", "InventoryUpdateDTO"):
                balances.update(inventory(payload))
        if (
            not daily
            or daily.get("daily_id") != state.daily_id
            or daily["daily_time"] != timestamp(ts)
            or any(v < state.resources.get(k, 0) for k, v in balances.items())
        ):
            raise ProtocolError("uncertain")
        return dict(**proof, daily_id=state.daily_id, daily_time=daily["daily_time"])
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
            or Fields(Fields(rows["ReworkedWonderDTO"]).one(ReworkedWonderDTO.PRODUCTIONS)).one(
                ProductionDTO.STARTED_AT
            )
            != ts
            or set(balances) != {"research_points"}
            or balances["research_points"] <= state.resources["research_points"]
        ):
            raise ProtocolError("uncertain")
        return dict(**proof, job=job, balance=balances["research_points"])
    if offer.operation == "finish_upgrade":
        # Ulepszone koszary odsyłają też stacjonujące oddziały.
        kinds.pop("UnitSquadDTO", None)
        if kinds != Counter(["BuildingDTO", "WorkersPush"]):
            raise ProtocolError("uncertain")
        rows = dict(parts)
        row = Fields(rows["BuildingDTO"])
        before = next(b for b in state.buildings if b.uid == offer.uid)
        targets = {field(UUID.VALUE, b.uid.encode()): b.uid for b in state.buildings}
        roster, _ = worker_rows(Fields(rows["WorkersPush"]).many(WorkersPush.WORKERS), targets)
        if (
            not production.same_crew(roster, people, state.worker_releases)
            or Fields(Fields(row.one(BuildingDTO.ID)).one(BuildingIdDTO.ID)).text(UUID.VALUE)
            != offer.uid
            or row.text(BuildingDTO.DEFINITION_ID) != offer.target
            or row.number(BuildingDTO.LEVEL) != offer.level
            or BuildingDTO.UPGRADE in row.items
            # Dom zaczyna naliczać monety od razu po ulepszeniu.
            or any(
                p.text(ProductionDTO.DEFINITION_ID).partition("_")[2] != offer.target
                for p in productions(row)
            )
            or row.number(BuildingDTO.X) != before.x
            or row.number(BuildingDTO.Y) != before.y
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
        targets = {field(UUID.VALUE, b.uid.encode()): b.uid for b in state.buildings}
        roster, _ = worker_rows(Fields(rows["WorkersPush"]).many(WorkersPush.WORKERS), targets)
        if (
            not production.same_crew(roster, people, state.worker_releases)
            or len(list(Fields(rows["InventoryUpdateDTO"]).many(InventoryUpdateDTO.ENTRIES))) != 1
        ):
            raise ProtocolError("uncertain")
        balances = inventory(rows["InventoryUpdateDTO"])
        if (
            Fields(rows["TradeOfferCollectedDTO"]).one(TradeOfferCollectedDTO.OFFER_ID) != sale.ref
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
    kinds.pop("WorkersPush", None)
    if (
        set(kinds) != {"VoidResponse", "BuildingDTO", "RewardsReceivedResponse", "UnitSquadDTO"}
        or kinds["VoidResponse"] != 1
        or kinds["BuildingDTO"] != 1
        or kinds["UnitSquadDTO"] != len(jobs) - len(remaining)
    ):
        raise ProtocolError("uncertain")
    row = Fields(dict(parts)["BuildingDTO"])
    entries = productions(row)
    gains, marks = unit_rewards(raw, offer.uid, state.squad_slots.get(offer.uid))
    if (
        Fields(Fields(row.one(BuildingDTO.ID)).one(BuildingIdDTO.ID)).text(UUID.VALUE) != offer.uid
        or row.text(BuildingDTO.DEFINITION_ID) != offer.recipe.partition("_")[2]
        or row.number(BuildingDTO.LEVEL) != offer.level
        or sorted(j.number(ProductionDTO.ID) for j in entries) != remaining
        or any(j.text(ProductionDTO.DEFINITION_ID) != offer.recipe for j in entries)
        or set(gains) != {offer.target}
        or (offer.quantity is not None and gains[offer.target] != offer.quantity)
        or set(marks).intersection(state.squad_marks)
    ):
        raise ProtocolError("uncertain")
    return dict(**proof, remaining=remaining, marks=marks, gains=gains)


def verify(offer, proof, state, book):
    if offer.operation == "collect_units" and proof.get("unit_check"):
        return verify_unit_change(offer, proof, state)
    previous = proof["previous"]
    if offer.operation in STATE_PROVES:
        if (state.resources or {}).get("premium", -1) < previous["premium"]:
            return None
        if offer.operation in ("sell", "buy"):
            if not market.confirmed(offer, previous, state, book):
                return None
            bought = {offer.target: offer.quantity} if offer.operation == "buy" else {}
            return Receipt(
                operation=offer.operation,
                request_id=offer.request_id,
                outcome="confirmed",
                gained=bought,
            )
        known = (state.technologies or {}).get(offer.target) == 2
        points = next((s.points for s in state.research if s.name == offer.target), 0)
        rows = {row.serial: row for row in state.incident_rows}
        row = rows.get(offer.quantity)
        wonder = next(((w.level, w.paid) for w in state.wonders if w.name == offer.target), None)
        proven = {
            "contribute": bool(
                wonder
                and proof["wonder"]
                and (
                    wonder[0] > proof["wonder"][0]
                    or wonder[1] >= proof["wonder"][1] + offer.quantity
                )
            )
            if offer.operation == "contribute"
            else False,
            "invest": known or points >= proof["points"] + (offer.quantity or 0),
            "unlock": known,
            "spawn_incident": state.spawn_timer is not None,
            "solve_incident": bool(row and row.state),
            "collect_incident": state.incidents is not None and row is None,
        }[offer.operation]
        if not proven:
            return None
        return Receipt(
            operation=offer.operation,
            request_id=offer.request_id,
            outcome="confirmed",
            gained={},
        )
    if offer.operation == "collect_task":
        if (
            state.tasks_ready is None
            or offer.target in state.tasks_ready
            or (state.resources or {}).get("premium", 0) < previous["premium"]
        ):
            return None
        return Receipt(
            operation="collect_task", request_id=offer.request_id, outcome="confirmed", gained={}
        )
    if offer.operation == "upgrade":
        if (state.resources or {}).get("premium") != previous["premium"] or not any(
            b.uid == offer.uid
            and b.upgrading
            and b.upgrade_recipe == offer.recipe
            and b.upgrade_end == proof["end"]
            for b in state.buildings
        ):
            return None
        return Receipt(
            operation="upgrade",
            request_id=offer.request_id,
            outcome="confirmed",
            end=proof["end"],
        )
    if offer.operation == "reward":
        if (
            state.daily_id != proof["daily_id"]
            or state.daily_time != proof["daily_time"]
            or (state.resources or {}).get("premium", 0) < previous["premium"]
        ):
            return None
        # Skład nagrody zmienia się co dzień, więc nie doliczamy jej do statystyk.
        return Receipt(
            operation="reward", request_id=offer.request_id, outcome="confirmed", gained={}
        )
    if (
        state.stale
        or not state.resources
        or state.resources.get("premium") != previous["premium"]
        or any(state.resources.get(k, 0) < v for k, v in previous.items())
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
            # Punkty badań odnawiają się co godzinę, więc saldo może już być wyższe.
            or state.resources.get("research_points", 0) < proof["balance"]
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
