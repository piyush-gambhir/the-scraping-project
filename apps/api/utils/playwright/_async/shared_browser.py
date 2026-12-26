"""One warm Chromium per process, with a new isolated context for every caller."""

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

from playwright.async_api import Error as PlaywrightError, Page, async_playwright

from app.config import settings
from utils.logger import setup_logger
from utils.playwright._async.browser import DEFAULT_ARGS, next_proxy

logger = setup_logger(__name__)

# An unused Chromium holds about 200 MB, so it is closed after this many seconds.
IDLE_SECONDS = 60
# Playwright has no timeout of its own for these steps. Without one, a browser or
# page that hangs would keep its slot forever.
OPEN_TIMEOUT = 60
PAGE_TIMEOUT = 60
CLOSE_TIMEOUT = 10


class _Chromium:
    """One Chromium and its driver. Starts when created; await `ready` to use it."""

    def __init__(self) -> None:
        self.playwright = None
        self.browser = None
        self.pages = 0
        self.retired = False
        self.stopping: asyncio.Task | None = None
        # A task, so that a caller that gives up does not cancel it for the others.
        self.ready = asyncio.create_task(self._start())

    async def _start(self) -> None:
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=True, args=DEFAULT_ARGS
        )

    def usable(self) -> bool:
        if self.retired:
            return False
        if not self.ready.done():
            return True
        return (
            not self.ready.cancelled()
            and self.ready.exception() is None
            and self.browser.is_connected()
        )

    def stop(self) -> asyncio.Task:
        self.retired = True
        if self.stopping is None:
            self.stopping = asyncio.create_task(self._stop())
        return self.stopping

    async def _stop(self) -> None:
        # Cancelling a launch halfway can leave its driver behind, so let it finish.
        await asyncio.wait([self.ready], timeout=CLOSE_TIMEOUT)
        self.ready.cancel()
        await asyncio.wait([self.ready])
        for close in (
            self.browser and self.browser.close,
            self.playwright and self.playwright.stop,
        ):
            if close:
                try:
                    async with asyncio.timeout(CLOSE_TIMEOUT):
                        await close()
                except Exception as e:
                    logger.warning("Error closing shared browser: %s", e)


class SharedBrowser:
    """
    Opens pages in one shared Chromium. Belongs to the event loop it is used on.

    At most `max_pages` pages are open at a time; further callers wait their turn in
    order of arrival. Chromium starts on first use, is replaced when it has died, and
    is closed after `idle_seconds` without a page.
    """

    def __init__(self, max_pages: int, idle_seconds: float = IDLE_SECONDS) -> None:
        self._slots = asyncio.Semaphore(max(1, max_pages))
        self._idle_seconds = idle_seconds
        self._idle_timer: asyncio.TimerHandle | None = None
        self._current: _Chromium | None = None
        self._running: set[_Chromium] = set()
        self._releases: set[asyncio.Task] = set()
        self._closed = False

    @asynccontextmanager
    async def page(self) -> AsyncIterator[Page]:
        """A page in its own context. The context is always closed afterwards."""
        await self._slots.acquire()
        # Opening and closing run in tasks of their own: if the caller is cancelled,
        # a context that is still being created is closed too.
        opening = asyncio.create_task(self._open())
        try:
            _, _, page = await asyncio.shield(opening)
            try:
                async with asyncio.timeout(PAGE_TIMEOUT):
                    yield page
            except TimeoutError as e:
                raise TimeoutError(f"Page not done after {PAGE_TIMEOUT} s") from e
        finally:
            release = asyncio.create_task(self._release(opening))
            self._releases.add(release)
            release.add_done_callback(self._releases.discard)
            await asyncio.shield(release)

    async def close(self) -> None:
        """Close everything, including pages in use. Later callers get an error."""
        self._closed = True
        self._cancel_idle_timer()
        await asyncio.gather(*[self._stop(chromium) for chromium in self._running])
        await asyncio.gather(*self._releases, return_exceptions=True)

    async def _open(self):
        while True:
            if self._closed:
                raise RuntimeError("The shared browser is closed")
            self._cancel_idle_timer()
            chromium = self._current
            reused = chromium is not None and chromium.usable()
            if not reused:
                if chromium:
                    self._retire(chromium)
                chromium = self._current = _Chromium()
                self._running.add(chromium)
            chromium.pages += 1
            context = None
            try:
                async with asyncio.timeout(OPEN_TIMEOUT):
                    await asyncio.shield(chromium.ready)
                    context = await chromium.browser.new_context(proxy=next_proxy())
                    return chromium, context, await context.new_page()
            except BaseException as e:
                # A dead driver only shows when it is used, so the browser is replaced
                # on any error here. Callers that did not start it themselves try again.
                if context:
                    await self._close_context(context)
                chromium.pages -= 1
                self._retire(chromium)
                if not (reused and isinstance(e, PlaywrightError)):
                    raise
                logger.warning("Shared browser is gone, starting a new one: %s", e)

    async def _release(self, opening: asyncio.Task) -> None:
        try:
            await asyncio.wait([opening])
            if opening.cancelled() or opening.exception():
                return
            chromium, context, _ = opening.result()
            closed = await self._close_context(context)
            chromium.pages -= 1
            if chromium.retired or not closed:
                self._retire(chromium)
        finally:
            self._slots.release()
            self._start_idle_timer()

    async def _close_context(self, context) -> bool:
        try:
            async with asyncio.timeout(CLOSE_TIMEOUT):
                await context.close()
            return True
        except Exception as e:
            logger.warning("Error closing browser context: %s", e)
            return False

    def _retire(self, chromium: _Chromium) -> None:
        """Give it no new pages, and stop it once its last page is closed."""
        chromium.retired = True
        if self._current is chromium:
            self._current = None
        if chromium.pages == 0:
            self._stop(chromium)

    def _stop(self, chromium: _Chromium) -> asyncio.Task:
        stopping = chromium.stop()
        stopping.add_done_callback(lambda _: self._running.discard(chromium))
        return stopping

    def _start_idle_timer(self) -> None:
        self._cancel_idle_timer()
        if self._current and self._current.pages == 0 and not self._closed:
            self._idle_timer = asyncio.get_running_loop().call_later(
                self._idle_seconds, self._retire, self._current
            )

    def _cancel_idle_timer(self) -> None:
        if self._idle_timer:
            self._idle_timer.cancel()
            self._idle_timer = None


# Playwright objects only work on the event loop that created them.
_shared: dict[asyncio.AbstractEventLoop, SharedBrowser] = {}


def get_shared_browser() -> SharedBrowser:
    loop = asyncio.get_running_loop()
    if loop not in _shared:
        for closed in [other for other in _shared if other.is_closed()]:
            del _shared[closed]
        _shared[loop] = SharedBrowser(settings.max_concurrent_browsers)
    return _shared[loop]


async def close_shared_browser() -> None:
    shared = _shared.pop(asyncio.get_running_loop(), None)
    if shared:
        await shared.close()
