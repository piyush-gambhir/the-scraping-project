import asyncio
import random
import selectors

import pytest

from scrapers import playwright_scraper
from scrapers.base_scraper import BrowserConfig, ScrapingMode
from scrapers.playwright_scraper import PlaywrightScraper

CLOSED = "Target page, context or browser has been closed"


class _Selector(selectors.DefaultSelector):
    """Skips over sleeps, and fails when nothing would ever wake the loop up."""

    skipped = 0.0

    def select(self, timeout=None):
        if timeout is None:
            raise AssertionError("a caller waits for ever")
        self.skipped += max(timeout, 0)
        return super().select(0)


class _Loop(asyncio.SelectorEventLoop):
    def __init__(self):
        self.fast = _Selector()
        super().__init__(self.fast)

    def time(self):
        return super().time() + self.fast.skipped


def _run(coroutine):
    with asyncio.Runner(loop_factory=_Loop) as runner:
        return runner.run(coroutine)


async def _hang():
    await asyncio.Event().wait()


class _World:
    """Counts what a real machine would be running."""

    def __init__(self):
        self.mode = "ok"
        self.launches = 0
        self.max_browsers = 0
        self.drivers = set()
        self.browsers = set()
        self.pages = set()
        self.frozen = False
        self.cleaning = False
        self.closed_under_pages = 0

    async def start(self):
        driver = _Driver(self)
        self.drivers.add(driver)
        await asyncio.sleep(0.2)
        return driver

    def kill(self, victim):
        for driver in list(self.drivers):
            driver.browser_dead = True
            driver.connected = False if victim == "browser" else driver.connected
            if victim == "driver":
                driver.driver_dead = True
                self.drivers.discard(driver)
            self.browsers.discard(driver)
            self.pages = {p for p in self.pages if p.driver is not driver}

    async def cleanup(self, scraper):
        self.cleaning = True
        await scraper.cleanup()

    def assert_nothing_left(self):
        assert not self.drivers and not self.browsers and not self.pages


class _Driver:
    """One driver process, which is also its browser and its context."""

    def __init__(self, world):
        self.world = world
        self.chromium = self
        self.connected = True
        self.driver_dead = False
        self.browser_dead = False
        self.context_closed = False
        self.new_page_error = None
        self.context = _Context(self)

    def check(self):
        if self.driver_dead or self.browser_dead or self.context_closed:
            raise RuntimeError(CLOSED)

    async def launch(self, **options):
        self.world.launches += 1
        mode = self.world.mode
        await asyncio.sleep(1)
        if mode == "fail" or self.driver_dead:
            raise RuntimeError("no browser")
        self.world.browsers.add(self)
        self.world.max_browsers = max(
            self.world.max_browsers, len(self.world.browsers)
        )
        if mode == "hang":
            await _hang()
        return self

    async def new_context(self, **options):
        await asyncio.sleep(0.05)
        self.check()
        return self.context

    def is_connected(self):
        return self.connected

    def drop_browser(self):
        if self in self.world.browsers and not self.world.cleaning:
            self.world.closed_under_pages += len(self.world.pages)
        self.world.browsers.discard(self)
        self.world.pages = {p for p in self.world.pages if p.driver is not self}
        self.browser_dead = True

    async def close(self):
        if self.driver_dead:
            raise RuntimeError(CLOSED)
        self.drop_browser()
        self.connected = False
        await asyncio.sleep(0.05)

    async def stop(self):
        self.drop_browser()
        await asyncio.sleep(0.05)
        self.world.drivers.discard(self)


class _Context:
    def __init__(self, driver):
        self.driver = driver

    async def new_page(self):
        await asyncio.sleep(0.05)
        self.driver.check()
        if self.driver.new_page_error:
            raise self.driver.new_page_error
        if self.driver.world.frozen:
            await _hang()
        return _Page(self.driver)

    async def cookies(self):
        if self.driver.world.frozen:
            await _hang()
        await asyncio.sleep(0.01)
        self.driver.check()
        return []

    async def close(self):
        if self.driver.world.frozen:
            await _hang()
        if self.driver.driver_dead:
            raise RuntimeError(CLOSED)
        if self.driver in self.driver.world.browsers and not self.driver.world.cleaning:
            self.driver.world.closed_under_pages += len(self.driver.world.pages)
        self.driver.context_closed = True
        await asyncio.sleep(0.05)


class _Page:
    status = 200

    def __init__(self, driver):
        self.driver = driver
        driver.world.pages.add(self)

    async def goto(self, url, timeout):
        await asyncio.sleep(0.5)
        self.driver.check()
        if "refused" in url:
            raise RuntimeError("net::ERR_CONNECTION_REFUSED")
        return self

    async def content(self):
        return "<html><body><main>hello</main></body></html>"

    async def close(self):
        self.driver.world.pages.discard(self)


@pytest.fixture(autouse=True)
def inline_parser(monkeypatch):
    # The virtual clock cannot see a parser thread waiting to wake the loop.
    async def parse_inline(func, /, *args, **kwargs):
        return func(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", parse_inline)


@pytest.fixture
def world(monkeypatch):
    world = _World()
    monkeypatch.setattr(playwright_scraper, "async_playwright", lambda: world)
    return world


def _scrape(scraper, path=""):
    return asyncio.ensure_future(
        scraper.scrape(f"http://site.test/{path}", ScrapingMode.STATIC)
    )


async def _scrape_all(scraper, count=5):
    return await asyncio.gather(
        *[_scrape(scraper) for _ in range(count)], return_exceptions=True
    )


def test_cold_and_running_scrapes_share_one_browser(world):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        cold = await _scrape_all(scraper)
        warm = await _scrape_all(scraper)
        assert all(r.success for r in cold + warm)
        assert world.launches == 1
        await world.cleanup(scraper)
        world.assert_nothing_left()

    _run(main())


def test_caller_arriving_during_a_launch_joins_it(world):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        first = _scrape(scraper)
        await asyncio.sleep(0.6)
        assert (await _scrape(scraper)).success and (await first).success
        assert world.launches == 1

    _run(main())


@pytest.mark.parametrize("mode", ["fail", "hang"])
def test_bad_launch_reaches_every_caller_and_leaves_nothing(world, mode):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        world.mode = mode
        results = await _scrape_all(scraper)
        message = {"fail": "no browser", "hang": "Timed out starting the browser"}
        assert [str(r) for r in results] == [message[mode]] * 5
        assert world.launches == 1
        world.assert_nothing_left()

        world.mode = "ok"
        assert (await _scrape(scraper)).success

    _run(main())


@pytest.mark.parametrize("victim", ["browser", "driver"])
def test_dead_browser_is_relaunched_once_for_all_callers(world, victim):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        await _scrape(scraper)
        world.kill(victim)
        assert all(r.success for r in await _scrape_all(scraper))
        assert world.launches == 2
        assert len(world.drivers) == len(world.browsers) == 1

    _run(main())


def test_scrape_that_fails_on_a_live_browser_is_not_repeated(world):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        running = _scrape(scraper)
        await asyncio.sleep(1.4)
        assert world.pages

        refused = await _scrape(scraper, "refused")
        scraper.browser.new_page_error = RuntimeError("page crashed")
        crashed = await _scrape(scraper)
        world.frozen = True
        unsure = await _scrape(scraper)

        assert refused.error_message == "net::ERR_CONNECTION_REFUSED"
        assert crashed.error_message == unsure.error_message == "page crashed"
        assert (await running).success
        assert world.launches == 1 and not world.closed_under_pages

    _run(main())


@pytest.mark.parametrize("mode", ["ok", "fail", "hang"])
@pytest.mark.parametrize("delay", [None, 0, 0.1, 0.7, 1.22, 1.27, 1.5])
def test_cleanup_during_launch_or_scrape_leaves_nothing(world, mode, delay):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        world.mode = mode
        scrapes = [_scrape(scraper) for _ in range(5)]
        if delay is not None:
            await asyncio.sleep(delay)
        await world.cleanup(scraper)
        await asyncio.gather(*scrapes, return_exceptions=True)
        assert world.launches <= 1
        world.assert_nothing_left()

        with pytest.raises(RuntimeError, match="closed"):
            await _scrape(scraper)
        world.assert_nothing_left()

    _run(main())


def test_frozen_browser_keeps_nobody_waiting_for_ever(world):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        await _scrape(scraper)
        world.frozen = True
        results = await _scrape_all(scraper)
        assert {r.error_message for r in results} == {"Timed out opening a page"}

        world.frozen = False
        assert (await _scrape(scraper)).success
        assert world.launches == 1

        world.frozen = True
        await world.cleanup(scraper)
        world.assert_nothing_left()

    _run(main())


@pytest.mark.parametrize("survivors", [0, 4])
def test_cancelled_callers_do_not_stop_the_shared_launch(world, survivors):
    async def main():
        scraper = PlaywrightScraper(BrowserConfig())
        scrapes = [_scrape(scraper) for _ in range(5)]
        await asyncio.sleep(0.6)
        for scrape in scrapes[: 5 - survivors]:
            scrape.cancel()
        results = await asyncio.gather(*scrapes, return_exceptions=True)
        assert all(r.success for r in results[5 - survivors :])

        assert (await _scrape(scraper)).success
        assert world.launches == 1
        await world.cleanup(scraper)
        world.assert_nothing_left()

    _run(main())


@pytest.mark.parametrize("first_seed", range(0, 400, 100))
def test_random_schedules(monkeypatch, first_seed):
    async def main(world, rng):
        scraper = PlaywrightScraper(BrowserConfig())
        scrapes, cleanup = [], None
        for _ in range(25):
            await asyncio.sleep(rng.choice([0, 0.01, 0.05, 0.3, 1]))
            action = rng.random()
            if action < 0.55:
                scrapes.append(_scrape(scraper))
            elif action < 0.7 and scrapes:
                rng.choice(scrapes).cancel()
            elif action < 0.82:
                world.kill(rng.choice(["browser", "driver"]))
            elif action < 0.86:
                world.frozen = not world.frozen
            elif action < 0.97:
                world.mode = rng.choice(["ok", "ok", "fail", "hang"])
            elif action > 0.98 and not cleanup:
                cleanup = asyncio.ensure_future(world.cleanup(scraper))
        await asyncio.gather(*scrapes, return_exceptions=True)
        if not cleanup:
            world.mode = "ok"
            world.frozen = False
            await asyncio.sleep(200)
            assert (await _scrape(scraper)).success
            cleanup = asyncio.ensure_future(world.cleanup(scraper))
        await cleanup
        world.assert_nothing_left()
        assert world.max_browsers <= 1
        assert not world.closed_under_pages

    for seed in range(first_seed, first_seed + 100):
        world = _World()
        monkeypatch.setattr(playwright_scraper, "async_playwright", lambda: world)
        try:
            _run(main(world, random.Random(seed)))
        except BaseException as error:
            error.add_note(f"seed {seed}")
            raise
