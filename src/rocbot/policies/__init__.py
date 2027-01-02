"""Reguły bezpieczeństwa dopuszczają jedną zmianę na pełny odczyt stanu."""

from rocbot.models import Offer, Snapshot


def expected_yield(building, base):
    return base * (100 + (building.bonus or 0)) // 100


def farm_yield(account, building, seconds, recipe=None):
    """Wartość orientacyjna z konfiguracji. Nie służy do rozliczania zbiorów."""
    if building.recipes:
        return next(
            (
                expected_yield(building, r.quantity)
                for r in building.recipes
                if r.name == recipe and r.duration == seconds and r.target == "food"
            ),
            None,
        )
    if building.recipe_issue or not seconds or seconds % 60 or "_Farm_Rural_" not in building.name:
        return None
    return account.farm_yields.get(building.level, {}).get(seconds // 60)


def priority_rank(priority, target):
    if priority == ("AUTO",):
        return 0
    return priority.index(target) if target in priority else None


def reserve_workers(a, operation):
    return (
        a.worker_reserve
        + (0 if operation in ("build", "upgrade") else a.building_workers)
        + (0 if operation == "train" else a.army_workers)
    )


def protected(a, state):
    result = a.reserves.copy()
    for module, operations, priority in (
        ("ConstructionManager", ("build", "upgrade"), a.construction_priority),
        ("ResearchManager", ("research",), a.research_priority),
    ):
        if module not in a.modules:
            continue
        options = [
            o
            for o in state.offers
            if o.operation in operations
            and priority_rank(priority, o.target) is not None
            and not o.premium
            and not o.purchase
        ]
        if options:
            planned = min(options, key=lambda o: priority_rank(priority, o.target))
            for key, amount in planned.cost.items():
                result[key] = result.get(key, 0) + amount
    return result


def fits(site, state, blocked):
    if (
        not state.expansions
        or site is None
        or any(not b.width or not b.height for b in state.buildings)
    ):
        return False
    if any(
        b.x < site.x + site.width
        and site.x < b.x + b.width
        and b.y < site.y + site.height
        and site.y < b.y + b.height
        for b in state.buildings
    ):
        return False
    return all(
        (x, y) not in blocked
        and any(e.x <= x < e.x + e.width and e.y <= y < e.y + e.height for e in state.expansions)
        for x in range(site.x, site.x + site.width)
        for y in range(site.y, site.y + site.height)
    )


def refusal(a, s: Snapshot, o: Offer, now):
    gems = o.premium or any(
        k.casefold() in {"gems", "premium", "diamonds", "gem"} and v for k, v in o.cost.items()
    )
    if (gems and not (a.mode == "simulate" and a.allow_gems)) or (
        o.purchase and not (a.mode == "simulate" and a.allow_purchases)
    ):
        return "premium_forbidden"
    if s.stale:
        return "incomplete"
    if (o.available_at and o.available_at > now) or (o.expires_at and o.expires_at <= now):
        return "expired_offer"
    if o.operation in (
        "bonus",
        "collect",
        "collect_wonder",
        "reward",
        "collect_units",
        "collect_sale",
        "finish_upgrade",
    ) and (o.workers or any(o.cost.values())):
        return "not_free"
    if o.workers and (s.workers is None or s.workers < o.workers + reserve_workers(a, o.operation)):
        return "workers"
    if a.spending != "AUTO" and any(v > a.spending.get(k, 0) for k, v in o.cost.items()):
        return "budget"
    locked = a.reserves if o.operation in ("research", "build", "upgrade") else protected(a, s)
    if any(v and v + locked.get(k, 0) > (s.resources or {}).get(k, 0) for k, v in o.cost.items()):
        return "resources"
    if o.technology and (s.technologies or {}).get(o.technology) != 2:
        return "requirements"
    if o.operation == "build" and not fits(o.site, s, set(a.blocked_tiles)):
        return "requirements"
    if o.operation == "train" and o.training_sizes:
        squads = s.squad_slots.get(o.uid)
        if (
            not a.empty_barracks
            or squads is None
            or o.limit is None
            or s.production is None
            or priority_rank(a.army_priority, o.target) is None
            or any(p.uid == o.uid for p in s.production)
            or sum(squads.values()) + o.quantity != o.limit
        ):
            return "requirements"
    elif o.operation == "train":
        if (
            o.limit is None
            or s.units is None
            or s.training is None
            or o.target not in s.units
            or o.target not in s.training
        ):
            return "incomplete"
        if s.units[o.target] + s.training[o.target] + o.quantity > o.limit:
            return "requirements"
    if o.operation == "battle":
        if (
            o.battle_type not in a.battle_limits
            or o.max_losses is None
            or o.max_losses > a.battle_limits[o.battle_type]
            or not o.attempts
            or not o.commander
            or o.commander not in (s.commanders or ())
        ):
            return "requirements"
    if o.operation == "alliance" and (
        o.target not in (s.alliance or ())
        or any(v > a.alliance_limits.get(k, 0) for k, v in o.cost.items())
    ):
        return "requirements"
    if o.operation in ("produce", "collect"):
        if (
            o.operation == "produce"
            and o.recipe
            and (
                priority_rank(a.production_priority, o.target) is None
                or not a.weights.get(o.target if o.target in {"food", "coins"} else "goods")
            )
        ):
            return "requirements"
        if (
            o.operation == "produce"
            and a.production_minutes
            and o.duration not in {minutes * 60 for minutes in a.production_minutes}
        ):
            return "requirements"
        if s.production is None:
            return "production_unknown"
        for uid in o.batch or [o.uid]:
            active = [p for p in s.production if p.uid == uid]
            if o.operation == "produce" and active:
                b = next(b for b in s.buildings if b.uid == uid)
                if (
                    not b.slots
                    or len(active) >= b.slots
                    or not o.recipe
                    or any(p.ready or p.recipe != o.recipe for p in active)
                ):
                    return "occupied"
            if o.operation == "collect":
                if o.batch:
                    from rocbot.providers.production import asset_for

                    building = next(b for b in s.buildings if b.uid == uid)

                    ready = any(
                        asset_for(building, p.recipe) == o.target
                        and (
                            p.ready
                            if o.target != "coins"
                            else (p.start and p.start + a.coin_interval <= now)
                        )
                        for p in active
                    )
                else:
                    ready = any(
                        p.end is not None
                        and p.end <= now
                        and p.name == o.target
                        and p.ready is not False
                        for p in active
                    )
                if not ready:
                    return "not_finished"
    return None


# Zapas na różnicę zegarów. Zbyt wczesny odbiór bonusu skończyłby się odmową.
DAILY_MARGIN = 60


def next_sync(a, state, now, ends=()):
    candidates = [now + a.sync_interval, *ends, *state.deadlines, state.worker_available_at]
    if "RewardManager" in a.modules:
        candidates.append(state.daily_next and state.daily_next + DAILY_MARGIN)
    candidates.extend(p.end for p in state.production or ())
    candidates.extend((state.worker_releases or {}).values())
    candidates.extend(o.available_at for o in state.offers)
    return max(now + a.min_interval, min(t for t in candidates if t is not None and t > now))
