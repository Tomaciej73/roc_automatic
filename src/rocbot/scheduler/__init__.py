import asyncio
import time
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from rocbot.logging import event, failure


class Schedule:
    def __init__(self):
        self.clock = AsyncIOScheduler(
            timezone=UTC,
            job_defaults={"misfire_grace_time": None, "coalesce": True, "max_instances": 1},
        )
        self.running = set()
        self.closing = False

    def plan(self, runner, due):
        if self.closing:
            return
        date = datetime.fromtimestamp(max(due, time.time()), UTC)
        self.clock.add_job(
            self.launch, "date", run_date=date, id=runner.key, replace_existing=True, args=[runner]
        )
        event(
            runner.a,
            "scheduler",
            "plan",
            "queued",
            pending=len(self.clock.get_jobs()),
            next_sync=date.isoformat(),
        )

    async def launch(self, runner):
        if self.closing:
            return
        task = asyncio.current_task()
        self.running.add(task)
        try:
            due = await runner.cycle()
            if due is not None:
                self.plan(runner, due)
        except Exception as exc:
            failure(runner.a, "scheduler", "cycle", exc, level="CRITICAL")
            self.plan(runner, time.time() + runner.a.max_backoff)
        finally:
            self.running.discard(task)

    async def close(self):
        self.closing = True
        self.clock.pause()
        if self.running:
            _, pending = await asyncio.wait(self.running.copy(), timeout=8)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        self.clock.shutdown(wait=False)
        await asyncio.sleep(0)
