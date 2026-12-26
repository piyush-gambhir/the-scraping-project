import time
import asyncio
from typing import Optional, Dict, Any, List
from playwright.async_api import async_playwright, Page, Browser, BrowserContext
import structlog

from .base_scraper import BaseScraper, BrowserConfig, ScrapingResult, ScrapingMode

logger = structlog.get_logger()


class PlaywrightScraper(BaseScraper):
    def __init__(self, config: BrowserConfig):
        super().__init__(config)
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self._initialized = False
        self._lock = asyncio.Lock()
        self._launch: Optional[asyncio.Task] = None
        self._closed = False

    async def _initialize(self) -> BrowserContext:
        """Return the browser context, launching the browser if it is not running"""
        if self._initialized and self.browser.is_connected():
            return self.context

        # Concurrent callers share one launch and its outcome. The shield keeps it
        # going for the others when one caller is cancelled.
        if self._launch is None or self._launch.done():
            self._launch = asyncio.create_task(self._launch_browser())
        return await asyncio.shield(self._launch)

    async def _launch_browser(self) -> BrowserContext:
        async with self._lock:
            if self._closed:
                raise RuntimeError("Playwright scraper is closed")
            await self._close()
            try:
                # launch() has its own time limit, but the steps around it have none,
                # and every caller is waiting for this one attempt.
                async with asyncio.timeout(self.config.timeout + 30):
                    return await self._start()
            except BaseException as e:
                await self._close()
                if isinstance(e, TimeoutError):
                    raise RuntimeError("Timed out starting the browser") from e
                raise

    async def _start(self) -> BrowserContext:
        try:
            self.playwright = await async_playwright().start()

            launch_options = {
                "headless": self.config.headless,
                "timeout": self.config.timeout * 1000,
            }

            self.browser = await self.playwright.chromium.launch(**launch_options)

            context_options = {
                "viewport": {
                    "width": self.config.viewport_width,
                    "height": self.config.viewport_height,
                },
                "extra_http_headers": self.config.extra_headers,
            }

            if self.config.user_agent:
                context_options["user_agent"] = self.config.user_agent

            if self.config.device == "mobile":
                context_options["viewport"] = {"width": 390, "height": 844}
                context_options["is_mobile"] = True
                context_options["device_scale_factor"] = 2

            if self.config.proxy_url:
                launch_options["proxy"] = {"server": self.config.proxy_url}

            self.context = await self.browser.new_context(**context_options)

            if self.config.cookies:
                await self.context.add_cookies(self.config.cookies)

            self._initialized = True
            logger.info("Playwright scraper initialized successfully")
            return self.context

        except Exception as e:
            logger.error("Failed to initialize Playwright scraper", error=str(e))
            raise

    async def _new_page(self, context: BrowserContext) -> Page:
        """Open a page, relaunching the browser once if it has died"""
        try:
            return await self._open_page(context)
        except Exception as e:
            # Other pages may still be using the browser, so only replace a dead one.
            if not await self._is_dead(context):
                raise
            if self.context is context:
                logger.warning("Browser is gone, relaunching", error=str(e))
                self._initialized = False
        context = await self._initialize()
        return await self._open_page(context)

    async def _open_page(self, context: BrowserContext) -> Page:
        # new_page() has no time limit of its own, so a frozen browser would keep
        # every caller waiting for ever.
        try:
            async with asyncio.timeout(self.config.timeout + 30):
                return await context.new_page()
        except TimeoutError as e:
            raise RuntimeError("Timed out opening a page") from e

    async def _is_dead(self, context: BrowserContext) -> bool:
        # is_connected() stays true when the Playwright driver process dies, so make
        # a cheap round trip instead. Only a "closed" error is proof: a browser that
        # is slow or reports something else may still be serving other pages.
        try:
            async with asyncio.timeout(5):
                await context.cookies()
            return False
        except Exception as e:
            return "closed" in str(e)

    async def scrape(
        self, url: str, mode: ScrapingMode = ScrapingMode.DYNAMIC, **kwargs
    ) -> ScrapingResult:
        """Scrape content from URL using Playwright"""
        start_time = time.time()

        context = await self._initialize()

        page = None
        try:
            page = await self._new_page(context)

            response = await page.goto(url, timeout=self.config.timeout * 1000)

            if not response:
                raise Exception("Failed to load page - no response")

            status_code = response.status

            if mode == ScrapingMode.STATIC:
                content = await self._scrape_static(page)
            elif mode == ScrapingMode.DYNAMIC:
                content = await self._scrape_dynamic(page, kwargs)
            else:
                content = await self._scrape_interactive(page, kwargs)

            # Parsing a big page takes seconds of CPU: keep it off the event loop.
            metadata, cleaned_content = await asyncio.to_thread(
                self._process_content, content, url
            )

            load_time = time.time() - start_time

            return ScrapingResult(
                url=url,
                content=cleaned_content,
                metadata=metadata,
                success=True,
                load_time=load_time,
                content_length=len(cleaned_content),
                status_code=status_code,
            )

        except Exception as e:
            load_time = time.time() - start_time
            logger.error("Scraping failed", url=url, error=str(e))

            return ScrapingResult(
                url=url,
                content="",
                metadata={},
                success=False,
                error_message=str(e),
                load_time=load_time,
                content_length=0,
            )

        finally:
            if page:
                await page.close()

    async def _scrape_static(self, page: Page) -> str:
        """Simple static content extraction"""
        return await page.content()

    async def _scrape_dynamic(self, page: Page, options: Dict[str, Any]) -> str:
        """Dynamic content extraction with waiting"""

        if self.config.wait_for_selector:
            try:
                await page.wait_for_selector(
                    self.config.wait_for_selector, timeout=self.config.wait_for_timeout
                )
            except Exception as e:
                logger.warning(
                    "Wait for selector failed",
                    selector=self.config.wait_for_selector,
                    error=str(e),
                )

        try:
            await page.wait_for_load_state("networkidle", timeout=10000)
        except Exception as e:
            logger.warning("Network idle wait failed", error=str(e))

        await asyncio.sleep(2)

        if options.get("infinite_scroll", False):
            await self._handle_infinite_scroll(page, options.get("scroll_limit", 5))

        return await page.content()

    async def _scrape_interactive(self, page: Page, options: Dict[str, Any]) -> str:
        """Interactive content extraction with user actions"""

        if options.get("handle_pagination", False):
            await self._handle_pagination(page, options.get("max_pages", 3))

        if options.get("close_modals", True):
            await self._close_modals(page)

        dropdown_selectors = options.get("dropdown_selectors", [])
        for selector in dropdown_selectors:
            try:
                await page.click(selector)
                await asyncio.sleep(1)
            except Exception as e:
                logger.warning(
                    "Failed to click dropdown", selector=selector, error=str(e)
                )

        await asyncio.sleep(2)

        return await page.content()

    async def _handle_infinite_scroll(self, page: Page, scroll_limit: int):
        """Handle infinite scroll pages"""
        scroll_count = 0

        while scroll_count < scroll_limit:
            previous_height = await page.evaluate("document.body.scrollHeight")

            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

            try:
                await page.wait_for_function(
                    f"document.body.scrollHeight > {previous_height}", timeout=5000
                )
            except:
                break

            scroll_count += 1
            await asyncio.sleep(1)

    async def _handle_pagination(self, page: Page, max_pages: int):
        """Handle pagination by clicking through pages"""
        current_page = 1

        while current_page < max_pages:
            next_selectors = [
                'a[aria-label="Next"]',
                'a:contains("Next")',
                ".pagination .next",
                '[data-testid="pagination-next"]',
                'button:contains("Next")',
            ]

            next_clicked = False
            for selector in next_selectors:
                try:
                    await page.click(selector, timeout=2000)
                    await page.wait_for_load_state("networkidle", timeout=10000)
                    next_clicked = True
                    break
                except:
                    continue

            if not next_clicked:
                break

            current_page += 1
            await asyncio.sleep(2)

    async def _close_modals(self, page: Page):
        """Close common modal dialogs"""
        modal_close_selectors = [
            '[aria-label="Close"]',
            ".modal .close",
            ".popup .close",
            '[data-dismiss="modal"]',
            'button:contains("Close")',
            'button:contains("×")',
        ]

        for selector in modal_close_selectors:
            try:
                if await page.is_visible(selector):
                    await page.click(selector)
                    await asyncio.sleep(0.5)
            except:
                continue

    async def screenshot(
        self, url: str, output_path: str, full_page: bool = True
    ) -> bool:
        """Take screenshot of the page"""
        context = await self._initialize()

        page = None
        try:
            page = await self._new_page(context)
            await page.goto(url, timeout=self.config.timeout * 1000)

            await page.wait_for_load_state("networkidle", timeout=10000)

            await page.screenshot(path=output_path, full_page=full_page)
            return True

        except Exception as e:
            logger.error("Screenshot failed", url=url, error=str(e))
            return False

        finally:
            if page:
                await page.close()

    async def extract_links(self, url: str) -> List[Dict[str, str]]:
        """Extract all links from the page"""
        context = await self._initialize()

        page = None
        try:
            page = await self._new_page(context)
            await page.goto(url, timeout=self.config.timeout * 1000)

            links = await page.evaluate("""
                () => {
                    const links = Array.from(document.querySelectorAll('a[href]'));
                    return links.map(link => ({
                        href: link.href,
                        text: link.textContent.trim(),
                        title: link.title || ''
                    }));
                }
            """)

            return links

        except Exception as e:
            logger.error("Link extraction failed", url=url, error=str(e))
            return []

        finally:
            if page:
                await page.close()

    async def cleanup(self):
        """Close the browser for good, after any launch that is still running"""
        self._closed = True
        async with self._lock:
            await self._close()
        logger.info("Playwright scraper cleaned up")

    async def _close(self):
        """Close whatever is open. One failing step does not skip the others."""
        self._initialized = False
        for name, method in (
            ("context", "close"),
            ("browser", "close"),
            ("playwright", "stop"),
        ):
            resource = getattr(self, name)
            if resource is None:
                continue
            try:
                async with asyncio.timeout(10):
                    await getattr(resource, method)()
            except Exception as e:
                logger.error("Cleanup failed", resource=name, error=repr(e))
            setattr(self, name, None)
