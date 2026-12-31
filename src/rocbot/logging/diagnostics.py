"""Zestawienie danych odczytanych z gry, bez identyfikatorów obiektów ani treści HTTP."""

from collections import defaultdict
from time import time

from rocbot.logging import event
from rocbot.policies import expected_yield, farm_yield, reserve_workers
from rocbot.providers.production import farm_profiles, food_variants, start_recipe, training_sizes


def empty_farm_details(account, state, building, templates):
    """Wyjaśnij brak oferty również wtedy, gdy nie ma obsady do jej utworzenia."""
    if "ProductionManager" not in account.modules:
        return {}
    recipe = start_recipe(building)
    options = food_variants(building)
    if building.recipe_issue:
        return dict(reason="farm_parameters_unknown")
    if (not recipe and not options) or state.city != "City_Capital":
        return dict(reason="farm_unsupported")
    if not account.empty_farms:
        return dict(reason="farm_disabled")
    if account.provider != "eu_verified":
        return dict(reason="provider_read_only")
    if not account.weights.get("food") or not set(account.production_priority) & {"food", "AUTO"}:
        return dict(reason="food_disabled")
    if state.workers is None or state.assignments is None:
        return dict(reason="unknown_workers")
    if options:
        allowed = {m * 60 for m in account.production_minutes}
        valid = [r for r in options if not allowed or r.duration in allowed]
        if not valid:
            return dict(reason="farm_duration", duration=options[0].duration)
        required = min(r.workers for r in valid)
        duration = valid[0].duration
    else:
        template = templates.get((building.name, building.level))
        if not template or template[0] != recipe:
            return dict(reason="farm_parameters_unknown")
        _, duration, required = template
    if account.production_minutes and duration not in {m * 60 for m in account.production_minutes}:
        return dict(reason="farm_duration", duration=duration)
    if state.assignments.get(building.uid):
        return dict(reason="occupied")
    reserve = reserve_workers(account, "produce")
    if state.workers < reserve + required:
        return dict(reason="workers", available=state.workers, required=required, reserve=reserve)
    return {}


def changes(previous, state):
    """Porównanie dla dziennika. Nie uzupełnia bieżącego odczytu danymi z historii."""
    if previous is None or previous.city != state.city:
        return {}
    summary = {}
    if (
        "total_workers" not in previous.stale
        and previous.total_workers is not None
        and state.total_workers is not None
        and previous.total_workers != state.total_workers
    ):
        summary["worker_change"] = [previous.total_workers, state.total_workers]
    old = {b.uid: b for b in previous.buildings}
    for field in ("level", "slots"):
        count = sum(
            1
            for b in state.buildings
            if b.uid in old
            and getattr(b, field) is not None
            and getattr(old[b.uid], field) is not None
            and getattr(b, field) != getattr(old[b.uid], field)
        )
        if count:
            summary[field + "_changes"] = count
    if previous.resources and state.resources and "resources" not in previous.stale:
        count = sum(
            previous.resources[k] != state.resources[k]
            for k in previous.resources.keys() & state.resources.keys()
            if "resources." + k not in previous.stale
        )
        if count:
            summary["balance_changes"] = count
    return summary


def snapshot_events(account, state, previous=None):
    if not account.debug:
        return
    if summary := changes(previous, state):
        event(account, "validation", "changes", "observed", level="DEBUG", **summary)
    event(
        account,
        "validation",
        "snapshot",
        "validated",
        level="DEBUG",
        buildings=len(state.buildings),
        production=len(state.production) if state.production is not None else None,
        offers=len(state.offers),
    )
    counts = dict(
        worker_rows=state.worker_rows,
        push_rows=state.push_rows,
        separate_workers=state.separate_workers,
    )
    if state.workers is None:
        event(
            account,
            "validation",
            "roster",
            "unavailable",
            level="DEBUG",
            **counts,
            reason=state.worker_issue or "unknown_workers",
            worker_fields=state.worker_fields,
        )
    else:
        assigned = None
        if state.total_workers is not None and state.total_workers >= state.workers:
            assigned = state.total_workers - state.workers
        event(
            account,
            "validation",
            "roster",
            "decoded",
            level="DEBUG",
            **counts,
            free=state.workers,
            assigned_count=assigned,
            wonder_workers=state.wonder_workers,
            incident_workers=state.incident_workers,
            away_workers=state.away_workers,
            total=state.total_workers,
        )
    event(
        account,
        "validation",
        "inventory",
        "decoded" if state.resources is not None else "unavailable",
        level="DEBUG",
        inventory_count=len(state.resources) if state.resources is not None else None,
        balances={k: (state.resources or {}).get(k) for k in ("food", "coins", "premium")},
        required_balances=all(
            name in (state.resources or {}) for name in ("food", "coins", "premium")
        ),
    )
    if "RewardManager" in account.modules:
        event(
            account,
            "validation",
            "daily",
            "observed",
            level="DEBUG",
            daily_index=state.daily_index,
            daily_time=state.daily_time,
            daily_next=state.daily_next,
            due=bool(state.daily_next and time() >= state.daily_next),
        )
    if "IncidentManager" in account.modules:
        event(
            account,
            "validation",
            "incidents",
            "observed",
            level="DEBUG",
            incident_count=len(state.incidents) if state.incidents is not None else None,
            incident_workers=state.incident_workers if state.workers is not None else None,
            usable=None
            if state.workers is None
            else max(0, state.workers - reserve_workers(account, "incident")),
        )
    for b in state.buildings:
        if b.upgrading:
            event(
                account,
                "validation",
                "upgrade_timer",
                "observed",
                level="DEBUG",
                building=b.name,
                level_now=b.level,
                end=b.upgrade_end,
                workers=state.assignments.get(b.uid, 0) if state.assignments is not None else None,
            )
    if state.trade_slots is not None:
        event(
            account,
            "validation",
            "trade_summary",
            "observed",
            level="DEBUG",
            slots=state.trade_slots,
            trade_free=state.trade_free,
            trade_accepted=state.trade_accepted,
        )
    if state.production is None:
        return
    by_uid = defaultdict(list)
    for job in state.production:
        by_uid[job.uid].append(job)
    for b in sorted(
        (b for b in state.buildings if "_Barracks_" in b.name), key=lambda b: (b.y, b.x)
    ):
        jobs = sorted(by_uid[b.uid], key=lambda j: j.position)
        event(
            account,
            "validation",
            "barracks",
            "observed",
            level="DEBUG",
            building=b.name,
            level_now=b.level,
            slots=b.slots,
            jobs=len(jobs),
            workers=state.assignments.get(b.uid, 0) if state.assignments is not None else None,
            ready_count=sum(j.ready is True for j in jobs),
            durations=[j.duration for j in jobs],
            recipes=[j.recipe for j in jobs],
            quantities=[j.quantity for j in jobs],
            squads=state.squad_slots.get(b.uid),
            variants=[r.model_dump() for r in b.recipes],
            training_sizes=training_sizes(state, b, b.recipes[0])
            if not jobs and len(b.recipes) == 1
            else [],
        )
    _, templates = farm_profiles(state, by_uid, time())
    farms = sorted((b for b in state.buildings if "_Farm_" in b.name), key=lambda b: (b.y, b.x))
    for number, b in enumerate(farms, 1):
        jobs = sorted(by_uid[b.uid], key=lambda job: job.position)
        running = [j for j in jobs if j.start and not j.ready]
        kind = "wiejskie" if "_Rural_" in b.name else "domowe" if "_Domestic_" in b.name else "inne"
        event(
            account,
            "validation",
            "queue",
            "decoded",
            level="DEBUG",
            farm=number,
            kind=kind,
            level_now=b.level,
            workers=state.assignments.get(b.uid, 0) if state.assignments is not None else None,
            jobs=len(jobs),
            slots=b.slots,
            ready_count=sum(j.ready is True for j in jobs),
            running=len(running),
            waiting=sum(not j.start and not j.ready for j in jobs),
            durations=[j.duration for j in jobs],
            recipes=[j.recipe for j in jobs],
            yields=[farm_yield(account, b, j.duration, j.recipe) for j in jobs],
            end=min((j.end for j in running if j.end), default=None),
            **(empty_farm_details(account, state, b, templates) if not jobs else {}),
        )
        if variants_live := food_variants(b):
            event(
                account,
                "validation",
                "farm_variants",
                "decoded",
                level="DEBUG",
                farm=number,
                level_now=b.level,
                bonus=b.bonus,
                variants=[
                    dict(
                        recipe=r.name,
                        duration=r.duration,
                        workers=r.workers,
                        base=r.quantity,
                        quantity=expected_yield(b, r.quantity),
                    )
                    for r in variants_live
                ],
            )
        elif not jobs and not b.recipe_issue and "ProductionManager" in account.modules:
            variants = account.farm_yields.get(b.level, {}) if kind == "wiejskie" else {}
            allowed = account.production_minutes or sorted(variants, key=lambda t: -variants[t] / t)
            choices = [t for t in allowed if variants.get(t)]
            if (
                choices
                and set(account.production_priority).intersection(("food", "AUTO"))
                and account.weights.get("food")
            ):
                event(
                    account,
                    "validation",
                    "farm_plan",
                    "observed",
                    level="DEBUG",
                    farm=number,
                    minutes=choices[0],
                    quantity=variants[choices[0]],
                    yields=variants,
                )
