import json
import hashlib
from typing import Optional, Dict, Any
from datetime import datetime, timedelta
from redis import asyncio as aioredis
import structlog

from app.config import settings
from utils.models.extraction import ExtractionResult, ExtractionStatus

logger = structlog.get_logger()


class CacheManager:
    """Manages caching for web scraping results"""

    def __init__(self):
        self.redis: Optional[aioredis.Redis] = None
        self.cache_prefix = "scraping:cache"
        self.default_ttl = settings.cache_ttl
        self._initialized = False

    async def _initialize(self):
        """Initialize Redis connection"""
        if self._initialized:
            return

        try:
            self.redis = await aioredis.from_url(settings.redis_url)
            self._initialized = True
            logger.info("Cache manager initialized")
        except Exception as e:
            logger.error("Failed to initialize cache manager", error=str(e))
            raise

    def _generate_cache_key(self, url: str, schema: Dict[str, Any]) -> str:
        """Generate cache key from URL and schema"""
        content = f"{url}:{json.dumps(schema, sort_keys=True)}"
        hash_object = hashlib.sha256(content.encode())
        return f"{self.cache_prefix}:{hash_object.hexdigest()}"

    async def get(self, url: str, schema: Dict[str, Any]) -> Optional[ExtractionResult]:
        """Get cached extraction result"""
        if not settings.enable_caching:
            return None

        await self._initialize()

        try:
            cache_key = self._generate_cache_key(url, schema)
            cached_data = await self.redis.get(cache_key)

            if cached_data:
                result_dict = json.loads(cached_data)

                created_at = datetime.fromisoformat(result_dict.get("created_at", ""))
                if datetime.utcnow() - created_at > timedelta(seconds=self.default_ttl):
                    await self.redis.delete(cache_key)
                    return None

                logger.info("Cache hit", url=url, cache_key=cache_key)
                return ExtractionResult(**result_dict)

            return None

        except Exception as e:
            logger.error("Cache get failed", url=url, error=str(e))
            return None

    async def set(
        self,
        url: str,
        schema: Dict[str, Any],
        result: ExtractionResult,
        ttl: Optional[int] = None,
    ):
        """Cache extraction result"""
        if not settings.enable_caching:
            return

        await self._initialize()

        try:
            cache_key = self._generate_cache_key(url, schema)
            cache_ttl = ttl or self.default_ttl

            if result.status == ExtractionStatus.COMPLETED and result.data:
                result_dict = result.dict()
                await self.redis.setex(
                    cache_key, cache_ttl, json.dumps(result_dict, default=str)
                )

                logger.info("Cache set", url=url, cache_key=cache_key, ttl=cache_ttl)

        except Exception as e:
            logger.error("Cache set failed", url=url, error=str(e))

    async def invalidate(self, url: str, schema: Dict[str, Any]):
        """Invalidate cached result for specific URL and schema"""
        await self._initialize()

        try:
            cache_key = self._generate_cache_key(url, schema)
            await self.redis.delete(cache_key)
            logger.info("Cache invalidated", url=url, cache_key=cache_key)

        except Exception as e:
            logger.error("Cache invalidation failed", url=url, error=str(e))

    async def invalidate_url(self, url: str):
        """Invalidate all cached results for a URL (all schemas)"""
        await self._initialize()

        try:
            url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]
            pattern = f"{self.cache_prefix}:*{url_hash}*"

            keys = await self.redis.keys(pattern)
            if keys:
                await self.redis.delete(*keys)
                logger.info("URL cache invalidated", url=url, keys_count=len(keys))

        except Exception as e:
            logger.error("URL cache invalidation failed", url=url, error=str(e))

    _SCAN_BATCH_SIZE = 250

    async def _iter_cache_batches(self, pattern: str):
        """Yield cache keys in bounded batches using non-blocking SCAN."""
        batch = []
        async for key in self.redis.scan_iter(match=pattern, count=self._SCAN_BATCH_SIZE):
            batch.append(key)
            if len(batch) >= self._SCAN_BATCH_SIZE:
                yield batch
                batch = []
        if batch:
            yield batch

    async def clear_expired(self) -> int:
        """Remove expired cache entries and return number removed"""
        await self._initialize()

        try:
            pattern = f"{self.cache_prefix}:*"
            expired_count = 0

            async for keys in self._iter_cache_batches(pattern):
                ttl_pipe = self.redis.pipeline(transaction=False)
                for key in keys:
                    ttl_pipe.ttl(key)
                ttls = await ttl_pipe.execute()

                no_ttl_keys = [key for key, ttl in zip(keys, ttls) if ttl == -1]
                if not no_ttl_keys:
                    continue

                get_pipe = self.redis.pipeline(transaction=False)
                for key in no_ttl_keys:
                    get_pipe.get(key)
                values = await get_pipe.execute()

                to_delete = []
                for key, cached_data in zip(no_ttl_keys, values):
                    if not cached_data:
                        continue
                    try:
                        result_dict = json.loads(cached_data)
                        created_at = datetime.fromisoformat(
                            result_dict.get("created_at", "")
                        )
                        if datetime.utcnow() - created_at > timedelta(
                            seconds=self.default_ttl
                        ):
                            to_delete.append(key)
                    except Exception:
                        to_delete.append(key)

                if to_delete:
                    await self.redis.delete(*to_delete)
                    expired_count += len(to_delete)

            if expired_count > 0:
                logger.info("Expired cache entries removed", count=expired_count)
            return expired_count

        except Exception as e:
            logger.error("Failed to clear expired cache", error=str(e))
            return 0

    async def get_cache_stats(self) -> Dict[str, Any]:
        """Get cache statistics"""
        await self._initialize()

        try:
            pattern = f"{self.cache_prefix}:*"
            total_entries = 0
            total_size = 0
            expired_entries = 0

            async for keys in self._iter_cache_batches(pattern):
                total_entries += len(keys)
                pipe = self.redis.pipeline(transaction=False)
                for key in keys:
                    pipe.memory_usage(key)
                    pipe.ttl(key)
                results = await pipe.execute()

                for i in range(0, len(results), 2):
                    size, ttl = results[i], results[i + 1]
                    if size:
                        total_size += size
                    if ttl == -2:
                        expired_entries += 1

            return {
                "total_entries": total_entries,
                "total_size_bytes": total_size,
                "expired_entries": expired_entries,
                "hit_rate": await self._calculate_hit_rate(),
                "default_ttl": self.default_ttl,
            }

        except Exception as e:
            logger.error("Failed to get cache stats", error=str(e))
            return {}

    async def _calculate_hit_rate(self) -> float:
        """Calculate cache hit rate from Redis info"""
        try:
            info = await self.redis.info("stats")
            hits = info.get("keyspace_hits", 0)
            misses = info.get("keyspace_misses", 0)

            if hits + misses == 0:
                return 0.0

            return hits / (hits + misses)

        except Exception as e:
            logger.error("Failed to calculate hit rate", error=str(e))
            return 0.0

    async def warm_cache(self, urls: list, schema: Dict[str, Any]):
        """Pre-warm cache with common URLs and schema combinations"""
        logger.info("Cache warming not implemented yet", urls_count=len(urls))
        pass

    async def cleanup(self):
        """Clean up cache resources"""
        if self.redis:
            await self.redis.close()
            self._initialized = False
            logger.info("Cache manager cleaned up")
