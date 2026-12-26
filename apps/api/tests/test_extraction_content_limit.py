import asyncio
import json

import pytest

import utils.core.extraction_engine as ee
from scrapers.base_scraper import ScrapingResult
from utils.llm_providers.base import LLMResponse
from utils.models.extraction import ExtractionRequest

LIMIT = ee.MAX_CHUNK_CHARS * ee.MAX_CHUNKS
SMALL = "\n".join(f"line {i} with some text" for i in range(500))
MEDIUM = "\n".join(f"line {i} with some text" for i in range(15_000))
HUGE = "\n".join(f"line {i} with some text" for i in range(60_000))


class FakeSchema:
    """Stands in for ExtractionSchema so the tests only depend on the page text."""

    def __init__(self, **_kwargs):
        pass

    def to_llm_prompt(self):
        return "Extract the title."

    def to_json_schema(self):
        return {"properties": {"title": {"type": "string"}}}


class FakeValidator:
    def __init__(self, _schema):
        pass

    def validate(self, data):
        return {"valid": True, "data": data, "errors": []}


class FakeProvider:
    def __init__(self):
        self.prompts = []

    async def generate(self, request, **_kwargs):
        self.prompts.append(request.prompt)
        return LLMResponse(
            content=json.dumps({"title": "x"}),
            tokens_used=1,
            cost_estimate=0.0,
            provider="fake",
            model="fake",
            processing_time=0.0,
            success=True,
        )

    # The engine calls this one instead once failover lives in ProviderManager.
    generate_with_failover = generate

    async def generate_batch(self, requests):
        return [await self.generate(request) for request in requests]

    def _select_provider(self, _request, _strategy):
        return self


def sent_prompt(monkeypatch, content, bulk):
    """Run a real extraction over the given page text and return the LLM prompt."""

    class FakeScraper:
        async def scrape(self, url, **_kwargs):
            return ScrapingResult(
                url=url,
                content=content,
                metadata={},
                success=True,
                load_time=0.0,
                content_length=len(content),
            )

    async def get_scraper(_request):
        return FakeScraper()

    monkeypatch.setattr(ee, "ExtractionSchema", FakeSchema)
    monkeypatch.setattr(ee, "SchemaValidator", FakeValidator)
    monkeypatch.setattr(ee.settings, "respect_robots", False)
    engine = ee.ExtractionEngine()
    engine.provider_manager = FakeProvider()
    engine._get_scraper = get_scraper
    request = ExtractionRequest(
        urls=["https://example.com/"],
        schema={},
        enable_caching=False,
        enable_compression=False,
        use_provider_bulk=bulk,
        bulk_min_urls=1,
    )
    asyncio.run(engine.extract_batch(request))
    assert len(engine.provider_manager.prompts) == 1
    return engine.provider_manager.prompts[0]


@pytest.mark.parametrize(
    "content",
    [
        "",
        "short",
        "\n" * 1_000,
        "x" * 1_001,
        "title\n" + "x" * 1_000,
        "\n".join(f"line {i}" for i in range(300)),
        "\n\n".join(f"paragraph {i}\nsecond line" for i in range(100)),
        "\n".join("y" * n for n in (99, 100, 101, 250, 1, 0, 49, 51)),
    ],
)
def test_chunks_are_bounded_and_lose_nothing(content):
    chunks = ee.ExtractionEngine()._chunk_content(content, 100)
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert all(len(chunk) >= 90 for chunk in chunks[:-1])
    assert "".join(chunks) == content


def test_chunks_prefer_paragraphs_then_lines():
    chunk = ee.ExtractionEngine()._chunk_content
    assert chunk("a" * 91 + "\n\n" + "b" * 4 + "\n" + "c" * 60, 100) == [
        "a" * 91 + "\n\n",
        "b" * 4 + "\n" + "c" * 60,
    ]
    assert chunk("a" * 95 + "\n" + "b" * 60, 100) == ["a" * 95 + "\n", "b" * 60]


@pytest.mark.parametrize("bulk", [False, True])
@pytest.mark.parametrize(
    "content",
    [
        SMALL,
        MEDIUM,
        "x" * LIMIT,
        MEDIUM.replace("\n", "\n\n")[:LIMIT],
        ("नमस्ते दुनिया\n" * LIMIT)[:LIMIT],
    ],
)
def test_pages_within_the_limit_are_sent_whole(monkeypatch, content, bulk):
    assert len(content) <= LIMIT
    prompt = sent_prompt(monkeypatch, content, bulk)
    assert prompt.endswith("Webpage content to extract from:\n\n" + content)


@pytest.mark.parametrize("bulk", [False, True])
@pytest.mark.parametrize(
    "content", [HUGE, "x" * 1_000_000, "\n".join(["y" * 5_000] * 200)]
)
def test_huge_pages_are_cut_to_the_limit(monkeypatch, content, bulk):
    prompt = sent_prompt(monkeypatch, content, bulk)
    sent = prompt.split("Webpage content to extract from:\n\n", 1)[1]
    assert content.startswith(sent)
    assert LIMIT * 0.9 <= len(sent) <= LIMIT
    # Fits a 128k-token context with max_tokens=4000 at 4 bytes per token.
    assert len(prompt.encode()) / 4 + 4_000 < 128_000
