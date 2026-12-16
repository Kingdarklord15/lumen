"""Polite HTTP: a mailto in the User-Agent, per-host rate limits, retries on 429/5xx.
Tests replace `transport` with a fake to avoid the network."""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

import requests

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
    "arxiv.org": 1.0,
}
_next_turn: dict[str, float] = {}
_lock = threading.Lock()
_local = threading.local()


def _default_transport(method: str, url: str, **kw) -> Response:
    """One session per thread: it keeps connections open, so repeat calls to a site skip the slow handshake."""
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
    return _local.session.request(method, url, timeout=kw.pop("timeout", 30), **kw)


transport: Callable[..., Response] = _default_transport


def _throttle(url: str) -> None:
    """Wait for our turn with this host. The turn is booked while holding the lock, but the waiting
    happens after letting go of it, so one slow host never holds up requests to the others."""
    host = urlparse(url).netloc
    gap = _HOST_INTERVAL.get(host, 0.0)
    if not gap:
        return
    with _lock:
        now = time.monotonic()
        turn = max(now, _next_turn.get(host, 0.0))
        _next_turn[host] = turn + gap
    if turn > now:
        time.sleep(turn - now)


def request(method: str, url: str, *, params: dict | None = None, headers: dict | None = None,
            json: Any = None, retries: int = 3, stream: bool = False, timeout: float = 30) -> Response:
    hdrs = {"User-Agent": settings.user_agent}
    if headers:
        hdrs.update(headers)
    kw: dict[str, Any] = {"params": params, "headers": hdrs, "stream": stream, "timeout": timeout}
    if json is not None:
        kw["json"] = json
    for attempt in range(retries):
        last_try = attempt == retries - 1
        _throttle(url)
        try:
            resp = transport(method, url, **kw)
        except requests.ConnectionError:
            if last_try or method != "GET":       # only reads are safe to repeat
                raise
        else:
            if last_try or resp.status_code not in (429, 500, 502, 503, 504):
                return resp
        time.sleep(2 ** attempt)                  # 1 s, then 2 s, then 4 s
    raise RuntimeError("retries must be at least 1")


def get_json(url: str, *, params: dict | None = None, headers: dict | None = None) -> Any:
    resp = request("GET", url, params=params, headers=headers)
    if resp.status_code == 404:
        return None
    if resp.status_code >= 400:
        raise HttpError(resp.status_code, url)
    return resp.json()
