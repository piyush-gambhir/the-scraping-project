import time
import tiktoken
from typing import List, Optional
from openai import AsyncOpenAI
from .base import BaseLLMProvider, LLMRequest, LLMResponse, ProviderCapabilities
from typing import List as _List
import json
import asyncio
import time as _time
import io
from app.config import settings


class OpenAIProvider(BaseLLMProvider):
    def __init__(self, api_key: str, model: Optional[str] = None):
        super().__init__(api_key, model)
        self.client = AsyncOpenAI(api_key=api_key)
        self._default_model = model or "gpt-4o-mini"

        self.pricing = {
            "gpt-4o": {"input": 0.005, "output": 0.015},
            "gpt-4o-mini": {"input": 0.000150, "output": 0.000600},
            "gpt-4-turbo": {"input": 0.010, "output": 0.030},
            "gpt-3.5-turbo": {"input": 0.0015, "output": 0.002},
        }

    async def generate(self, request: LLMRequest) -> LLMResponse:
        start_time = time.time()
        model = request.model or self._default_model

        try:
            messages = []
            if request.system_prompt:
                messages.append({"role": "system", "content": request.system_prompt})
            messages.append({"role": "user", "content": request.prompt})

            response = await self.client.chat.completions.create(
                model=model,
                messages=messages,
                max_tokens=request.max_tokens,
                temperature=request.temperature,
                response_format={"type": "json_object"}
                if request.json_mode
                else {"type": "text"},
            )

            content = response.choices[0].message.content or ""
            tokens_used = response.usage.total_tokens if response.usage else 0

            processing_time = time.time() - start_time
            cost_estimate = self.estimate_cost(
                response.usage.prompt_tokens if response.usage else 0,
                response.usage.completion_tokens if response.usage else 0,
                model,
            )

            return LLMResponse(
                content=content,
                tokens_used=tokens_used,
                cost_estimate=cost_estimate,
                provider="openai",
                model=model,
                processing_time=processing_time,
                success=True,
            )

        except Exception as e:
            return LLMResponse(
                content="",
                tokens_used=0,
                cost_estimate=0.0,
                provider="openai",
                model=model,
                processing_time=time.time() - start_time,
                success=False,
                error_message=str(e),
            )

    def get_available_models(self) -> List[str]:
        return ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"]

    def estimate_cost(
        self, prompt_tokens: int, completion_tokens: int, model: str
    ) -> float:
        if model not in self.pricing:
            model = "gpt-4o-mini"

        input_cost = (prompt_tokens / 1000) * self.pricing[model]["input"]
        output_cost = (completion_tokens / 1000) * self.pricing[model]["output"]
        return input_cost + output_cost

    def get_token_count(self, text: str) -> int:
        try:
            encoding = tiktoken.encoding_for_model(self._default_model)
            return len(encoding.encode(text))
        except:
            return len(text) // 4

    @property
    def default_model(self) -> str:
        return self._default_model

    def get_capabilities(self, model: str) -> ProviderCapabilities:
        base_capabilities = {
            "gpt-4o": ProviderCapabilities(
                max_tokens=128000,
                supports_json_mode=True,
                supports_function_calling=True,
                supports_vision=True,
                cost_per_1k_input_tokens=0.005,
                cost_per_1k_output_tokens=0.015,
                requests_per_minute=10000,
            ),
            "gpt-4o-mini": ProviderCapabilities(
                max_tokens=128000,
                supports_json_mode=True,
                supports_function_calling=True,
                supports_vision=True,
                cost_per_1k_input_tokens=0.000150,
                cost_per_1k_output_tokens=0.000600,
                requests_per_minute=10000,
            ),
        }

        return base_capabilities.get(model, base_capabilities["gpt-4o-mini"])

    async def generate_batch(self, requests: _List[LLMRequest]) -> _List[LLMResponse]:
        """Use OpenAI Batch API (file upload -> batch job) when enabled, else fallback.

        This implementation creates a temporary in-memory JSONL, uploads it,
        and polls for results. Falls back to per-request generate on any API
        errors or if the feature flag is disabled.
        """
        if (
            not settings.use_openai_batch_api
            or len(requests) < settings.openai_batch_min_reqs
        ):
            return await super().generate_batch(requests)

        try:
            lines = []
            for i, r in enumerate(requests):
                messages = []
                if r.system_prompt:
                    messages.append({"role": "system", "content": r.system_prompt})
                messages.append({"role": "user", "content": r.prompt})
                body = {
                    "model": r.model or self._default_model,
                    "messages": messages,
                    "temperature": r.temperature,
                    "max_tokens": r.max_tokens,
                    "response_format": {"type": "json_object"}
                    if r.json_mode
                    else {"type": "text"},
                }
                lines.append(
                    json.dumps(
                        {
                            "custom_id": f"req-{i}",
                            "method": "POST",
                            "url": "/v1/chat/completions",
                            "body": body,
                        }
                    )
                )

            jsonl_bytes = ("\n".join(lines)).encode("utf-8")

            upload = await self.client.files.create(
                file=("batch.jsonl", io.BytesIO(jsonl_bytes))
            )

            batch = await self.client.batches.create(
                input_file_id=upload.id,
                endpoint="/v1/chat/completions",
                completion_window="24h",
            )

            start = _time.time()
            poll_interval = max(1, settings.openai_batch_poll_interval)
            timeout = settings.openai_batch_timeout_seconds
            while True:
                b = await self.client.batches.retrieve(batch.id)
                status = getattr(b, "status", None)
                if status in (
                    "completed",
                    "failed",
                    "expired",
                    "cancelling",
                    "cancelled",
                ):
                    break
                if _time.time() - start > timeout:
                    raise TimeoutError("OpenAI batch timed out")
                await asyncio.sleep(poll_interval)

            if getattr(b, "output_file_id", None):
                file_content = await self.client.files.content(b.output_file_id)
                raw = file_content.read().decode("utf-8")
                out_lines = [json.loads(l) for l in raw.splitlines() if l.strip()]
                by_id = {item.get("custom_id"): item for item in out_lines}
                results: _List[LLMResponse] = []
                for i in range(len(requests)):
                    item = by_id.get(f"req-{i}") or {}
                    item_error = item.get("error")
                    response = item.get("response") or {}
                    status_code = response.get("status_code")
                    body = response.get("body") or {}
                    choices = body.get("choices") or []
                    if item_error or (isinstance(status_code, int) and status_code >= 400) or not choices:
                        err_msg = (
                            item_error.get("message")
                            if isinstance(item_error, dict)
                            else str(item_error or body.get("error") or f"Batch item failed (status={status_code})")
                        )
                        results.append(
                            LLMResponse(
                                content="",
                                tokens_used=0,
                                cost_estimate=0.0,
                                provider="openai",
                                model=requests[i].model or self._default_model,
                                processing_time=0.0,
                                success=False,
                                error_message=err_msg,
                            )
                        )
                        continue
                    message = choices[0].get("message", {})
                    content = message.get("content", "")
                    usage = body.get("usage") or {}
                    prompt_tokens = usage.get("prompt_tokens", 0)
                    completion_tokens = usage.get("completion_tokens", 0)
                    total_tokens = usage.get(
                        "total_tokens", prompt_tokens + completion_tokens
                    )
                    results.append(
                        LLMResponse(
                            content=content,
                            tokens_used=total_tokens,
                            cost_estimate=self.estimate_cost(
                                prompt_tokens, completion_tokens, self._default_model
                            ),
                            provider="openai",
                            model=requests[i].model or self._default_model,
                            processing_time=0.0,
                            success=True,
                        )
                    )
                return results
            else:
                return await super().generate_batch(requests)

        except Exception:
            return await super().generate_batch(requests)
