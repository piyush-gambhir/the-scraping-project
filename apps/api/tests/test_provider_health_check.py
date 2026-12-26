"""Health checks are real, paid generations, so these tests count them."""

import asyncio

import pytest

from utils.llm_providers import provider_manager as pm
from utils.llm_providers.base import LLMRequest, LLMResponse


class FakeProvider:
    def __init__(self, name):
        self.name = name
        self.calls = 0
        self.success = True
        self.error = None
        self.gate = None

    async def generate(self, request):
        self.calls += 1
        if self.gate:
            await self.gate.wait()
        if self.error:
            raise self.error
        return LLMResponse(
            content="hi",
            tokens_used=1,
            cost_estimate=0.0,
            provider=self.name,
            model="m",
            processing_time=0.0,
            success=self.success,
        )


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(pm, "monotonic", lambda: now[0])
    return now


@pytest.fixture
def make_manager(monkeypatch):
    monkeypatch.setattr(pm.ProviderManager, "_initialize_providers", lambda self: None)

    def make(*names):
        manager = pm.ProviderManager()
        for name in names:
            manager.providers[name] = FakeProvider(name)
            manager.provider_health[name] = True
            manager.provider_stats[name] = {
                "requests": 0,
                "successes": 0,
                "failures": 0,
                "avg_response_time": 0.0,
                "total_cost": 0.0,
            }
        return manager

    return make


def calls(manager):
    return {name: p.calls for name, p in manager.providers.items()}


@pytest.mark.asyncio
async def test_no_providers(make_manager):
    assert await make_manager().health_check() == {}


@pytest.mark.asyncio
async def test_healthy_result_is_reused_for_the_period(clock, make_manager):
    manager = make_manager("a", "b")
    end = clock[0] + pm.HEALTHY_RECHECK_SECONDS
    while clock[0] < end:
        assert await manager.health_check() == {"a": True, "b": True}
        clock[0] += 30
    assert calls(manager) == {"a": 1, "b": 1}

    await manager.health_check()
    assert calls(manager) == {"a": 2, "b": 2}


@pytest.mark.asyncio
async def test_providers_are_checked_together_and_callers_share_one_check(
    make_manager,
):
    manager = make_manager("a", "b")
    gate = asyncio.Event()
    for provider in manager.providers.values():
        provider.gate = gate

    callers = [asyncio.create_task(manager.health_check()) for _ in range(5)]
    await asyncio.sleep(0.01)
    # Both are in flight before either has answered.
    assert calls(manager) == {"a": 1, "b": 1}

    gate.set()
    assert await asyncio.gather(*callers) == [{"a": True, "b": True}] * 5
    assert calls(manager) == {"a": 1, "b": 1}


@pytest.mark.asyncio
async def test_cancelled_caller_does_not_cancel_the_check(make_manager):
    manager = make_manager("a")
    provider = manager.providers["a"]
    provider.gate = asyncio.Event()

    first = asyncio.create_task(manager.health_check())
    second = asyncio.create_task(manager.health_check())
    await asyncio.sleep(0.01)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first

    provider.gate.set()
    assert await second == {"a": True}
    assert provider.calls == 1


@pytest.mark.asyncio
async def test_hanging_provider_is_bounded(monkeypatch, make_manager):
    monkeypatch.setattr(pm, "HEALTH_CHECK_TIMEOUT_SECONDS", 0.05)
    manager = make_manager("a", "hangs", "c")
    manager.providers["hangs"].gate = asyncio.Event()

    result = await asyncio.wait_for(manager.health_check(), 5)

    assert result == {"a": True, "hangs": False, "c": True}
    assert manager.provider_health == result


@pytest.mark.asyncio
@pytest.mark.parametrize("raises", [True, False])
async def test_failed_provider_is_retried_soon_and_recovers(
    clock, make_manager, raises
):
    manager = make_manager("a", "bad")
    bad = manager.providers["bad"]
    if raises:
        bad.error = RuntimeError("boom")
    else:
        bad.success = False

    assert await manager.health_check() == {"a": True, "bad": False}
    await manager.health_check()
    assert calls(manager) == {"a": 1, "bad": 1}

    bad.error, bad.success = None, True
    clock[0] += pm.UNHEALTHY_RECHECK_SECONDS
    assert await manager.health_check() == {"a": True, "bad": True}
    assert manager.provider_health["bad"] is True
    assert calls(manager) == {"a": 1, "bad": 2}


@pytest.mark.asyncio
async def test_failed_extraction_brings_the_next_check_forward(clock, make_manager):
    manager = make_manager("a", "b")
    await manager.health_check()

    manager.providers["a"].success = False
    await manager.generate(LLMRequest(prompt="p"), preferred_provider="a")
    clock[0] += pm.UNHEALTHY_RECHECK_SECONDS

    assert await manager.health_check() == {"a": False, "b": True}
    assert calls(manager) == {"a": 3, "b": 1}  # check, extraction, check
