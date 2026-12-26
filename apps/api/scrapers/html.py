import asyncio
from typing import Optional

from bs4 import BeautifulSoup

from utils.logger import setup_logger
from utils.playwright._async.browser import launch_browser
from utils.playwright._async.navigation import navigate_to_url
from utils.playwright._async.html import get_html_content
from utils.html import (
    remove_irrelevant_tags,
    remove_empty_tags,
    remove_html_comments,
    remove_hidden_elements,
    remove_inline_styles_and_scripts,
    normalize_whitespace,
    remove_duplicate_attributes,
    remove_irrelevant_attributes,
)

from helpers.website_captcha_check import website_captcha_check

from app.models.response import ScriptResponseModel, ErrorResponse

logger = setup_logger(__name__)


def _process_html(page_content: str, clean: bool) -> Optional[str]:
    """
    Return the page HTML, cleaned if asked, or None if it shows a CAPTCHA.

    CPU-bound and synchronous: call it in a worker thread.
    """
    soup = BeautifulSoup(page_content, "html.parser")

    if website_captcha_check(soup):
        return None

    if clean:
        soup = remove_irrelevant_tags(soup)
        soup = remove_empty_tags(soup)
        soup = remove_html_comments(soup)
        soup = remove_hidden_elements(soup)
        soup = remove_inline_styles_and_scripts(soup)
        soup = normalize_whitespace(soup)
        soup = remove_duplicate_attributes(soup)
        soup = remove_irrelevant_attributes(soup)

    return str(soup)


async def scrape_html(url: str, clean: bool = False) -> ScriptResponseModel:
    browser = None
    context = None
    page = None
    playwright = None

    try:
        logger.info("Starting scrape for URL: %s", url)

        browser, playwright, context, page = await launch_browser(create_context=True)

        await navigate_to_url(page=page, url=url, timeout=30000)

        page_content = await get_html_content(page)
        if not page_content:
            logger.error("Failed to retrieve page content from %s", url)
            return ScriptResponseModel(
                success=False,
                error=[
                    ErrorResponse(
                        message="No content retrieved.",
                        code="CONTENT_FETCH_ERROR",
                        type="SCRAPE_ERROR",
                        param=None,
                    )
                ],
            ).to_dict()

        # Parsing a big page takes seconds of CPU: keep it off the event loop.
        html = await asyncio.to_thread(_process_html, page_content, clean)

        if html is None:
            logger.warning("CAPTCHA detected on %s", url)
            return ScriptResponseModel(
                success=False,
                error=[
                    ErrorResponse(
                        message="CAPTCHA detected on the page.",
                        code="CAPTCHA_DETECTED",
                        type="SCRAPE_ERROR",
                        param=None,
                    )
                ],
            ).to_dict()

        return ScriptResponseModel(
            success=True,
            message="HTML content successfully scraped and cleaned."
            if clean
            else "HTML content successfully scraped.",
            data={"html": html},
        ).to_dict()

    except Exception as e:
        logger.error("Unexpected error while scraping %s: %s", url, e)
        return ScriptResponseModel(
            success=False,
            error=[
                ErrorResponse(
                    message=str(e),
                    code="UNHANDLED_ERROR",
                    type="SCRAPE_ERROR",
                    param=None,
                )
            ],
        ).to_dict()

    finally:
        try:
            if page:
                await page.close()
                logger.debug("Page closed")
            if context:
                await context.close()
                logger.debug("Context closed")
            if browser:
                await browser.close()
                logger.debug("Browser closed")
            if playwright:
                await playwright.stop()
                logger.debug("Playwright stopped")
        except Exception as cleanup_error:
            logger.error(f"Error during cleanup: {str(cleanup_error)}")
