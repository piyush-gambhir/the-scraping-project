import json

import pytest
from redis.exceptions import TimeoutError as RedisTimeoutError

from utils.queue import job_manager
from utils.queue.job_manager import JobManager


class _FakePipeline:
    def __init__(self, redis):
        self.redis = redis
        self.ops = []

    def llen(self, key):
        self.ops.append(("llen", key))
        return self

    def hlen(self, key):
        self.ops.append(("hlen", key))
        return self

    async def execute(self):
        out = []
        for op, key in self.ops:
            if op == "llen":
                out.append(len(self.redis.lists.get(key, [])))
            elif op == "hlen":
                out.append(len(self.redis.hashes.get(key, {})))
        self.ops.clear()
        return out


class _FakeRedis:
    def __init__(self, hashes=None, lists=None):
        self.hashes = hashes or {}
        self.lists = lists or {}
        self.hget_calls = 0
        self.hmget_calls = 0
        self.pipelines_created = 0

    async def hkeys(self, key):
        return list(self.hashes.get(key, {}).keys())

    async def hget(self, key, field):
        self.hget_calls += 1
        raise AssertionError("list_jobs must use hmget instead of per-key hget")

    async def hmget(self, key, fields):
        self.hmget_calls += 1
        if not fields:
            raise RuntimeError("Empty HMGET must not be sent")
        table = self.hashes.get(key, {})
        return [table.get(field) for field in fields]

    def pipeline(self, transaction=False):
        self.pipelines_created += 1
        return _FakePipeline(self)


def _sample_job(job_id: str, status: str = "pending") -> str:
    return json.dumps(
        {
            "id": job_id,
            "name": f"job-{job_id}",
            "status": status,
            "progress": 0,
            "total_urls": 1,
            "completed_urls": 0,
            "failed_urls": 0,
            "total_cost": 0.0,
            "created_at": "2026-01-01T00:00:00",
            "completed_at": None,
        }
    )


@pytest.mark.asyncio
async def test_list_jobs_batches_hmget_and_guards_empty():
    jm = JobManager()
    jm.redis = _FakeRedis(hashes={jm.jobs_storage: {}})
    assert await jm.list_jobs() == []
    assert jm.redis.hmget_calls == 0

    jm.redis = _FakeRedis(
        hashes={
            jm.jobs_storage: {
                "j1": _sample_job("j1", "pending"),
                "j2": _sample_job("j2", "completed"),
                "j3": None,
            }
        }
    )
    jobs = await jm.list_jobs(limit=10, offset=0, status="completed")
    assert [j["id"] for j in jobs] == ["j2"]
    assert jm.redis.hmget_calls == 1
    assert jm.redis.hget_calls == 0


@pytest.mark.asyncio
async def test_get_queue_stats_uses_single_pipeline():
    jm = JobManager()
    jm.redis = _FakeRedis(
        hashes={jm.jobs_storage: {"j1": "{}", "j2": "{}"}},
        lists={
            jm.pending_queue: ["a"],
            jm.processing_queue: ["b", "c"],
            jm.completed_queue: [],
            jm.failed_queue: ["d"],
        },
    )

    stats = await jm.get_queue_stats()

    assert jm.redis.pipelines_created == 1
    assert stats == {
        "pending": 1,
        "processing": 2,
        "completed": 0,
        "failed": 1,
        "total_jobs": 2,
    }


class _IdleRedis:
    """Empty queue. Like redis-py, a blocking pop fails if the socket timeout is not longer."""

    def __init__(self, manager, socket_timeout):
        self.manager = manager
        self.socket_timeout = socket_timeout
        self.waits = []

    def __await__(self):
        yield from ()
        return self

    async def brpop(self, key, timeout=0):
        self.waits.append(timeout)
        if len(self.waits) == 3:
            self.manager._shutdown = True
        if timeout == 0 or timeout >= self.socket_timeout:
            raise RedisTimeoutError("Timeout reading from redis")
        return None


@pytest.mark.asyncio
async def test_idle_worker_waits_less_than_the_socket_timeout(monkeypatch):
    jm = JobManager()
    errors = []
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    class _Logger:
        def info(self, *args, **kwargs):
            pass

        def error(self, event, **kwargs):
            errors.append(event)

    # 5 seconds is the redis-py default when no socket_timeout is passed.
    monkeypatch.setattr(
        job_manager.aioredis,
        "from_url",
        lambda url, socket_timeout=5, **kwargs: _IdleRedis(jm, socket_timeout),
    )
    monkeypatch.setattr(job_manager, "ExtractionEngine", lambda: None)
    monkeypatch.setattr(job_manager.settings, "job_workers", 1)
    monkeypatch.setattr(job_manager, "logger", _Logger())
    monkeypatch.setattr(job_manager.asyncio, "sleep", fake_sleep)

    await jm.initialize()
    await jm._workers[0]

    assert len(jm.redis.waits) == 3
    # Leave room for network delay and a briefly blocked event loop.
    assert all(0 < wait <= jm.redis.socket_timeout - 2 for wait in jm.redis.waits)
    assert errors == []
    assert sleeps == []
