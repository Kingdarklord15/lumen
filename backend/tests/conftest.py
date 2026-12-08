"""Shared fixtures: an isolated data dir, a fake web (no network), and two workspace
fixtures from different fields to prove Lumen is general."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Callable
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import http  # noqa: E402
from app.config import reset_settings  # noqa: E402
from app.figures.clip_embedder import FingerprintEmbedder, set_image_embedder  # noqa: E402
from app.search.embedder import HashingEmbedder, set_embedder  # noqa: E402
from app.search.rerank import LexicalReranker, set_reranker  # noqa: E402
from pdfgen import make_pdf  # noqa: E402


class FakeResponse:
    def __init__(self, status: int = 200, body: object = None, content: bytes | None = None, ctype: str = "application/json"):
        self.status_code = status
        self._body = body
        self.content = content if content is not None else json.dumps(body).encode()
        self.headers = {"content-type": ctype, "content-length": str(len(self.content))}
        self.text = self.content.decode("latin-1")

    def json(self):
        return self._body if self._body is not None else json.loads(self.content)

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]


class FakeWeb:
    """Route table: (method, regex on URL) → fn(url, params, json) -> FakeResponse."""

    def __init__(self):
        self.routes: list[tuple[str, re.Pattern, Callable]] = []
        self.calls: list[tuple[str, str, dict | None]] = []

    def on(self, method: str, pattern: str, fn: Callable | FakeResponse):
        f = fn if callable(fn) else (lambda *a, _r=fn: _r)
        self.routes.insert(0, (method, re.compile(pattern), f))

    def __call__(self, method, url, params=None, headers=None, json=None, stream=False, timeout=None):
        self.calls.append((method, url, params))
        for m, pat, fn in self.routes:
            if m == method and pat.search(unquote(url)):
                return fn(url, params or {}, json)
        return FakeResponse(404, {"error": "not found"})


@pytest.fixture(autouse=True)
def lumen_env(tmp_path, monkeypatch):
    reset_settings(data_dir=tmp_path / "data", llm_provider="none", contact_email="test@example.org",
                   embedder="hashing", image_embedder="fingerprint", start_worker=False,
                   reranker="lexical")
    set_embedder(HashingEmbedder())
    set_reranker(LexicalReranker())
    set_image_embedder(FingerprintEmbedder())
    web = FakeWeb()
    monkeypatch.setattr(http, "transport", web)
    monkeypatch.setattr(http, "_HOST_INTERVAL", {})
    monkeypatch.setattr("time.sleep", lambda s: None)
    yield web


@pytest.fixture
def web(lumen_env) -> FakeWeb:
    return lumen_env


# ---------- OpenAlex-shaped fixtures ----------

def oa_work(wid: str, title: str, abstract: str, year: int, authors: list[tuple[str, str, str]], doi: str | None = None,
            pdf_url: str | None = None, concepts: list[str] | None = None, cited: int = 5) -> dict:
    words = abstract.split()
    inv: dict[str, list[int]] = {}
    for i, w in enumerate(words):
        inv.setdefault(w, []).append(i)
    return {
        "id": f"https://openalex.org/{wid}", "doi": f"https://doi.org/{doi}" if doi else None,
        "display_name": title, "publication_year": year, "abstract_inverted_index": inv,
        "authorships": [{"author": {"id": f"https://openalex.org/{aid}", "display_name": name},
                         "institutions": [{"id": "https://openalex.org/I1", "display_name": inst}] if inst else []}
                        for name, aid, inst in authors],
        "topics": [{"display_name": c} for c in (concepts or [])],
        "cited_by_count": cited, "referenced_works": [],
        "open_access": {"is_oa": bool(pdf_url), "oa_status": "gold" if pdf_url else "closed", "oa_url": pdf_url},
        "best_oa_location": {"pdf_url": pdf_url} if pdf_url else None,
        "primary_location": {"source": {"display_name": "Journal of Tests"}},
    }


FIXTURES = {
    "materials": {
        "name": "Ada Moreau", "author_id": "A100", "inst": "Northfield Institute of Technology",
        "collab": "Piet Lindqvist", "topics": ["electron microscopy", "grain boundaries"],
        "rules": {"name_variants": ["Ada Moreau", "A. Moreau"], "author_ids": ["A100"],
                  "affiliations": ["Northfield Institute"], "collaborators": ["Piet Lindqvist"],
                  "domain_topics": ["electron microscopy", "grain boundaries", "ceramics"],
                  "negative_terms": ["cardiology"], "active_years": [2005, 2024]},
        "works": [
            ("W1", "Twin boundaries in alumina observed by electron microscopy",
             "High resolution electron microscopy reveals twin boundaries in alumina ceramics with atomic steps", 2015),
            ("W2", "Grain boundaries and dislocations in spinel ceramics",
             "We study grain boundaries in spinel using diffraction contrast imaging and electron microscopy", 2018),
        ],
        "namesake": ("W9", "Cardiac outcomes after stent placement",
                     "A cardiology cohort study of stent placement outcomes in older adults", 2019),
    },
    "biology": {
        "name": "Kenji Okafor", "author_id": "A200", "inst": "Riverside Marine Biology Station",
        "collab": "Lena Duarte", "topics": ["coral reefs", "symbiosis"],
        "rules": {"name_variants": ["Kenji Okafor", "K. Okafor"], "author_ids": ["A200"],
                  "affiliations": ["Riverside Marine"], "collaborators": ["Lena Duarte"],
                  "domain_topics": ["coral reefs", "symbiosis", "bleaching"],
                  "negative_terms": ["semiconductor"], "active_years": [2010, 2025]},
        "works": [
            ("W3", "Thermal stress and coral bleaching in shallow reefs",
             "Rising sea temperature triggers coral bleaching through loss of algal symbiosis in shallow reefs", 2016),
            ("W4", "Symbiosis recovery after bleaching events",
             "Symbiosis between corals and algae recovers within months after moderate bleaching events", 2021),
        ],
        "namesake": ("W8", "Doping profiles in silicon semiconductor wafers",
                     "Semiconductor doping profiles measured by secondary ion mass spectrometry", 2020),
    },
}


def install_openalex_researcher(web: FakeWeb, fx: dict) -> None:
    good = [oa_work(w, t, a, y, [(fx["name"], fx["author_id"], fx["inst"]), (fx["collab"], "A9" + w, "")],
                    doi=f"10.1000/{w.lower()}", concepts=fx["topics"]) for w, t, a, y in fx["works"]]
    w, t, a, y = fx["namesake"]
    bad = oa_work(w, t, a, y, [(fx["name"].split()[0][0] + ". " + fx["name"].split()[1], "A999", "Other University")],
                  doi=f"10.1000/{w.lower()}")

    def works(url, params, _json):
        flt = params.get("filter", "")
        if "author.id" in flt:
            return FakeResponse(200, {"results": good, "meta": {"next_cursor": None}})
        if "raw_author_name" in flt:
            return FakeResponse(200, {"results": good + [bad], "meta": {"next_cursor": None}})
        return FakeResponse(200, {"results": [], "meta": {}})

    web.on("GET", r"api\.openalex\.org/works$", works)
    web.on("GET", r"api\.crossref\.org/works$", FakeResponse(200, {"message": {"items": []}}))


@pytest.fixture(params=["materials", "biology"])
def fixture_workspace(request, web):
    """A researcher workspace in each of two unrelated fields, harvested and indexed."""
    from app.jobs.queue import drain, enqueue
    from app.workspaces import service

    fx = FIXTURES[request.param]
    install_openalex_researcher(web, fx)
    ws = service.create_workspace(fx["name"], "researcher", rules=fx["rules"], domain_prompt=", ".join(fx["topics"]))
    enqueue("harvest", ws["id"])
    drain()
    return ws, fx


@pytest.fixture
def pdf_bytes() -> Callable[..., bytes]:
    return make_pdf
