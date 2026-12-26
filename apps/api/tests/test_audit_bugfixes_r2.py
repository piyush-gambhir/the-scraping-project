import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from helpers.sitemaps.requests_impl import fetch_sitemap_urls_requests
from utils.apm.message import capture_message
from utils.auth.rate_limiting import RateLimiter
from utils.llm_providers.base import LLMRequest
from utils.llm_providers.openai_provider import OpenAIProvider


def test_rate_limiter_handles_missing_client_and_ignores_spoofed_xff(monkeypatch):
    monkeypatch.delenv("TRUST_PROXY_HEADERS", raising=False)
    limiter = RateLimiter()

    req_none = MagicMock()
    req_none.client = None
    req_none.headers = {"X-Forwarded-For": "1.2.3.4"}
    assert limiter.get_client_id(req_none) == "ip:unknown"

    req = MagicMock()
    req.client.host = "10.0.0.5"
    req.headers = {"X-Forwarded-For": "203.0.113.9"}
    assert limiter.get_client_id(req) == "ip:10.0.0.5"

    monkeypatch.setenv("TRUST_PROXY_HEADERS", "true")
    assert limiter.get_client_id(req) == "ip:203.0.113.9"


def test_fetch_sitemap_urls_stops_cyclic_recursion():
    cyclic_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://example.com/a.xml</loc></sitemap>
      <sitemap><loc>https://example.com/b.xml</loc></sitemap>
    </sitemapindex>"""
    fake_resp = MagicMock()
    fake_resp.text = cyclic_xml
    fake_resp.raise_for_status = MagicMock()

    with patch("helpers.sitemaps.requests_impl.requests.get", return_value=fake_resp) as mock_get:
        urls = fetch_sitemap_urls_requests("https://example.com/a.xml", max_depth=3)

    assert urls == []
    assert mock_get.call_count <= 2


@pytest.mark.asyncio
async def test_openai_batch_marks_failed_items_unsuccessful():
    provider = OpenAIProvider(api_key="test-key")
    batch_obj = MagicMock(id="batch-1", status="completed", output_file_id="file-1")
    provider.client = MagicMock()
    provider.client.files.create = AsyncMock(return_value=MagicMock(id="in-1"))
    provider.client.batches.create = AsyncMock(return_value=batch_obj)
    provider.client.batches.retrieve = AsyncMock(return_value=batch_obj)
    output_line = json.dumps(
        {
            "custom_id": "req-0",
            "response": {"status_code": 500, "body": {"error": {"message": "boom"}}},
        }
    )
    file_content = MagicMock()
    file_content.read.return_value = output_line.encode("utf-8")
    provider.client.files.content = AsyncMock(return_value=file_content)

    with patch("utils.llm_providers.openai_provider.settings") as mock_settings:
        mock_settings.use_openai_batch_api = True
        mock_settings.openai_batch_min_reqs = 1
        mock_settings.openai_batch_poll_interval = 0
        mock_settings.openai_batch_timeout_seconds = 10
        results = await provider.generate_batch([LLMRequest(prompt="hi")])
    assert len(results) == 1
    assert results[0].success is False
    assert results[0].content == ""


def test_capture_message_uses_logging_info_fallback():
    client = MagicMock()
    capture_message(client, "hello", level="nonexistent_level")
    client.capture_message.assert_called_once_with("hello")
