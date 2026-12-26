import asyncio
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helpers.sitemaps import robots
from helpers.sitemaps.robots import is_allowed_by_robots

RULES = b"User-agent: *\nDisallow: /private\n\nUser-agent: badbot\nDisallow: /\n"


class _Site(ThreadingHTTPServer):
    """A local site. `reply` writes the answer to each robots.txt request."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.reply = _rules
        self.requests = []
        self.reached = threading.Event()
        self.release = threading.Event()
        self.url = f"http://127.0.0.1:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append((self.path, self.headers["User-Agent"]))
        self.server.reached.set()
        try:
            self.server.reply(self)
        except OSError:
            pass

    def log_message(self, *args):
        pass


def _answer(status, body=b"", length=None, **headers):
    def reply(handler):
        handler.send_response(status)
        handler.send_header("Content-Length", str(length or len(body)))
        for name, value in headers.items():
            handler.send_header(name, value)
        handler.end_headers()
        handler.wfile.write(body)

    return reply


_rules = _answer(200, RULES)


def _held(handler):
    handler.server.release.wait(10)
    _rules(handler)


@pytest.fixture
def site():
    robots._robots_cache.clear()
    server = _Site()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.release.set()
    server.shutdown()
    server.server_close()
    robots._robots_cache.clear()


def _check(url, *args):
    return asyncio.run(is_allowed_by_robots(url, *args))


async def _until(condition):
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.005)


def test_pages_of_one_origin_share_one_fetch(site):
    # asyncio.run() per page: the cache also has to work across event loops.
    assert all(_check(f"{site.url}/page/{i}") for i in range(20))
    assert not _check(f"{site.url}/private/a")
    assert not _check(f"{site.url}/page/1", "badbot")
    assert [path for path, _ in site.requests] == ["/robots.txt"]
    assert site.requests[0][1].startswith("Python-urllib/")


@pytest.mark.asyncio
async def test_concurrent_callers_share_one_fetch_and_the_loop_keeps_running(site):
    site.reply = _held
    tasks = [
        asyncio.create_task(is_allowed_by_robots(f"{site.url}{path}"))
        for path in ("/a", "/b", "/private/c")
    ]
    # The server answers only once this loop has run, so a blocking fetch fails here.
    await _until(site.reached.is_set)
    assert not any(task.done() for task in tasks)
    site.release.set()
    assert await asyncio.gather(*tasks) == [True, True, False]
    assert len(site.requests) == 1


@pytest.mark.asyncio
async def test_cancelled_caller_does_not_affect_the_others(site):
    site.reply = _held
    first = asyncio.create_task(is_allowed_by_robots(f"{site.url}/private/a"))
    await _until(site.reached.is_set)
    second = asyncio.create_task(is_allowed_by_robots(f"{site.url}/private/b"))
    await asyncio.sleep(0)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    site.release.set()
    assert await second is False
    assert len(site.requests) == 1


def test_refetches_after_the_configured_ttl(site, monkeypatch):
    monkeypatch.setattr(robots.settings, "robots_cache_ttl_seconds", 100)
    assert _check(f"{site.url}/new")
    site.reply = _answer(200, b"User-agent: *\nDisallow: /new\n")
    now = time.monotonic()
    monkeypatch.setattr(robots.time, "monotonic", lambda: now + 90)
    assert _check(f"{site.url}/new")
    monkeypatch.setattr(robots.time, "monotonic", lambda: now + 101)
    assert not _check(f"{site.url}/new")
    assert len(site.requests) == 2


@pytest.mark.parametrize(
    ("reply", "public", "private", "brief"),
    [
        (_rules, True, False, False),
        (_answer(401), False, False, False),
        (_answer(403), False, False, False),
        (_answer(404), True, True, False),
        (_answer(429), True, True, True),
        (_answer(500), False, False, True),
        (_answer(503), False, False, True),
        (_answer(200, RULES, length=1000), True, True, True),
    ],
    ids=["200", "401", "403", "404", "429", "500", "503", "dropped mid-body"],
)
def test_verdicts_and_how_long_they_are_kept(site, reply, public, private, brief):
    site.reply = reply
    assert _check(f"{site.url}/a") is public
    assert _check(f"{site.url}/private/a") is private
    assert len(site.requests) == 1
    expires, _ = robots._robots_cache[site.url]
    assert (expires - time.monotonic() <= robots.ROBOTS_FAILURE_TTL_SECONDS) is brief


def test_unreachable_site_is_allowed_and_retried_soon(site, monkeypatch):
    site.reply = lambda handler: None
    assert _check(f"{site.url}/private/a")
    site.reply = _rules
    assert _check(f"{site.url}/private/a")
    later = time.monotonic() + robots.ROBOTS_FAILURE_TTL_SECONDS + 1
    monkeypatch.setattr(robots.time, "monotonic", lambda: later)
    assert not _check(f"{site.url}/private/a")
    assert len(site.requests) == 2


def test_follows_redirects(site):
    def reply(handler):
        if handler.path == "/robots.txt":
            _answer(302, Location="/moved.txt")(handler)
        else:
            _rules(handler)

    site.reply = reply
    assert not _check(f"{site.url}/private/a")
    assert [path for path, _ in site.requests] == ["/robots.txt", "/moved.txt"]


def _trickle(prefix):
    def reply(handler):
        handler.wfile.write(prefix)
        for _ in range(200):
            handler.wfile.write(b"x")
            time.sleep(0.05)

    return reply


@pytest.mark.parametrize(
    "reply",
    [
        lambda handler: handler.server.release.wait(10),
        _trickle(b"HTTP/1.1 200 OK\r\nX-Slow: "),
        _trickle(b"HTTP/1.1 200 OK\r\nContent-Length: 9999\r\n\r\n" + RULES),
        # Cut off without a length, this looks like a complete file.
        _trickle(b"HTTP/1.1 200 OK\r\n\r\n" + RULES),
    ],
    ids=["silent", "slow headers", "slow body", "slow body without length"],
)
def test_time_limit_covers_servers_that_never_finish(site, monkeypatch, reply):
    monkeypatch.setattr(robots, "ROBOTS_FETCH_TIMEOUT_SECONDS", 0.3)
    site.reply = reply

    async def check():
        async with asyncio.timeout(5):
            assert await is_allowed_by_robots(f"{site.url}/private/a")
            # The fetching thread ends too, and the failure is kept only briefly.
            await _until(lambda: site.url not in robots._robots_fetches)

    asyncio.run(check())
    expires, _ = robots._robots_cache[site.url]
    assert expires - time.monotonic() <= robots.ROBOTS_FAILURE_TTL_SECONDS


@pytest.mark.asyncio
async def test_stuck_lookup_does_not_hold_callers_or_pile_up_threads(monkeypatch):
    calls, release = [], threading.Event()

    def stuck(base):
        calls.append(base)
        release.wait(10)
        return robots._Robots(None, 0.0)

    monkeypatch.setattr(robots, "ROBOTS_FETCH_TIMEOUT_SECONDS", 0.1)
    monkeypatch.setattr(robots, "_fetch_robots", stuck)
    async with asyncio.timeout(5):
        for i in range(5):
            assert await is_allowed_by_robots(f"http://stuck.invalid/{i}")
        assert len(calls) == 1
        release.set()
        await _until(lambda: not robots._robots_fetches)


@pytest.mark.asyncio
async def test_failing_to_start_a_thread_allows_and_recovers(site, monkeypatch):
    def fail(self):
        raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(robots.threading.Thread, "start", fail)
        assert await is_allowed_by_robots(f"{site.url}/private/a")
    assert not await is_allowed_by_robots(f"{site.url}/private/a")


def test_cache_is_bounded(site, monkeypatch):
    monkeypatch.setattr(robots, "ROBOTS_CACHE_MAX_ORIGINS", 2)
    port = site.server_port
    for host in ("127.0.0.1", "localhost", "127.0.0.1", "LOCALHOST"):
        _check(f"http://{host}:{port}/a")
    assert list(robots._robots_cache) == [
        f"http://127.0.0.1:{port}",
        f"http://LOCALHOST:{port}",
    ]
    monkeypatch.setattr(robots, "ROBOTS_CACHE_MAX_BYTES", 10)
    robots._robots_cache.clear()
    assert not _check(f"{site.url}/private/a")
    assert not robots._robots_cache
