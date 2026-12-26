from playwright.async_api import async_playwright
import itertools
from typing import Optional
from app.config import settings
import time

from utils.logger import setup_logger

logger = setup_logger(__name__)

DEFAULT_ARGS = ["--no-sandbox", "--disable-gpu"]


def next_proxy() -> dict | None:
    """The next proxy of the round robin over PROXY_LIST, or None if not enabled."""
    if getattr(settings, "proxies_enabled", False) and settings.proxy_list:
        proxies = [p.strip() for p in settings.proxy_list.split(",") if p.strip()]
        if proxies:
            if not hasattr(next_proxy, "_cycle"):
                next_proxy._cycle = itertools.cycle(proxies)  # type: ignore[attr-defined]
            return {"server": next(next_proxy._cycle)}  # type: ignore[attr-defined]
    return None


async def launch_browser(
    headless: bool = True,
    browser_type: str = "chromium",
    args: list | None = None,
    create_context: bool = False,
    proxy: dict | None = None,
):
    """
    Launches the browser using Playwright asynchronously.

    :param headless: Whether to run the browser in headless mode.
    :param browser_type: Browser type, e.g., 'chromium', 'firefox', or 'webkit'.
    :param args: Additional launch arguments for the browser.
    :param create_context: If True, creates a new browser context and page.
    :return: Tuple of (browser, playwright, context, page) if create_context is True,
             otherwise (browser, playwright).
    """

    start_time = time.time()
    logger.debug(
        "Launching %s browser asynchronously (headless: %s)", browser_type, headless
    )

    playwright = await async_playwright().start()
    try:
        launch_args = args or DEFAULT_ARGS
        proxy_dict = proxy if proxy is not None else next_proxy()
        if browser_type == "chromium":
            browser = await playwright.chromium.launch(
                headless=headless, args=launch_args, proxy=proxy_dict
            )
            logger.debug("Chromium browser launched successfully")
        elif browser_type == "firefox":
            browser = await playwright.firefox.launch(
                headless=headless, args=launch_args, proxy=proxy_dict
            )
            logger.debug("Firefox browser launched successfully")
        elif browser_type == "webkit":
            browser = await playwright.webkit.launch(
                headless=headless, args=launch_args, proxy=proxy_dict
            )
            logger.debug("Webkit browser launched successfully")
        else:
            logger.error("Invalid browser type: %s", browser_type)
            raise ValueError(
                "Invalid browser type. Choose 'chromium', 'firefox', or 'webkit'."
            )

        elapsed_time = time.time() - start_time
        logger.debug(f"Browser launched in {elapsed_time:.2f} seconds")

        if create_context:
            context = await browser.new_context()
            page = await context.new_page()
            logger.debug("Browser context and page created successfully")
            return browser, playwright, context, page

        return browser, playwright
    except Exception as e:
        logger.error("Error launching browser asynchronously: %s", e)
        await playwright.stop()
        raise
