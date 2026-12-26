from __future__ import annotations

import os
from pathlib import Path
from typing import Optional
from playwright.async_api import Page, Download

from utils.logger import setup_logger

logger = setup_logger(__name__)


async def wait_for_download(
    page: Page,
    save_dir: str | Path,
    timeout_ms: Optional[int] = None,
) -> str:
    """Wait for a download and save it to the given directory.

    Returns the absolute file path of the saved download.
    """
    save_path = Path(save_dir)
    save_path.mkdir(parents=True, exist_ok=True)

    logger.debug("Waiting for download event...")
    download: Download = await page.wait_for_event("download", timeout=timeout_ms)

    suggested = Path(download.suggested_filename or "").name
    if not suggested or suggested in (".", ".."):
        raise ValueError(f"Unsafe download filename: {download.suggested_filename!r}")
    base_dir = save_path.resolve()
    target = (base_dir / suggested).resolve()
    if not target.is_relative_to(base_dir):
        raise ValueError(f"Download path escapes save_dir: {download.suggested_filename!r}")
    await download.save_as(str(target))
    logger.info("Download saved: %s", target)
    return str(target)
