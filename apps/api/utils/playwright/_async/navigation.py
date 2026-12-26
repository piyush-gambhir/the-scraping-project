from playwright.async_api import Page, TimeoutError
from utils.logger import setup_logger

logger = setup_logger(__name__)


async def navigate_to_url(
    page: Page,
    url: str,
    wait_until: str = "networkidle",
    timeout: int = 60000,
    headers: dict | None = None,
    raise_if_unreachable: bool = False,
) -> bool:
    """
    Navigates the provided Page instance to the specified URL asynchronously with enhanced error handling.

    Args:
        page (Page): The Playwright Page instance to use.
        url (str): The URL to navigate to.
        wait_until (str): The condition to wait for. Defaults to "networkidle".
        timeout (int): The maximum time to wait for navigation, in milliseconds. Defaults to 60 seconds.
        raise_if_unreachable (bool): Raise if the browser shows its own error page instead of the site,
            for example because the connection was refused. Defaults to False.

    Returns:
        bool: True if navigation was successful, False otherwise.
    """
    try:
        logger.info("Navigating to URL: %s...", url[:100])
        if headers:
            await page.set_extra_http_headers(headers)


        await page.goto(url, timeout=timeout, wait_until=wait_until)
        logger.info("Successfully navigated to %s", url)
        return True
    except TimeoutError as te:
        logger.error("TimeoutError while navigating to URL: %s. Error: %s", url, te)
        return False
    except Exception as e:
        logger.error("Unexpected error navigating to URL: %s. Error: %s", url, e)
        if raise_if_unreachable and _shows_error_page(page, str(e)):
            raise RuntimeError("Failed to fetch HTML content") from e
        return False


def _shows_error_page(page: Page, error: str) -> bool:
    # The error page can appear a moment after goto() fails, so its URL alone is not
    # enough. ERR_ABORTED (a download, a 204) has no error page.
    return (
        "net::ERR_" in error
        and "net::ERR_ABORTED" not in error
        and page.url.startswith(("about:blank", "chrome-error:"))
    )
