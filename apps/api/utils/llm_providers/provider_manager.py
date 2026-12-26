import asyncio
from time import monotonic
from typing import Dict, List, Optional, Any, Tuple
from enum import Enum
import structlog

from app.config import settings
from .base import (
    GENERATE_LIMIT_SECONDS,
    BaseLLMProvider,
    LLMRequest,
    LLMResponse,
    generate_within_limit,
)
from .openai_provider import OpenAIProvider
from .anthropic_provider import AnthropicProvider
from .google_provider import GoogleProvider
from .azure_openai_provider import AzureOpenAIProvider
from .together_provider import TogetherProvider
from .nvidia_provider import NvidiaProvider

logger = structlog.get_logger()

# Checking a provider is a real, paid generation, and Docker asks for the health
# every 30 s with a 10 s limit. A working provider is therefore checked rarely.
# A failing one gets no extractions, so it is retried on every Docker check.
HEALTH_CHECK_TIMEOUT_SECONDS = 5
HEALTHY_RECHECK_SECONDS = 15 * 60
UNHEALTHY_RECHECK_SECONDS = 20


class ProviderStrategy(Enum):
    COST_OPTIMIZED = "cost_optimized"
    PERFORMANCE = "performance"
    BALANCED = "balanced"
    ROUND_ROBIN = "round_robin"


class ProviderManager:
    def __init__(self):
        self.providers: Dict[str, BaseLLMProvider] = {}
        self.provider_health: Dict[str, bool] = {}
        self.provider_stats: Dict[str, Dict[str, Any]] = {}
        # Per provider: when it was last checked, and its failure count then.
        self._last_checks: Dict[str, Tuple[float, int]] = {}
        self._running_check: Optional[asyncio.Future] = None
        self._initialize_providers()

    def _initialize_providers(self):
        """Initialize available LLM providers based on configuration"""
        if settings.openai_api_key:
            try:
                self.providers["openai"] = OpenAIProvider(settings.openai_api_key)
                self.provider_health["openai"] = True
                self.provider_stats["openai"] = {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "avg_response_time": 0.0,
                    "total_cost": 0.0,
                }
                logger.info("OpenAI provider initialized")
            except Exception as e:
                logger.error("Failed to initialize OpenAI provider", error=str(e))

        if settings.anthropic_api_key:
            try:
                self.providers["anthropic"] = AnthropicProvider(
                    settings.anthropic_api_key
                )
                self.provider_health["anthropic"] = True
                self.provider_stats["anthropic"] = {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "avg_response_time": 0.0,
                    "total_cost": 0.0,
                }
                logger.info("Anthropic provider initialized")
            except Exception as e:
                logger.error("Failed to initialize Anthropic provider", error=str(e))

        if settings.google_api_key:
            try:
                self.providers["google"] = GoogleProvider(settings.google_api_key)
                self.provider_health["google"] = True
                self.provider_stats["google"] = {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "avg_response_time": 0.0,
                    "total_cost": 0.0,
                }
                logger.info("Google provider initialized")
            except Exception as e:
                logger.error("Failed to initialize Google provider", error=str(e))
        if settings.azure_openai_api_key and settings.azure_openai_endpoint:
            try:
                deployment = "gpt-4o-mini"
                self.providers["azure_openai"] = AzureOpenAIProvider(
                    api_key=settings.azure_openai_api_key,
                    endpoint=settings.azure_openai_endpoint,
                    deployment=deployment,
                )
                self.provider_health["azure_openai"] = True
                self.provider_stats["azure_openai"] = {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "avg_response_time": 0.0,
                    "total_cost": 0.0,
                }
                logger.info("Azure OpenAI provider initialized")
            except Exception as e:
                logger.error("Failed to initialize Azure OpenAI provider", error=str(e))
        if settings.together_api_key:
            try:
                self.providers["together"] = TogetherProvider(settings.together_api_key)
                self.provider_health["together"] = True
                self.provider_stats["together"] = {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "avg_response_time": 0.0,
                    "total_cost": 0.0,
                }
                logger.info("Together.ai provider initialized")
            except Exception as e:
                logger.error("Failed to initialize Together.ai provider", error=str(e))
        if settings.nvidia_api_key:
            try:
                self.providers["nvidia"] = NvidiaProvider(settings.nvidia_api_key)
                self.provider_health["nvidia"] = True
                self.provider_stats["nvidia"] = {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "avg_response_time": 0.0,
                    "total_cost": 0.0,
                }
                logger.info("NVIDIA provider initialized")
            except Exception as e:
                logger.error("Failed to initialize NVIDIA provider", error=str(e))

        if not self.providers:
            logger.warning("No LLM providers initialized! Check your API keys.")

    async def generate(
        self,
        request: LLMRequest,
        preferred_provider: Optional[str] = None,
        strategy: ProviderStrategy = ProviderStrategy.COST_OPTIMIZED,
    ) -> LLMResponse:
        """Generate response using the best available provider"""

        if preferred_provider and preferred_provider in self.providers:
            provider = self.providers[preferred_provider]
            if self.provider_health.get(preferred_provider, False):
                return await self._generate_with_provider(provider, request)

        provider = self._select_provider(request, strategy)
        if not provider:
            return LLMResponse(
                content="",
                tokens_used=0,
                cost_estimate=0.0,
                provider="none",
                model="none",
                processing_time=0.0,
                success=False,
                error_message="No available providers",
            )

        return await self._generate_with_provider(provider, request)

    async def generate_with_failover(
        self,
        request: LLMRequest,
        preferred_provider: Optional[str] = None,
        strategy: ProviderStrategy = ProviderStrategy.COST_OPTIMIZED,
    ) -> LLMResponse:
        """Like generate(), but after a failure try each other provider once.

        Then the same providers are tried again in turn, up to 4 attempts in
        total. Only one slow failure, such as a timeout, is tried again. If
        nothing works, the first failure is returned.
        """
        first = await self.generate(request, preferred_provider, strategy)
        if first.success or first.provider not in self.providers:
            return first

        failures = [first]
        for alt in [ProviderStrategy.PERFORMANCE, ProviderStrategy.BALANCED] + [
            ProviderStrategy.ROUND_ROBIN
        ] * len(self.providers):
            tried = [failure.provider for failure in failures]
            provider = self._select_provider(request, alt, exclude=tried)
            if provider is None:
                break
            response = await self._generate_with_provider(provider, request)
            if response.success:
                return response
            failures.append(response)

        attempts = len(failures)
        repeated_slow_failure = False
        while failures and attempts < 4:
            failure = failures.pop(0)
            if failure.processing_time > GENERATE_LIMIT_SECONDS / 2:
                if repeated_slow_failure:
                    continue
                repeated_slow_failure = True
            response = await self._generate_with_provider(
                self.providers[failure.provider], request
            )
            if response.success:
                return response
            attempts += 1
            failures.append(response)

        return first

    def _select_provider(
        self,
        request: LLMRequest,
        strategy: ProviderStrategy,
        exclude: Optional[List[str]] = None,
    ) -> Optional[BaseLLMProvider]:
        """Select the best provider based on strategy"""
        available_providers = [
            (name, provider)
            for name, provider in self.providers.items()
            if self.provider_health.get(name, False) and name not in (exclude or [])
        ]

        if not available_providers:
            return None

        if strategy == ProviderStrategy.COST_OPTIMIZED:
            return self._select_cheapest_provider(available_providers, request)
        elif strategy == ProviderStrategy.PERFORMANCE:
            return self._select_fastest_provider(available_providers)
        elif strategy == ProviderStrategy.BALANCED:
            return self._select_balanced_provider(available_providers, request)
        else:
            return self._select_round_robin_provider(available_providers)

    def _select_cheapest_provider(
        self, providers: List[tuple], request: LLMRequest
    ) -> BaseLLMProvider:
        """Select provider with lowest estimated cost"""
        best_provider = None
        lowest_cost = float("inf")

        for name, provider in providers:
            prompt_tokens = provider.get_token_count(request.prompt)
            estimated_completion_tokens = min(request.max_tokens or 1000, 1000)

            cost = provider.estimate_cost(
                prompt_tokens, estimated_completion_tokens, provider.default_model
            )

            if cost < lowest_cost:
                lowest_cost = cost
                best_provider = provider

        return best_provider or providers[0][1]

    def _select_fastest_provider(self, providers: List[tuple]) -> BaseLLMProvider:
        """Select provider with best average response time"""
        best_provider = None
        best_time = float("inf")

        for name, provider in providers:
            avg_time = self.provider_stats[name]["avg_response_time"]
            if avg_time < best_time:
                best_time = avg_time
                best_provider = provider

        return best_provider or providers[0][1]

    def _select_balanced_provider(
        self, providers: List[tuple], request: LLMRequest
    ) -> BaseLLMProvider:
        """Select provider balancing cost and performance"""
        best_provider = None
        best_score = float("inf")

        for name, provider in providers:
            prompt_tokens = provider.get_token_count(request.prompt)
            estimated_completion_tokens = min(request.max_tokens or 1000, 1000)
            cost = provider.estimate_cost(
                prompt_tokens, estimated_completion_tokens, provider.default_model
            )

            avg_time = self.provider_stats[name]["avg_response_time"]
            normalized_time = avg_time / 10.0

            score = cost + normalized_time

            if score < best_score:
                best_score = score
                best_provider = provider

        return best_provider or providers[0][1]

    def _select_round_robin_provider(self, providers: List[tuple]) -> BaseLLMProvider:
        """Simple round-robin selection"""
        total_requests = sum(
            stats["requests"] for stats in self.provider_stats.values()
        )
        selected_index = total_requests % len(providers)
        return providers[selected_index][1]

    async def _generate_with_provider(
        self, provider: BaseLLMProvider, request: LLMRequest
    ) -> LLMResponse:
        """Generate response with specific provider and update stats"""
        provider_name = provider.name

        try:
            self.provider_stats[provider_name]["requests"] += 1

            response = await generate_within_limit(provider, request)

            if response.success:
                self.provider_stats[provider_name]["successes"] += 1
                self.provider_health[provider_name] = True
            else:
                self.provider_stats[provider_name]["failures"] += 1

            stats = self.provider_stats[provider_name]
            current_avg = stats["avg_response_time"]
            total_requests = stats["requests"]
            stats["avg_response_time"] = (
                current_avg * (total_requests - 1) + response.processing_time
            ) / total_requests

            stats["total_cost"] += response.cost_estimate

            return response

        except Exception as e:
            self.provider_stats[provider_name]["failures"] += 1
            logger.error(f"Provider {provider_name} failed", error=str(e))

            stats = self.provider_stats[provider_name]
            failure_rate = stats["failures"] / max(stats["requests"], 1)
            if failure_rate > 0.5:
                self.provider_health[provider_name] = False

            return LLMResponse(
                content="",
                tokens_used=0,
                cost_estimate=0.0,
                provider=provider_name,
                model=provider.default_model,
                processing_time=0.0,
                success=False,
                error_message=str(e),
            )

    def get_provider_stats(self) -> Dict[str, Any]:
        """Get comprehensive provider statistics"""
        return {
            "providers": list(self.providers.keys()),
            "health": self.provider_health.copy(),
            "stats": self.provider_stats.copy(),
            "total_providers": len(self.providers),
        }

    async def health_check(self) -> Dict[str, bool]:
        """Report provider health, checking only providers whose result is too old"""
        if self._running_check is None or self._running_check.done():
            due = [name for name in self.providers if self._is_check_due(name)]
            self._running_check = (
                asyncio.gather(*(self._check_provider(name) for name in due))
                if due
                else None
            )

        if self._running_check is not None:
            # Shielded: a caller that goes away must not cancel the check that
            # other callers are waiting for.
            await asyncio.shield(self._running_check)

        return {name: self.provider_health[name] for name in self.providers}

    def _is_check_due(self, name: str) -> bool:
        if name not in self._last_checks:
            return True

        checked_at, failures = self._last_checks[name]
        # An extraction that failed since the last check puts a healthy result in
        # doubt, so an outage under traffic is not hidden for the long period.
        trusted = (
            self.provider_health[name]
            and self.provider_stats[name]["failures"] == failures
        )
        period = HEALTHY_RECHECK_SECONDS if trusted else UNHEALTHY_RECHECK_SECONDS
        return monotonic() - checked_at >= period

    async def _check_provider(self, name: str) -> None:
        test_request = LLMRequest(
            prompt="Hello, this is a health check.", max_tokens=10
        )
        failures = self.provider_stats[name]["failures"]

        try:
            response = await asyncio.wait_for(
                self.providers[name].generate(test_request),
                HEALTH_CHECK_TIMEOUT_SECONDS,
            )
            self.provider_health[name] = response.success
        except Exception as e:
            self.provider_health[name] = False
            logger.error(f"Health check failed for {name}", error=repr(e))

        self._last_checks[name] = (monotonic(), failures)
