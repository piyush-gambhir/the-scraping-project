import asyncio
import json
import time
import tempfile
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Union, Any, Callable
from dataclasses import dataclass, field
import base64

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Response,
    Request,
    Route,
)

from utils.logger import setup_logger

logger = setup_logger(__name__)


@dataclass
class BrowserConfig:
    """Configuration for browser initialization"""

    headless: bool = False
    viewport: Dict[str, int] = field(
        default_factory=lambda: {"width": 1280, "height": 720}
    )
    slow_mo: int = 0
    timeout: int = 30000
    user_agent: Optional[str] = None
    locale: Optional[str] = None
    timezone: Optional[str] = None
    record_video: bool = False
    record_har: bool = False
    devtools: bool = False
    temp_dir: Optional[str] = None
    auto_save_data: bool = True


@dataclass
class NetworkRequest:
    """Network request data structure"""

    url: str
    method: str
    headers: Dict[str, str]
    post_data: Optional[str]
    timestamp: float
    resource_type: str


@dataclass
class NetworkResponse:
    """Network response data structure"""

    url: str
    status: int
    headers: Dict[str, str]
    body: Optional[str]
    timestamp: float


@dataclass
class NetworkTransaction:
    """Combined network request and response"""

    id: str
    url: str
    method: str
    resource_type: str
    request: NetworkRequest
    response: Optional[NetworkResponse] = None
    duration_ms: Optional[float] = None
    completed: bool = False


class PlaywrightUtils:
    """Comprehensive Playwright wrapper for Python"""

    def __init__(self, config: Optional[BrowserConfig] = None):
        self.config = config or BrowserConfig()
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None

        self.temp_dir = (
            Path(self.config.temp_dir)
            if self.config.temp_dir
            else Path(tempfile.mkdtemp(prefix="playwright_"))
        )
        self.downloads_path = self.temp_dir / "downloads"
        self.screenshots_path = self.temp_dir / "screenshots"
        self.videos_path = self.temp_dir / "videos"
        self.data_path = self.temp_dir / "data"

        logger.info(f"Initialized PlaywrightUtils with temp directory: {self.temp_dir}")

        self.network_requests: List[NetworkRequest] = []
        self.network_responses: List[NetworkResponse] = []
        self.network_transactions: Dict[str, NetworkTransaction] = {}
        self.network_monitoring = True

        self.current_url: Optional[str] = None
        self.saved_files: Dict[str, str] = {}

        self._create_directories()

    def _create_directories(self):
        """Create necessary directories"""
        try:
            for path in [
                self.downloads_path,
                self.screenshots_path,
                self.videos_path,
                self.data_path,
            ]:
                path.mkdir(parents=True, exist_ok=True)
            logger.debug(
                f"Created directories: {[str(p) for p in [self.downloads_path, self.screenshots_path, self.videos_path, self.data_path]]}"
            )
        except Exception as e:
            logger.error(f"Failed to create directories: {e}")
            raise

    def _sanitize_url_for_filename(self, url: str) -> str:
        """Convert URL to safe filename"""
        clean_url = re.sub(r"^https?://", "", url)
        clean_url = re.sub(r'[<>:"/\\|?*]', "_", clean_url)
        clean_url = re.sub(r"_+", "_", clean_url)
        if len(clean_url) > 100:
            clean_url = clean_url[:100]
        return clean_url.strip("_")

    def _get_timestamp(self) -> str:
        """Get current timestamp for filenames"""
        return datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]

    async def _auto_save_data(self, url: str, html: str) -> Dict[str, str]:
        """Automatically save HTML and network data to temp folder"""
        if not self.config.auto_save_data:
            logger.debug("Auto-save disabled, skipping data save")
            return {}

        try:
            url_clean = self._sanitize_url_for_filename(url)
            timestamp = self._get_timestamp()

            saved_files = {}

            html_filename = f"{url_clean}_{timestamp}_html.html"
            html_path = self.data_path / html_filename

            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html)
            saved_files["html"] = str(html_path)
            logger.info(f"Saved HTML to: {html_path}")

            network_filename = f"{url_clean}_{timestamp}_network_transactions.json"
            network_path = self.data_path / network_filename

            transactions_data = {
                "url": url,
                "timestamp": time.time(),
                "saved_at": datetime.now().isoformat(),
                "transactions": [
                    {
                        "id": trans.id,
                        "url": trans.url,
                        "method": trans.method,
                        "resource_type": trans.resource_type,
                        "duration_ms": trans.duration_ms,
                        "completed": trans.completed,
                        "request": {
                            "headers": trans.request.headers,
                            "post_data": trans.request.post_data,
                            "timestamp": trans.request.timestamp,
                        },
                        "response": {
                            "status": trans.response.status,
                            "headers": trans.response.headers,
                            "body": trans.response.body,
                            "timestamp": trans.response.timestamp,
                        }
                        if trans.response
                        else None,
                    }
                    for trans in self.network_transactions.values()
                ],
                "summary": {
                    "total_transactions": len(self.network_transactions),
                    "completed_transactions": len(self.get_completed_transactions()),
                    "pending_transactions": len(self.get_pending_transactions()),
                },
            }

            with open(network_path, "w", encoding="utf-8") as f:
                json.dump(transactions_data, f, indent=2, ensure_ascii=False)
            saved_files["network"] = str(network_path)
            logger.info(f"Saved network transactions to: {network_path}")

            self.saved_files.update(saved_files)

            logger.debug(f"Auto-saved data for {url}: {len(saved_files)} files")
            return saved_files

        except Exception as e:
            logger.error(f"Failed to auto-save data for {url}: {e}")
            return {}

    async def __aenter__(self):
        """Async context manager entry"""
        await self.init()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.close()

    async def init(self, browser_type: str = "chromium") -> None:
        """Initialize browser with specified engine"""
        try:
            logger.info(f"Initializing browser: {browser_type}")
            self.playwright = await async_playwright().start()

            if browser_type == "chromium":
                browser_engine = self.playwright.chromium
            elif browser_type == "firefox":
                browser_engine = self.playwright.firefox
            elif browser_type == "webkit":
                browser_engine = self.playwright.webkit
            else:
                raise ValueError(f"Unsupported browser type: {browser_type}")

            logger.debug(
                f"Launching {browser_type} with headless={self.config.headless}"
            )
            self.browser = await browser_engine.launch(
                headless=self.config.headless,
                slow_mo=self.config.slow_mo,
                devtools=self.config.devtools,
            )

            context_options = {
                "viewport": self.config.viewport,
                "user_agent": self.config.user_agent,
                "locale": self.config.locale,
                "timezone_id": self.config.timezone,
            }

            if self.config.record_video:
                context_options["record_video_dir"] = str(self.videos_path)
                logger.debug(f"Video recording enabled: {self.videos_path}")

            if self.config.record_har:
                context_options["record_har_path"] = str(
                    self.videos_path / "network.har"
                )
                logger.debug(f"HAR recording enabled")

            context_options = {
                k: v for k, v in context_options.items() if v is not None
            }

            self.context = await self.browser.new_context(**context_options)
            self.page = await self.context.new_page()

            self.page.set_default_timeout(self.config.timeout)
            logger.debug(f"Set default timeout: {self.config.timeout}ms")

            self._setup_network_monitoring()

            logger.info("Browser initialization completed successfully")

        except Exception as e:
            logger.error(f"Failed to initialize browser: {e}")
            raise

    def _setup_network_monitoring(self):
        """Setup network request/response monitoring"""
        if not self.page:
            logger.warning("Page not available for network monitoring setup")
            return

        logger.debug("Setting up network monitoring")

        async def on_request(request: Request):
            if self.network_monitoring:
                request_id = f"{request.url}_{int(time.time() * 1000000)}"

                network_req = NetworkRequest(
                    url=request.url,
                    method=request.method,
                    headers=dict(request.headers),
                    post_data=request.post_data,
                    timestamp=time.time(),
                    resource_type=request.resource_type,
                )
                self.network_requests.append(network_req)

                transaction = NetworkTransaction(
                    id=request_id,
                    url=request.url,
                    method=request.method,
                    resource_type=request.resource_type,
                    request=network_req,
                )
                self.network_transactions[request_id] = transaction
                logger.debug(f"Captured request: {request.method} {request.url}")

        async def on_response(response: Response):
            if self.network_monitoring:
                matching_transaction = None
                for trans_id, transaction in self.network_transactions.items():
                    if (
                        transaction.url == response.url
                        and not transaction.completed
                        and transaction.method == response.request.method
                    ):
                        matching_transaction = transaction
                        break

                try:
                    body = await response.text() if response.status < 400 else None
                except Exception as e:
                    logger.debug(
                        f"Could not read response body for {response.url}: {e}"
                    )
                    body = None

                network_resp = NetworkResponse(
                    url=response.url,
                    status=response.status,
                    headers=dict(response.headers),
                    body=body,
                    timestamp=time.time(),
                )
                self.network_responses.append(network_resp)

                if matching_transaction:
                    matching_transaction.response = network_resp
                    matching_transaction.completed = True
                    matching_transaction.duration_ms = (
                        network_resp.timestamp - matching_transaction.request.timestamp
                    ) * 1000
                    logger.debug(
                        f"Completed transaction: {response.status} {response.url} ({matching_transaction.duration_ms:.1f}ms)"
                    )
                else:
                    logger.debug(
                        f"No matching transaction found for response: {response.url}"
                    )

        self.page.on("request", on_request)
        self.page.on("response", on_response)
        logger.info("Network monitoring enabled")

    def start_network_monitoring(self):
        """Start monitoring network requests (automatically enabled by default)"""
        self.network_monitoring = True
        logger.info("Network monitoring started")

    def clear_network_data(self):
        """Clear all network monitoring data"""
        count_before = len(self.network_transactions)
        self.network_requests.clear()
        self.network_responses.clear()
        self.network_transactions.clear()
        logger.info(f"Cleared network data: {count_before} transactions removed")

    def stop_network_monitoring(self):
        """Stop monitoring network requests"""
        self.network_monitoring = False
        logger.info("Network monitoring stopped")

    def get_network_transactions(
        self, filter_func: Optional[Callable] = None
    ) -> List[NetworkTransaction]:
        """Get combined request/response transactions with optional filtering"""
        transactions = list(self.network_transactions.values())
        if filter_func:
            return [trans for trans in transactions if filter_func(trans)]
        return transactions

    def get_completed_transactions(self) -> List[NetworkTransaction]:
        """Get only completed transactions (with responses)"""
        return [
            trans for trans in self.network_transactions.values() if trans.completed
        ]

    def get_pending_transactions(self) -> List[NetworkTransaction]:
        """Get pending transactions (without responses)"""
        return [
            trans for trans in self.network_transactions.values() if not trans.completed
        ]

    def get_current_network_state(self) -> Dict[str, Any]:
        """Get current network state with all data at this moment"""
        transactions = list(self.network_transactions.values())
        completed = [t for t in transactions if t.completed]
        pending = [t for t in transactions if not t.completed]

        total_requests = len(self.network_requests)
        total_responses = len(self.network_responses)

        resource_types = {}
        for trans in transactions:
            resource_types[trans.resource_type] = (
                resource_types.get(trans.resource_type, 0) + 1
            )

        status_codes = {}
        for trans in completed:
            if trans.response:
                status = trans.response.status
                status_codes[status] = status_codes.get(status, 0) + 1

        durations = [t.duration_ms for t in completed if t.duration_ms is not None]
        avg_duration = sum(durations) / len(durations) if durations else 0

        return {
            "timestamp": time.time(),
            "monitoring_active": self.network_monitoring,
            "transactions": {
                "total": len(transactions),
                "completed": len(completed),
                "pending": len(pending),
                "success_rate": len(completed) / len(transactions)
                if transactions
                else 0,
            },
            "requests_responses": {
                "total_requests": total_requests,
                "total_responses": total_responses,
            },
            "resource_types": resource_types,
            "status_codes": status_codes,
            "performance": {
                "average_duration_ms": round(avg_duration, 2),
                "fastest_ms": min(durations) if durations else 0,
                "slowest_ms": max(durations) if durations else 0,
            },
            "latest_transactions": [
                {
                    "url": trans.url,
                    "method": trans.method,
                    "resource_type": trans.resource_type,
                    "status": trans.response.status if trans.response else None,
                    "duration_ms": trans.duration_ms,
                    "completed": trans.completed,
                }
                for trans in sorted(
                    transactions, key=lambda x: x.request.timestamp, reverse=True
                )[:5]
            ],
        }

    def get_temp_directory(self) -> str:
        """Get the temp directory path"""
        return str(self.temp_dir)

    def get_saved_files(self) -> Dict[str, str]:
        """Get all saved files from current session"""
        return self.saved_files.copy()

    def list_data_files(self) -> Dict[str, List[str]]:
        """List all files in the data directory"""
        html_files = list(self.data_path.glob("*_html.html"))
        network_files = list(self.data_path.glob("*_network_transactions.json"))

        return {
            "html_files": [str(f) for f in html_files],
            "network_files": [str(f) for f in network_files],
            "data_directory": str(self.data_path),
        }

    def get_network_requests(
        self, filter_func: Optional[Callable] = None
    ) -> List[NetworkRequest]:
        """Get captured network requests with optional filtering"""
        if filter_func:
            return [req for req in self.network_requests if filter_func(req)]
        return self.network_requests.copy()

    def get_network_responses(
        self, filter_func: Optional[Callable] = None
    ) -> List[NetworkResponse]:
        """Get captured network responses with optional filtering"""
        if filter_func:
            return [resp for resp in self.network_responses if filter_func(resp)]
        return self.network_responses.copy()

    async def goto(
        self,
        url: str,
        wait_until: str = "domcontentloaded",
        timeout: Optional[int] = None,
    ) -> Response:
        """Navigate to URL with optional wait conditions

        Args:
            url: URL to navigate to
            wait_until: When to consider navigation complete
                       ('load', 'domcontentloaded', 'networkidle', 'commit')
            timeout: Optional timeout override
        """
        if not self.page:
            raise RuntimeError("Browser not initialized. Call init() first.")

        logger.info(f"Navigating to: {url} (wait_until={wait_until})")

        try:
            response = await self.page.goto(
                url, wait_until=wait_until, timeout=timeout or self.config.timeout
            )

            self.current_url = url

            if response:
                logger.info(f"Navigation completed: {response.status} {response.url}")
            else:
                logger.warning(
                    f"Navigation completed but no response received for: {url}"
                )

            return response

        except Exception as e:
            logger.error(f"Navigation failed for {url}: {e}")
            raise

    async def load_page_and_wait(
        self,
        url: str,
        wait_until: str = "networkidle",
        additional_wait: float = 0,
        timeout: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Load page, wait for completion, and return network + HTML data

        Args:
            url: URL to load
            wait_until: Wait condition ('load', 'domcontentloaded', 'networkidle')
            additional_wait: Extra seconds to wait after initial condition
            timeout: Optional timeout override

        Returns:
            Dict with HTML content and network state
        """
        if not self.page:
            raise RuntimeError("Browser not initialized. Call init() first.")

        logger.info(
            f"Loading page: {url} (wait_until={wait_until}, additional_wait={additional_wait}s)"
        )

        try:
            response = await self.goto(url, wait_until=wait_until, timeout=timeout)

            if additional_wait > 0:
                logger.debug(f"Additional wait: {additional_wait}s")
                await asyncio.sleep(additional_wait)

            logger.debug("Extracting HTML and network state")
            html = await self.get_current_html()
            network_state = self.get_current_network_state()

            saved_files = await self._auto_save_data(url, html)

            result = {
                "url": url,
                "navigation_response": {
                    "status": response.status if response else None,
                    "url": response.url if response else None,
                },
                "html": html,
                "network": network_state,
                "page_info": {
                    "title": await self.page.title(),
                    "url": self.page.url,
                    "html_size": len(html),
                },
                "saved_files": saved_files,
            }

            logger.info(
                f"Page load completed: {len(html)} chars HTML, {network_state['transactions']['total']} network transactions"
            )

            return result

        except Exception as e:
            logger.error(f"Failed to load page {url}: {e}")
            raise

    async def get_html(self) -> str:
        """Get full HTML content of current page"""
        if not self.page:
            raise RuntimeError("Page not available")
        return await self.page.content()

    async def get_current_html(self) -> str:
        """Get current HTML content at this moment (alias for get_html)"""
        return await self.get_html()

    async def save_current_data(
        self, custom_name: Optional[str] = None
    ) -> Dict[str, str]:
        """Manually save current HTML and network data to temp folder"""
        if not self.current_url:
            raise RuntimeError("No current URL - navigate to a page first")

        logger.info(f"Manually saving current data (custom_name={custom_name})")

        try:
            html = await self.get_current_html()

            if custom_name:
                url_clean = self._sanitize_url_for_filename(custom_name)
            else:
                url_clean = self._sanitize_url_for_filename(self.current_url)

            timestamp = self._get_timestamp()

            saved_files = {}

            html_filename = f"{url_clean}_{timestamp}_html.html"
            html_path = self.data_path / html_filename

            with open(html_path, "w", encoding="utf-8") as f:
                f.write(html)
            saved_files["html"] = str(html_path)
            logger.info(f"Manually saved HTML to: {html_path}")

            network_filename = f"{url_clean}_{timestamp}_network_transactions.json"
            network_path = self.data_path / network_filename

            await self.save_network_data(str(network_path), format="transactions")
            saved_files["network"] = str(network_path)
            logger.info(f"Manually saved network data to: {network_path}")

            return saved_files

        except Exception as e:
            logger.error(f"Failed to manually save data: {e}")
            raise

    async def get_inner_html(self, selector: str) -> str:
        """Get inner HTML of specific element"""
        if not self.page:
            raise RuntimeError("Page not available")
        return await self.page.inner_html(selector)

    async def get_text_content(self, selector: str) -> str:
        """Get text content of element"""
        if not self.page:
            raise RuntimeError("Page not available")
        return await self.page.text_content(selector) or ""

    async def get_all_text_contents(self, selector: str) -> List[str]:
        """Get text content of all matching elements"""
        if not self.page:
            raise RuntimeError("Page not available")
        return await self.page.locator(selector).all_text_contents()

    async def click(self, selector: str, **kwargs) -> None:
        """Enhanced click with options"""
        if not self.page:
            raise RuntimeError("Page not available")

        logger.debug(f"Clicking element: {selector}")

        try:
            options = {"timeout": self.config.timeout, **kwargs}

            await self.page.click(selector, **options)
            logger.debug(f"Successfully clicked: {selector}")

        except Exception as e:
            logger.error(f"Failed to click {selector}: {e}")
            raise

    async def type_text(
        self, selector: str, text: str, clear: bool = True, delay: int = 0
    ) -> None:
        """Type text into element with options"""
        if not self.page:
            raise RuntimeError("Page not available")

        if clear:
            await self.page.fill(selector, "")

        await self.page.type(selector, text, delay=delay)

    async def fill(self, selector: str, text: str) -> None:
        """Fill element with text"""
        if not self.page:
            raise RuntimeError("Page not available")
        await self.page.fill(selector, text)

    async def select_option(
        self, selector: str, value: Union[str, List[str]], by: str = "value"
    ) -> None:
        """Select option(s) from dropdown"""
        if not self.page:
            raise RuntimeError("Page not available")

        if by == "value":
            await self.page.select_option(selector, value)
        elif by == "label":
            if isinstance(value, str):
                await self.page.select_option(selector, label=value)
            else:
                await self.page.select_option(selector, label=value)
        elif by == "index":
            await self.page.select_option(selector, index=value)

    async def upload_files(
        self, selector: str, file_paths: Union[str, List[str]]
    ) -> None:
        """Upload files to input element"""
        if not self.page:
            raise RuntimeError("Page not available")

        if isinstance(file_paths, str):
            file_paths = [file_paths]

        await self.page.set_input_files(selector, file_paths)

    async def screenshot(
        self,
        filename: Optional[str] = None,
        full_page: bool = False,
        element_selector: Optional[str] = None,
    ) -> str:
        """Take screenshot with automatic naming"""
        if not self.page:
            raise RuntimeError("Page not available")

        try:
            if not filename:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"screenshot_{timestamp}.png"

            filepath = self.screenshots_path / filename

            if element_selector:
                logger.debug(f"Taking element screenshot: {element_selector}")
                element = self.page.locator(element_selector)
                await element.screenshot(path=str(filepath))
            else:
                logger.debug(
                    f"Taking {'full page' if full_page else 'viewport'} screenshot"
                )
                await self.page.screenshot(path=str(filepath), full_page=full_page)

            logger.info(f"Screenshot saved: {filepath}")
            return str(filepath)

        except Exception as e:
            logger.error(f"Failed to take screenshot: {e}")
            raise

    async def screenshot_base64(self, full_page: bool = False) -> str:
        """Take screenshot and return as base64 string"""
        if not self.page:
            raise RuntimeError("Page not available")

        screenshot_bytes = await self.page.screenshot(full_page=full_page)
        return base64.b64encode(screenshot_bytes).decode()

    async def wait_for_selector(
        self, selector: str, state: str = "visible", timeout: Optional[int] = None
    ) -> None:
        """Wait for selector with state"""
        if not self.page:
            raise RuntimeError("Page not available")

        await self.page.wait_for_selector(
            selector, state=state, timeout=timeout or self.config.timeout
        )

    async def wait_for_url(
        self, url: Union[str, callable], timeout: Optional[int] = None
    ) -> None:
        """Wait for URL to match pattern"""
        if not self.page:
            raise RuntimeError("Page not available")

        await self.page.wait_for_url(url, timeout=timeout or self.config.timeout)

    async def wait_for_load_state(
        self, state: str = "networkidle", timeout: Optional[int] = None
    ) -> None:
        """Wait for page load state"""
        if not self.page:
            raise RuntimeError("Page not available")

        await self.page.wait_for_load_state(
            state, timeout=timeout or self.config.timeout
        )

    async def wait_for_response(
        self, url_pattern: Union[str, callable], timeout: Optional[int] = None
    ) -> Response:
        """Wait for network response"""
        if not self.page:
            raise RuntimeError("Page not available")

        return await self.page.wait_for_response(
            url_pattern, timeout=timeout or self.config.timeout
        )

    async def execute_script(self, script: str, *args) -> Any:
        """Execute JavaScript in page context"""
        if not self.page:
            raise RuntimeError("Page not available")

        return await self.page.evaluate(script, *args)

    async def get_cookies(self) -> List[Dict]:
        """Get all cookies"""
        if not self.context:
            raise RuntimeError("Context not available")

        return await self.context.cookies()

    async def add_cookies(self, cookies: List[Dict]) -> None:
        """Add cookies to context"""
        if not self.context:
            raise RuntimeError("Context not available")

        await self.context.add_cookies(cookies)

    async def clear_cookies(self) -> None:
        """Clear all cookies"""
        if not self.context:
            raise RuntimeError("Context not available")

        await self.context.clear_cookies()

    async def set_extra_headers(self, headers: Dict[str, str]) -> None:
        """Set extra headers for all requests"""
        if not self.context:
            raise RuntimeError("Context not available")

        await self.context.set_extra_http_headers(headers)

    async def route(self, url_pattern: Union[str, callable], handler: callable) -> None:
        """Intercept and handle requests"""
        if not self.page:
            raise RuntimeError("Page not available")

        await self.page.route(url_pattern, handler)

    async def mock_response(
        self,
        url_pattern: Union[str, callable],
        status: int = 200,
        body: str = "",
        headers: Optional[Dict] = None,
    ) -> None:
        """Mock network response"""
        if not self.page:
            raise RuntimeError("Page not available")

        async def handler(route: Route):
            await route.fulfill(status=status, body=body, headers=headers or {})

        await self.page.route(url_pattern, handler)

    async def new_page(self) -> Page:
        """Create new page in same context"""
        if not self.context:
            raise RuntimeError("Context not available")

        return await self.context.new_page()

    async def switch_to_frame(self, frame_selector: str) -> Page:
        """Switch to iframe"""
        if not self.page:
            raise RuntimeError("Page not available")

        frame = self.page.frame_locator(frame_selector)
        return frame

    def get_page(self) -> Page:
        """Get current page instance"""
        if not self.page:
            raise RuntimeError("Page not available")
        return self.page

    def get_context(self) -> BrowserContext:
        """Get current context"""
        if not self.context:
            raise RuntimeError("Context not available")
        return self.context

    async def save_network_data(
        self, filename: Optional[str] = None, format: str = "transactions"
    ) -> str:
        """Save network data to JSON file

        Args:
            filename: Output filename
            format: 'transactions' (combined), 'separate' (old format), or 'both'
        """
        if not filename:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"network_data_{timestamp}.json"

        if not filename.endswith(".json"):
            filepath = Path(filename)
        else:
            filepath = self.data_path / filename

        if format == "transactions":
            data = {
                "transactions": [
                    {
                        "id": trans.id,
                        "url": trans.url,
                        "method": trans.method,
                        "resource_type": trans.resource_type,
                        "duration_ms": trans.duration_ms,
                        "completed": trans.completed,
                        "request": {
                            "headers": trans.request.headers,
                            "post_data": trans.request.post_data,
                            "timestamp": trans.request.timestamp,
                        },
                        "response": {
                            "status": trans.response.status,
                            "headers": trans.response.headers,
                            "body": trans.response.body[:1000]
                            if trans.response and trans.response.body
                            else None,
                            "timestamp": trans.response.timestamp,
                        }
                        if trans.response
                        else None,
                    }
                    for trans in self.network_transactions.values()
                ],
                "summary": {
                    "total_transactions": len(self.network_transactions),
                    "completed_transactions": len(self.get_completed_transactions()),
                    "pending_transactions": len(self.get_pending_transactions()),
                },
            }
        elif format == "separate":
            data = {
                "requests": [
                    {
                        "url": req.url,
                        "method": req.method,
                        "headers": req.headers,
                        "post_data": req.post_data,
                        "timestamp": req.timestamp,
                        "resource_type": req.resource_type,
                    }
                    for req in self.network_requests
                ],
                "responses": [
                    {
                        "url": resp.url,
                        "status": resp.status,
                        "headers": resp.headers,
                        "body": resp.body[:1000] if resp.body else None,
                        "timestamp": resp.timestamp,
                    }
                    for resp in self.network_responses
                ],
            }
        else:
            data = {
                "transactions": [
                    {
                        "id": trans.id,
                        "url": trans.url,
                        "method": trans.method,
                        "resource_type": trans.resource_type,
                        "duration_ms": trans.duration_ms,
                        "completed": trans.completed,
                        "request": {
                            "headers": trans.request.headers,
                            "post_data": trans.request.post_data,
                            "timestamp": trans.request.timestamp,
                        },
                        "response": {
                            "status": trans.response.status,
                            "headers": trans.response.headers,
                            "body": trans.response.body[:1000]
                            if trans.response and trans.response.body
                            else None,
                            "timestamp": trans.response.timestamp,
                        }
                        if trans.response
                        else None,
                    }
                    for trans in self.network_transactions.values()
                ],
                "requests": [
                    {
                        "url": req.url,
                        "method": req.method,
                        "headers": req.headers,
                        "post_data": req.post_data,
                        "timestamp": req.timestamp,
                        "resource_type": req.resource_type,
                    }
                    for req in self.network_requests
                ],
                "responses": [
                    {
                        "url": resp.url,
                        "status": resp.status,
                        "headers": resp.headers,
                        "body": resp.body[:1000] if resp.body else None,
                        "timestamp": resp.timestamp,
                    }
                    for resp in self.network_responses
                ],
                "summary": {
                    "total_transactions": len(self.network_transactions),
                    "completed_transactions": len(self.get_completed_transactions()),
                    "pending_transactions": len(self.get_pending_transactions()),
                },
            }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        return str(filepath)

    async def close(self) -> None:
        """Close browser and cleanup"""
        logger.info("Closing browser and cleaning up")

        try:
            if self.page:
                await self.page.close()
                logger.debug("Page closed")
            if self.context:
                await self.context.close()
                logger.debug("Context closed")
            if self.browser:
                await self.browser.close()
                logger.debug("Browser closed")
            if self.playwright:
                await self.playwright.stop()
                logger.debug("Playwright stopped")

            if self.saved_files:
                logger.info(
                    f"Session summary: {len(self.saved_files)} files saved to {self.temp_dir}"
                )

        except Exception as e:
            logger.error(f"Error during cleanup: {e}")
            raise


async def quick_screenshot(url: str, filename: Optional[str] = None, **kwargs) -> str:
    """Quick screenshot of a URL"""
    config = BrowserConfig(**kwargs)

    async with PlaywrightUtils(config) as pw:
        await pw.goto(url)
        await pw.wait_for_load_state("networkidle")
        return await pw.screenshot(filename)


async def quick_html(url: str, **kwargs) -> str:
    """Quick HTML extraction from URL"""
    config = BrowserConfig(**kwargs)

    async with PlaywrightUtils(config) as pw:
        await pw.goto(url)
        await pw.wait_for_load_state("networkidle")
        return await pw.get_html()


async def quick_network_analysis(url: str, **kwargs) -> Dict:
    """Quick network analysis of a URL with combined request/response data"""
    config = BrowserConfig(**kwargs)

    async with PlaywrightUtils(config) as pw:
        pw.start_network_monitoring()
        await pw.goto(url)
        await pw.wait_for_load_state("networkidle")

        transactions = pw.get_network_transactions()
        completed = pw.get_completed_transactions()
        pending = pw.get_pending_transactions()

        return {
            "transactions": transactions,
            "completed_transactions": completed,
            "pending_transactions": pending,
            "summary": {
                "total_requests": len(pw.network_requests),
                "total_responses": len(pw.network_responses),
                "total_transactions": len(transactions),
                "completed_count": len(completed),
                "pending_count": len(pending),
                "success_rate": len(completed) / len(transactions)
                if transactions
                else 0,
            },
        }


if __name__ == "__main__":

    async def main():
        logger.info("=== Starting Playwright Utils Demo ===")

        async with PlaywrightUtils() as pw:
            logger.info(f"Temp directory: {pw.get_temp_directory()}")

            result = await pw.load_page_and_wait(
                "https://httpbin.org/json", wait_until="networkidle"
            )

            logger.info(f"Page loaded: {result['page_info']['title']}")
            logger.info(f"HTML Size: {result['page_info']['html_size']:,} chars")
            logger.info(
                f"Network Requests: {result['network']['transactions']['total']}"
            )

            logger.info("Auto-saved files:")
            for file_type, filepath in result["saved_files"].items():
                logger.info(f"  {file_type}: {Path(filepath).name}")

            result2 = await pw.load_page_and_wait("https://httpbin.org/html")
            logger.info("Second page files:")
            for file_type, filepath in result2["saved_files"].items():
                logger.info(f"  {file_type}: {Path(filepath).name}")

            try:
                manual_files = await pw.save_current_data("custom_snapshot")
                logger.info("Manual save completed:")
                for file_type, filepath in manual_files.items():
                    logger.info(f"  {file_type}: {Path(filepath).name}")
            except Exception as e:
                logger.error(f"Manual save failed: {e}")

            all_files = pw.list_data_files()
            logger.info(
                f"Session summary - HTML files: {len(all_files['html_files'])}, Network files: {len(all_files['network_files'])}"
            )

            for i, html_file in enumerate(all_files["html_files"][:2]):
                logger.info(f"  HTML {i + 1}: {Path(html_file).name}")
            for i, network_file in enumerate(all_files["network_files"][:2]):
                logger.info(f"  Network {i + 1}: {Path(network_file).name}")

        logger.info("=== Quick Page Load Demo ===")
        try:
            quick_result = await quick_page_load("https://httpbin.org/robots.txt")
            logger.info(
                f"Quick save files: {list(quick_result.get('saved_files', {}).keys())}"
            )
        except Exception as e:
            logger.error(f"Quick page load failed: {e}")

        logger.info("=== Demo Completed ===")

    asyncio.run(main())
