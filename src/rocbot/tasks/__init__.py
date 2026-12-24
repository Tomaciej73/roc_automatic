"""Reguły wybierają tylko propozycje dostawcy. Nie tworzą żądań do gry."""

from collections import defaultdict
from itertools import combinations
from time import monotonic, time

from rocbot.logging import event
from rocbot.policies import refusal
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


class ConstructionManager(Manager):
    operations = ("build", "upgrade")
    priority = "construction_priority"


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


class WorkerManager(Manager):
    def analyze(self, a, state, store, key):
        if state.workers is None:
            return "NOT_SUPPORTED", {"reason": "unknown_workers"}
        return "analyzed", dict(
            available=state.workers,
            reserve=a.worker_reserve,
            usable=max(0, state.workers - a.worker_reserve),
            next_free=state.worker_available_at,
        )


class StatisticsManager(Manager):
    def analyze(self, a, state, store, key):
        return "analyzed", dict(
            city=state.city,
            buildings=len(state.buildings),
            culture=sum(b.culture for b in state.buildings),
            collected=store.stats(key),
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
        best = 0
        for group in groups.values():
            for x, y in combinations(group, 2):
                before = (x.culture >= x.full_at) + (y.culture >= y.full_at)
                after = (x.culture >= y.full_at) + (y.culture >= x.full_at)
                if after - before > best:
                    best = after - before
                    stats.update(suggest_swap=(x.uid, y.uid), estimated_gain=best)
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
        raw = await provider.reconcile(offer.request_id)
        if raw is None:
            event(a, "tasks", offer.operation, "unconfirmed", level="WARNING")
            raise Temporary(a.sync_interval)
        ends.append(settle(a, key, store, offer, raw, started))
        changed = True
    for name in a.modules:
        manager = MANAGERS[name]
        started = monotonic()
        event(a, name, "task", "started")
        if not manager.operations:
            result, info = manager.analyze(a, state, store, key)
            event(a, name, "task", result, elapsed=monotonic() - started, **info)
            continue
        if not provider.capabilities.intersection(manager.operations):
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
        for o in manager.select(a, state):
            if o.operation not in provider.capabilities:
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
            ends.append(settle(a, key, store, o, raw, started, buildings.get(o.uid), state.workers))
            changed = True
            break
        if not changed:
            event(a, name, "task", "skipped", reason=reason, elapsed=monotonic() - started)
    return [end for end in ends if end is not None]
