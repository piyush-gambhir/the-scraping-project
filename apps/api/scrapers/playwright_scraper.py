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

    async def _initialize(self):
        """Initialize Playwright browser"""
        if self._initialized:
            return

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

        except Exception as e:
            logger.error("Failed to initialize Playwright scraper", error=str(e))
            raise

    async def scrape(
        self, url: str, mode: ScrapingMode = ScrapingMode.DYNAMIC, **kwargs
    ) -> ScrapingResult:
        """Scrape content from URL using Playwright"""
        start_time = time.time()

        await self._initialize()

        page = None
        try:
            page = await self.context.new_page()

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
        await self._initialize()

        page = None
        try:
            page = await self.context.new_page()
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
        await self._initialize()

        page = None
        try:
            page = await self.context.new_page()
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
        """Clean up Playwright resources"""
        try:
            if self.context:
                await self.context.close()
            if self.browser:
                await self.browser.close()
            if self.playwright:
                await self.playwright.stop()

            self._initialized = False
            logger.info("Playwright scraper cleaned up successfully")

        except Exception as e:
            logger.error("Cleanup failed", error=str(e))
