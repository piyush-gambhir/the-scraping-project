"""HTML parsing runs off the event loop, and its output is pinned."""

import asyncio
import threading
from contextlib import asynccontextmanager

import pytest
from bs4 import BeautifulSoup
from bs4.exceptions import ParserRejectedMarkup

import scrapers.html as html_scraper
from scrapers.base_scraper import BrowserConfig, ScrapingMode
from scrapers.playwright_scraper import PlaywrightScraper
from utils.html import remove_empty_tags

PAGE = """<!DOCTYPE html><html lang="en"><head><title> Shop </title>
<meta name="description" content=" Things "><meta name="keywords" content="a, b,,">
<link rel="canonical" href="https://e.com/c">
<script type="application/ld+json">{"@type": "Thing"}</script></head>
<body><nav>Menu</nav><header>Top</header>
<main><div class="sidebar">Side</div><h1>Title</h1><!-- note -->
<div><div><span> </span></div></div>
<p style="color:red" onclick="x()">One &amp; <a href="/l" rel="nofollow">two</a></p>
<img src="/a.jpg" alt="A"></main><footer>End</footer></body></html>"""


class _Page:
    closed = False

    def __init__(self, content):
        self._content = content

    async def goto(self, url, **kwargs):
        return type("Response", (), {"status": 200})()

    async def content(self):
        return self._content

    async def close(self):
        self.closed = True


class _Resource:
    def __init__(self, page=None):
        self.page = page

    async def new_page(self):
        return self.page

    async def close(self):
        pass

    async def stop(self):
        pass

    def is_connected(self):
        return True


def _scraper(content):
    scraper = PlaywrightScraper(BrowserConfig())
    scraper.browser = _Resource()
    scraper.context = _Resource(_Page(content))
    scraper._initialized = True
    return scraper


def _rejecting_parser(*args, **kwargs):
    raise ParserRejectedMarkup("rejected")


def _stub_browser(monkeypatch, content):
    page = _Page(content)

    async def launch_browser(**kwargs):
        return _Resource(), _Resource(), _Resource(), page

    class SharedBrowser:
        @asynccontextmanager
        async def page(self):
            try:
                yield page
            finally:
                await page.close()

    async def navigate_to_url(**kwargs):
        pass

    # A browser per request, or the shared one: only one of the two names exists.
    monkeypatch.setattr(html_scraper, "launch_browser", launch_browser, raising=False)
    monkeypatch.setattr(
        html_scraper, "get_shared_browser", SharedBrowser, raising=False
    )
    monkeypatch.setattr(html_scraper, "navigate_to_url", navigate_to_url)
    return page


@pytest.mark.asyncio
async def test_scrape_output_is_unchanged():
    result = await _scraper(PAGE).scrape("https://e.com/", mode=ScrapingMode.STATIC)

    assert result.success
    # Only tags are dropped by name; an element with class "sidebar" stays.
    assert result.content == "Side\nTitle\nOne &\ntwo"
    assert result.metadata == {
        "title": "Shop",
        "description": "Things",
        "canonical_url": "https://e.com/c",
        "language": "en",
        "author": "",
        "published_date": "",
        "modified_date": "",
        "keywords": ["a", "b"],
        "images": [{"src": "/a.jpg", "alt": "A", "title": ""}],
        "links": [{"href": "/l", "text": "two", "rel": ["nofollow"]}],
        "schema_org": [{"@type": "Thing"}],
    }


@pytest.mark.asyncio
async def test_unparsable_page_keeps_its_fallback(monkeypatch):
    monkeypatch.setattr("bs4.BeautifulSoup", _rejecting_parser)
    result = await _scraper(PAGE).scrape("https://e.com/", mode=ScrapingMode.STATIC)

    assert result.success
    assert result.content == PAGE
    assert result.metadata == {
        "title": "",
        "description": "",
        "canonical_url": "https://e.com/",
        "error": "rejected",
    }


@pytest.mark.asyncio
async def test_scrape_html_output_is_unchanged(monkeypatch):
    _stub_browser(monkeypatch, PAGE)
    result = await html_scraper.scrape_html("https://e.com/", clean=True)
    # The leading "html" is what whitespace normalisation leaves of the doctype.
    assert result["data"]["html"] == (
        "html<html><body><main><div>Side</div><h1>Title</h1>"
        "<p>One &amp;</p></main></body></html>"
    )


@pytest.mark.asyncio
async def test_scrape_html_reports_captcha_and_parse_errors(monkeypatch):
    _stub_browser(monkeypatch, '<div class="g-recaptcha"></div>')
    result = await html_scraper.scrape_html("https://e.com/", clean=True)
    assert result["error"][0]["code"] == "CAPTCHA_DETECTED"

    page = _stub_browser(monkeypatch, PAGE)
    monkeypatch.setattr(html_scraper, "BeautifulSoup", _rejecting_parser)
    result = await html_scraper.scrape_html("https://e.com/", clean=True)
    assert result["error"][0]["code"] == "UNHANDLED_ERROR"
    assert result["error"][0]["message"] == "rejected"
    assert page.closed


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["scrape", "scrape_html"])
async def test_event_loop_runs_while_a_page_is_parsed(monkeypatch, path):
    """The parse waits for an event that only the running loop can set."""
    loop = asyncio.get_running_loop()
    parsing = asyncio.Event()
    loop_ran = threading.Event()
    waited = []

    def blocking(original):
        def wrapper(*args, **kwargs):
            loop.call_soon_threadsafe(parsing.set)
            waited.append(loop_ran.wait(timeout=5))
            return original(*args, **kwargs)

        return wrapper

    if path == "scrape":
        scraper = _scraper(PAGE)
        monkeypatch.setattr(
            scraper, "_extract_metadata", blocking(scraper._extract_metadata)
        )
        coroutine = scraper.scrape("https://e.com/", mode=ScrapingMode.STATIC)
    else:
        _stub_browser(monkeypatch, PAGE)
        monkeypatch.setattr(
            html_scraper,
            "website_captcha_check",
            blocking(html_scraper.website_captcha_check),
        )
        coroutine = html_scraper.scrape_html("https://e.com/", clean=True)

    task = asyncio.create_task(coroutine)
    await parsing.wait()
    loop_ran.set()
    await task

    assert waited == [True]


@pytest.mark.asyncio
async def test_cancelling_during_a_parse_closes_the_page(monkeypatch):
    loop = asyncio.get_running_loop()
    parsing = asyncio.Event()
    release = threading.Event()
    scraper = _scraper(PAGE)

    def blocked_parse(content, url):
        loop.call_soon_threadsafe(parsing.set)
        release.wait(timeout=5)
        return {}, ""

    monkeypatch.setattr(scraper, "_process_content", blocked_parse)
    task = asyncio.create_task(
        scraper.scrape("https://e.com/", mode=ScrapingMode.STATIC)
    )
    await parsing.wait()
    task.cancel()
    try:
        with pytest.raises(asyncio.CancelledError):
            await task
        assert scraper.context.page.closed
    finally:
        release.set()


@pytest.mark.parametrize(
    "html, expected",
    [
        ("<div><p><span> \n</span></p></div>", ""),
        ("<div><!-- c --></div><div>x<!-- c --></div>", "<div>x<!-- c --></div>"),
        ("<div><br/></div><div><hr/><p></p></div>", "<div><br/></div><div><hr/></div>"),
        ("<div><iframe></iframe><b></b></div>", "<div><iframe></iframe></div>"),
        ("<p><img/><img src=''/></p><img src='a'/>", '<img src="a"/>'),
        ("<p><a>text</a></p><a href=''>t</a><a href='x'></a>", '<a href="">t</a>'),
        ("<div><a><p>x</p><a>y</a></a> </div>z", "z"),
        ("<ruby><rt>r</rt></ruby><template>t</template>",) * 2,
    ],
)
def test_remove_empty_tags_output(html, expected):
    assert str(remove_empty_tags(html)) == expected


@pytest.mark.parametrize("depth", [1, 50, 2000])
def test_remove_empty_tags_walks_the_tree_once(monkeypatch, depth):
    soup = BeautifulSoup(
        "<p>keep</p>" + "<div>" * depth + "</div>" * depth, "html.parser"
    )
    passes = []
    find_all = soup.find_all

    def counting_find_all(*args, **kwargs):
        passes.append(args)
        return find_all(*args, **kwargs)

    monkeypatch.setattr(soup, "find_all", counting_find_all)

    assert str(remove_empty_tags(soup)) == "<p>keep</p>"
    assert len(passes) == 1
