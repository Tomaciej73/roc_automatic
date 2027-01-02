"""Miasto w pamięci. Wykonuje zlecenia bota według katalogu, bez sieci i bez gry."""

import time

from rocbot.accounts import Runner
from rocbot.models import Production
from rocbot.providers import collections, production
from rocbot.providers.eu import OPERATIONS


class City:
    capabilities = frozenset(OPERATIONS)

    def __init__(self, account, state, design, now):
        self.account, self.state, self.design, self.now = account, state, design, now
        self.serial = 10**12
        self.log = []

    def advance(self):
        """Serwer kończy produkcje i ulepszenia, których czas minął."""
        jobs, crew = [], dict(self.state.assignments)
        for b in self.state.buildings:
            queue = sorted(
                (p for p in self.state.production if p.uid == b.uid), key=lambda p: p.position
            )
            begin = None
            for p in queue:
                if not p.ready and p.duration and not p.recipe.startswith("Production1_"):
                    start = p.start or begin
                    end = start + p.duration if start else None
                    p = p.model_copy(
                        update={
                            "start": start if start and start <= self.now else None,
                            "end": end if start and start <= self.now else None,
                            "ready": bool(end and end <= self.now),
                        }
                    )
                    begin = end
                jobs.append(p)
            if queue and crew.get(b.uid) and all(p.ready for p in jobs if p.uid == b.uid):
                crew.pop(b.uid)
        buildings = []
        for b in self.state.buildings:
            if b.upgrading and b.upgrade_end and b.upgrade_end <= self.now:
                crew.pop(b.uid, None)
                name = b.upgrade.to
                fresh = self.design[name]
                goods = {"recipes": list(fresh.recipes), "upgrade": fresh.upgrade}
                done = dict(upgrading=False, upgrade_end=None, upgrade_recipe=None)
                b = b.model_copy(update=goods | done | {"name": name, "level": b.level + 1})
                self.log.append((self.now, "ulepszono", name, {}))
                for r in (r for r in fresh.recipes if not r.workers):
                    # Dom po ulepszeniu sam zaczyna naliczać monety.
                    self.serial += 1
                    end = self.now + r.duration
                    row = dict(uid=b.uid, name=r.name, recipe=r.name, serial=self.serial)
                    row |= dict(start=self.now, end=end, duration=r.duration, ready=False)
                    jobs.append(Production(**row, workers=None))
            buildings.append(b)
        self.update(buildings=buildings, production=jobs, assignments=crew)

    def update(self, **values):
        crew = values.get("assignments", self.state.assignments)
        queue = values.get("production", self.state.production)
        ends = {}
        for uid in crew:
            mine = [p for p in queue if p.uid == uid and not p.ready]
            first = next((p.end for p in mine if p.end), None)
            if first:
                ends[uid] = first + sum(p.duration for p in mine if not p.end)
        others = (
            self.state.total_workers - self.state.workers - sum(self.state.assignments.values())
        )
        self.state = self.state.model_copy(
            update=values
            | {
                "workers": self.state.total_workers - others - sum(crew.values()),
                "worker_releases": ends,
                "worker_available_at": min(ends.values(), default=None),
            }
        )

    async def sync(self):
        self.now = int(time.time())
        self.advance()
        state = self.state.model_copy(update={"offers": []})
        planned = production.offers(state, self.account, self.now)
        planned += collections.offers(state, self.account, None, self.now)
        ends = [b.upgrade_end for b in state.buildings if b.upgrade_end]
        self.current = state.model_copy(update={"offers": planned, "deadlines": ends})
        return self.current.model_dump()

    async def execute(self, offer):
        money = dict(self.state.resources)
        for name, amount in offer.cost.items():
            money[name] -= amount
            assert money[name] >= 0, "wydano więcej, niż było"
        queue, crew = list(self.state.production), dict(self.state.assignments)
        squads = {uid: dict(v) for uid, v in self.state.squad_slots.items()}
        buildings, gained = self.state.buildings, {}
        if offer.workers:
            assert self.state.workers >= offer.workers and not crew.get(offer.uid)
            crew[offer.uid] = offer.workers
        if offer.operation in ("produce", "train"):
            have = [p for p in queue if p.uid == offer.uid]
            for i, size in enumerate(offer.training_sizes or [None] * offer.copies):
                self.serial += 1
                first = not have and not i
                queue.append(
                    Production(
                        uid=offer.uid,
                        name=offer.recipe,
                        recipe=offer.recipe,
                        serial=self.serial,
                        position=len(have) + i,
                        duration=offer.duration,
                        start=self.now if first else None,
                        end=self.now + offer.duration if first else None,
                        ready=False,
                        quantity=size,
                        workers=offer.workers or crew.get(offer.uid),
                    )
                )
        elif offer.operation in ("collect", "collect_units"):
            kept = []
            for p in queue:
                mine = p.uid in (offer.batch or [offer.uid])
                b = next(b for b in buildings if b.uid == p.uid)
                recipe = next((r for r in b.recipes if r.name == p.recipe), None)
                if mine and p.recipe.startswith("Production1_") and offer.target == "coins":
                    share = min(1, (self.now - p.start) / p.duration)
                    gained["coins"] = gained.get("coins", 0) + int(recipe.quantity * share)
                    kept.append(p.model_copy(update={"start": self.now}))
                elif mine and p.ready:
                    amount = p.quantity or recipe.quantity
                    gained[offer.target] = gained.get(offer.target, 0) + amount
                    if offer.operation == "collect_units":
                        slots = squads[p.uid]
                        place = min(
                            (str(i) for i in range(b.slots)),
                            key=lambda i: abs(recipe.quantity - slots.get(i, 0) - amount),
                        )
                        slots[place] = slots.get(place, 0) + amount
                else:
                    kept.append(p)
            queue = []
            for b in buildings:
                rest = sorted((p for p in kept if p.uid == b.uid), key=lambda p: p.position)
                queue += [p.model_copy(update={"position": i}) for i, p in enumerate(rest)]
            for name, amount in gained.items():
                if name in money:
                    money[name] += amount
        elif offer.operation == "upgrade":
            work = dict(
                upgrading=True,
                upgrade_recipe=offer.recipe,
                upgrade_start=self.now,
                upgrade_end=self.now + offer.duration,
            )
            buildings = [b.model_copy(update=work) if b.uid == offer.uid else b for b in buildings]
            queue = [p for p in queue if p.uid != offer.uid]
        self.update(
            resources=money,
            production=queue,
            assignments=crew,
            squad_slots=squads,
            buildings=buildings,
        )
        self.log.append((self.now, offer.operation, offer.target, dict(offer.cost)))
        return dict(
            request_id=offer.request_id,
            operation=offer.operation,
            outcome="confirmed",
            gained=gained,
            end=self.now + (offer.duration or 1),
        )

    async def reconcile(self, request_id, **_):
        return None

    async def close(self):
        pass


async def run(account, state, design, store, monkeypatch, start, hours):
    """Prowadź konto przez podaną liczbę godzin. Zwraca miasto z dziennikiem zleceń."""
    clock = [float(start)]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    for module in ("rocbot.tasks", "rocbot.logging.diagnostics"):
        monkeypatch.setattr(module + ".time", lambda: clock[0])
    city = City(account, state, design, start)
    runner = Runner(account, city, store)
    cycles = 0
    while clock[0] < start + hours * 3600:
        due = await runner.cycle()
        assert due, store.db.execute("SELECT reason FROM accounts").fetchall()
        cycles += 1
        assert cycles < 5000 * hours
        clock[0] = max(due, clock[0] + 1)
    city.cycles = cycles
    return city
