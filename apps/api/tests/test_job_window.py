import asyncio
from unittest.mock import AsyncMock

import pytest

from utils.core.extraction_engine import ExtractionEngine
from utils.models.extraction import (
    BatchExtractionJob,
    ExtractionRequest,
    ExtractionResult,
    ExtractionStatus,
)
from utils.queue.job_manager import JobManager


class _Pages:
    """Fake pages behind the real extract_batch: each one finishes when the test says so."""

    def __init__(self, count, **request):
        self.urls = [f"https://example.com/{i}" for i in range(count)]
        self.gates = {url: asyncio.Event() for url in self.urls}
        self.errors = {}
        self.started = []
        self.cancelled = []
        self.live = self.peak = 0
        self.saves = []
        self.hooks = []

        self.engine = object.__new__(ExtractionEngine)
        self.engine._process_url = self._page
        self.manager = JobManager()
        self.manager.extraction_engine = self.engine
        self.manager.update_job = self._save
        self.manager._send_webhook_notification = self._hook
        self.job = BatchExtractionJob(
            request=ExtractionRequest(urls=self.urls, schema={}, **request),
            total_urls=count,
        )

    async def _page(self, url, request):
        self.started.append(self.urls.index(url))
        self.live += 1
        self.peak = max(self.peak, self.live)
        try:
            await self.gates[url].wait()
            if url in self.errors:
                raise self.errors[url]
            return ExtractionResult(
                id=f"ok-{url}", url=url, status=ExtractionStatus.COMPLETED
            )
        except asyncio.CancelledError:
            self.cancelled.append(self.urls.index(url))
            raise
        finally:
            self.live -= 1

    async def _save(self, job):
        assert job.completed_urls + job.failed_urls == len(job.results)
        assert [r.url for r in job.results] == self.urls[: len(job.results)]
        self.saves.append(len(job.results))

    async def _hook(self, job, event):
        self.hooks.append((event, len(job.results)))

    def start(self):
        return asyncio.create_task(self.manager._process_job(self.job, "w"))

    async def finish(self, *indexes):
        for i in indexes:
            self.gates[self.urls[i]].set()
        await self.settle()

    async def settle(self):
        for _ in range(50):
            await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_slow_url_does_not_block_others_and_order_is_kept():
    pages = _Pages(12, webhook_url="https://example.com/hook")
    task = pages.start()
    await pages.settle()
    assert pages.started == [0, 1, 2, 3, 4]

    for i in range(1, 12):
        await pages.finish(i)
        assert pages.live <= 5
    assert pages.started == list(range(12))
    # URL 0 is still running, so nothing is reported ahead of it.
    assert pages.saves == []
    assert pages.job.completed_urls == 0

    await pages.finish(0)
    await task

    assert pages.peak == 5
    assert [r.url for r in pages.job.results] == pages.urls
    assert pages.job.status == ExtractionStatus.COMPLETED
    assert pages.job.progress == 100
    # Same saves and webhooks as one group of 5 after another.
    assert pages.saves == [5, 10, 12, 12]
    assert pages.hooks == [
        ("progress", 5),
        ("progress", 10),
        ("progress", 12),
        ("completed", 12),
    ]


@pytest.mark.asyncio
async def test_slow_url_holds_back_a_limited_number_of_results():
    pages = _Pages(60)
    task = pages.start()
    await pages.settle()
    await pages.finish(*range(1, 60))
    # 29 finished results wait for URL 0; the rest is not fetched yet.
    assert pages.started == list(range(30))
    assert pages.saves == []

    await pages.finish(0)
    await task
    assert pages.started == list(range(60))
    assert [r.url for r in pages.job.results] == pages.urls


@pytest.mark.asyncio
async def test_repeated_url_waits_for_the_group_before_it():
    pages = _Pages(12)
    pages.job.request.urls = [*pages.urls[:7], pages.urls[0]]
    task = pages.start()
    await pages.settle()
    await pages.finish(1, 2, 3, 4, 5, 6)
    # URL 0 is still running, so its copy cannot use the cached result yet.
    assert pages.started == [0, 1, 2, 3, 4]

    pages.manager.update_job = AsyncMock()
    await pages.finish(0)
    await task
    assert pages.started == [0, 1, 2, 3, 4, 5, 6, 0]
    assert [r.url for r in pages.job.results] == pages.job.request.urls


@pytest.mark.asyncio
async def test_slow_webhook_does_not_idle_the_slots():
    pages = _Pages(10, webhook_url="https://example.com/hook")
    release = asyncio.Event()

    async def slow_hook(job, event):
        await release.wait()

    pages.manager._send_webhook_notification = slow_hook
    task = pages.start()
    await pages.settle()
    await pages.finish(*range(5))
    assert pages.saves == [5]
    assert pages.started == list(range(10))

    release.set()
    await pages.finish(*range(5, 10))
    await task
    assert len(pages.job.results) == 10


@pytest.mark.asyncio
async def test_failing_url_becomes_failed_result():
    pages = _Pages(8)
    pages.errors[pages.urls[6]] = RuntimeError("boom")
    task = pages.start()
    await pages.settle()
    await pages.finish(*range(8))
    await task

    failed = pages.job.results[6]
    assert failed.status == ExtractionStatus.FAILED
    assert failed.url == pages.urls[6]
    assert failed.error_message == "boom"
    # The position inside the group of 5, as extract_batch numbers it.
    assert failed.id == f"{pages.job.request.id}_1"
    assert (pages.job.completed_urls, pages.job.failed_urls) == (7, 1)


@pytest.mark.asyncio
async def test_error_from_the_engine_stops_the_job():
    pages = _Pages(8)

    async def broken(request):
        if request.urls == [pages.urls[2]]:
            raise RuntimeError("engine down")
        return [await pages._page(request.urls[0], request)]

    pages.engine.extract_batch = broken
    task = pages.start()
    await pages.settle()
    await pages.finish(0, 1)
    with pytest.raises(RuntimeError, match="engine down"):
        await task
    assert pages.live == 0


@pytest.mark.asyncio
async def test_cancelling_the_worker_cancels_running_urls():
    pages = _Pages(12)
    task = pages.start()
    await pages.settle()
    await pages.finish(1)
    assert pages.started == [0, 1, 2, 3, 4, 5]

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert pages.live == 0
    assert sorted(pages.cancelled) == [0, 2, 3, 4, 5]
    assert len(pages.started) == 6


@pytest.mark.asyncio
async def test_cancelling_during_a_webhook_cancels_running_urls():
    pages = _Pages(12, webhook_url="https://example.com/hook")

    async def hang(job, event):
        await asyncio.Event().wait()

    pages.manager._send_webhook_notification = hang
    task = pages.start()
    await pages.settle()
    await pages.finish(*range(5))
    assert pages.live == 5

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert pages.live == 0
    assert len(pages.started) == 10


@pytest.mark.asyncio
async def test_shutdown_finishes_running_urls_but_starts_no_new_ones():
    pages = _Pages(12)
    task = pages.start()
    await pages.settle()
    await pages.finish(0, 1)
    assert pages.started == list(range(7))

    pages.manager._shutdown = True
    await pages.finish(*range(2, 12))
    await task

    assert pages.started == list(range(7))
    assert [r.url for r in pages.job.results] == pages.urls[:7]
    assert pages.job.status != ExtractionStatus.COMPLETED


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "min_urls, groups", [(4, [5, 5, 2]), (5, [5, 5, 2]), (6, [1] * 12)]
)
async def test_provider_bulk_still_gets_groups_of_five(min_urls, groups):
    pages = _Pages(12, use_provider_bulk=True, bulk_min_urls=min_urls)
    calls = []

    async def extract_batch(request):
        calls.append(len(request.urls))
        return [
            ExtractionResult(id=url, url=url, status=ExtractionStatus.COMPLETED)
            for url in request.urls
        ]

    pages.engine.extract_batch = extract_batch
    await pages.start()

    assert calls == groups
    assert pages.saves == [5, 10, 12, 12]
