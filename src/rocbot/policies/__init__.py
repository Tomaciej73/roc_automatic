"""Reguły bezpieczeństwa dopuszczają jedną zmianę na odczyt stanu."""

from rocbot.models import Offer, Snapshot


def refusal(a, s: Snapshot, o: Offer, now):
    if o.premium or o.purchase or any(k.casefold() == "gems" and v for k, v in o.cost.items()):
        return "premium_forbidden"
    if o.operation in ("bonus", "collect", "reward") and (o.workers or any(o.cost.values())):
        return "not_free"
    if o.workers and (s.workers is None or s.workers < o.workers + a.worker_reserve):
        return "workers"
    if any(v > a.spending.get(k, 0) for k, v in o.cost.items()):
        return "budget"
    if any(v > (s.resources or {}).get(k, 0) for k, v in o.cost.items()):
        return "resources"
    if o.operation in ("produce", "collect"):
        if s.production is None:
            return "production_unknown"
        active = [p for p in s.production if p.uid == o.uid]
        if o.operation == "produce" and active:
            return "occupied"
        if o.operation == "collect" and not any(
            p.end <= now and p.name == o.target for p in active
        ):
            return "not_finished"
    return None


def next_sync(a, state, now, ends=()):
    candidates = [now + a.sync_interval, *ends]
    if state.worker_available_at is not None:
        candidates.append(state.worker_available_at)
    candidates.extend(p.end for p in state.production or ())
    return max(now + a.min_interval, min(t for t in candidates if t > now))
