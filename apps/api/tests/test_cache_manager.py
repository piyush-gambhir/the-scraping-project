from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from utils.caching import CacheManager


class _FakePipeline:
    def __init__(self, redis):
        self.redis = redis
        self.ops = []

    def ttl(self, key):
        self.ops.append(("ttl", key))
        return self

    def get(self, key):
        self.ops.append(("get", key))
        return self

    def memory_usage(self, key):
        self.ops.append(("memory_usage", key))
        return self

    async def execute(self):
        results = []
        for op, key in self.ops:
            if op == "ttl":
                results.append(self.redis.ttls.get(key, -2))
            elif op == "get":
                results.append(self.redis.store.get(key))
            elif op == "memory_usage":
                results.append(self.redis.sizes.get(key))
        self.ops.clear()
        return results


class _FakeRedis:
    def __init__(self, store, ttls, sizes):
        self.store = store
        self.ttls = ttls
        self.sizes = sizes
        self.deleted = []
        self.pipelines_created = 0
        self.keys_called = False

    async def keys(self, pattern):
        self.keys_called = True
        raise AssertionError("Blocking redis.keys() must not be called")

    async def scan_iter(self, match=None, count=None):
        for key in list(self.store.keys()):
            yield key

    def pipeline(self, transaction=False):
        self.pipelines_created += 1
        return _FakePipeline(self)

    async def delete(self, *keys):
        self.deleted.extend(keys)
        for key in keys:
            self.store.pop(key, None)

    async def info(self, section=None):
        return {"keyspace_hits": 3, "keyspace_misses": 1}

    async def close(self):
        pass


@pytest.mark.asyncio
async def test_get_cache_stats_uses_scan_and_pipeline():
    cm = CacheManager()
    cm._initialized = True
    cm.redis = _FakeRedis(
        store={
            "scraping:cache:a": '{"created_at": "2026-01-01T00:00:00"}',
            "scraping:cache:b": '{"created_at": "2026-01-01T00:00:00"}',
        },
        ttls={"scraping:cache:a": 100, "scraping:cache:b": -2},
        sizes={"scraping:cache:a": 128, "scraping:cache:b": None},
    )

    stats = await cm.get_cache_stats()

    assert not cm.redis.keys_called
    assert cm.redis.pipelines_created == 1
    assert stats["total_entries"] == 2
    assert stats["total_size_bytes"] == 128
    assert stats["expired_entries"] == 1
    assert stats["hit_rate"] == 0.75


@pytest.mark.asyncio
async def test_clear_expired_uses_scan_and_batches_deletes():
    cm = CacheManager()
    cm._initialized = True
    old_ts = (datetime.utcnow() - timedelta(seconds=cm.default_ttl + 60)).isoformat()
    fresh_ts = datetime.utcnow().isoformat()
    cm.redis = _FakeRedis(
        store={
            "scraping:cache:old": f'{{"created_at": "{old_ts}"}}',
            "scraping:cache:fresh": f'{{"created_at": "{fresh_ts}"}}',
            "scraping:cache:ttl": f'{{"created_at": "{old_ts}"}}',
        },
        ttls={"scraping:cache:old": -1, "scraping:cache:fresh": -1, "scraping:cache:ttl": 300},
        sizes={},
    )

    removed = await cm.clear_expired()

    assert not cm.redis.keys_called
    assert removed == 1
    assert cm.redis.deleted == ["scraping:cache:old"]
    assert cm.redis.pipelines_created == 2
