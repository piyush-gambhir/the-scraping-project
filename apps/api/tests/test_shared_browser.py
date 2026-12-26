import asyncio

import pytest
from playwright.async_api import Error as PlaywrightError

from app.api.dependencies import cleanup_dependencies
from scrapers.html import scrape_html
from utils.playwright._async import browser as browser_module
from utils.playwright._async import shared_browser
from utils.playwright._async.shared_browser import SharedBrowser, get_shared_browser


class FakePage:
    def __init__(self, fake):
        self.fake = fake
        self.url = "about:blank"

    async def goto(self, url, **kwargs):
        await self.fake.navigation.wait()
        if self.fake.goto_error:
            raise self.fake.goto_error
        self.url = url

    async def content(self):
        return "<html><body><p>hello</p></body></html>"


class FakeContext:
    def __init__(self, fake):
        self.fake = fake

    async def new_page(self):
        await asyncio.sleep(0)
        return FakePage(self.fake)

    async def close(self):
        await asyncio.sleep(0)
        self.fake.open_contexts -= 1
        self.fake.contexts_closed += 1


class FakeBrowser:
    def __init__(self, fake):
        self.fake = fake
        self.connected = True
        self.driver_dead = False

    def is_connected(self):
        return self.connected

    async def new_context(self, **kwargs):
        await self.fake.context_gate.wait()
        if self.driver_dead:
            raise PlaywrightError("Target page, context or browser has been closed")
        self.fake.context_options.append(kwargs)
        self.fake.open_contexts += 1
        self.fake.most_open = max(self.fake.most_open, self.fake.open_contexts)
        return FakeContext(self.fake)

    async def close(self):
        self.connected = False
        self.fake.browsers_closed += 1


class FakePlaywright:
    """Stands in for async_playwright() and counts what is started and closed."""

    def __init__(self):
        self.browsers = []
        self.launch_options = []
        self.context_options = []
        self.launch_error = self.goto_error = None
        self.browsers_closed = self.drivers_stopped = 0
        self.open_contexts = self.contexts_closed = self.most_open = 0
        self.navigation = asyncio.Event()
        self.navigation.set()
        self.context_gate = asyncio.Event()
        self.context_gate.set()
        self.chromium = self

    async def start(self):
        return self

    async def launch(self, **kwargs):
        await asyncio.sleep(0)
        self.launch_options.append(kwargs)
        if self.launch_error:
            raise self.launch_error
        self.browsers.append(FakeBrowser(self))
        return self.browsers[-1]

    async def stop(self):
        self.drivers_stopped += 1


def run(monkeypatch, scenario):
    async def main():
        fake = FakePlaywright()
        monkeypatch.setattr(shared_browser, "async_playwright", lambda: fake)
        try:
            await asyncio.wait_for(scenario(fake), 10)
        finally:
            await cleanup_dependencies()
        assert fake.open_contexts == 0
        assert fake.browsers_closed == len(fake.browsers)
        assert fake.drivers_stopped == len(fake.launch_options)

    asyncio.run(main())


async def scrape():
    return await scrape_html("https://example.com")


async def until(condition):
    while not condition():
        await asyncio.sleep(0)


def test_requests_share_one_browser_but_no_context(monkeypatch):
    async def scenario(fake):
        results = await asyncio.gather(*[scrape() for _ in range(4)])
        results.append(await scrape())

        assert all(result["success"] for result in results)
        assert fake.launch_options == [
            {"headless": True, "args": ["--no-sandbox", "--disable-gpu"]}
        ]
        assert fake.context_options == [{"proxy": None}] * 5
        assert fake.contexts_closed == 5

    run(monkeypatch, scenario)


@pytest.mark.parametrize("how", ["chromium", "driver"])
def test_dead_browser_is_replaced_once(monkeypatch, how):
    async def scenario(fake):
        await scrape()
        if how == "chromium":
            fake.browsers[0].connected = False
        else:  # Playwright still reports the browser as connected
            fake.browsers[0].driver_dead = True

        results = await asyncio.gather(*[scrape() for _ in range(4)])

        assert all(result["success"] for result in results)
        assert len(fake.launch_options) == 2

    run(monkeypatch, scenario)


def test_launch_error_is_reported_and_not_remembered(monkeypatch):
    async def scenario(fake):
        fake.launch_error = PlaywrightError("no chromium")
        failed = await scrape()
        assert failed["success"] is False
        assert failed["error"][0]["message"] == "no chromium"

        fake.launch_error = None
        assert (await scrape())["success"]

    run(monkeypatch, scenario)


@pytest.mark.parametrize(
    ("error", "success"),
    [("net::ERR_CONNECTION_REFUSED", False), ("net::ERR_ABORTED", True)],
)
def test_site_that_cannot_be_reached_is_an_error(monkeypatch, error, success):
    async def scenario(fake):
        fake.goto_error = PlaywrightError(f"Page.goto: {error} at https://example.com/")
        result = await scrape()
        assert result["success"] is success
        if not success:
            assert result["error"][0]["message"] == "Failed to fetch HTML content"

    run(monkeypatch, scenario)


def test_open_pages_are_capped_and_the_rest_wait(monkeypatch):
    async def scenario(fake):
        monkeypatch.setattr(shared_browser.settings, "max_concurrent_browsers", 2)
        fake.navigation.clear()
        requests = [asyncio.create_task(scrape()) for _ in range(5)]
        await until(lambda: fake.open_contexts == 2)
        for _ in range(50):
            await asyncio.sleep(0)
        assert fake.open_contexts == 2

        fake.navigation.set()
        results = await asyncio.gather(*requests)
        assert all(result["success"] for result in results)
        assert fake.most_open == 2

    run(monkeypatch, scenario)


@pytest.mark.parametrize("stage", ["opening", "navigating"])
def test_cancelled_request_closes_its_context(monkeypatch, stage):
    async def scenario(fake):
        monkeypatch.setattr(shared_browser.settings, "max_concurrent_browsers", 1)
        await scrape()
        gate = fake.context_gate if stage == "opening" else fake.navigation
        gate.clear()
        request = asyncio.create_task(scrape())
        if stage == "navigating":
            await until(lambda: fake.open_contexts == 1)
        else:
            for _ in range(10):
                await asyncio.sleep(0)
        request.cancel()
        await asyncio.sleep(0)
        gate.set()
        with pytest.raises(asyncio.CancelledError):
            await request

        assert (await scrape())["success"]  # the slot is free again
        assert fake.contexts_closed == 3
        assert len(fake.launch_options) == 1

    run(monkeypatch, scenario)


def test_page_that_hangs_gives_its_slot_back(monkeypatch):
    async def scenario(fake):
        monkeypatch.setattr(shared_browser.settings, "max_concurrent_browsers", 1)
        monkeypatch.setattr(shared_browser, "PAGE_TIMEOUT", 0.01)
        fake.navigation.clear()
        assert (await scrape())["success"] is False
        fake.navigation.set()
        assert (await scrape())["success"]

    run(monkeypatch, scenario)


def test_shutdown_closes_everything_even_with_a_request_running(monkeypatch):
    async def scenario(fake):
        fake.navigation.clear()
        request = asyncio.create_task(scrape())
        await until(lambda: fake.open_contexts == 1)
        old = get_shared_browser()

        await cleanup_dependencies()

        assert (fake.browsers_closed, fake.drivers_stopped) == (1, 1)
        with pytest.raises(RuntimeError):
            async with old.page():
                pass
        fake.navigation.set()
        await request

    run(monkeypatch, scenario)


def test_idle_browser_is_closed_and_starts_again(monkeypatch):
    async def scenario(fake):
        shared = SharedBrowser(max_pages=1, idle_seconds=0.02)
        async with shared.page():
            await asyncio.sleep(0.05)
            assert fake.browsers_closed == 0  # in use, so not idle
        await until(lambda: fake.drivers_stopped == 1)

        async with shared.page():
            pass
        assert len(fake.launch_options) == 2
        await shared.close()

    run(monkeypatch, scenario)


def test_each_event_loop_gets_its_own_browser(monkeypatch):
    async def scenario(fake):
        assert (await scrape())["success"]
        assert len(fake.launch_options) == 1

    run(monkeypatch, scenario)
    run(monkeypatch, scenario)


def test_proxies_rotate_per_request(monkeypatch):
    async def scenario(fake):
        monkeypatch.setattr(browser_module.settings, "proxies_enabled", True)
        monkeypatch.setattr(browser_module.settings, "proxy_list", "http://a, http://b")
        monkeypatch.delattr(browser_module.next_proxy, "_cycle", raising=False)
        for _ in range(3):
            await scrape()

        used = [options["proxy"]["server"] for options in fake.context_options]
        assert used == ["http://a", "http://b", "http://a"]
        assert len(fake.launch_options) == 1

    run(monkeypatch, scenario)
    del browser_module.next_proxy._cycle
