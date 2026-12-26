"""Failover between LLM providers, checked by counting provider calls."""

import asyncio

import pytest

from app.config import settings
from utils.llm_providers import base
from utils.llm_providers import provider_manager as pm
from utils.llm_providers.azure_openai_provider import AzureOpenAIProvider
from utils.llm_providers.base import LLMRequest, LLMResponse

REQUEST = LLMRequest(prompt="p", max_tokens=10)


class _Provider:
    default_model = "m"

    def __init__(self, name, cost, mode):
        self.name, self.cost, self.mode = name, cost, mode
        self.calls = self.cancelled = 0

    def get_token_count(self, text):
        return 1

    def estimate_cost(self, prompt_tokens, completion_tokens, model):
        return self.cost

    async def generate(self, request):
        self.calls += 1
        mode = self.mode.pop(0) if isinstance(self.mode, list) else self.mode
        try:
            # Healthy answers are slower than failures, as with real providers.
            await asyncio.sleep({"hang": 3600, "ok": 0.01}.get(mode, 0))
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        return LLMResponse(
            content="{}" if mode == "ok" else "",
            tokens_used=1,
            cost_estimate=0.0,
            provider=self.name,
            model="m",
            # "gave_up" failed by itself after the 600s its SDK allows.
            processing_time={"gave_up": 600.0, "ok": 1.0}.get(mode, 0.001),
            success=mode == "ok",
            error_message=None if mode == "ok" else f"{self.name} down",
        )


@pytest.fixture
def make(monkeypatch):
    for key in ("openai", "anthropic", "google", "azure_openai", "together", "nvidia"):
        monkeypatch.setattr(settings, f"{key}_api_key", None)

    def _make(*modes):
        """One provider per mode, cheapest first: p0, p1, ..."""
        manager = pm.ProviderManager()
        for i, mode in enumerate(modes):
            name = f"p{i}"
            manager.providers[name] = _Provider(name, i + 1, mode)
            manager.provider_health[name] = True
            manager.provider_stats[name] = {
                "requests": 0,
                "successes": 0,
                "failures": 0,
                "avg_response_time": 0.0,
                "total_cost": 0.0,
            }
        return manager

    return _make


@pytest.fixture
def short_limit(monkeypatch):
    """A hang ends after 0.05s and counts as the 610s it stands for."""

    async def wait_for(call, timeout):
        return await real_wait_for(call, 0.05 if timeout == 610 else timeout)

    real_wait_for = asyncio.wait_for
    monkeypatch.setattr(base.asyncio, "wait_for", wait_for)


def _calls(manager):
    return [p.calls for p in manager.providers.values()]


@pytest.mark.asyncio
async def test_success_calls_only_the_cheapest_provider(make):
    manager = make("ok", "ok", "ok")
    res = await manager.generate_with_failover(REQUEST)
    assert res.success and res.provider == "p0"
    assert _calls(manager) == [1, 0, 0]


@pytest.mark.asyncio
async def test_every_url_fails_over_from_a_broken_provider(make):
    manager = make("fail", "ok")
    for i in range(1, 6):
        res = await manager.generate_with_failover(REQUEST)
        assert res.success and res.provider == "p1"
        assert _calls(manager) == [i, i]


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["fail", "hang"])
async def test_20_urls_at_once_fail_over(make, short_limit, bad):
    manager = make(bad, "ok", "ok")
    results = await asyncio.gather(
        *[manager.generate_with_failover(REQUEST) for _ in range(20)]
    )
    assert all(r.success for r in results)
    assert _calls(manager)[0] == 20 and sum(_calls(manager)) == 40


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "providers, calls",
    [(1, [4]), (2, [2, 2]), (3, [2, 1, 1]), (4, [1] * 4), (6, [1] * 6)],
)
async def test_all_down_makes_four_attempts_or_one_each(make, providers, calls):
    manager = make(*["fail"] * providers)
    res = await manager.generate_with_failover(REQUEST)
    assert not res.success and res.error_message == "p0 down"
    assert _calls(manager) == calls


@pytest.mark.asyncio
async def test_first_error_is_returned_and_preferred_goes_first(make):
    manager = make("fail", "fail", "fail")
    res = await manager.generate_with_failover(REQUEST, preferred_provider="p2")
    assert res.error_message == "p2 down"
    assert _calls(manager) == [1, 1, 2]


@pytest.mark.asyncio
async def test_single_provider_is_rescued_by_the_fourth_attempt(make):
    manager = make(["fail", "fail", "fail", "ok"])
    assert (await manager.generate_with_failover(REQUEST)).success


@pytest.mark.asyncio
@pytest.mark.parametrize("slow", ["hang", "gave_up"])
@pytest.mark.parametrize(
    "others, calls", [([], [2]), (["fail"], [2, 2]), (["hang", "hang"], [2, 1, 1])]
)
async def test_only_one_slow_failure_is_repeated(
    make, short_limit, slow, others, calls
):
    manager = make(slow, *others)
    assert not (await manager.generate_with_failover(REQUEST)).success
    assert _calls(manager) == calls


@pytest.mark.asyncio
@pytest.mark.parametrize("others", [[], ["fail"]])
async def test_one_hang_loses_nothing(make, short_limit, others):
    manager = make(["hang", "ok"], *others)
    assert (await manager.generate_with_failover(REQUEST)).success
    assert manager.provider_health["p0"]


@pytest.mark.asyncio
async def test_hang_counts_as_a_failure_in_the_stats(make, short_limit):
    manager = make("hang")
    res = await manager.generate_with_failover(REQUEST)
    assert res.error_message == "No answer within 610s"
    stats = manager.provider_stats["p0"]
    assert stats["failures"] == 2 and stats["avg_response_time"] == 610
    assert manager.providers["p0"].cancelled == 2


@pytest.mark.asyncio
async def test_cancelling_the_request_stops_it_without_more_calls(make):
    manager = make("hang", "ok")
    task = asyncio.create_task(manager.generate_with_failover(REQUEST))
    await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert _calls(manager) == [1, 0]
    assert manager.providers["p0"].cancelled == 1
    assert manager.provider_health["p0"]


def test_limit_is_above_what_the_sdks_allow_for_one_request():
    from anthropic import AsyncAnthropic
    from openai import AsyncOpenAI

    from utils.llm_providers.google_provider import GENERATE_DEADLINE_SECONDS

    for client in (AsyncOpenAI(api_key="k"), AsyncAnthropic(api_key="k")):
        assert client.timeout.read < base.GENERATE_LIMIT_SECONDS
    assert GENERATE_DEADLINE_SECONDS < base.GENERATE_LIMIT_SECONDS


def test_azure_provider_name_matches_its_manager_key():
    provider = AzureOpenAIProvider("k", "https://example.invalid", "d")
    assert provider.name == "azure_openai"
