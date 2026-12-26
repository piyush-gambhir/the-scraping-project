import asyncio
import time
import json
from typing import Dict, Any, List, Optional
import structlog

from utils.models.schema import ExtractionSchema, SchemaValidator
from utils.models.extraction import (
    ExtractionRequest,
    ExtractionResult,
    ExtractionStatus,
)
from utils.llm_providers.provider_manager import ProviderManager, ProviderStrategy
from utils.llm_providers.base import LLMRequest
from scrapers.playwright_scraper import PlaywrightScraper
from scrapers.base_scraper import BrowserConfig, ScrapingMode
from utils.compression import TokenCompressor
from utils.caching import CacheManager
from helpers.sitemaps.robots import extract_sitemaps_from_robots, is_allowed_by_robots
from app.config import settings

logger = structlog.get_logger()

# Page text sent to the LLM is limited to the first MAX_CHUNKS chunks (400,000
# characters). At about 4 characters per token that is 100,000 tokens. A 128k-token
# context (gpt-4o-mini) minus max_tokens=4000 for the answer leaves 124,000, so
# 24,000 stay free for the prompts, the schema and text that needs more tokens.
MAX_CHUNK_CHARS = 40_000
MAX_CHUNKS = 10


class ExtractionEngine:
    def __init__(self):
        self.provider_manager = ProviderManager()
        self.token_compressor = TokenCompressor()
        self.cache_manager = CacheManager()
        self._scrapers: Dict[str, PlaywrightScraper] = {}

    async def extract_single(self, request: ExtractionRequest) -> ExtractionResult:
        """Extract data from a single URL"""
        if not request.urls:
            return ExtractionResult(
                id=request.id,
                url="",
                status=ExtractionStatus.FAILED,
                error_message="No URLs provided",
            )

        url = request.urls[0]
        return await self._process_url(url, request)

    async def extract_batch(self, request: ExtractionRequest) -> List[ExtractionResult]:
        """Extract data from multiple URLs"""
        if not request.urls:
            return []

        if request.use_provider_bulk and len(request.urls) >= request.bulk_min_urls:
            return await self._extract_batch_with_provider_bulk(request)

        semaphore = asyncio.Semaphore(5)

        async def process_with_semaphore(url: str) -> ExtractionResult:
            async with semaphore:
                return await self._process_url(url, request)

        tasks = [process_with_semaphore(url) for url in request.urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        processed_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                processed_results.append(
                    ExtractionResult(
                        id=f"{request.id}_{i}",
                        url=request.urls[i],
                        status=ExtractionStatus.FAILED,
                        error_message=str(result),
                    )
                )
            else:
                processed_results.append(result)

        return processed_results

    async def _process_url(
        self, url: str, request: ExtractionRequest
    ) -> ExtractionResult:
        """Process a single URL extraction"""
        start_time = time.time()
        result_id = f"{request.id}_{hash(url)}"

        try:
            if getattr(settings, "respect_robots", True):
                if not await is_allowed_by_robots(url):
                    return ExtractionResult(
                        id=result_id,
                        url=url,
                        status=ExtractionStatus.FAILED,
                        error_message="Blocked by robots.txt",
                        processing_time=time.time() - start_time,
                    )

            if request.enable_caching:
                cached_result = await self.cache_manager.get(url, request.schema)
                if cached_result:
                    logger.info("Cache hit", url=url)
                    return cached_result

            scraper = await self._get_scraper(request)
            options: Dict[str, Any] = {}
            if request.handle_infinite_scroll:
                options["infinite_scroll"] = True
                options["scroll_limit"] = request.scroll_limit
            if request.handle_pagination:
                options["handle_pagination"] = True
                options["max_pages"] = request.max_pages
            if request.dropdown_selectors:
                options["dropdown_selectors"] = request.dropdown_selectors
            options["close_modals"] = request.close_modals

            scraping_result = await scraper.scrape(
                url,
                mode=ScrapingMode.DYNAMIC
                if request.handle_javascript
                else ScrapingMode.STATIC,
                **options,
            )

            if not scraping_result.success:
                return ExtractionResult(
                    id=result_id,
                    url=url,
                    status=ExtractionStatus.FAILED,
                    error_message=f"Scraping failed: {scraping_result.error_message}",
                    processing_time=time.time() - start_time,
                )

            try:
                schema = ExtractionSchema(**request.schema)
                validator = SchemaValidator(schema)
            except Exception as e:
                return ExtractionResult(
                    id=result_id,
                    url=url,
                    status=ExtractionStatus.FAILED,
                    error_message=f"Invalid schema: {str(e)}",
                    processing_time=time.time() - start_time,
                )

            content_for_llm = self._limit_content(scraping_result.content)

            llm_prompt = self._build_extraction_prompt(schema, content_for_llm)

            if request.enable_compression:
                llm_prompt = self.token_compressor.compress(llm_prompt)

            llm_request = LLMRequest(
                prompt=llm_prompt,
                system_prompt="You are an expert data extraction assistant. Extract structured data from web content according to the provided schema. Return only valid JSON.",
                max_tokens=4000,
                temperature=0.1,
                json_mode=True,
            )

            provider_strategy = self._get_provider_strategy(request)
            llm_response = await self.provider_manager.generate_with_failover(
                llm_request,
                preferred_provider=request.preferred_provider,
                strategy=provider_strategy,
            )

            if not llm_response.success:
                return ExtractionResult(
                    id=result_id,
                    url=url,
                    status=ExtractionStatus.FAILED,
                    error_message=f"LLM processing failed: {llm_response.error_message}",
                    processing_time=time.time() - start_time,
                    provider_used=llm_response.provider,
                    model_used=llm_response.model,
                )

            try:
                extracted_data = json.loads(llm_response.content)
                if isinstance(extracted_data, dict) and "_map" in extracted_data:
                    alias_map = extracted_data.get("_map") or {}
                    restored: Dict[str, Any] = {}
                    for k, v in extracted_data.items():
                        if k == "_map":
                            continue
                        original = next(
                            (orig for orig, alias in alias_map.items() if alias == k), k
                        )
                        restored[original] = v
                    extracted_data = restored
                validation_result = validator.validate(extracted_data)

                result = ExtractionResult(
                    id=result_id,
                    url=url,
                    status=ExtractionStatus.COMPLETED
                    if validation_result["valid"]
                    else ExtractionStatus.FAILED,
                    data=validation_result["data"],
                    raw_content=scraping_result.content
                    if request.include_raw_content
                    else None,
                    metadata=scraping_result.metadata
                    if request.include_metadata
                    else None,
                    validation_errors=validation_result["errors"],
                    provider_used=llm_response.provider,
                    model_used=llm_response.model,
                    tokens_used=llm_response.tokens_used,
                    cost_estimate=llm_response.cost_estimate,
                    processing_time=time.time() - start_time,
                    confidence_score=self._calculate_confidence_score(
                        validation_result
                    ),
                )

                if result.status == ExtractionStatus.COMPLETED:
                    try:
                        if request.summarize:
                            summary_req = LLMRequest(
                                prompt=f"Summarize the following content in 3-5 bullet points.\n\n{scraping_result.content[:5000]}",
                                system_prompt="You are a world-class summarization assistant.",
                                max_tokens=256,
                                temperature=0.2,
                                json_mode=False,
                            )
                            summary_resp = await self.provider_manager.generate(
                                summary_req
                            )
                            if summary_resp.success:
                                result.summary = summary_resp.content
                        if request.extract_entities:
                            entities_req = LLMRequest(
                                prompt=(
                                    "Extract a simple JSON list of unique named entities (people, organizations, places)\n"
                                    "from the following content. Return only JSON array of strings.\n\n"
                                    f"{scraping_result.content[:4000]}"
                                ),
                                system_prompt="You are an expert NER assistant.",
                                max_tokens=200,
                                temperature=0.0,
                                json_mode=True,
                            )
                            entities_resp = await self.provider_manager.generate(
                                entities_req
                            )
                            if entities_resp.success:
                                try:
                                    result.entities = json.loads(entities_resp.content)
                                except Exception:
                                    pass
                    except Exception:
                        pass

                if (
                    request.enable_caching
                    and result.status == ExtractionStatus.COMPLETED
                ):
                    await self.cache_manager.set(url, request.schema, result)

                return result

            except json.JSONDecodeError as e:
                return ExtractionResult(
                    id=result_id,
                    url=url,
                    status=ExtractionStatus.FAILED,
                    error_message=f"Invalid JSON response: {str(e)}",
                    processing_time=time.time() - start_time,
                    provider_used=llm_response.provider,
                    model_used=llm_response.model,
                    tokens_used=llm_response.tokens_used,
                    cost_estimate=llm_response.cost_estimate,
                )

        except Exception as e:
            logger.error("Extraction failed", url=url, error=str(e))
            return ExtractionResult(
                id=result_id,
                url=url,
                status=ExtractionStatus.FAILED,
                error_message=f"Unexpected error: {str(e)}",
                processing_time=time.time() - start_time,
            )

    def _build_extraction_prompt(self, schema: ExtractionSchema, content: str) -> str:
        """Build the extraction prompt for LLM"""
        prompt = schema.to_llm_prompt()
        compressed_prompt = self.token_compressor.compress(prompt)
        json_schema = schema.to_json_schema()
        field_map = self.token_compressor.create_field_mapping(json_schema)
        numeric_map = {}
        idx = 1
        for field_name in json_schema.get("properties", {}).keys():
            alias = f"f{idx}"
            numeric_map[field_name] = alias
            idx += 1

        mapping_instructions = (
            "Return JSON where top-level keys use these aliases to reduce tokens: "
        )
        mapping_instructions += ", ".join([f"{k}=>{v}" for k, v in numeric_map.items()])
        mapping_instructions += ". Include a companion object '_map' mapping aliases back to original names."

        final_prompt = (
            f"{compressed_prompt}\n\n{mapping_instructions}\n\n"
            f"Webpage content to extract from:\n\n{content}"
        )
        return final_prompt

    def _limit_content(self, content: str) -> str:
        """Keep the start of the page, up to MAX_CHUNKS chunks of MAX_CHUNK_CHARS."""
        if len(content) <= MAX_CHUNK_CHARS * MAX_CHUNKS:
            return content
        return "".join(self._chunk_content(content, MAX_CHUNK_CHARS)[:MAX_CHUNKS])

    def _chunk_content(self, content: str, max_chars: int) -> list[str]:
        """Split content into chunks of at most max_chars; joining them restores it.

        Cuts after a blank line if possible, else after a line break, else mid-line.
        Only breaks in the last tenth of a chunk count, so chunks stay nearly full.
        """
        chunks: list[str] = []
        start = 0
        while len(content) - start > max_chars:
            end = start + max_chars
            for separator in ("\n\n", "\n"):
                found = content.rfind(separator, start + max_chars * 9 // 10, end)
                if found != -1:
                    end = found + len(separator)
                    break
            chunks.append(content[start:end])
            start = end
        chunks.append(content[start:])
        return chunks

    def _get_provider_strategy(self, request: ExtractionRequest) -> ProviderStrategy:
        """Determine provider selection strategy"""
        return ProviderStrategy.COST_OPTIMIZED

    async def _get_scraper(self, request: ExtractionRequest) -> PlaywrightScraper:
        """Get or create a scraper instance"""
        scraper_key = f"{request.headless}_{request.timeout}_{request.device}_{bool(request.proxy_url)}"

        if scraper_key not in self._scrapers:
            config = BrowserConfig(
                headless=request.headless,
                timeout=request.timeout,
                wait_for_selector=request.wait_for_selector,
                user_agent=request.user_agent,
                extra_headers=request.extra_headers or {},
                cookies=request.cookies or [],
                device=request.device,
                proxy_url=request.proxy_url,
            )
            self._scrapers[scraper_key] = PlaywrightScraper(config)

        return self._scrapers[scraper_key]

    async def _extract_batch_with_provider_bulk(
        self, request: ExtractionRequest
    ) -> List[ExtractionResult]:
        """Attempt provider-side bulk generation to reduce costs for large batches.

        Current implementation still operates per-URL scraping, but combines
        LLM generations when possible via provider.generate_batch(...).
        """
        semaphore = asyncio.Semaphore(5)

        async def scrape_only(url: str) -> tuple[str, str, Dict[str, Any]]:
            async with semaphore:
                scraper = await self._get_scraper(request)
                sr = await scraper.scrape(
                    url,
                    mode=ScrapingMode.DYNAMIC
                    if request.handle_javascript
                    else ScrapingMode.STATIC,
                )
                return (
                    url,
                    sr.content if sr.success else "",
                    sr.metadata if sr.success else {},
                )

        scraped = await asyncio.gather(*[scrape_only(u) for u in request.urls])

        try:
            schema = ExtractionSchema(**request.schema)
            validator = SchemaValidator(schema)
        except Exception as e:
            return [
                ExtractionResult(
                    id=f"{request.id}_{i}",
                    url=url,
                    status=ExtractionStatus.FAILED,
                    error_message=f"Invalid schema: {str(e)}",
                )
                for i, (url, *_rest) in enumerate(scraped)
            ]

        llm_requests: List[LLMRequest] = []
        ids: List[str] = []
        for url, content, _meta in scraped:
            rid = f"{request.id}_{hash(url)}"
            ids.append(rid)
            content_for_llm = self._limit_content(content)

            prompt = self._build_extraction_prompt(schema, content_for_llm)
            if request.enable_compression:
                prompt = self.token_compressor.compress(prompt)

            llm_requests.append(
                LLMRequest(
                    prompt=prompt,
                    system_prompt="You are an expert data extraction assistant. Extract structured data per schema and alias map.",
                    max_tokens=4000,
                    temperature=0.1,
                    json_mode=True,
                )
            )

        provider = self.provider_manager
        provider_strategy = self._get_provider_strategy(request)
        selected_provider = provider._select_provider(
            llm_requests[0], provider_strategy
        )
        if selected_provider is None:
            return await self.extract_batch(
                ExtractionRequest(**{**request.dict(), "use_provider_bulk": False})
            )

        responses = await selected_provider.generate_batch(llm_requests)

        results: List[ExtractionResult] = []
        for i, resp in enumerate(responses):
            url = request.urls[i]
            rid = ids[i]
            if not resp.success:
                results.append(
                    ExtractionResult(
                        id=rid,
                        url=url,
                        status=ExtractionStatus.FAILED,
                        error_message=f"LLM processing failed: {resp.error_message}",
                        provider_used=resp.provider,
                        model_used=resp.model,
                        tokens_used=resp.tokens_used,
                        cost_estimate=resp.cost_estimate,
                    )
                )
                continue

            try:
                extracted_data = json.loads(resp.content)
                validation_result = validator.validate(extracted_data)
                results.append(
                    ExtractionResult(
                        id=rid,
                        url=url,
                        status=ExtractionStatus.COMPLETED
                        if validation_result["valid"]
                        else ExtractionStatus.FAILED,
                        data=validation_result["data"],
                        validation_errors=validation_result["errors"],
                        provider_used=resp.provider,
                        model_used=resp.model,
                        tokens_used=resp.tokens_used,
                        cost_estimate=resp.cost_estimate,
                    )
                )
            except Exception as e:
                results.append(
                    ExtractionResult(
                        id=rid,
                        url=url,
                        status=ExtractionStatus.FAILED,
                        error_message=f"Invalid JSON response: {str(e)}",
                        provider_used=resp.provider,
                        model_used=resp.model,
                        tokens_used=resp.tokens_used,
                        cost_estimate=resp.cost_estimate,
                    )
                )

        return results

    def _calculate_confidence_score(self, validation_result: Dict[str, Any]) -> float:
        """Calculate confidence score based on validation results"""
        if not validation_result["valid"]:
            return 0.0

        data = validation_result["data"]
        if not data:
            return 0.0

        total_fields = len(data)
        populated_fields = sum(
            1 for value in data.values() if value is not None and value != ""
        )

        if total_fields == 0:
            return 0.0

        return min(populated_fields / total_fields, 1.0)

    async def cleanup(self):
        """Clean up resources"""
        for scraper in self._scrapers.values():
            await scraper.cleanup()
        self._scrapers.clear()
