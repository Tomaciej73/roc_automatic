"""Zestawienie danych odczytanych z gry, bez identyfikatorów obiektów ani treści HTTP."""

from collections import defaultdict

from rocbot.logging import event


def snapshot_events(account, state):
    if not account.debug:
        return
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
            total=state.total_workers,
        )
    event(
        account,
        "validation",
        "inventory",
        "decoded" if state.resources is not None else "unavailable",
        level="DEBUG",
        inventory_count=len(state.resources) if state.resources is not None else None,
        required_balances=all(
            name in (state.resources or {}) for name in ("food", "coins", "premium")
        ),
    )
    if state.production is None:
        return
    by_uid = defaultdict(list)
    for job in state.production:
        by_uid[job.uid].append(job)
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
            end=min((j.end for j in running if j.end), default=None),
        )
