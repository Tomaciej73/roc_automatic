import asyncio
import random
import time

from pydantic import ValidationError

from rocbot.config import validation_details
from rocbot.logging import event, failure
from rocbot.logging.diagnostics import snapshot_events
from rocbot.policies import next_sync
from rocbot.providers import GameProvider, collections
from rocbot.tasks import run_modules
from rocbot.validation import Pause, ProtocolError, SessionExpired, Temporary, snapshot


class LoginWindowFull(Exception):
    """Następne logowanie musi poczekać na zwolnienie miejsca w limicie godzinnym."""


class Runner:
    def __init__(self, account, provider: GameProvider, store):
        self.a = account
        self.key = store.key_for(account)
        self.provider = provider
        self.store = store
        self.lock = asyncio.Lock()

    def _retry(self):
        """Nieczytelna odpowiedź albo błąd programu. Próbuj coraz rzadziej, ale nie kończ pracy."""
        count = self.store.failures(self.key)
        return time.time() + min(self.a.max_backoff, 300 * 2 ** min(15, count))

    async def cycle(self):
        if self.lock.locked():
            event(self.a, "scheduler", "cycle", "duplicate", level="WARNING")
            return None
        async with self.lock:
            a = self.a
            start = time.monotonic()
            event(a, "scheduler", "cycle", "started")
            self.store.begin(self.key, a.min_interval)
            reason = None
            due = None
            try:
                if getattr(self.provider, "needs_login", False):
                    if not self.store.login(self.key, a.login_limit):
                        raise LoginWindowFull
                read_at = time.time()
                data = await self.provider.sync()
                state = snapshot(data, a)
                # Zachowaj ostatni stan sprzed wysłania, również przy migracji
                # z 0.6.0 i przy restarcie po utracie odpowiedzi.
                for offer in self.store.unsettled(self.key):
                    if (
                        offer.operation == "collect_units"
                        and self.store.proof(self.key, offer) is None
                    ):
                        checkpoint = collections.unit_checkpoint(offer, self.store.stored(self.key))
                        self.store.stage(self.key, offer, checkpoint)
                previous = self.store.save(self.key, state)
                snapshot_events(a, state, previous)
                event(
                    a,
                    "accounts",
                    "sync",
                    "validated",
                    city=state.city,
                    count=len(state.buildings),
                    workers=state.workers,
                    total=state.total_workers,
                    production=len(state.production) if state.production is not None else None,
                    elapsed=time.monotonic() - start,
                )
                ends = await run_modules(a, self.key, self.provider, state, self.store, read_at)
                now = time.time()
                due = next_sync(a, state, now, ends)
                if not any(end <= now + a.min_interval + 1 for end in ends):
                    # Nic nie wysłano, więc następny odczyt może poczekać.
                    due = max(due, now + random.uniform(*a.cycle_pause))
            except Temporary as exc:
                count = self.store.failures(self.key)
                delay = max(exc.delay, a.min_interval, min(a.max_backoff, 60 * 2 ** min(15, count)))
                due = time.time() + delay
                reason = "temporary"
                event(
                    a,
                    "scheduler",
                    "sync",
                    "backoff",
                    level="WARNING",
                    wait_s=delay,
                    attempt=count + 1,
                )
            except LoginWindowFull:
                reason = "login_window"
                due = max(
                    time.time() + a.min_interval, self.store.next_login(self.key, a.login_limit)
                )
            except SessionExpired as exc:
                reason = str(exc)
                if reason in SessionExpired.recoverable and a.renewal_delay:
                    due = time.time() + max(a.renewal_delay, a.min_interval)
                else:
                    failure(a, "accounts", "pause", exc, reason=reason)
            except ProtocolError as exc:
                reason = str(exc)
                due = self._retry()
                failure(a, "accounts", "retry", exc, level="WARNING", reason=reason)
            except Pause as exc:
                reason = str(exc)
                failure(a, "accounts", "pause", exc, reason=reason)
            except ValidationError as exc:
                reason = "validation"
                due = self._retry()
                failure(a, "validation", "retry", exc, fields=validation_details(exc))
            except Exception as exc:
                reason = "internal_error"
                due = self._retry()
                failure(a, "accounts", "retry", exc)
            self.store.finish(self.key, due, reason)
            event(
                a,
                "scheduler",
                "cycle",
                "paused" if due is None else "backoff" if reason else "scheduled",
                level="WARNING" if reason else "INFO",
                elapsed=time.monotonic() - start,
                **({"next_sync": due} if due is not None else {}),
                **({"reason": reason} if reason else {}),
            )
            return due
