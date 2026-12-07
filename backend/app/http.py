"""Polite HTTP: a mailto in the User-Agent, per-host rate limits, retries on 429/5xx.
Tests replace `transport` with a fake to avoid the network."""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from .config import settings


class Response(Protocol):
    status_code: int
    headers: Any
    content: bytes

    def json(self) -> Any: ...


class HttpError(RuntimeError):
    def __init__(self, status: int, url: str):
        super().__init__(f"HTTP {status} for {url}")
        self.status = status


# Minimum seconds between requests per host
_HOST_INTERVAL = {
    "api.openalex.org": 0.12,
    "api.crossref.org": 0.1,
    "api.semanticscholar.org": 1.05,
    "api.unpaywall.org": 0.1,
    "export.arxiv.org": 3.0,
}
_last_call: dict[str, float] = {}
_lock = threading.Lock()


def _default_transport(method: str, url: str, **kw) -> Response:
    import requests

    return requests.request(method, url, timeout=kw.pop("timeout", 30), **kw)


transport: Callable[..., Response] = _default_transport


def _throttle(url: str) -> None:
    host = urlparse(url).netloc
    gap = _HOST_INTERVAL.get(host, 0.0)
    if not gap:
        return
    with _lock:
        wait = _last_call.get(host, 0) + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call[host] = time.monotonic()


def request(method: str, url: str, *, params: dict | None = None, headers: dict | None = None,
            json: Any = None, retries: int = 3, stream: bool = False, timeout: float = 30) -> Response:
    hdrs = {"User-Agent": settings.user_agent}
    if headers:
        hdrs.update(headers)
    delay = 1.0
    last: Response | None = None
    for attempt in range(retries):
        _throttle(url)
        kw: dict[str, Any] = {"params": params, "headers": hdrs, "stream": stream, "timeout": timeout}
        if json is not None:
            kw["json"] = json
        resp = transport(method, url, **kw)
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
            last = resp
            time.sleep(delay)
            delay *= 2
            continue
        return resp
    assert last is not None
    return last


def get_json(url: str, *, params: dict | None = None, headers: dict | None = None) -> Any:
    resp = request("GET", url, params=params, headers=headers)
    if resp.status_code == 404:
        return None
    if resp.status_code >= 400:
        raise HttpError(resp.status_code, url)
    return resp.json()
