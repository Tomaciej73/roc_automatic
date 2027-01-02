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
        "collect_task",
        "collect_units",
        "collect_sale",
        "finish_upgrade",
    ) and (o.workers or any(o.cost.values())):
        return "not_free"
    if o.workers and (s.workers is None or s.workers < o.workers + reserve_workers(a, o.operation)):
        return "workers"
    # O punktach badań decyduje kolejka punkty_badań, więc nie potrzebują osobnego limitu.
    limited = {k: v for k, v in o.cost.items() if k != "research_points"}
    if a.spending != "AUTO" and any(v > a.spending.get(k, 0) for k, v in limited.items()):
        return "budget"
    # Szkolenie i produkcja z katalogu nie czekają, aż uzbiera się na ulepszenie.
    own = (
        o.operation
        in (
            "research",
            "invest",
            "contribute",
            "unlock",
            "build",
            "upgrade",
            "train",
        )
        or o.output
    )
    locked = a.reserves if own else protected(a, s)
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


def staffing(a, state, now):
    """Zadanie czekające na ludzi i budynki, których kolejek nie warto teraz uzupełniać.

    Kolejność: wojsko, ulepszenia, produkcja. Kolejki produkcji kończą się najpóźniej jak trzeba:
    wystarczy zwolnić tyle osób, ilu brakuje, zaczynając od budynków kończących najwcześniej.
    """
    waiting = None
    # Sprawdź wszystko poza ludźmi. Zadanie, na które nas nie stać, nie może wstrzymywać produkcji.
    staffed = state.model_copy(update={"workers": 10**6})
    for module, operation in (
        ("ArmyManager", "train"),
        ("IncidentManager", "solve_incident"),
        ("ConstructionManager", "upgrade"),
    ):
        if module not in a.modules:
            continue
        offers = [
            o
            for o in state.offers
            if o.operation == operation
            and (
                operation == "solve_incident"
                or priority_rank(
                    a.army_priority if operation == "train" else a.construction_priority, o.target
                )
                is not None
            )
        ]
        ready = [o for o in offers if refusal(a, staffed, o, now) is None]
        if ready:
            first = min(ready, key=lambda o: (o.workers, sum(o.cost.values())))
            missing = first.workers + reserve_workers(a, operation) - state.workers
            if missing <= 0:
                return first, set()
            held, freed = set(), 0
            releases = state.worker_releases or {}
            for uid in sorted(releases, key=lambda uid: (releases[uid], uid)):
                held.add(uid)
                freed += (state.assignments or {}).get(uid, 0)
                if freed >= missing:
                    return first, held
            continue
        later = [
            o
            for o in offers
            if o.available_at
            and o.available_at > now
            and refusal(a, staffed, o.model_copy(update={"available_at": None}), now) is None
        ]
        if later and waiting is None:
            waiting = min(later, key=lambda o: (sum(o.cost.values()), o.available_at))
    return (waiting, {waiting.uid}) if waiting else (None, set())


def plans(state):
    """Koszty z katalogu jako (krok, koszt, cel): wojsko, to co dostępne, potem dalsze badania."""
    steps = {r.name: r.step for r in (*state.research, *state.research_later)}
    known = state.technologies or {}
    rows = [
        (r.step, {k: v for k, v in r.cost.items() if k != "research_points"}, r.name)
        for r in (*state.research, *state.research_later)
    ]
    for b in state.buildings:
        rows += [
            (0, {k: v * (b.slots or 1) for k, v in r.cost.items()}, r.unit)
            for r in b.recipes
            if r.unit and r.cost
        ]
        plan = b.upgrade
        if not plan or not plan.cost or not set(plan.goods) <= set(state.unlocked_goods):
            continue
        waits = [0 if known.get(name) == 2 else steps.get(name) for name in plan.research]
        if None not in waits:
            rows.append((max(waits, default=0) + 1, plan.cost, plan.to))
    return sorted(rows, key=lambda row: (row[0], row[2]))


def needed(state):
    """Ile każdego surowca potrzeba razem na wszystkie znane plany."""
    total = {}
    for _, cost, _ in plans(state):
        for name, amount in cost.items():
            total[name] = total.get(name, 0) + amount
    return total


def shortages(state):
    """Czego i na co zabraknie najwcześniej: surowiec -> (krok, brakująca ilość, część, cel).

    Koszty z katalogu sumują się w kolejności: wojsko, to co dostępne teraz, a potem kolejne
    kroki badań razem z ulepszeniami, które odblokują.
    """
    total, result = {}, {}
    for step, cost, purpose in plans(state):
        for name, amount in cost.items():
            total[name] = total.get(name, 0) + amount
            missing = total[name] - (state.resources or {}).get(name, 0)
            if missing > 0:
                first = result.get(name, (step, 0, 0, purpose))
                if first[0] == step:
                    result[name] = (step, missing, missing / total[name], first[3])
    return result


def urgency(lacking, name):
    """Im bliższy krok i większa brakująca część, tym pilniej. Bez braku na końcu.

    Żywność zużywa każda praca, więc wyprzedza towary, których jest już dość.
    """
    row = lacking.get(name)
    return (-row[0], row[2]) if row else (-98 if name == "food" else -99, 0)


def lasting(a, state, options):
    """Kolejka ma wystarczyć do następnego odczytu, jeśli budynek ma taką recepturę."""
    slots = {b.uid: b.slots or 0 for b in state.buildings}

    def long(o):
        return o.duration * slots[o.uid] >= a.sync_interval

    places = {o.uid for o in options if long(o)}
    return [o for o in options if o.uid not in places or not o.workers or long(o)]


def worth(a, lacking, building, target, duration, quantity, people):
    """Wartość zlecenia: kolejność czasów z ustawień, pilność, plon na godzinę i osobę."""
    durations = [m * 60 for m in a.production_minutes]
    rank = durations.index(duration) if duration in durations else len(durations)
    hourly = expected_yield(building, quantity) * 3600 / duration
    return (-rank, *urgency(lacking, target), hourly / max(1, people))


def handover(a, state, lacking, now):
    """Kolejki, których nie uzupełniać, bo ludzie przydadzą się lepiej gdzie indziej.

    Kolejka dobiega końca, gdy jej budynek ma lepszą recepturę, gdy ludzi potrzebuje pilniejszy
    towar albo gdy inny budynek da z tej samej obsady więcej tego samego.
    Drugi wynik mówi, czy bot czeka na ludzi: pilność towaru, na który czekają, i do kiedy.
    """
    from rocbot.providers.production import asset_for, offers

    if state.production is None or state.workers is None:
        return set(), None
    queues = {}
    for p in state.production:
        queues.setdefault(p.uid, p.recipe)
    places = {b.uid: b for b in state.buildings}
    # Co dałoby się zlecić przy pustych kolejkach i wolnych ludziach, z limitami i rezerwami.
    free = {"workers": 10**6, "production": [], "assignments": {}, "worker_releases": {}}
    staffed = state.model_copy(update=free)
    options = [
        o
        for o in offers(staffed, a, now)
        if o.operation == "produce" and o.workers and refusal(a, staffed, o, now) is None
    ]
    best = {}
    for o in lasting(a, state, options):
        quantity = o.output.get(o.target, 0)
        value = worth(a, lacking, places[o.uid], o.target, o.duration, quantity, o.workers)
        best[o.uid] = max((value, o.workers, o.target), best.get(o.uid, ((),)))
    # Wartość trwających kolejek, o ile katalog zna ich recepturę.
    running = {}
    for uid, name in queues.items():
        b = places.get(uid)
        r = next((r for r in b.recipes if r.name == name), None) if b else None
        if r and r.workers and r.duration and r.quantity and asset_for(b, name):
            value = worth(a, lacking, b, r.target, r.duration, r.quantity, r.workers)
            running[uid] = (value, r.target)
    # Ten sam budynek może robić coś pilniejszego albo szybciej.
    held = {uid for uid, row in best.items() if uid in running and row[0] > running[uid][0]}
    idle = sorted((row for uid, row in best.items() if uid not in queues), reverse=True)
    if not idle:
        return held, None
    spare = state.workers - reserve_workers(a, "produce")
    crews = state.assignments or {}
    releases = state.worker_releases or {}
    _, people, target = max(idle, key=lambda row: urgency(lacking, row[2]))
    wanted, missing = urgency(lacking, target), people - spare
    if missing <= 0:
        return held, None
    chosen = set()
    for uid in sorted(releases, key=lambda uid: (releases[uid], uid)):
        if uid in queues and uid in places:
            if urgency(lacking, asset_for(places[uid], queues[uid])) < wanted:
                chosen.add(uid)
                missing -= crews.get(uid, 0)
                if missing <= 0:
                    return held | chosen, (wanted, releases[uid])
    # Dla samego plonu zamieniaj jedną obsadę na raz, żeby nikt nie czekał bezczynnie.
    for value, people, target in idle:
        worse = [
            (running[uid][0], uid)
            for uid in releases
            if uid in running
            and running[uid][1] == target
            and running[uid][0] < value
            and crews.get(uid, 0) + spare >= people
        ]
        if worse:
            return held | {min(worse)[1]}, None
    return held, None


# Zapas na różnicę zegarów. Zbyt wczesny odbiór bonusu skończyłby się odmową.
DAILY_MARGIN = 60


def next_sync(a, state, now, ends=()):
    candidates = [now + a.sync_interval, *ends, *state.deadlines, state.worker_available_at]
    if "RewardManager" in a.modules:
        candidates.append(state.daily_next and state.daily_next + DAILY_MARGIN)
    candidates.extend(p.end for p in state.production or ())
    candidates.extend((state.worker_releases or {}).values())
    candidates.extend(o.available_at for o in state.offers)
    candidates.extend(
        r.started + r.duration
        for r in state.incident_rows
        if r.state == 1 and r.started and r.duration
    )
    return max(now + a.min_interval, min(t for t in candidates if t is not None and t > now))
