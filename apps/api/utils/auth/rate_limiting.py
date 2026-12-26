import time
import os
from typing import Dict, Optional
from fastapi import HTTPException, Request
import structlog
import asyncio
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta

logger = structlog.get_logger()


@dataclass
class RateLimitRule:
    requests_per_minute: int = 60
    requests_per_hour: int = 1000
    requests_per_day: int = 10000
    burst_limit: int = 10


class RateLimiter:
    def __init__(self):
        self.request_history: Dict[str, deque] = defaultdict(lambda: deque())
        self.burst_tokens: Dict[str, Dict[str, any]] = defaultdict(lambda: {
            'tokens': 10,
            'last_refill': time.time()
        })
        
        self.default_limits = RateLimitRule()
        
        self.api_key_limits: Dict[str, RateLimitRule] = {}
    
    def set_api_key_limits(self, api_key_name: str, limits: RateLimitRule):
        """Set custom rate limits for specific API key"""
        self.api_key_limits[api_key_name] = limits
    
    def get_client_id(self, request: Request, api_key_name: Optional[str] = None) -> str:
        """Get unique identifier for rate limiting"""
        if api_key_name:
            return f"api_key:{api_key_name}"
        
        client_ip = request.client.host if request.client else "unknown"
        if os.getenv("TRUST_PROXY_HEADERS", "").lower() in ("1", "true", "yes"):
            forwarded_for = request.headers.get("X-Forwarded-For")
            if forwarded_for:
                client_ip = forwarded_for.split(",")[0].strip() or client_ip
        
        return f"ip:{client_ip}"
    
    def get_limits(self, api_key_name: Optional[str] = None) -> RateLimitRule:
        """Get rate limits for client"""
        if api_key_name and api_key_name in self.api_key_limits:
            return self.api_key_limits[api_key_name]
        return self.default_limits
    
    async def check_rate_limit(
        self, 
        request: Request, 
        api_key_name: Optional[str] = None,
        endpoint_type: str = "default"
    ) -> bool:
        """Check if request should be rate limited"""
        
        client_id = self.get_client_id(request, api_key_name)
        limits = self.get_limits(api_key_name)
        current_time = time.time()
        
        if not await self._check_burst_limit(client_id, limits, current_time):
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded: too many requests in burst",
                headers={"Retry-After": "1"}
            )
        
        history = self.request_history[client_id]
        
        cutoff_time = current_time - 86400
        while history and history[0] < cutoff_time:
            history.popleft()
        
        history.append(current_time)
        
        if not self._check_time_limits(history, limits, current_time):
            retry_after = self._calculate_retry_after(history, limits, current_time)
            
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded",
                headers={"Retry-After": str(retry_after)}
            )
        
        logger.debug("Rate limit check passed", 
                    client_id=client_id,
                    requests_count=len(history))
        
        return True
    
    async def _check_burst_limit(
        self, 
        client_id: str, 
        limits: RateLimitRule, 
        current_time: float
    ) -> bool:
        """Check burst limit using token bucket"""
        bucket = self.burst_tokens[client_id]
        
        time_passed = current_time - bucket['last_refill']
        tokens_to_add = min(limits.burst_limit, bucket['tokens'] + time_passed)
        
        bucket['tokens'] = tokens_to_add
        bucket['last_refill'] = current_time
        
        if bucket['tokens'] >= 1:
            bucket['tokens'] -= 1
            return True
        
        return False
    
    def _check_time_limits(
        self, 
        history: deque, 
        limits: RateLimitRule, 
        current_time: float
    ) -> bool:
        """Check time-based rate limits"""
        
        minute_ago = current_time - 60
        minute_requests = sum(1 for t in history if t > minute_ago)
        if minute_requests > limits.requests_per_minute:
            return False
        
        hour_ago = current_time - 3600
        hour_requests = sum(1 for t in history if t > hour_ago)
        if hour_requests > limits.requests_per_hour:
            return False
        
        day_ago = current_time - 86400
        day_requests = sum(1 for t in history if t > day_ago)
        if day_requests > limits.requests_per_day:
            return False
        
        return True
    
    def _calculate_retry_after(
        self, 
        history: deque, 
        limits: RateLimitRule, 
        current_time: float
    ) -> int:
        """Calculate when client can retry"""
        
        minute_ago = current_time - 60
        minute_requests = sum(1 for t in history if t > minute_ago)
        
        if minute_requests > limits.requests_per_minute:
            oldest_in_minute = min(t for t in history if t > minute_ago)
            return int(oldest_in_minute + 60 - current_time + 1)
        
        hour_ago = current_time - 3600
        hour_requests = sum(1 for t in history if t > hour_ago)
        
        if hour_requests > limits.requests_per_hour:
            oldest_in_hour = min(t for t in history if t > hour_ago)
            return int(oldest_in_hour + 3600 - current_time + 1)
        
        return 60
    
    def get_rate_limit_info(
        self, 
        request: Request, 
        api_key_name: Optional[str] = None
    ) -> Dict[str, any]:
        """Get current rate limit status for client"""
        
        client_id = self.get_client_id(request, api_key_name)
        limits = self.get_limits(api_key_name)
        current_time = time.time()
        
        history = self.request_history[client_id]
        
        minute_ago = current_time - 60
        hour_ago = current_time - 3600
        day_ago = current_time - 86400
        
        minute_requests = sum(1 for t in history if t > minute_ago)
        hour_requests = sum(1 for t in history if t > hour_ago)
        day_requests = sum(1 for t in history if t > day_ago)
        
        return {
            "limits": {
                "requests_per_minute": limits.requests_per_minute,
                "requests_per_hour": limits.requests_per_hour,
                "requests_per_day": limits.requests_per_day,
                "burst_limit": limits.burst_limit
            },
            "current_usage": {
                "requests_last_minute": minute_requests,
                "requests_last_hour": hour_requests,
                "requests_last_day": day_requests
            },
            "remaining": {
                "requests_per_minute": max(0, limits.requests_per_minute - minute_requests),
                "requests_per_hour": max(0, limits.requests_per_hour - hour_requests),
                "requests_per_day": max(0, limits.requests_per_day - day_requests)
            },
            "reset_times": {
                "minute_reset": int(current_time + 60),
                "hour_reset": int(current_time + 3600),
                "day_reset": int(current_time + 86400)
            }
        }


rate_limiter = RateLimiter()


async def apply_rate_limit(
    request: Request,
    api_key_name: Optional[str] = None,
    endpoint_type: str = "default"
):
    """Middleware function to apply rate limiting"""
    await rate_limiter.check_rate_limit(request, api_key_name, endpoint_type)
    return True