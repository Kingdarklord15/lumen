"""Things that once went wrong, or that must stay fast. Each test describes one promise."""
from __future__ import annotations

import sqlite3
import threading
import time

import numpy as np
import pytest
import requests
from conftest import FakeResponse, oa_work

from app import http
from app.acquisition.fetch import fetch_many
from app.agent.research_agent import ask, ask_stream
from app.config import settings
from app.db import get_conn, init_db
from app.figures import figure_index
from app.ingest.pipeline import after_ingest, ingest_text
from app.llm import client as llm
from app.rag import memory
from app.search import hybrid, index
from app.search.embedder import get_embedder
from app.workspaces import service

real_sleep = time.sleep          # conftest turns time.sleep off for the app


def _library(*titles: str) -> tuple[str, list[str]]:
    """A workspace holding one paper per title, already indexed."""
    wid = service.create_workspace("Library", "library")["id"]
    pids = [service.upsert_publication({"title": t, "abstract": f"{t}. A short abstract."}) for t in titles]
    for pid in pids:
        service.link_publication(wid, pid)
    after_ingest(pids)
    return wid, pids


def _found(wid: str, query: str, **kw) -> list[str]:
    return [h.publication_id for h in hybrid.search(wid, query, **kw)]


# ---------- the search index keeps up with the library ----------

def test_rebuild_only_embeds_new_or_changed_texts(monkeypatch):
    wid, pids = _library("Quokka habitat mapping", "Solar cell degradation")
    embedded: list[str] = []
    embedder = get_embedder()
    original = embedder.embed
    monkeypatch.setattr(embedder, "embed", lambda texts: embedded.extend(texts) or original(texts))
    index.rebuild(wid)
    assert embedded == []
    service.set_publication_fields(pids[0], abstract="A new abstract about wombats.")
    index.rebuild(wid)
    assert len(embedded) == 1 and "wombats" in embedded[0]
    assert _found(wid, "wombats")[0] == pids[0]


def test_finding_papers_embeds_each_one_only_once(web, monkeypatch):
    from app.jobs.queue import drain, enqueue

    works = [oa_work(f"W{i}", f"Quokka habitat study number {i}", "Quokka habitat on islands", 2020, []) for i in range(5)]
    web.on("GET", r"api\.openalex\.org/works$", FakeResponse(200, {"results": works, "meta": {}}))
    wid = service.create_workspace("Quokkas", "topic", seed={"query": "quokka habitat"})["id"]
    embedded: list[str] = []
    embedder = get_embedder()
    original = embedder.embed
    monkeypatch.setattr(embedder, "embed", lambda texts: embedded.extend(texts) or original(texts))
    enqueue("harvest", wid)
    drain()
    assert len(embedded) == 5 and len(_found(wid, "quokka habitat")) == 5
    enqueue("harvest", wid)                     # "Re-discover papers" finds the same ones again
    drain()
    assert len(embedded) == 5


def test_removed_paper_disappears_from_search():
    wid, (quokka, _) = _library("Quokka habitat mapping", "Solar cell degradation")
    assert quokka in _found(wid, "quokka habitat")
    service.unlink_publication(wid, quokka)
    assert quokka not in _found(wid, "quokka habitat")


def test_paper_read_in_one_workspace_is_searchable_in_another():
    _, (quokka,) = _library("Quokka habitat mapping")
    ingest_text(quokka, "The spring survey counted twelve thousand animals on the island after fox control began.")
    other, _ = _library("Solar cell degradation")
    service.link_publication(other, quokka)
    assert _found(other, "spring survey counted animals")[0] == quokka


def test_search_does_not_wait_for_a_running_update():
    wid, (quokka,) = _library("Quokka habitat mapping")
    extra = service.upsert_publication({"title": "Wombat burrow temperatures"})
    service.link_publication(wid, extra)
    with index.FileLock(str(settings.workspace_dir(wid) / ".index.lock")):      # pretend an update is running
        assert _found(wid, "quokka habitat") == [quokka]
    assert extra in _found(wid, "wombat burrow")


def test_index_from_an_older_version_is_reused(monkeypatch):
    wid, pids = _library("Quokka habitat mapping", "Solar cell degradation")
    idx = index.load(wid)
    vpath, _ = index._paths(wid)
    np.savez_compressed(vpath, ids=np.array(idx.ids, dtype=object), vectors=idx.vectors, embedder=np.array(idx.embedder))
    index._cache.clear()
    monkeypatch.setattr(get_embedder(), "embed", lambda texts: pytest.fail("should reuse the saved vectors"))
    assert _found(wid, "quokka habitat")[0] == pids[0]


def test_search_within_chosen_papers_uses_keywords_too():
    titles = [f"Graphene membrane study number {i}" for i in range(200)]
    wid, pids = _library(*titles, "Catalysts and solvents with one mention of graphene")
    hit = hybrid.search(wid, "graphene membrane", publication_ids=[pids[-1]])[0]
    assert hit.publication_id == pids[-1]
    assert hit.rrf > 1.5 / 61                    # ranked first by both searches, not only by meaning


def test_deleting_a_workspace_removes_its_files():
    wid, _ = _library("Quokka habitat mapping")
    folder = settings.data_dir / "workspaces" / wid
    assert folder.exists()
    service.delete_workspace(wid)
    assert not folder.exists()


def test_figure_search_within_a_workspace_looks_past_other_figures():
    from PIL import Image

    _, (busy,) = _library("Paper with many figures")
    wid, (mine,) = _library("Paper with one figure")
    path = settings.figures_dir / "f.png"
    Image.new("RGB", (40, 40), "white").save(path)
    figures = [(f"busy{i}", busy, 1, "Figure 1", "Growth curve of the cells", str(path)) for i in range(120)]
    figures.append(("mine", mine, 1, "Figure 1", "Growth curve", str(path)))
    with get_conn() as c:
        c.executemany("INSERT INTO figures (id,publication_id,page,label,caption,image_path) VALUES (?,?,?,?,?,?)", figures)
    figure_index.add_publications([busy, mine])
    assert [f["id"] for f in figure_index.search_text("growth curve of the cells", workspace_id=wid)] == ["mine"]


# ---------- finding and downloading papers ----------

def test_same_title_is_stored_once():
    first = service.upsert_publication({"title": "A Study of Quokka Habitats!", "year": 2020})
    assert service.upsert_publication({"title": "a study of quokka habitats", "year": 2020}) == first
    assert service.upsert_publication({"title": "A Study of Quokka Habitats!", "year": 2021}) != first


def test_older_database_gets_title_keys():
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    pid = service.upsert_publication({"title": "A Study of Quokka Habitats"})
    with sqlite3.connect(settings.db_path) as c:
        c.execute("UPDATE publications SET title_key=NULL")
    init_db()
    assert service.upsert_publication({"title": "A study of quokka habitats"}) == pid


def test_papers_are_fetched_at_the_same_time_and_failures_are_contained(web, pdf_bytes):
    at_once, most = 0, 0
    lock = threading.Lock()

    def serve(url, params, _json):
        nonlocal at_once, most
        with lock:
            at_once += 1
            most = max(most, at_once)
        real_sleep(0.05)
        with lock:
            at_once -= 1
        if url.endswith("/3"):
            raise OSError("server hung up")
        return FakeResponse(200, content=pdf_bytes([["Results", "The measured value rose to forty two units in the final test."]]),
                            ctype="application/pdf")

    web.on("GET", r"papers\.example\.org", serve)
    pids = [service.upsert_publication({"title": f"Paper {i}", "oa_pdf_url": f"https://papers.example.org/{i}"}) for i in range(6)]
    states = {pid: res["state"] for pid, res in fetch_many(pids)}
    assert states.pop(pids[3]) == "download_failed"
    assert set(states.values()) == {"ingested"} and most > 1


def test_a_slow_site_does_not_hold_up_others(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(http, "_HOST_INTERVAL", {"slow.example": 5.0, "fast.example": 0.1})
    monkeypatch.setattr(http, "_next_turn", {})

    def sleep(seconds: float) -> None:
        assert not http._lock.locked(), "waited while blocking everyone else"
        waits.append(seconds)

    monkeypatch.setattr("time.sleep", sleep)
    for url in ("https://slow.example/1", "https://slow.example/2", "https://fast.example/1"):
        http._throttle(url)
    assert len(waits) == 1 and waits[0] == pytest.approx(5, abs=0.5)


def test_dropped_connection_is_retried_for_reads_only(monkeypatch):
    calls: list[str] = []

    def flaky(method, url, **kw):
        calls.append(method)
        if len(calls) < 2:
            raise requests.ConnectionError("reset")
        return FakeResponse(200, {"ok": True})

    monkeypatch.setattr(http, "transport", flaky)
    assert http.get_json("https://example.org") == {"ok": True}
    calls.clear()
    with pytest.raises(requests.ConnectionError):
        http.request("POST", "https://example.org", json={})
    assert calls == ["POST"]


# ---------- chat ----------

def test_stopping_an_answer_keeps_the_question():
    wid, _ = _library("Quokka habitat mapping")
    events = ask_stream(wid, "Where do quokkas live?", allow_acquire=False)
    chat_id = next(events)["conversation_id"]
    next(events)
    events.close()
    assert [m["content"] for m in memory.messages(chat_id)] == ["Where do quokkas live?"]


def test_interrupted_model_does_not_glue_two_answers_together(monkeypatch):
    wid, _ = _library("Quokka habitat mapping")

    def drops(*a, **k):
        yield "Quokkas live on islands [E1]."
        raise requests.ConnectionError("connection lost")

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: {})
    monkeypatch.setattr(llm, "stream", drops)
    answer = ask(wid, "Where do quokkas live?", allow_acquire=False)["answer"]
    assert answer.startswith("Quokkas live on islands [E1].") and "stopped before finishing" in answer
    assert "Most relevant passages" not in answer
