import asyncio
import http.client
import re
import socket
import threading
import time
import urllib.error
import urllib.request
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import urllib.robotparser as robotparser
from collections import OrderedDict
from concurrent.futures import Future
from urllib.parse import urlparse
from functools import lru_cache
from typing import NamedTuple, Optional
from app.config import settings

from utils.logger import setup_logger
from utils.url import ensure_protocol

logger = setup_logger(__name__)

ROBOTS_FETCH_TIMEOUT_SECONDS = 5.0
ROBOTS_FAILURE_TTL_SECONDS = 30.0
ROBOTS_CACHE_MAX_ORIGINS = 256
# Bigger files are used but not kept, so a few huge ones cannot fill the memory.
ROBOTS_CACHE_MAX_BYTES = 512 * 1024


def extract_sitemaps_from_robots(website_url, timeout=10, retries=3):
    robots_url = ensure_protocol(website_url) + "/robots.txt"
    session = requests.Session()
    retry = Retry(
        total=retries,
        backoff_factor=1,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    try:
        response = session.get(robots_url, timeout=timeout)
        if response.status_code == 200:
            sitemaps = re.findall(r"Sitemap:\s*(\S+)", response.text, re.I)
            logger.info("Found %d sitemap(s) in robots.txt", len(sitemaps))
            return sitemaps
        else:
            logger.warning("robots.txt returned status %s", response.status_code)
    except Exception as e:
        logger.warning("Failed to fetch robots.txt from %s: %s", robots_url, str(e))
    return []


class _Deadline:
    """Overall time limit for one fetch, redirects included.

    Socket timeouts restart on every received byte, so a server that trickles its
    answer never hits them. This shuts the connection down instead, which wakes the
    blocked read and lets the fetching thread end.
    """

    def __init__(self, seconds: float):
        self.expired = False
        self._sockets: list[socket.socket] = []
        self._timer = threading.Timer(seconds, self._expire)
        self._timer.daemon = True

    def __enter__(self) -> "_Deadline":
        self._timer.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self._timer.cancel()
        for sock in self._sockets:
            sock.close()

    def watch(self, sock: socket.socket) -> None:
        # A duplicate, because wrapping a socket in TLS detaches the original.
        self._sockets.append(sock.dup())
        if self.expired:
            self._expire()

    def _expire(self) -> None:
        self.expired = True
        for sock in list(self._sockets):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


_current_fetch = threading.local()


def _watched_connect(*args, **kwargs) -> socket.socket:
    sock = socket.create_connection(*args, **kwargs)
    try:
        _current_fetch.deadline.watch(sock)
    except BaseException:
        sock.close()
        raise
    return sock


def _watched(connection_class):
    def build(*args, **kwargs):
        connection = connection_class(*args, **kwargs)
        connection._create_connection = _watched_connect
        return connection

    return build


class _WatchedHTTPHandler(urllib.request.HTTPHandler):
    def do_open(self, http_class, req, **kwargs):
        return super().do_open(_watched(http_class), req, **kwargs)


class _WatchedHTTPSHandler(urllib.request.HTTPSHandler):
    def do_open(self, http_class, req, **kwargs):
        return super().do_open(_watched(http_class), req, **kwargs)


@lru_cache(maxsize=1)
def _robots_opener() -> urllib.request.OpenerDirector:
    # Same opener as urllib.request.urlopen (user agent, redirects, proxies, TLS).
    return urllib.request.build_opener(_WatchedHTTPHandler, _WatchedHTTPSHandler)


class _Robots(NamedTuple):
    parser: Optional[robotparser.RobotFileParser]  # None: unreachable, so allowed
    ttl: float


def _fetch_robots(base: str) -> _Robots:
    """RobotFileParser.read() with a time limit and a cache lifetime. Blocks."""
    full_ttl = float(settings.robots_cache_ttl_seconds)
    failure_ttl = min(ROBOTS_FAILURE_TTL_SECONDS, full_ttl)
    parser = robotparser.RobotFileParser(f"{base}/robots.txt")
    ttl = full_ttl
    with _Deadline(ROBOTS_FETCH_TIMEOUT_SECONDS) as deadline:
        _current_fetch.deadline = deadline
        try:
            with _robots_opener().open(
                parser.url, timeout=ROBOTS_FETCH_TIMEOUT_SECONDS
            ) as response:
                raw = response.read()
        except urllib.error.HTTPError as err:
            err.close()
            raw = None
            if err.code in (401, 403):
                parser.disallow_all = True
            elif 400 <= err.code < 500:
                parser.allow_all = True
            # Otherwise the parser stays unread, which disallows everything.
            if not 400 <= err.code < 500 or err.code in (408, 429):
                ttl = failure_ttl
        except Exception:
            return _Robots(None, failure_ttl)
        # A connection cut by the deadline can look like a complete, shorter answer.
        if deadline.expired:
            return _Robots(None, failure_ttl)
    if raw is not None:
        parser.parse(raw.decode("utf-8", "surrogateescape").splitlines())
        if len(raw) > ROBOTS_CACHE_MAX_BYTES:
            ttl = 0.0
    return _Robots(parser, ttl)


class _Fetch(NamedTuple):
    future: "Future[_Robots]"
    give_up_at: float


_robots_lock = threading.Lock()
_robots_cache: "OrderedDict[str, tuple[float, _Robots]]" = OrderedDict()
_robots_fetches: dict[str, _Fetch] = {}


def _finish_fetch(base: str, future: "Future[_Robots]", robots: _Robots) -> None:
    with _robots_lock:
        if robots.ttl > 0:
            _robots_cache[base] = (time.monotonic() + robots.ttl, robots)
            _robots_cache.move_to_end(base)
            while len(_robots_cache) > ROBOTS_CACHE_MAX_ORIGINS:
                _robots_cache.popitem(last=False)
        del _robots_fetches[base]
    future.set_result(robots)


def _run_fetch(base: str, future: "Future[_Robots]") -> None:
    robots = _Robots(None, 0.0)
    try:
        robots = _fetch_robots(base)
    except Exception as e:
        logger.warning("Failed to read robots.txt from %s: %s", base, str(e))
    finally:
        _finish_fetch(base, future, robots)


async def _get_robots(base: str) -> _Robots:
    """Return the robots.txt of an origin, with at most one fetch at a time.

    The fetch belongs to its own thread and not to a caller, so a cancelled caller or
    a closed event loop does not affect the others. A daemon thread rather than the
    default executor: hanging servers cannot use up threads other code needs, or hold
    up shutdown.
    """
    with _robots_lock:
        cached = _robots_cache.get(base)
        if cached is not None:
            if cached[0] > time.monotonic():
                _robots_cache.move_to_end(base)
                return cached[1]
            del _robots_cache[base]
        fetch = _robots_fetches.get(base)
        is_new = fetch is None
        if fetch is None:
            fetch = _Fetch(Future(), time.monotonic() + ROBOTS_FETCH_TIMEOUT_SECONDS)
            # Marked as running so that cancelling one waiter cannot cancel it.
            fetch.future.set_running_or_notify_cancel()
            _robots_fetches[base] = fetch
    if is_new:
        try:
            threading.Thread(
                target=_run_fetch,
                args=(base, fetch.future),
                name="robots-fetch",
                daemon=True,
            ).start()
        except RuntimeError:  # the process is out of threads
            _finish_fetch(base, fetch.future, _Robots(None, 0.0))
    try:
        # The thread can outlive the limit in a DNS lookup, which cannot be interrupted.
        return await asyncio.wait_for(
            asyncio.wrap_future(fetch.future), fetch.give_up_at - time.monotonic()
        )
    except TimeoutError:
        return _Robots(None, 0.0)


async def is_allowed_by_robots(url: str, user_agent: str = "*") -> bool:
    """Check robots.txt allow rules for a given URL.

    Fallback to allowing if robots cannot be fetched or parsed.
    """
    try:
        parsed = urlparse(url)
        robots = await _get_robots(f"{parsed.scheme}://{parsed.netloc}")
        if robots.parser is None:
            return True
        return robots.parser.can_fetch(user_agent, url)
    except Exception:
        return True
