import asyncio
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List, Tuple
from pydantic import BaseModel
from enum import Enum


class ProviderType(Enum):
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GOOGLE = "google"
    AZURE_OPENAI = "azure_openai"
    TOGETHER = "together"
    NVIDIA = "nvidia"


class LLMResponse(BaseModel):
    content: str
    tokens_used: int
    cost_estimate: float
    provider: str
    model: str
    processing_time: float
    success: bool
    error_message: Optional[str] = None


class LLMRequest(BaseModel):
    prompt: str
    system_prompt: Optional[str] = None
    max_tokens: Optional[int] = None
    temperature: float = 0.1
    model: Optional[str] = None
    json_mode: bool = False


class BaseLLMProvider(ABC):
    def __init__(self, api_key: str, model: Optional[str] = None):
        self.api_key = api_key
        self.model = model
        self.name = self.__class__.__name__.lower().replace("provider", "")

    @abstractmethod
    async def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate response from LLM"""
        pass

    @abstractmethod
    def get_available_models(self) -> List[str]:
        """Get list of available models for this provider"""
        pass

    @abstractmethod
    def estimate_cost(
        self, prompt_tokens: int, completion_tokens: int, model: str
    ) -> float:
        """Estimate cost for given token usage"""
        pass

    @abstractmethod
    def get_token_count(self, text: str) -> int:
        """Get approximate token count for text"""
        pass

    @property
    @abstractmethod
    def default_model(self) -> str:
        """Get default model for this provider"""
        pass

    async def generate_batch(self, requests: List[LLMRequest]) -> List[LLMResponse]:
        """Generate multiple results in one provider call if supported.

        Default implementation falls back to per-request generate.
        """
        results: List[LLMResponse] = []
        for req in requests:
            results.append(await self.generate(req))
        return results

    def validate_api_key(self) -> bool:
        """Validate API key is present and potentially valid"""
        return bool(self.api_key and len(self.api_key) > 10)


# Limit for one generate() call, SDK retries included. The SDKs wait up to 600s
# for each HTTP request, and Gemini retries for up to 600s, so an answer that
# they would return in that time is never cut off.
GENERATE_LIMIT_SECONDS = 610


async def generate_within_limit(
    provider: BaseLLMProvider, request: LLMRequest
) -> LLMResponse:
    try:
        return await asyncio.wait_for(
            provider.generate(request), timeout=GENERATE_LIMIT_SECONDS
        )
    except TimeoutError:
        return LLMResponse(
            content="",
            tokens_used=0,
            cost_estimate=0.0,
            provider=provider.name,
            model=provider.default_model,
            processing_time=GENERATE_LIMIT_SECONDS,
            success=False,
            error_message=f"No answer within {GENERATE_LIMIT_SECONDS}s",
        )


class ProviderCapabilities(BaseModel):
    max_tokens: int
    supports_json_mode: bool
    supports_function_calling: bool
    supports_vision: bool
    cost_per_1k_input_tokens: float
    cost_per_1k_output_tokens: float
    requests_per_minute: int
