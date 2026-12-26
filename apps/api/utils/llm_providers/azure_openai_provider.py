import time
from typing import List, Optional
import httpx

from .base import BaseLLMProvider, LLMRequest, LLMResponse, ProviderCapabilities


class AzureOpenAIProvider(BaseLLMProvider):
    """Minimal Azure OpenAI Chat Completions provider via REST API.

    Requires endpoint like 'https://<resource>.openai.azure.com' and a deployment name.
    """

    def __init__(
        self,
        api_key: str,
        endpoint: str,
        deployment: str,
        api_version: str = "2024-02-15-preview",
    ):
        super().__init__(api_key, model=deployment)
        self.name = "azure_openai"  # the key ProviderManager uses
        self.endpoint = endpoint.rstrip("/")
        self.deployment = deployment
        self.api_version = api_version
        self._default_model = deployment

        self.pricing = {
            "default": {"input": 0.003, "output": 0.006},
        }

    async def generate(self, request: LLMRequest) -> LLMResponse:
        start_time = time.time()
        try:
            messages = []
            if request.system_prompt:
                messages.append({"role": "system", "content": request.system_prompt})
            messages.append({"role": "user", "content": request.prompt})

            url = f"{self.endpoint}/openai/deployments/{self.deployment}/chat/completions?api-version={self.api_version}"
            headers = {"api-key": self.api_key, "Content-Type": "application/json"}

            payload = {
                "messages": messages,
                "temperature": request.temperature,
                "max_tokens": request.max_tokens,
            }

            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()

            choice = (data.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            content = message.get("content", "")

            usage = data.get("usage") or {}
            prompt_tokens = usage.get("prompt_tokens", 0)
            completion_tokens = usage.get("completion_tokens", 0)
            total_tokens = usage.get("total_tokens", prompt_tokens + completion_tokens)

            processing_time = time.time() - start_time
            cost_estimate = self.estimate_cost(
                prompt_tokens, completion_tokens, self._default_model
            )

            return LLMResponse(
                content=content,
                tokens_used=total_tokens,
                cost_estimate=cost_estimate,
                provider="azure_openai",
                model=self._default_model,
                processing_time=processing_time,
                success=True,
            )
        except Exception as e:
            return LLMResponse(
                content="",
                tokens_used=0,
                cost_estimate=0.0,
                provider="azure_openai",
                model=self._default_model,
                processing_time=time.time() - start_time,
                success=False,
                error_message=str(e),
            )

    def get_available_models(self) -> List[str]:
        return [self.deployment]

    def estimate_cost(
        self, prompt_tokens: int, completion_tokens: int, model: str
    ) -> float:
        p = self.pricing.get("default")
        return (prompt_tokens / 1000) * p["input"] + (completion_tokens / 1000) * p[
            "output"
        ]

    def get_token_count(self, text: str) -> int:
        return len(text) // 4

    @property
    def default_model(self) -> str:
        return self._default_model

    def get_capabilities(self, model: str) -> ProviderCapabilities:
        return ProviderCapabilities(
            max_tokens=128000,
            supports_json_mode=True,
            supports_function_calling=True,
            supports_vision=False,
            cost_per_1k_input_tokens=self.pricing["default"]["input"],
            cost_per_1k_output_tokens=self.pricing["default"]["output"],
            requests_per_minute=2000,
        )
