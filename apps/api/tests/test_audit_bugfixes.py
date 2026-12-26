from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from utils.error_handling.handlers import app_exception_handler
from utils.html import save_html_to_file
from utils.playwright._async.download import wait_for_download
from utils.zenrows import get_zenrows_proxy


@pytest.mark.asyncio
async def test_app_exception_handler_handles_fastapi_http_exception():
    response = await app_exception_handler(
        MagicMock(),
        HTTPException(status_code=404, detail="Not found", headers={"X-Test": "1"}),
    )
    assert response.status_code == 404
    assert response.headers.get("X-Test") == "1"
    assert b"Not found" in response.body
    assert b"HTTP_404" in response.body


def test_zenrows_debug_log_redacts_credentials(monkeypatch, caplog):
    monkeypatch.setenv("ZENROWS_PROXY_SERVER_DOMAIN", "proxy.example")
    monkeypatch.setenv("ZENROWS_PROXY_SERVER_PORT", "8080")
    monkeypatch.setenv("ZENROWS_PROXY_USERNAME", "super-secret-user")
    monkeypatch.setenv("ZENROWS_PROXY_PASSWORD", "super-secret-pass")

    with caplog.at_level("DEBUG", logger="utils.zenrows"):
        proxy = get_zenrows_proxy()

    assert proxy["username"] == "super-secret-user"
    assert proxy["password"] == "super-secret-pass"
    assert "super-secret-user" not in caplog.text
    assert "super-secret-pass" not in caplog.text


@pytest.mark.asyncio
async def test_save_html_to_file_blocks_path_traversal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="outside working directory"):
        await save_html_to_file("<html></html>", "../../escape.html")


@pytest.mark.asyncio
async def test_wait_for_download_strips_directory_traversal(tmp_path):
    fake_download = MagicMock()
    fake_download.suggested_filename = "../../evil.pdf"
    fake_download.save_as = AsyncMock()
    fake_page = MagicMock()
    fake_page.wait_for_event = AsyncMock(return_value=fake_download)

    saved = await wait_for_download(fake_page, tmp_path)
    assert Path(saved) == (tmp_path / "evil.pdf").resolve()
    fake_download.save_as.assert_awaited_once_with(str((tmp_path / "evil.pdf").resolve()))


def test_dashboard_escapes_provider_html():
    text = Path("app/api/routes/dashboard.py").read_text(encoding="utf-8")
    assert "function escapeHtml(value)" in text
    assert "escapeHtml(provider.toUpperCase())" in text
