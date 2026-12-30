"""Lokalny przegląd wolnych pól. Nie zmienia miasta."""

from rocbot.providers.wire import bonus


def footprint(x, y, width, height):
    return {(i, j) for i in range(x, x + width) for j in range(y, y + height)}


def culture_at(x, y, w, h, emitters):
    return sum(
        e.emission
        for e in emitters
        if max(0, e.x - x - w, x - e.x - e.width, e.y - y - h, y - e.y - e.height) < e.radius
    )


def improvement(state, a, blocked):
    buildings = state.buildings
    if (
        len(buildings) > 500
        or sum(e.width * e.height for e in state.expansions) > 10000
        or any(not b.width or not b.height or b.width * b.height > 1024 for b in buildings)
    ):
        return None
    emitters = [b for b in buildings if b.emission and b.radius]
    if not emitters:
        return None
    allowed = set()
    for e in state.expansions:
        allowed.update(footprint(e.x, e.y, e.width, e.height))
    occupied = set()
    for b in buildings:
        occupied.update(footprint(b.x, b.y, b.width, b.height))
    free = allowed - blocked - occupied
    checks = 0
    best = 0
    recommendation = None
    for b in buildings:
        if not b.swappable or b.skin or len(b.thresholds) != 3 or b.bonus is None or b.bonus >= 100:
            continue
        category = next(
            (
                v
                for k, v in (("_Farm_", "food"), ("_Home_", "coins"), ("_Workshop_", "goods"))
                if k in b.name
            ),
            None,
        )
        if not category or culture_at(b.x, b.y, b.width, b.height, emitters) != b.culture:
            continue
        weight = a.weights.get(category, 0)
        own = footprint(b.x, b.y, b.width, b.height)
        candidates = free | (own - blocked)
        for x, y in sorted(candidates):
            for w, h in dict.fromkeys(((b.width, b.height), (b.height, b.width))):
                checks += w * h + len(emitters)
                if checks > 2_000_000:
                    return recommendation
                if not footprint(x, y, w, h) <= candidates:
                    continue
                new = bonus(culture_at(x, y, w, h, emitters), b.thresholds)
                if (score := (new - b.bonus) * weight) > best:
                    best = score
                    turn = " po obrocie" if w != b.width else ""
                    recommendation = dict(
                        estimated_gain=new - b.bonus,
                        recommendation=f"Sprawdź {b.name} z ({b.x}, {b.y}) na ({x}, {y}){turn}. Szacowana premia {b.bonus}% → {new}%.",
                    )
    return recommendation
