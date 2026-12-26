import asyncio
import threading
from types import SimpleNamespace

import httpx
import pytest

import app.api.routes.pdf.to_text as pdf_route
import helpers.youtube.download_youtube_video as video_helper
from app.main import app

PDF_PATH = "/api/v1/pdf/to_text"
VIDEO_PATH = "/api/v1/youtube/video"
PDF_BODY = {"pdf_url": "http://pdf.test/a.pdf"}
VIDEO_BODY = {"url": "https://youtu.be/a"}


class _Block:
    """A blocking call that only the event loop can release."""

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()

    def __call__(self):
        self.started.set()
        # The timeout only ends a failing run: a blocked loop can never release us.
        if not self.release.wait(timeout=5):
            raise RuntimeError("event loop was blocked")


class _Overlap:
    """Records whether two calls were ever running at the same time."""

    def __init__(self):
        self.active = 0
        self.seen = threading.Event()

    def __call__(self):
        self.active += 1
        if self.active > 1:
            self.seen.set()
        self.seen.wait(timeout=0.1)
        self.active -= 1


def _client():
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def _stub_pdf(monkeypatch, *, on_fetch=None, on_parse=None, status_code=200):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        if on_fetch:
            on_fetch()
        return SimpleNamespace(status_code=status_code, content=b"%PDF")

    def reader(_file):
        if on_parse:
            on_parse()
        pages = [SimpleNamespace(extract_text=lambda t=t: t) for t in ("one ", "two")]
        return SimpleNamespace(pages=pages)

    monkeypatch.setattr(pdf_route.requests, "get", get)
    monkeypatch.setattr(pdf_route.pypdf, "PdfReader", reader)
    return calls


def _stub_youtube(monkeypatch, download):
    class Streams(list):
        def filter(self, **_kwargs):
            return self

        def order_by(self, _key):
            return self

        def desc(self):
            return self

        def first(self):
            return self[0]

    stream = SimpleNamespace(resolution="720p", download=download)
    monkeypatch.setattr(video_helper.os, "makedirs", lambda *_a, **_k: None)
    monkeypatch.setattr(
        video_helper,
        "YouTube",
        lambda _url: SimpleNamespace(title="A video", streams=Streams([stream])),
    )


async def _post_while_blocked(path, body, block):
    """Serve another request while `path` is blocked, then let it finish."""
    async with _client() as client:
        request = asyncio.create_task(client.post(path, json=body))
        while not block.started.is_set():
            await asyncio.sleep(0)
        other = await client.get("/api/v1/platform/")
        assert other.status_code == 200
        assert not request.done()
        block.release.set()
        return await request


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["on_fetch", "on_parse"])
async def test_pdf_work_does_not_block_other_requests(monkeypatch, stage):
    block = _Block()
    _stub_pdf(monkeypatch, **{stage: block})

    response = await _post_while_blocked(PDF_PATH, PDF_BODY, block)

    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["data"] == {"text": "one two"}


@pytest.mark.asyncio
async def test_pdf_fetch_has_a_timeout(monkeypatch):
    calls = _stub_pdf(monkeypatch)

    async with _client() as client:
        await client.post(PDF_PATH, json=PDF_BODY)

    assert calls == [(PDF_BODY["pdf_url"], {"timeout": pdf_route.PDF_FETCH_TIMEOUT})]


@pytest.mark.asyncio
async def test_pdfs_are_fetched_together_but_parsed_one_at_a_time(monkeypatch):
    fetches = threading.Barrier(2, timeout=5)
    parses = _Overlap()
    _stub_pdf(monkeypatch, on_fetch=fetches.wait, on_parse=parses)

    async with _client() as client:
        responses = await asyncio.gather(
            *(client.post(PDF_PATH, json=PDF_BODY) for _ in range(2))
        )

    assert [response.status_code for response in responses] == [200, 200]
    assert not parses.seen.is_set()


@pytest.mark.asyncio
async def test_pdf_errors_keep_their_shape(monkeypatch):
    def fail():
        raise pdf_route.requests.exceptions.ReadTimeout("timed out")

    for stub in ({"status_code": 404}, {"on_fetch": fail}, {"on_parse": fail}):
        _stub_pdf(monkeypatch, **stub)
        with pytest.raises(pdf_route.InternalServerError) as error:
            await pdf_route.pdf_to_text(_FakeRequest(PDF_BODY))
        assert error.value.message == "Internal server error"
        assert error.value.error_code == "UNHANDLED_ERROR"


class _FakeRequest:
    def __init__(self, body):
        self.body = body

    async def json(self):
        return self.body


@pytest.mark.asyncio
async def test_video_download_does_not_block_other_requests(monkeypatch):
    block = _Block()

    def download(output_path):
        block()
        return f"{output_path}/a.mp4"

    _stub_youtube(monkeypatch, download)

    response = await _post_while_blocked(VIDEO_PATH, VIDEO_BODY, block)

    assert response.status_code == 200
    assert response.json()["message"] == "Video downloaded successfully"
    assert response.json()["data"] == {
        "title": "A video",
        "file_path": "./tmp/youtube/videos/a.mp4",
        "resolution": "720p",
    }


@pytest.mark.asyncio
async def test_video_downloads_never_overlap(monkeypatch):
    # pytubefix keeps module-level state and same-title videos share a file.
    downloads = _Overlap()

    def download(output_path):
        downloads()
        return f"{output_path}/a.mp4"

    _stub_youtube(monkeypatch, download)

    results = await asyncio.gather(
        *(video_helper.download_youtube_video_pytube(url=str(i)) for i in range(3))
    )

    assert all(result.success for result in results)
    assert not downloads.seen.is_set()


@pytest.mark.asyncio
async def test_video_errors_keep_their_shape(monkeypatch):
    def download(output_path):
        raise OSError("connection dropped")

    _stub_youtube(monkeypatch, download)

    result = await video_helper.download_youtube_video_pytube(url="u")

    assert result.success is False
    assert result.error.message == "An error occurred: connection dropped"
    assert result.error.type == "INTERNAL_SERVER_ERROR"
    assert result.error.code == "UNHANDLED_ERROR"
