"""Phase 2: acquire loop, OA resolution, jobs, evaluator, scheduler."""
from __future__ import annotations

import time

from conftest import FakeResponse, oa_work

from app.agent.evaluator import evaluate
from app.agent.research_agent import ask
from app.jobs.queue import drain, enqueue, get_job
from app.jobs.scheduler import due_refreshes
from app.workspaces import service


def _install_discoverable_paper(web, pdf_bytes, pages):
    work = oa_work("W77", "Perovskite stability under humidity", "Humidity degrades perovskite films", 2022,
                   [("Some Author", "A77", "")], doi="10.1000/w77", pdf_url="https://repo.example.org/w77.pdf")

    def works(url, params, _json):
        if params.get("search"):
            return FakeResponse(200, {"results": [work], "meta": {"next_cursor": None}})
        return FakeResponse(200, {"results": [], "meta": {}})

    web.on("GET", r"api\.openalex\.org/works$", works)
    web.on("GET", r"repo\.example\.org/w77\.pdf", FakeResponse(200, content=pdf_bytes(pages), ctype="application/pdf"))


def test_acquire_loop_answers_from_newly_ingested_paper(web, pdf_bytes):
    ws = service.create_workspace("Empty library", "library")
    _install_discoverable_paper(web, pdf_bytes, [
        ["Introduction", "Perovskite solar cells are promising but unstable in air."],
        ["Results", "Films stored at 80 percent relative humidity lost half their efficiency within 200 hours."],
    ])
    out = ask(ws["id"], "How fast does humidity degrade perovskite efficiency?")
    steps = [s["step"] for s in out["trace"]]
    assert "discover" in steps and "fetch" in steps
    assert out["newly_ingested"], out["trace"]
    used = [c for c in out["citations"] if c["used"]]
    assert used and any(c["page"] == 2 and c["new"] for c in used)
    assert "200 hours" in out["answer"]


def test_acquire_is_capped_to_one_round(web, pdf_bytes):
    ws = service.create_workspace("Empty", "library")
    web.on("GET", r"api\.openalex\.org/works$", FakeResponse(200, {"results": [], "meta": {}}))
    out = ask(ws["id"], "Something nobody has written about")
    assert sum(1 for s in out["trace"] if s["step"] == "discover") == 1
    assert out["faithfulness"]["insufficient"]


def test_paywalled_paper_is_recorded_not_bypassed(web):
    from app.acquisition.fetch import fetch_fulltext

    pid = service.upsert_publication({"doi": "10.1000/closed", "title": "A closed access paper about testing things"})
    web.on("GET", r"api\.openalex\.org/works/", FakeResponse(200, oa_work("W5", "x", "y", 2020, [], doi="10.1000/closed")))
    res = fetch_fulltext(pid)
    assert res["state"] == "no_oa_copy"
    assert service.get_publication(pid)["fulltext_state"] == "no_oa_copy"


def test_html_landing_page_is_rejected(web):
    from app.acquisition.fetch import fetch_fulltext

    pid = service.upsert_publication({"doi": "10.1000/landing", "title": "Paper whose PDF link is a landing page",
                                      "oa_pdf_url": "https://pub.example.org/landing"})
    web.on("GET", r"pub\.example\.org/landing", FakeResponse(200, content=b"<html>bot check</html>", ctype="text/html"))
    assert fetch_fulltext(pid)["state"] == "download_failed"


def test_job_queue_runs_and_reports(fixture_workspace):
    ws, _ = fixture_workspace
    job = enqueue("fetch_oa", ws["id"], limit=5)
    drain()
    done = get_job(job["id"])
    assert done["status"] == "done" and done["progress"] == 1
    assert done["result"]["attempted"] == 2


def test_failed_job_is_marked_failed():
    job = enqueue("harvest", "does-not-exist")
    drain()
    assert get_job(job["id"])["status"] == "failed"


def test_evaluator_flags_unsupported_sentences():
    ev = {"E1": "Coral bleaching follows loss of algal symbiosis at high temperature."}
    good = evaluate("Bleaching follows loss of algal symbiosis at high temperature [E1].", ev)
    assert good.score == 1.0 and good.verdict == "ok"
    bad = evaluate("Bleaching follows symbiosis loss [E1]. Quantum gravity explains reef colour [E1].", ev)
    assert bad.score == 0.5 and bad.unsupported


def test_scheduler_queues_due_refresh():
    ws = service.create_workspace("Weekly topic", "topic", refresh_schedule="weekly", seed={"query": "x"})
    assert due_refreshes(at=time.time()) == []
    assert due_refreshes(at=time.time() + 8 * 86400) == [ws["id"]]
    assert due_refreshes(at=time.time() + 8 * 86400) == []  # already queued
