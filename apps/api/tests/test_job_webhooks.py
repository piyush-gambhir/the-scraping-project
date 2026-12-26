import asyncio
import functools
import hashlib
import hmac
import json

import httpx
import pytest

from app.config import settings
from utils.models.extraction import (
    BatchExtractionJob,
    ExtractionRequest,
    ExtractionResult,
    ExtractionStatus,
)
from utils.queue.job_manager import JobManager

pytestmark = pytest.mark.asyncio

URLS = 25
EVENTS = ["progress"] * 5 + ["completed"]


class _Redis:
    async def hset(self, *args):
        return 1

    async def close(self):
        pass


class _Engine:
    async def extract_batch(self, request):
        return [
            ExtractionResult(id=url, url=url, status=ExtractionStatus.COMPLETED)
            for url in request.urls
        ]

    async def cleanup(self):
        pass


@pytest.fixture
def endpoint(monkeypatch):
    """Fake webhook endpoint: records every POST, then runs `endpoint.reply`."""

    class Endpoint:
        posts = []

        async def reply(self):
            return httpx.Response(200)

        async def handle(self, request):
            self.posts.append(request)
            return await self.reply()

        @property
        def bodies(self):
            return [json.loads(post.content) for post in self.posts]

        @property
        def events(self):
            return [body["event"] for body in self.bodies]

    fake = Endpoint()
    fake.posts = []
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        functools.partial(
            httpx.AsyncClient, transport=httpx.MockTransport(fake.handle)
        ),
    )
    monkeypatch.setattr(settings, "webhook_max_retries", 3)
    monkeypatch.setattr(settings, "webhook_backoff_seconds", 0)
    return fake


def _manager():
    manager = JobManager()
    manager.redis = _Redis()
    manager.extraction_engine = _Engine()
    return manager


def _job():
    return BatchExtractionJob(
        request=ExtractionRequest(
            urls=[f"https://example.com/{i}" for i in range(URLS)],
            schema={},
            webhook_url="https://hooks.example.com/job",
        ),
        total_urls=URLS,
    )


async def _run(manager):
    job = _job()
    await asyncio.wait_for(manager._process_job(job, "worker"), timeout=5)
    assert job.completed_urls == URLS
    return job


async def _drain(manager):
    if manager._webhook_tasks:
        await asyncio.wait_for(asyncio.gather(*manager._webhook_tasks), timeout=5)
    assert manager._webhook_queues == {}


async def test_healthy_endpoint_gets_each_event_once_in_order(endpoint):
    manager = _manager()
    await _run(manager)
    await _drain(manager)

    assert endpoint.events == EVENTS
    assert [b["completed_urls"] for b in endpoint.bodies] == [5, 10, 15, 20, 25, 25]


async def test_non_200_is_not_retried(endpoint):
    async def reply():
        return httpx.Response(500)

    endpoint.reply = reply
    manager = _manager()
    await _run(manager)
    await _drain(manager)

    assert endpoint.events == EVENTS


async def test_one_failure_is_retried_without_losing_or_reordering(endpoint):
    async def reply():
        if len(endpoint.posts) == 1:
            raise httpx.ConnectError("blip")
        return httpx.Response(200)

    endpoint.reply = reply
    manager = _manager()
    await _run(manager)
    await _drain(manager)

    assert endpoint.events == ["progress"] + EVENTS
    assert endpoint.posts[0].content == endpoint.posts[1].content


async def test_refused_endpoint_gets_bounded_attempts_with_backoff(
    endpoint, monkeypatch
):
    async def reply():
        raise httpx.ConnectError("refused")

    endpoint.reply = reply
    monkeypatch.setattr(settings, "webhook_backoff_seconds", 2)
    sleeps = []

    async def sleep(seconds):
        sleeps.append(seconds)

    manager = _manager()
    await _run(manager)
    monkeypatch.setattr("utils.queue.job_manager.asyncio.sleep", sleep)
    await _drain(manager)

    # 1 try + 3 retries for the first event; then only the newest event is worth it.
    assert endpoint.events == ["progress"] * 4 + ["completed"] * 4
    assert sleeps == [2, 4, 6, 2, 4, 6]


async def test_hanging_endpoint_does_not_hold_up_the_job(endpoint):
    released = asyncio.Event()

    async def reply():
        await released.wait()
        return httpx.Response(200)

    endpoint.reply = reply
    manager = _manager()
    await _run(manager)
    assert len(endpoint.posts) <= 1

    released.set()
    await _drain(manager)
    assert endpoint.events == EVENTS


async def test_shutdown_still_sends_completed(endpoint):
    manager = _manager()
    await _run(manager)
    await manager.cleanup()

    assert endpoint.events[-1] == "completed"
    assert not manager._webhook_tasks


async def test_shutdown_does_not_wait_forever_for_a_hanging_endpoint(endpoint):
    async def reply():
        await asyncio.Event().wait()

    endpoint.reply = reply
    manager = _manager()
    await _run(manager)
    await asyncio.wait_for(manager._flush_webhooks(timeout=0.05), timeout=5)

    assert not manager._webhook_tasks
    assert manager._webhook_queues == {}


async def test_signature_matches_the_bytes_sent(endpoint, monkeypatch):
    monkeypatch.setattr(settings, "webhook_secret", "test-secret")
    manager = _manager()
    await _run(manager)
    await _drain(manager)

    for post in endpoint.posts:
        expected = hmac.new(b"test-secret", post.content, hashlib.sha256).hexdigest()
        assert post.headers["X-Webhook-Signature"] == expected
