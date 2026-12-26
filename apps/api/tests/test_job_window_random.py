"""Random schedules: the job loop must end like the plain "groups of 5" loop, never later."""

import asyncio
import random
import selectors
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from utils.core.extraction_engine import ExtractionEngine
from utils.models.extraction import (
    BatchExtractionJob,
    ExtractionRequest,
    ExtractionResult,
    ExtractionStatus,
)
from utils.queue import job_manager
from utils.queue.job_manager import JobManager

SIZE = 5
AHEAD = 30
EVENTS = (
    "none",
    "cancel",
    "cancel twice",
    "shutdown",
    "api cancel",
    "save error",
    "webhook error",
    "engine error",
)


class _Clock(selectors.DefaultSelector):
    """Jumps to the next timer instead of waiting for it."""

    now = 0.0

    def select(self, timeout=None):
        if timeout is None:
            raise RuntimeError("deadlock: nothing left to wait for")
        self.now += max(timeout, 0)
        return super().select(0)


def _run(main):
    clock = _Clock()

    def new_loop():
        loop = asyncio.SelectorEventLoop(clock)
        loop.time = lambda: clock.now
        return loop

    with asyncio.Runner(loop_factory=new_loop) as runner:
        return runner.run(main)


async def _groups_of_five(self, job, worker_name):
    """Reference: the loop that waits for each group of 5."""
    urls = job.request.urls
    for i in range(0, len(urls), SIZE):
        if self._shutdown:
            break
        batch_request = job.request.copy()
        batch_request.urls = urls[i : i + SIZE]
        for result in await self.extraction_engine.extract_batch(batch_request):
            job.results.append(result)
            if result.status == ExtractionStatus.COMPLETED:
                job.completed_urls += 1
            else:
                job.failed_urls += 1
        job.update_progress()
        await self.update_job(job)
        if job.request.webhook_url:
            await self._send_webhook_notification(job, "progress")
    job.completed_at = datetime.utcnow()
    await self.update_job(job)
    if job.request.webhook_url:
        await self._send_webhook_notification(job, "completed")


class _Schedule:
    def __init__(self, seed):
        rnd = random.Random(seed)
        self.event = EVENTS[seed % len(EVENTS)]
        n = rnd.choice((0, 1, 4, 5, 6, rnd.randrange(80), rnd.randrange(80)))
        page_time = rnd.choice(
            (
                lambda: 0,
                lambda: rnd.randrange(4),
                lambda: rnd.lognormvariate(1.4, 0.5),
                lambda: 30 if rnd.random() < 0.2 else rnd.uniform(1, 8),
                lambda: 300 if rnd.random() < 0.03 else rnd.uniform(1, 8),
            )
        )
        self.times = [page_time() for _ in range(n)]
        self.failing = {i for i in range(n) if rnd.random() < 0.1}
        self.raising = {i for i in range(n) if rnd.random() < 0.1}
        self.save_time = 0 if self.event == "api cancel" else rnd.choice((0, 0.01, 2))
        self.webhook_time = rnd.choice((0, 0.1, 9))
        self.cleanup_time = rnd.choice((0, 1))
        self.at = rnd.uniform(0, 1.2 * sum(self.times) / SIZE + 1)
        self.step = rnd.randrange(1, n // SIZE + 3)
        self.bad_url = rnd.randrange(n) if n else None

        urls = [f"https://example.com/{i}" for i in range(n)]
        if n and rnd.random() < 0.15:
            urls[rnd.randrange(n)] = rnd.choice(urls)
        self.request = ExtractionRequest(
            urls=urls,
            schema={},
            webhook_url=rnd.choice((None, "https://example.com/hook")),
        )


class _Run:
    """Plays one schedule with the given job loop and records what happened."""

    def __init__(self, schedule, process_job):
        self.s = schedule
        self.saves = []  # (time, stored results)
        self.webhooks = []
        self.stored = None
        self.started = {}  # position -> start time
        self.live = self.peak = 0
        self.finished = self.unsaved_peak = 0
        self.error = None
        _run(self._play(process_job))

    async def _page(self, url, request):
        i = int(url.rsplit("/", 1)[1])
        self.started.setdefault(i, self.clock())
        self.live += 1
        self.peak = max(self.peak, self.live)
        try:
            await asyncio.sleep(self.s.times[i])
            self.finished += 1
            saved = self.saves[-1][1] if self.saves else 0
            self.unsaved_peak = max(self.unsaved_peak, self.finished - saved)
            if i in self.s.raising:
                raise RuntimeError(f"page {i}")
            return ExtractionResult(
                id=f"page-{i}",
                url=url,
                status=ExtractionStatus.FAILED
                if i in self.s.failing
                else ExtractionStatus.COMPLETED,
                cost_estimate=i,
                tokens_used=i,
                created_at=datetime(2026, 1, 1),
            )
        except asyncio.CancelledError:
            await asyncio.sleep(self.s.cleanup_time)
            raise
        finally:
            self.live -= 1

    async def _extract_batch(self, request):
        if self.s.event == "engine error":
            if self.s.request.urls[self.s.bad_url] in request.urls:
                raise RuntimeError("engine")
        return await ExtractionEngine.extract_batch(self.engine, request)

    async def _save(self, job):
        assert job.completed_urls + job.failed_urls == len(job.results)
        await asyncio.sleep(self.s.save_time)
        if self.s.event == "save error" and len(self.saves) + 1 == self.s.step:
            raise RuntimeError("save")
        self.stored = job.model_copy(deep=True)
        if job.status != ExtractionStatus.CANCELLED:
            self.saves.append((self.clock(), len(job.results)))

    async def _load(self, job_id):
        return self.stored.model_copy(deep=True)

    async def _webhook(self, job, event):
        if self.s.event == "webhook error" and len(self.webhooks) + 1 == self.s.step:
            raise RuntimeError("webhook")
        self.webhooks.append((event, job.progress, len(job.results)))
        await asyncio.sleep(self.s.webhook_time)

    async def _play(self, process_job):
        self.clock = asyncio.get_running_loop().time
        self.engine = object.__new__(ExtractionEngine)
        self.engine._process_url = self._page
        manager = JobManager()
        manager.extraction_engine = MagicMock(extract_batch=self._extract_batch)
        manager.redis = _Redis()
        manager.update_job = self._save
        manager.get_job = self._load
        manager._send_webhook_notification = self._webhook

        job = BatchExtractionJob(
            id="job",
            request=self.s.request,
            total_urls=len(self.s.request.urls),
            status=ExtractionStatus.PROCESSING,
        )
        self.stored = job.model_copy(deep=True)
        task = asyncio.create_task(process_job(manager, job, "w"))
        await asyncio.wait([task], timeout=self.s.at)
        if self.s.event.startswith("cancel"):
            task.cancel()
            if self.s.event == "cancel twice":
                await asyncio.sleep(0.5)
                task.cancel()
        elif self.s.event == "shutdown":
            manager._shutdown = True
        elif self.s.event == "api cancel":
            await manager.cancel_job("job")
        try:
            await task
        except (RuntimeError, asyncio.CancelledError) as e:
            self.error = repr(e)
        assert self.live == 0
        assert asyncio.all_tasks() == {asyncio.current_task()}

    def outcome(self):
        return self.stored.model_dump(
            exclude={"created_at": True, "completed_at": True}
            | {"results": {"__all__": {"created_at"}}}
        )


class _Redis:
    """Only the queue commands; job storage is stubbed separately."""

    def __init__(self, pending=()):
        self.pending = [job_id.encode() for job_id in pending]
        self.done = []

    async def brpop(self, key, timeout=0):
        if self.pending:
            return key, self.pending.pop()
        await asyncio.sleep(1)

    async def lrem(self, *args):
        pass

    async def lpush(self, key, job_id):
        pass

    async def close(self):
        pass

    def pipeline(self, transaction=False):
        async def execute():
            self.done.append(1)

        return MagicMock(execute=execute)


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(job_manager, "logger", MagicMock())


@pytest.mark.parametrize("event", range(len(EVENTS)), ids=EVENTS)
def test_random_schedules_match_the_grouped_loop(event):
    for seed in range(event, 800, len(EVENTS)):
        s = _Schedule(seed)
        new = _Run(s, JobManager._process_job)
        old = _Run(s, _groups_of_five)
        note = f"seed {seed}"

        assert new.peak <= SIZE, note
        assert new.unsaved_peak <= AHEAD, note

        # Whatever was stored is the start of the URL list: nothing lost, doubled or moved.
        urls = [r.url for r in new.stored.results]
        assert urls == s.request.urls[: len(urls)], note
        counts = [count for _, count in new.saves]
        assert counts == sorted(counts), note

        # At any moment (so after any crash) at least as much is stored as with groups.
        for time, count in old.saves:
            assert max((c for t, c in new.saves if t <= time + 1e-6), default=-1) >= (
                count
            ), note
        assert len(new.stored.results) >= len(old.stored.results), note

        if s.event == "shutdown":
            assert all(t <= s.at for t in new.started.values()), note
            assert len(set(urls)) == len(new.started), note
            shared = len(old.stored.results)
            assert (
                new.outcome()["results"][:shared] == old.outcome()["results"][:shared]
            ), note
        elif not s.event.startswith("cancel"):
            assert new.outcome() == old.outcome(), note
            assert new.error == old.error, note
            assert counts == [count for _, count in old.saves], note
            assert new.webhooks == old.webhooks, note


@pytest.mark.parametrize("seed", range(40))
def test_random_jobs_on_three_workers(seed):
    rnd = random.Random(seed)
    sizes = {f"job-{k}": rnd.randrange(1, 40) for k in range(6)}
    stop_at = rnd.uniform(0, 60) if seed % 2 else None
    live = dict.fromkeys(sizes, 0)
    stored = {}

    async def page(url, request):
        job_id = url.split("/")[3]
        live[job_id] += 1
        assert live[job_id] <= SIZE
        assert sum(live.values()) <= 3 * SIZE
        try:
            await asyncio.sleep(rnd.uniform(0, 10))
            return ExtractionResult(
                id=url, url=url, status=ExtractionStatus.COMPLETED
            )
        finally:
            live[job_id] -= 1

    async def load(job_id):
        urls = [f"https://example.com/{job_id}/{i}" for i in range(sizes[job_id])]
        request = ExtractionRequest(urls=urls, schema={})
        return BatchExtractionJob(id=job_id, request=request, total_urls=len(urls))

    async def save(job):
        stored[job.id] = [r.url for r in job.results]
        assert stored[job.id] == job.request.urls[: len(job.results)]

    async def play():
        engine = object.__new__(ExtractionEngine)
        engine._process_url = page

        async def close_engine():
            pass

        engine.cleanup = close_engine
        manager = JobManager()
        manager.extraction_engine = engine
        manager.redis = _Redis(sizes)
        manager.get_job = load
        manager.update_job = save
        manager._workers = [
            asyncio.create_task(manager._worker(f"w{k}")) for k in range(3)
        ]
        await asyncio.sleep(stop_at if stop_at is not None else 1000)
        await manager.cleanup()
        assert sum(live.values()) == 0
        assert asyncio.all_tasks() == {asyncio.current_task()}
        if stop_at is None:
            assert {k: len(v) for k, v in stored.items()} == sizes
            assert len(manager.redis.done) == len(sizes)

    _run(play())
