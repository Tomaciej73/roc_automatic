"""Reguły wybierają tylko propozycje dostawcy. Nie tworzą żądań do gry."""

import asyncio
from collections import defaultdict
from itertools import combinations
from time import monotonic, time

from rocbot.logging import event
from rocbot.policies import (
    expected_yield,
    handover,
    lasting,
    priority_rank,
    protected,
    refusal,
    reserve_workers,
    shortages,
    staffing,
    urgency,
)
from rocbot.providers import Pending
from rocbot.providers.collections import missing_regions
from rocbot.tasks.layout import footprint, improvement
from rocbot.validation import Declined, SessionExpired, Temporary, Unexplained, receipt

# Tyle klient gry czeka na odpowiedź. Wcześniejszy odczyt mógłby jeszcze nie pokazać skutku.
REPLY_LIMIT = 300
# Tyle zapisów z rzędu może wrócić do planu po odmowie sesji. Każdy oznacza nowe logowanie.
SESSION_REFUSALS = 2
# Odmówione zlecenie wraca do planu po tym czasie. Seria odmów oznacza zmianę w grze i pauzę.
REFUSED_FOR = 6 * 3600
REFUSALS = 10


class Manager:
    operations = ()
    priority = None

    def select(self, a, state):
        candidates = [o for o in state.offers if o.operation in self.operations]
        if self.priority:
            priority = getattr(a, self.priority)
            if self.priority != "bonus_codes" and priority == ("AUTO",):
                return candidates
            rank = {v: i for i, v in enumerate(priority)}
            candidates = sorted(
                (o for o in candidates if o.target in rank), key=lambda o: rank[o.target]
            )
        return candidates


class ResourceCollector(Manager):
    operations = ("collect", "collect_wonder")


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
        if a.production_priority == ("AUTO",) and output:
            # Najpierw to, czego najbardziej brakuje na ulepszenia i wojsko.
            hourly = expected_yield(b, output) * 3600 / o.duration
            people = o.workers or (state.assignments or {}).get(o.uid, 0)
            return (
                urgency(shortages(state), o.target),
                hourly / max(1, people),
                0,
                b.bonus or 0,
                b.level or 0,
            )
        weight = a.weights.get(category, 0) * (1 + deficit) / (1 + cost)
        if not output:
            return (weight, 0, not passive, b.bonus or 0, b.level or 0)
        hourly = expected_yield(b, output) * 3600 / o.duration
        effective = o.workers or (state.assignments or {}).get(o.uid, 0)
        return (
            weight * hourly / max(1, effective),
            hourly,
            not passive,
            b.bonus or 0,
            b.level or 0,
        )

    def select(self, a, state):
        candidates = super().select(a, state)
        task, held = staffing(a, state, time())
        if task:
            # Nowe zlecenia nie mogą zabrać ludzi, na których czeka ważniejsze zadanie.
            # Kto zostaje ponad jego obsadę, pracuje normalnie.
            needed = task.workers + reserve_workers(a, task.operation)
            spare = float("inf") if task.available_at else (state.workers or 0) - needed
            candidates = [
                o
                for o in candidates
                if o.uid not in held
                and not (o.operation == "produce" and o.workers and o.workers > spare)
            ]
        if not task and a.production_priority == ("AUTO",):
            lacking = shortages(state)
            now = time()
            held, waiting = handover(a, state, lacking, now)

            def fits(o):
                # Kto czeka na resztę obsady, może w tym czasie skończyć krótsze zlecenie.
                if not waiting or not o.workers or urgency(lacking, o.target) >= waiting[0]:
                    return True
                return now + o.duration * o.copies <= waiting[1]

            candidates = [o for o in candidates if o.uid not in held and fits(o)]
        if a.production_priority == ("AUTO",):
            candidates = lasting(a, state, candidates)
        durations = [m * 60 for m in a.production_minutes]
        return sorted(
            (
                o
                for o in candidates
                if a.weights.get(o.target if o.target in ("food", "coins") else "goods", 0)
                and (not durations or o.duration in durations)
            ),
            key=lambda o: (
                -(durations.index(o.duration) if durations else 0),
                self.score(a, state, o),
            ),
            reverse=True,
        )


class ConstructionManager(Manager):
    operations = ("build", "upgrade", "finish_upgrade")
    priority = "construction_priority"

    def select(self, a, state):
        done = [o for o in state.offers if o.operation == "finish_upgrade" and a.finish_upgrades]
        planned = [o for o in super().select(a, state) if o.operation != "finish_upgrade"]
        # Gdy na nic nie stać, w dzienniku wystarczy najbliższy cel.
        now = time()
        planned = [o for o in planned if not refusal(a, state, o, now)] or planned
        army = staffing(a, state, now)[0]
        if army and army.operation == "train":
            planned = [o for o in planned if o.operation != "upgrade"]
        return done + sorted(
            planned,
            key=lambda o: (
                priority_rank(a.construction_priority, o.target),
                -sum(o.output.values()) / o.duration,
                sum(o.cost.values()),
            ),
        )


class ResearchManager(Manager):
    operations = ("research", "invest", "contribute", "unlock")
    priority = "research_priority"

    def select(self, a, state):
        """Najpierw odblokowanie, potem badanie już zaczęte, a na końcu najtańsze."""
        # Cel punktów wybrała już kolejka punkty_badań.
        points_first = [o for o in state.offers if o.operation in ("contribute", "invest")]
        points = {s.name: (not s.points, s.cost["research_points"]) for s in state.research}
        chosen = [
            o
            for o in super().select(a, state)
            if o.operation != "invest" and o.operation != "contribute"
        ]
        return sorted(
            points_first + chosen,
            key=lambda o: (o.operation != "unlock", points.get(o.target, (True, 0))),
        )


class ArmyManager(Manager):
    operations = ("train", "collect_units")
    priority = "army_priority"

    def select(self, a, state):
        done = [o for o in state.offers if o.operation == "collect_units" and a.collect_units]
        return done + [o for o in super().select(a, state) if o.operation == "train"]


class CombatManager(Manager):
    operations = ("battle",)
    priority = "battle_priority"


class RewardManager(Manager):
    operations = ("reward", "collect_task")

    def select(self, a, state):
        return [
            o
            for o in super().select(a, state)
            if (
                a.collect_tasks
                if o.operation == "collect_task"
                else a.collect_daily
                if o.target == "daily_bonus"
                else a.rewards
            )
        ]


class BonusCodeManager(Manager):
    operations = ("bonus",)
    priority = "bonus_codes"


class IncidentManager(Manager):
    operations = ("collect_incident", "solve_incident", "spawn_incident")


class AllianceManager(Manager):
    operations = ("alliance",)

    def select(self, a, state):
        return [
            o
            for o in super().select(a, state)
            if o.target in (state.alliance or ()) and (o.cost or (a.rewards and o.output))
        ]


class TradeManager(Manager):
    operations = ("collect_sale", "buy", "sell")

    def select(self, a, state):
        """Zapłata zwalnia miejsce, zakup uzupełnia brak, na końcu sprzedaż nadwyżki."""
        limits = a.trade_limits
        return sorted(
            (
                o
                for o in super().select(a, state)
                if (
                    a.collect_sales
                    if o.operation == "collect_sale"
                    else limits == "AUTO" or limits.get(o.trade_type)
                )
            ),
            key=lambda o: self.operations.index(o.operation),
        )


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
        IncidentManager,
        AllianceManager,
        TradeManager,
    )
}


def settle(a, key, store, offer, raw, started, building=None, workers=None, **details):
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
        **details,
    )
    return result.end


def needs(state, lacking):
    """Najbliższe braki do dziennika: surowiec, ilość, cel i czy miasto umie go wytworzyć."""
    made = {r.target for b in state.buildings for r in b.recipes if r.target != "units"}
    rows = sorted(lacking.items(), key=lambda row: (row[1][0], -row[1][2], row[0]))
    return [
        dict(
            item=name,
            missing=missing,
            goal=goal,
            made=name in made,
            market=name in state.tradable,
        )
        for name, (_, missing, _, goal) in rows[:5]
    ]


def report_worker_skips(a, state, groups):
    for (required, target), uids in groups.items():
        event(
            a,
            "ProductionManager",
            "produce",
            "skipped",
            reason="workers",
            available=state.workers,
            required=required,
            reserve=reserve_workers(a, "produce"),
            target=target,
            variants=len(uids),
            buildings=len(set(uids)),
        )
    groups.clear()


def reply_deadline(a, key, store, offer):
    """Do kiedy może przyjść odpowiedź. Zamiar powstaje przed przerwą między żądaniami."""
    sent = store.sent(key, offer)
    if store.refused_before(key, offer, time() - sent + 1):
        # Serwer już odpowiedział, więc nie ma na co czekać.
        return sent
    return sent + a.min_interval + REPLY_LIMIT


def verdict(a, key, provider, store, offer, state, read_at):
    """Rozlicz zapis bez potwierdzenia według stanu odczytanego po czasie na odpowiedź.

    Zlecenie nie jest wysyłane drugi raz, a zysk nie jest naliczany. Brak wyniku oznacza,
    że jest za wcześnie albo z odczytu nie da się tego ustalić.
    """
    if (
        read_at < reply_deadline(a, key, store, offer)
        or offer.operation not in provider.capabilities
        or state.production is None
        or not state.resources
    ):
        return None
    offered = any(o.request_id == offer.request_id for o in state.offers)
    return dict(
        request_id=offer.request_id,
        operation=offer.operation,
        outcome="rejected" if offered else "unknown",
    )


async def run_modules(a, key, provider, state, store, read_at):
    """Rozlicz zaległe zapisy i wykonaj moduły. read_at to początek odczytu stanu."""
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
        details = {}
        if raw is None:
            raw = verdict(a, key, provider, store, offer, state, read_at)
            if offer.operation == "collect_units":
                slots = state.squad_slots.get(offer.uid)
                details = dict(
                    expected=(proof or {}).get("expected", offer.quantity),
                    before=sum(proof["squads"].values()) if proof and "squads" in proof else None,
                    after=sum(slots.values()) if slots is not None else None,
                    jobs=sum(j.uid == offer.uid for j in state.production)
                    if state.production is not None
                    else None,
                )
            if raw is None:
                # Udany odczyt z nierozliczonym zapisem nie jest błędem logowania.
                # Blokada zapisów pozostaje, następna próba wykonuje tylko odczyt.
                event(a, "tasks", offer.operation, "unconfirmed", level="WARNING", **details)
                deadline = reply_deadline(a, key, store, offer)
                # Po tym czasie częstsze odczyty niczego już nie wyjaśnią.
                return [max(deadline, time() + a.min_interval)] if read_at < deadline else []
        ends.append(settle(a, key, store, offer, raw, started, **details))
        if offer.operation == "collect_units" and proof and proof.get("unit_check"):
            return [time() + a.min_interval]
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
        if (
            manager.priority
            and not getattr(a, manager.priority)
            and not (name == "ArmyManager" and a.collect_units)
            and not (name == "ConstructionManager" and a.finish_upgrades)
        ):
            event(
                a,
                name,
                "task",
                "skipped",
                reason="missing_codes" if manager.priority == "bonus_codes" else "empty_priority",
                selection=manager.priority,
            )
            continue
        if a.mode != "simulate" and not provider.capabilities.intersection(manager.operations):
            event(
                a,
                name,
                "task",
                "NOT_SUPPORTED",
                reason="daily_read_only" if name == "RewardManager" else "provider_read_only",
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
        worker_skips = defaultdict(list)
        for o in candidates:
            if a.mode != "simulate" and o.operation not in provider.capabilities:
                reason = "NOT_SUPPORTED"
                continue
            reason = refusal(a, state, o, time())
            if reason:
                if reason == "workers" and o.operation == "produce":
                    worker_skips[o.workers, o.target].append(o.uid)
                    continue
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
                    reserve=reserve_workers(a, o.operation),
                    target=o.target,
                )
                continue
            if (
                o.trade_type
                and a.trade_limits != "AUTO"
                and store.count_trade(key, o.trade_type) >= a.trade_limits.get(o.trade_type, 0)
            ):
                reason = "budget"
                continue
            report_worker_skips(a, state, worker_skips)
            if a.mode != "execute":
                event(
                    a,
                    name,
                    o.operation,
                    "simulated" if a.mode == "simulate" else "observed",
                    target=o.target,
                    workers=o.workers,
                    duration=o.duration,
                    cost=o.cost,
                    quantity=o.quantity,
                    level_now=o.level,
                    recipe=o.recipe,
                )
                reason = None
                break
            if store.refused_before(key, o, REFUSED_FOR):
                reason = "refused_before"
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
                duration=o.duration,
                workers=o.workers,
                quantity=o.quantity,
                level_now=o.level,
                recipe=o.recipe,
                cost=o.cost,
                selection=manager.priority or "eligible",
            )
            # Po awarii, przekroczeniu limitu czasu lub błędnym potwierdzeniu zapis czeka na uzgodnienie.
            # Jawna odmowa serwera oznacza, że zlecenie nie weszło, i nie wymaga uzgodnienia.
            refused = dict(request_id=o.request_id, operation=o.operation, outcome="rejected")
            try:
                raw = await provider.execute(o)
            except SessionExpired:
                if store.session_refusals(key) < SESSION_REFUSALS:
                    store.release(key, o, "session_refused")
                else:
                    settle(a, key, store, o, refused, started, buildings.get(o.uid), state.workers)
                raise
            except Declined as exc:
                settle(a, key, store, o, refused, started, buildings.get(o.uid), state.workers)
                # Odmowa dotyczy jednego zlecenia. Konto pracuje dalej, chyba że odmów jest seria.
                if store.declined(key, o) >= REFUSALS:
                    raise
                event(a, name, o.operation, "declined", level="WARNING", reason=str(exc))
                return [time() + a.min_interval]
            except Unexplained:
                # Jedna niejasna odmowa nie wstrzymuje reszty konta.
                store.unexplained(key, o)
                event(a, name, o.operation, "unconfirmed", level="WARNING", target=o.target)
                return [time() + a.min_interval]
            except (TimeoutError, Temporary) as exc:
                if getattr(exc, "refused", False):
                    store.release(key, o)
                    raise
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
        report_worker_skips(a, state, worker_skips)
        if name == "ResearchManager" and not changed:
            for study in state.research:
                ready = study.points >= study.cost.get("research_points", 0)
                if ready and (places := missing_regions(state, study)):
                    event(a, name, "unlock", "region_needed", target=study.name, regions=places)
        if name == "ProductionManager" and not changed and a.production_priority == ("AUTO",):
            if lacking := shortages(state):
                event(a, name, "needs", "analyzed", needs=needs(state, lacking))
        if not changed and reason and not (name == "ProductionManager" and reason == "workers"):
            if reason == "no_authorized_offer":
                event(a, name, "task", "nothing", elapsed=monotonic() - started)
            else:
                event(a, name, "task", "skipped", reason=reason, elapsed=monotonic() - started)
    return [end for end in ends if end is not None]
