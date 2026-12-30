import asyncio
import fcntl
import signal
import time
from contextlib import AsyncExitStack

from rocbot import pl
from rocbot.accounts import Runner
from rocbot.config import ROOT, Issue, Paths, password, read_config, validation_details
from rocbot.logging import event, failure
from rocbot.providers.eu import create_provider
from rocbot.scheduler import Schedule
from rocbot.storage import Store


async def serve(stop=None, factory=create_provider):
    paths = Paths()
    paths.data.mkdir(parents=True, exist_ok=True)
    heartbeat = paths.data / "alive"
    loop = asyncio.get_running_loop()

    def loop_error(loop, context):
        error = context.get("exception")
        if error:
            failure(None, "asyncio", "callback", error, level="CRITICAL")
        else:
            event(None, "asyncio", "callback", "failed", level="ERROR")

    if stop is None:
        loop.set_exception_handler(loop_error)
        stop = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
    async with AsyncExitStack() as stack:
        lock = stack.enter_context((paths.data / "roc.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        heartbeat.unlink(missing_ok=True)
        stack.callback(heartbeat.unlink, missing_ok=True)
        version = (ROOT / "VERSION").read_text().strip()
        event(None, "service", "startup", "starting", version=version)
        try:
            settings, accounts, errors = read_config(paths.config)
        except Exception as exc:
            event(
                None,
                "config",
                "validate",
                "invalid",
                level="ERROR",
                fields=validation_details(exc),
                line=getattr(exc, "lineno", None),
            )
            raise
        for section, fields in errors.items():
            event(
                None,
                "config",
                "validate",
                "invalid_account",
                level="ERROR",
                section=section,
                fields=fields,
            )
        event(settings, "config", "validate", "loaded", level="DEBUG", enabled=len(accounts))
        invalid = bool(errors and not accounts)
        if invalid:
            event(None, "service", "startup", "no_valid_accounts", level="ERROR")
        else:
            event(None, "service", "startup", "active" if accounts else "idle")
        store = Store(paths.data / "roc.sqlite3")
        stack.callback(store.close)
        clock = Schedule()
        clock.clock.start(paused=True)
        invalid_profiles = 0
        for a in accounts:
            due, reason = store.restore(a)
            if reason:
                event(a, "accounts", "restore", "paused", level="WARNING", reason=reason)
                continue
            try:
                pwd = password(paths.secrets, a)
                provider = factory(a, pwd)
                event(
                    a,
                    "config",
                    "profile",
                    "loaded",
                    level="DEBUG",
                    debug=a.debug,
                    city=a.city,
                    enabled_modules=[pl.MODULES[m] for m in a.modules],
                    sync_interval=a.sync_interval,
                    min_interval=a.min_interval,
                )
                event(a, "accounts", "restore", "ready", mode=a.mode, provider=a.provider)
                stack.push_async_callback(provider.close)
                runner = Runner(a, provider, store)
                clock.plan(runner, due)
                event(
                    a,
                    "accounts",
                    "restore",
                    "ready",
                    level="DEBUG",
                    delay_s=max(0, round(due - time.time())),
                )
            except Exception as exc:
                failure(
                    a,
                    "config",
                    "credentials_or_provider",
                    exc,
                    reason="missing_password"
                    if isinstance(exc, Issue)
                    else "missing_or_invalid_credentials_or_provider",
                )
                invalid_profiles += 1
                store.finish(store.key_for(a), None, "configuration")
        stack.push_async_callback(clock.close)
        clock.clock.resume()
        if accounts and invalid_profiles == len(accounts):
            invalid = True
            event(None, "service", "startup", "no_valid_accounts", level="ERROR")
        if not invalid:
            event(None, "service", "startup", "ready", pending=len(clock.clock.get_jobs()))
        while not stop.is_set():
            if not invalid:
                heartbeat.touch()
            try:
                await asyncio.wait_for(stop.wait(), 10)
            except TimeoutError:
                pass
        event(None, "service", "shutdown", "draining")
    event(None, "service", "shutdown", "stopped")
