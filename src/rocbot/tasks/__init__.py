"""Reguły wybierają tylko propozycje dostawcy. Nie tworzą żądań do gry."""

import asyncio
from collections import defaultdict
from itertools import combinations
from time import monotonic, time

from rocbot.logging import event
from rocbot.policies import protected, refusal, reserve_workers
from rocbot.providers import Pending
from rocbot.tasks.layout import footprint, improvement
from rocbot.validation import Temporary, receipt


class Manager:
    operations = ()
    priority = None

    def select(self, a, state):
        candidates = [o for o in state.offers if o.operation in self.operations]
        if self.priority:
            rank = {v: i for i, v in enumerate(getattr(a, self.priority))}
            candidates = sorted(
                (o for o in candidates if o.target in rank), key=lambda o: rank[o.target]
            )
        return candidates


class ResourceCollector(Manager):
    operations = ("collect",)


class ProductionManager(Manager):
    operations = ("produce",)
    priority = "production_priority"

    def score(self, a, state, o):
        b = next(b for b in state.buildings if b.uid == o.uid)
        stock = state.resources or {}
        needed = protected(a, state)
        category = o.target if o.target in ("coins", "food") else "goods"
        target = max(a.goals.get(o.target, 0), needed.get(o.target, 0))
        supply = stock.get(o.target, 0)
        passive = category == "coins" and any("_Home_" in p.name for p in state.production or ())
        deficit = max(0, target - supply) / max(1, target)
        cost = sum(v / max(1, stock.get(k, 0)) for k, v in o.cost.items())
        output = o.output.get(o.target)
        urgency = a.weights.get(category, 0) * (1 + deficit) / (1 + cost)
        if not output:
            return (urgency, 0, not passive, b.bonus or 0, b.level or 0)
        hourly = output * 3600 / o.duration * (1 + (b.bonus or 0) / 100)
        effective = o.workers or (state.assignments or {}).get(o.uid, 0)
        return (
            urgency * hourly / max(1, effective),
            hourly,
            not passive,
            b.bonus or 0,
            b.level or 0,
        )

    def select(self, a, state):
        candidates = super().select(a, state)
        return sorted(
            (
                o
                for o in candidates
                if a.weights.get(o.target if o.target in ("food", "coins") else "goods", 0)
            ),
            key=lambda o: self.score(a, state, o),
            reverse=True,
        )


class ConstructionManager(Manager):
    operations = ("build", "upgrade")
    priority = "construction_priority"

    def select(self, a, state):
        rank = {v: i for i, v in enumerate(a.construction_priority)}
        return sorted(
            super().select(a, state),
            key=lambda o: (
                rank[o.target],
                -sum(o.output.values()) / o.duration,
                sum(o.cost.values()),
            ),
        )


class ResearchManager(Manager):
    operations = ("research",)
    priority = "research_priority"


class ArmyManager(Manager):
    operations = ("train",)
    priority = "army_priority"


class CombatManager(Manager):
    operations = ("battle",)
    priority = "battle_priority"


class RewardManager(Manager):
    operations = ("reward",)

    def select(self, a, state):
        return super().select(a, state) if a.rewards else []


class BonusCodeManager(Manager):
    operations = ("bonus",)
    priority = "bonus_codes"


class AllianceManager(Manager):
    operations = ("alliance",)

    def select(self, a, state):
        return [
            o
            for o in super().select(a, state)
            if o.target in (state.alliance or ()) and (o.cost or (a.rewards and o.output))
        ]


class TradeManager(Manager):
    operations = ("trade",)

    def select(self, a, state):
        stock = state.resources or {}
        needs = protected(a, state)
        candidates = []
        for o in super().select(a, state):
            if not a.trade_limits.get(o.trade_type, 0) or not o.cost or not o.output:
                continue
            if (o.cost.keys() | o.output.keys()) - a.trade_rates.keys():
                continue
            if not all(
                stock.get(k, 0) - v >= max(a.goals.get(k, 0), needs.get(k, 0))
                for k, v in o.cost.items()
            ):
                continue
            if not any(
                stock.get(k, 0) < max(a.goals.get(k, 0), needs.get(k, 0)) and v
                for k, v in o.output.items()
            ):
                continue
            cost = sum(v * a.trade_rates[k] for k, v in o.cost.items())
            gain = sum(v * a.trade_rates[k] for k, v in o.output.items())
            if gain >= cost > 0:
                candidates.append((gain / cost, o))
        return [o for _, o in sorted(candidates, key=lambda row: row[0], reverse=True)]


class WorkerManager(Manager):
    def plan(self, a, state):
        available = max(0, (state.workers or 0) - reserve_workers(a, "produce"))
        selected = {}
        balance = (state.resources or {}).copy()
        if "ProductionManager" in a.modules:
            for o in ProductionManager().select(a, state):
                if (
                    o.uid in selected
                    or o.workers > available
                    or refusal(a, state.model_copy(update={"resources": balance}), o, time())
                ):
                    continue
                selected[o.uid] = o.workers
                available -= o.workers
                for k, v in o.cost.items():
                    balance[k] = balance.get(k, 0) - v
        return selected

    def analyze(self, a, state, store, key):
        if state.workers is None:
            return "NOT_SUPPORTED", {"reason": state.worker_issue or "unknown_workers"}
        return "analyzed", dict(
            available=state.workers,
            total=state.total_workers,
            assigned=state.assignments,
            queue=self.plan(a, state),
            reserve=reserve_workers(a, "produce"),
            usable=max(0, state.workers - reserve_workers(a, "produce")),
            next_free=min(
                (t for t in (state.worker_releases or {}).values() if t > time()),
                default=state.worker_available_at if not state.worker_releases else None,
            ),
        )


class StatisticsManager(Manager):
    def analyze(self, a, state, store, key):
        return "analyzed", dict(
            city=state.city,
            buildings=len(state.buildings),
            culture=sum(b.culture for b in state.buildings),
            collected=store.stats(key),
            hour=store.period(key, 3600),
            day=store.period(key, 86400),
            wins=store.battles(key).get("won", 0),
            defeats=store.battles(key).get("lost", 0),
            workers=state.workers,
            production=len(state.production) if state.production is not None else None,
        )


class CityOptimizer(Manager):
    """Oszacuj wpływ zamiany dwóch budynków o tych samych wymiarach na premię kultury."""

    def analyze(self, a, state, store, key):
        groups = defaultdict(list)
        targets = [b for b in state.buildings if b.full_at]
        if not targets:
            return "NOT_SUPPORTED", {"reason": "unknown_thresholds"}
        for b in targets:
            if b.swappable and b.width and b.height:
                groups[b.width, b.height].append(b)
        stats = dict(eligible=len(targets), full=sum(b.culture >= b.full_at for b in targets))
        blocked = set(a.blocked_tiles) if a else set()
        if state.expansions and (result := improvement(state, a, blocked)):
            return "estimate", {**stats, **result}
        best = 0
        for group in groups.values():
            for x, y in combinations(group, 2):
                if blocked and any(
                    blocked.intersection(footprint(b.x, b.y, b.width, b.height)) for b in (x, y)
                ):
                    continue
                before = (x.culture >= x.full_at) + (y.culture >= y.full_at)
                after = (x.culture >= y.full_at) + (y.culture >= x.full_at)
                if after - before > best:
                    best = after - before
                    stats.update(
                        suggest_swap=(x.uid, y.uid),
                        estimated_gain=best,
                        recommendation=f"Sprawdź zamianę {x.name} ({x.x}, {x.y}) z {y.name} ({y.x}, {y.y}).",
                    )
                    # Jedna zamiana może dać pełną premię najwyżej jednemu budynkowi.
                    # Inaczej oba progi musiałyby być jednocześnie wyższe od siebie.
                    if best == 1:
                        return "estimate", stats
        return "estimate", stats


MANAGERS = {
    cls.__name__: cls()
    for cls in (
        WorkerManager,
        StatisticsManager,
        CityOptimizer,
        ResourceCollector,
        ProductionManager,
        ConstructionManager,
        ResearchManager,
        ArmyManager,
        CombatManager,
        RewardManager,
        BonusCodeManager,
        AllianceManager,
        TradeManager,
    )
}


def settle(a, key, store, offer, raw, started, building=None, workers=None):
    result = receipt(raw, offer)
    store.confirm(key, offer, result)
    event(
        a,
        "tasks",
        offer.operation,
        result.outcome,
        elapsed=monotonic() - started,
        level="INFO" if result.outcome == "confirmed" else "WARNING",
        uid=offer.uid,
        building=getattr(building, "name", None),
        target=offer.target,
        level_now=getattr(building, "level", None),
        target_level=offer.level,
        cost=offer.cost,
        workers=offer.workers,
        available=workers,
        quantity=offer.quantity,
        end=result.end,
        battle=result.battle,
        losses=result.losses,
        gained=result.gained,
    )
    return result.end


async def run_modules(a, key, provider, state, store):
    buildings = {b.uid: b for b in state.buildings}
    ends = []
    changed = False
    for offer in store.unsettled(key):
        started = monotonic()
        proof = store.proof(key, offer)
        if proof is not None:
            raw = await provider.reconcile(offer.request_id, offer=offer, proof=proof)
        else:
            raw = await provider.reconcile(offer.request_id)
        if raw is None:
            event(a, "tasks", offer.operation, "unconfirmed", level="WARNING")
            raise Temporary(max(a.min_interval, min(a.sync_interval, 300)))
        ends.append(settle(a, key, store, offer, raw, started))
    for name in a.modules:
        manager = MANAGERS[name]
        started = monotonic()
        event(a, name, "task", "started", level="DEBUG")
        if not manager.operations:
            if isinstance(manager, CityOptimizer):
                result, info = await asyncio.to_thread(manager.analyze, a, state, None, key)
            else:
                result, info = manager.analyze(a, state, store, key)
            event(a, name, "task", result, elapsed=monotonic() - started, **info)
            continue
        if a.mode != "simulate" and not provider.capabilities.intersection(manager.operations):
            event(
                a,
                name,
                "task",
                "NOT_SUPPORTED",
                reason="provider_read_only",
                elapsed=monotonic() - started,
            )
            continue
        if changed:
            event(a, name, "task", "await_fresh_snapshot", level="DEBUG")
            continue
        reason = "no_authorized_offer"
        candidates = manager.select(a, state)
        event(
            a,
            name,
            "plan_actions",
            "analyzed",
            level="DEBUG",
            offers=sum(o.operation in manager.operations for o in state.offers),
            candidates=len(candidates),
        )
        for o in candidates:
            if a.mode != "simulate" and o.operation not in provider.capabilities:
                reason = "NOT_SUPPORTED"
                continue
            reason = refusal(a, state, o, time())
            if reason:
                missing = {
                    k: v - (state.resources or {}).get(k, 0)
                    for k, v in o.cost.items()
                    if v > (state.resources or {}).get(k, 0)
                }
                event(
                    a,
                    name,
                    o.operation,
                    "skipped",
                    reason=reason,
                    missing=missing,
                    available=state.workers,
                    required=o.workers,
                    target=o.target,
                )
                continue
            if o.operation == "trade" and store.count_trade(
                key, o.trade_type
            ) >= a.trade_limits.get(o.trade_type, 0):
                reason = "budget"
                continue
            if a.mode != "execute":
                event(
                    a,
                    name,
                    o.operation,
                    "simulated" if a.mode == "simulate" else "observed",
                    target=o.target,
                    workers=o.workers,
                    cost=o.cost,
                    quantity=o.quantity,
                )
                reason = None
                break
            if not store.reserve(key, o):
                reason = "duplicate"
                continue
            event(
                a,
                name,
                o.operation,
                "started",
                target=o.target,
                uid=o.uid,
                selection=manager.priority or "eligible",
            )
            # Po awarii, przekroczeniu limitu czasu lub błędnym potwierdzeniu zapis czeka na uzgodnienie.
            try:
                raw = await provider.execute(o)
            except (TimeoutError, Temporary) as exc:
                event(
                    a,
                    name,
                    o.operation,
                    "unconfirmed",
                    level="WARNING",
                    elapsed=monotonic() - started,
                )
                raise Temporary(max(a.min_interval, getattr(exc, "delay", 0))) from exc
            if isinstance(raw, Pending):
                store.stage(key, o, raw.proof)
                event(
                    a,
                    name,
                    o.operation,
                    "await_fresh_snapshot",
                    target=o.target,
                    count=len(o.batch) or 1,
                )
                return [time() + a.min_interval]
            ends.append(settle(a, key, store, o, raw, started, buildings.get(o.uid), state.workers))
            if len(state.offers) > 1:
                ends.append(time() + a.min_interval)
            changed = True
            break
        if not changed and reason:
            event(a, name, "task", "skipped", reason=reason, elapsed=monotonic() - started)
    return [end for end in ends if end is not None]
