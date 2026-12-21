import asyncio
import json
import time
from types import SimpleNamespace

from scrapy.http import Request, TextResponse
from scrapy.spidermiddlewares.httperror import HttpError
from twisted.python.failure import Failure

from noon.middlewares import (
    CurlCffiDownloaderMiddleware,
    LARGE_BODY_SKIP_BYTES,
    compute_retry_backoff,
    is_store_blocked,
)
from noon.spiders.product_detail_spider import ProductDetailSpider


def test_is_store_blocked_skips_json_xml_and_large_bodies():
    json_payload = json.dumps({"title": "Access Denied: Just a moment"}).encode("utf-8")
    assert is_store_blocked(json_payload, status=200, headers={"Content-Type": "application/json; charset=utf-8"}) is False

    xml_payload = b"<url><loc>https://www.noon.com/uae-en/access-denied/</loc></url>"
    assert is_store_blocked(xml_payload, status=200, headers={"Content-Type": "application/xml"}) is False

    large_html = ("<html><body>Access Denied " + ("x" * LARGE_BODY_SKIP_BYTES) + "</body></html>").encode("utf-8")
    assert is_store_blocked(large_html, status=200, headers={"Content-Type": "text/html"}) is False

    small_cf = b"<html><title>Just a moment...</title></html>"
    assert is_store_blocked(small_cf, status=200, headers={"Content-Type": "text/html"}) is True
    assert is_store_blocked(b"{}", status=403, headers={"Content-Type": "application/json"}) is True
    assert is_store_blocked(json_payload, status=200, headers={"Content-Type": "application/json", "cf-mitigated": "challenge"}) is True


def test_compute_retry_backoff_and_clamping():
    assert compute_retry_backoff(0, base_delay=2.0, max_delay=30.0, jitter=0.5) == 2.5
    assert compute_retry_backoff(1, base_delay=2.0, max_delay=30.0, jitter=0.5) == 4.5
    assert compute_retry_backoff(5, base_delay=2.0, max_delay=30.0, jitter=0.5) == 30.0
    assert compute_retry_backoff(0, retry_after="12", base_delay=2.0, max_delay=30.0) == 12.0
    assert compute_retry_backoff(0, retry_after="99", base_delay=2.0, max_delay=30.0) == 30.0


def test_middleware_retries_status_zero_and_empty_200(monkeypatch):
    sleeps = []

    async def fake_sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    class FakeSession:
        def __init__(self, status_code, content):
            self._status_code = status_code
            self._content = content

        async def request(self, **kwargs):
            return SimpleNamespace(
                url=kwargs["url"],
                status_code=self._status_code,
                content=self._content,
                headers={"Content-Type": "application/json"},
            )

        async def close(self):
            pass

    mw = CurlCffiDownloaderMiddleware(retry_backoff_base=2.0, retry_backoff_max=30.0)
    mw.session = FakeSession(status_code=0, content=b"")
    req = Request(url="https://www.noon.com/_svc/catalog/api/v3/u/pdp/")
    assert asyncio.run(mw.process_request(req)).status == 503
    assert mw._force_rotate is True
    assert len(sleeps) == 1 and sleeps[0] >= 2.0

    mw._force_rotate = False
    mw.session = FakeSession(status_code=200, content=b"  ")
    assert asyncio.run(mw.process_request(req)).status == 503
    assert mw._force_rotate is True
    assert len(sleeps) == 2 and sleeps[1] >= 2.0


def test_middleware_enforces_download_delay():
    mw = CurlCffiDownloaderMiddleware(download_delay=0.05, randomize_download_delay=False)

    async def run_three():
        t0 = time.monotonic()
        await mw._wait_download_delay()
        await mw._wait_download_delay()
        await mw._wait_download_delay()
        return time.monotonic() - t0

    assert asyncio.run(run_three()) >= 0.09


def test_middleware_refcounted_rotation_never_closes_inflight_session(monkeypatch):
    events = []
    created_sessions = []

    class SlowFakeSession:
        def __init__(self, idx):
            self.idx = idx
            self.closed = False
            self.in_flight = 0

        async def request(self, **kwargs):
            if self.closed:
                raise RuntimeError("Session is closed, cannot send request.")
            self.in_flight += 1
            events.append(("start", self.idx))
            try:
                await asyncio.sleep(0.05 if self.idx == 1 else 0.01)
                if self.closed:
                    raise RuntimeError("Session is closed, cannot send request.")
                return SimpleNamespace(
                    url=kwargs["url"],
                    status_code=200,
                    content=b'{"ok": true}',
                    headers={"Content-Type": "application/json"},
                )
            finally:
                self.in_flight -= 1
                events.append(("end", self.idx))

        async def close(self):
            assert self.in_flight == 0
            self.closed = True
            events.append(("close", self.idx))

    async def fake_create_session():
        s = SlowFakeSession(len(created_sessions) + 1)
        created_sessions.append(s)
        return s

    mw = CurlCffiDownloaderMiddleware(rotate_every=1, download_delay=0.0)
    monkeypatch.setattr(mw, "_create_session", fake_create_session)

    async def run_concurrent():
        r1, r2, r3 = await asyncio.gather(
            mw.process_request(Request(url="https://www.noon.com/uae-en/1/p/")),
            mw.process_request(Request(url="https://www.noon.com/uae-en/2/p/")),
            mw.process_request(Request(url="https://www.noon.com/uae-en/3/p/")),
        )
        await mw.spider_closed()
        return r1, r2, r3

    r1, r2, r3 = asyncio.run(run_concurrent())
    assert [r1.status, r2.status, r3.status] == [200, 200, 200]
    assert len(created_sessions) == 3
    assert all(s.closed for s in created_sessions)
    assert events.index(("end", 1)) < events.index(("close", 1))
    assert events.index(("start", 2)) < events.index(("end", 1))


def test_noon_spider_errback_logs_http_status(caplog):
    spider = ProductDetailSpider(sku="N12345", save_to_redis="false")
    req = Request(url="https://www.noon.com/uae-en/N12345/p/", meta={"sku": "N12345"})
    resp = TextResponse(url=req.url, status=429, body="Too Many Requests", encoding="utf-8", request=req)
    failure = Failure(HttpError(resp, "Ignoring non-200 response"))
    failure.request = req
    with caplog.at_level("ERROR"):
        spider.handle_request_error(failure)
    assert "status=429" in caplog.text
    assert "N12345" in caplog.text
