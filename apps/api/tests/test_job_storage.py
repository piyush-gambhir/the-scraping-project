import json
import random
from datetime import datetime
from enum import Enum

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from utils.models.extraction import (
    BatchExtractionJob,
    ExtractionRequest,
    ExtractionResult,
    ExtractionStatus,
)
from utils.queue.job_manager import JobManager


def _bytes(value):
    return value if isinstance(value, bytes) else str(value).encode()


class FakeRedis:
    """The few Redis commands JobManager uses. Pipelines apply all or nothing."""

    def __init__(self):
        self.data = {}
        self.calls = []
        self.bytes_written = 0
        self.appends = -1
        # Called with n ahead of the nth append (0 is the request). It may return
        # "before" or "after" to lose the connection before or after the transaction.
        self.on_append = lambda n: None
        self.fail_next_save = None  # the same for the next save of any kind
        self.manager = None

    def run(self, name, *args):
        self.calls.append((name, *args))
        return getattr(self, f"_{name}")(*args)

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        async def command(*args, **_):
            return self.run(name, *args)

        return command

    def pipeline(self, transaction=True):
        return FakePipeline(self)

    def _written(self, *values):
        self.bytes_written += sum(len(_bytes(v)) for v in values)

    def _llen(self, key):
        return len(self.data.get(key, []))

    def _delete(self, *keys):
        return sum(self.data.pop(key, None) is not None for key in keys)

    def _hset(self, key, field, value):
        self._written(value)
        self.data.setdefault(key, {})[_bytes(field)] = _bytes(value)

    def _hget(self, key, field):
        return self.data.get(key, {}).get(_bytes(field))

    def _hmget(self, key, fields):
        return [self._hget(key, field) for field in fields]

    def _hlen(self, key):
        return len(self.data.get(key, {}))

    def _hkeys(self, key):
        return list(self.data.get(key, {}))

    def _hdel(self, key, field):
        self.data.get(key, {}).pop(_bytes(field), None)

    def _rpush(self, key, *values):
        self._written(*values)
        self.data.setdefault(key, []).extend(_bytes(v) for v in values)
        return len(self.data[key])

    def _lpush(self, key, value):
        self.data.setdefault(key, []).insert(0, _bytes(value))

    def _lrange(self, key, start, end):
        assert (start, end) == (0, -1)
        return list(self.data.get(key, []))

    def _ltrim(self, key, start, end):
        assert start == 0 and end >= 0
        if key in self.data:
            self.data[key] = self.data[key][: end + 1]

    def _lrem(self, key, count, value):
        self.data[key] = [v for v in self.data.get(key, []) if v != _bytes(value)]

    def _brpop(self, keys):
        for key in keys:
            if self.data.get(key):
                return key.encode(), self.data[key].pop()
        self.manager._shutdown = True  # queue is empty: let the worker stop


class FakePipeline:
    def __init__(self, redis):
        self.redis = redis
        self.commands = []

    def __getattr__(self, name):
        return lambda *args: self.commands.append((name, *args))

    async def execute(self):
        fail = None
        names = [name for name, *_ in self.commands]
        if "hset" in names:
            fail, self.redis.fail_next_save = self.redis.fail_next_save, None
        if "rpush" in names:
            self.redis.appends += 1
            fail = self.redis.on_append(self.redis.appends) or fail
        if fail == "before":
            raise RedisConnectionError("connection lost")
        replies = [self.redis.run(*command) for command in self.commands]
        if fail == "after":
            raise RedisConnectionError("reply lost")
        return replies


class Engine:
    async def extract_batch(self, request):
        return [_result(url) for url in request.urls]


def _result(url):
    return ExtractionResult(
        id=url,
        url=url,
        status=ExtractionStatus.COMPLETED,
        data={"text": "x" * 500},
        metadata={"seen": datetime(2026, 1, 2, 3, 4, 5)},
        cost_estimate=0.5,
        created_at=datetime(2026, 1, 2, 3, 4, 6),
    )


def _job(urls=20):
    urls = [f"https://example.com/{i}" for i in range(urls)]
    return BatchExtractionJob(
        request=ExtractionRequest(urls=urls, schema={"name": "s"}), total_urls=len(urls)
    )


def _manager():
    manager = JobManager()
    manager.redis = FakeRedis()
    manager.redis.manager = manager
    manager.extraction_engine = Engine()
    return manager


async def _assert_complete(manager, job):
    saved = await manager.get_job(job.id)
    assert [r.url for r in saved.results] == job.request.urls
    assert saved.completed_urls == job.total_urls
    assert saved.status == ExtractionStatus.COMPLETED


@pytest.mark.asyncio
async def test_each_result_and_the_request_are_written_once():
    async def written(urls):
        manager = _manager()
        job = _job(urls)
        await manager.submit_job(job)
        await manager._worker("w")
        await _assert_complete(manager, job)

        calls = manager.redis.calls
        assert sum(len(c) - 2 for c in calls if c[0] == "rpush") == urls + 1
        return manager.redis.bytes_written

    # Rewriting everything per batch would make this about 16x.
    assert await written(400) < 4.2 * await written(100)


@pytest.mark.asyncio
async def test_list_jobs_never_reads_requests_or_results():
    manager = _manager()
    job = _job()
    await manager.submit_job(job)
    await manager._worker("w")
    manager.redis.calls.clear()

    [listed] = await manager.list_jobs(status="completed")

    assert [c[0] for c in manager.redis.calls] == ["hkeys", "hmget"]
    assert listed == {
        "id": job.id,
        "name": None,
        "status": "completed",
        "progress": 100,
        "total_urls": 20,
        "completed_urls": 20,
        "failed_urls": 0,
        "total_cost": 10.0,
        "created_at": str(job.created_at),
        "completed_at": listed["completed_at"],
    }
    assert len(manager.redis._hget(manager.jobs_storage, job.id)) < 500


@pytest.mark.asyncio
async def test_saved_job_reads_back_unchanged():
    manager = _manager()
    job = _job(5)
    job.results = [_result(url) for url in job.request.urls]
    await manager.update_job(job)

    saved = (await manager.get_job(job.id)).dict()

    expected = job.dict()
    for result in expected["results"]:
        result["metadata"] = {"seen": "2026-01-02 03:04:05"}
    assert saved == expected


OLD_FORMATS = {
    "enum names": str,
    "enum values": lambda v: v.value if isinstance(v, Enum) else str(v),
}


def _save_in_old_format(manager, job, default):
    blob = json.dumps(job.dict(), default=default)
    manager.redis._hset(manager.jobs_storage, job.id, blob)


@pytest.mark.asyncio
@pytest.mark.parametrize("default", OLD_FORMATS.values(), ids=OLD_FORMATS.keys())
async def test_jobs_saved_by_older_versions_still_work(default):
    manager = _manager()
    pending, cancelled, finished = _job(), _job(), _job(5)
    finished.results = [_result(url) for url in finished.request.urls]
    finished.completed_urls = 5
    finished.update_progress()
    for job in (pending, cancelled, finished):
        _save_in_old_format(manager, job, default)
    for job in (pending, cancelled):
        manager.redis._lpush(manager.old_pending_queue, job.id)
    assert (await manager.get_queue_stats())["pending"] == 2

    listed = await manager.list_jobs(status="pending")
    assert [j["id"] for j in listed] == [pending.id, cancelled.id]
    assert (await manager.get_job(pending.id)).request == pending.request
    await _assert_complete(manager, finished)

    assert await manager.cancel_job(cancelled.id)
    await manager._worker("w")

    await _assert_complete(manager, pending)
    saved = await manager.get_job(cancelled.id)
    assert (saved.status, saved.results) == (ExtractionStatus.CANCELLED, [])
    listed = await manager.list_jobs()
    assert [j["status"] for j in listed] == ["completed", "cancelled", "completed"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", ["before", "after"])
@pytest.mark.parametrize("failing", [1, 3])
async def test_lost_connection_neither_drops_nor_repeats_results(fail, failing):
    manager = _manager()
    job = _job()
    items_key = manager._items_key(job.id)
    stored = []

    def on_append(n):
        if n == 0:
            stored.append(0)
            return None
        summary = json.loads(manager.redis._hget(manager.jobs_storage, job.id))
        assert summary["completed_urls"] == manager.redis._llen(items_key) - 1
        stored.append(summary["completed_urls"])
        return fail if n == failing else None

    manager.redis.on_append = on_append
    await manager.submit_job(job)
    await manager._worker("w")

    assert stored[failing + 1] - stored[failing] == (5 if fail == "after" else 0)
    await _assert_complete(manager, job)
    assert manager.redis._llen(items_key) == 21


@pytest.mark.asyncio
async def test_cancel_with_a_stale_copy_keeps_the_workers_results():
    manager = _manager()
    job = _job()
    await manager.submit_job(job)
    stale = await manager.get_job(job.id)

    job.results = [_result(url) for url in job.request.urls[:5]]
    job.completed_urls = 5
    await manager.update_job(job)
    stale.status = ExtractionStatus.CANCELLED
    await manager.update_job(stale)

    # The summary and the results shown always belong together.
    assert (await manager.get_job(job.id)).results == []
    job.results.append(_result(job.request.urls[5]))
    job.completed_urls = 6
    await manager.update_job(job)
    saved = await manager.get_job(job.id)
    assert [r.url for r in saved.results] == job.request.urls[:6]


@pytest.mark.asyncio
async def test_evicted_job_is_restored_by_the_worker_or_reported_missing():
    def evict(n):
        if n == 3:
            del manager.redis.data[manager._items_key(job.id)]

    manager = _manager()
    manager.redis.on_append = evict
    job = _job()
    await manager.submit_job(job)
    await manager._worker("w")
    await _assert_complete(manager, job)

    # With no worker left to restore it, never return a job with results missing.
    del manager.redis.data[manager._items_key(job.id)]
    assert await manager.get_job(job.id) is None


@pytest.mark.asyncio
async def test_cleanup_removes_every_key_of_an_old_job():
    manager = _manager()
    old, recent = _job(5), _job(5)
    for job in (old, recent):
        job.results = [_result(url) for url in job.request.urls]
    old.created_at = datetime(2020, 1, 1)
    await manager.update_job(old)
    await manager.update_job(recent)

    await manager.cleanup_old_jobs()

    assert not [key for key in manager.redis.data if old.id in key]
    assert await manager.get_job(old.id) is None
    assert len((await manager.get_job(recent.id)).results) == 5


@pytest.mark.asyncio
async def test_new_jobs_are_not_offered_to_older_workers():
    manager = _manager()
    await manager.submit_job(_job())

    assert manager.old_pending_queue not in manager.redis.data
    assert (await manager.get_queue_stats())["pending"] == 1


def _expected(job):
    """What must come back if every save simply replaced the whole job."""
    job = job.dict()
    for result in job["results"]:
        result["metadata"] = {"seen": "2026-01-02 03:04:05"}
    return job


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", range(25))
async def test_random_operations_match_saving_the_whole_job(seed):
    rnd = random.Random(seed)
    manager = _manager()
    redis = manager.redis
    model = {}  # job id -> the job as last saved
    running = {}  # the workers' copies
    stale = {}  # copies read earlier by a slow cancel request

    async def save(job, write):
        redis.fail_next_save = fail = rnd.choice([None, None, "before", "after"])
        try:
            await write(job)
        except RedisConnectionError:
            pass
        if fail != "before":
            model[job.id] = _expected(job)

    actions = ["submit", "old job", "batch", "restart", "evict", "cancel"]
    actions += ["read stale", "save stale"]
    for _ in range(80):
        [action] = rnd.choices(actions, weights=[2, 1, 8, 1, 1, 2, 2, 2])
        job = rnd.choice(list(running.values())) if running else None

        if action == "old job":
            job = _job(rnd.randint(1, 40))
            _save_in_old_format(manager, job, rnd.choice(list(OLD_FORMATS.values())))
            model[job.id] = _expected(job)
            running[job.id] = await manager.get_job(job.id)
        elif action == "submit" or job is None:
            job = _job(rnd.randint(1, 40))
            await save(job, manager.submit_job)
            if job.id in model:
                running[job.id] = job
        elif action == "batch":
            urls = job.request.urls[len(job.results) :][:5]
            job.results += [_result(url) for url in urls]
            job.completed_urls = len(job.results)
            job.update_progress()
            await save(job, manager.update_job)
        elif action == "restart":
            manager = JobManager()
            manager.redis = redis
            running = {job_id: await manager.get_job(job_id) for job_id in running}
        elif action == "evict":
            if redis._delete(manager._items_key(job.id)):
                assert await manager.get_job(job.id) is None
            await manager.update_job(job)  # the worker's next save restores it
            model[job.id] = _expected(job)
        elif action == "cancel":
            before = model[job.id]
            can_cancel = before["status"] == ExtractionStatus.PENDING
            assert await manager.cancel_job(job.id) == can_cancel
            if can_cancel:
                cancelled = await manager.get_job(job.id)
                before["status"] = ExtractionStatus.CANCELLED
                before["completed_at"] = cancelled.completed_at
        elif action == "read stale":
            stale[job.id] = await manager.get_job(job.id)
        elif stale:
            _, job = stale.popitem()
            job.status = ExtractionStatus.CANCELLED
            await save(job, manager.update_job)

        if job.id in model:
            assert (await manager.get_job(job.id)).dict() == model[job.id]

    listed = {j["id"]: j for j in await manager.list_jobs(limit=1000)}
    assert listed.keys() == model.keys()
    for job_id, expected in model.items():
        assert (await manager.get_job(job_id)).dict() == expected
        assert listed[job_id]["completed_urls"] == expected["completed_urls"]
        assert listed[job_id]["status"] == expected["status"].value

    await manager.cleanup_old_jobs(days=-1)
    left = {key for key, value in redis.data.items() if value}
    assert left <= {manager.pending_queue, manager.completed_queue}
