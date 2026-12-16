"""RAG upgrade (query planning, memory, streaming, scoping, rerank, Ollama) and the insight
modules (Trend Radar, Lit Review + Gap Finder, Paper Explainer, Compare)."""
from __future__ import annotations

import json

import pytest
from conftest import FakeResponse

from app.agent.research_agent import ask, ask_stream
from app.config import settings
from app.ingest.pipeline import after_ingest
from app.insights import compare, explainer, review, trends
from app.llm import client as llm
from app.rag import memory
from app.rag.query import plan
from app.search import hybrid
from app.search.rerank import LexicalReranker
from app.workspaces import service


def _topic_workspace() -> tuple[dict, list[str]]:
    """30 dated papers: 'tool use' and 'multi-agent' rise, 'expert systems' fades, 'agent memory' is new."""
    ws = service.create_workspace("Agents", "topic", domain_prompt="AI agents")
    pids = []
    plan_rows = []
    for y in range(2018, 2021):
        for i in range(3):
            plan_rows.append((y, ["expert systems", "knowledge bases"], f"Rule based expert systems with knowledge bases study {y}-{i}"))
    for y in range(2021, 2024):
        for i in range(3):
            plan_rows.append((y, ["expert systems", "language models"], f"Language models compared with expert systems {y}-{i}"))
    for y in (2024, 2025):
        for i in range(6):
            topics = ["language models", "tool use", "multi-agent"] + (["agent memory"] if i < 4 else [])
            plan_rows.append((y, topics, f"Language model agents with tool use and multi-agent planning {y}-{i}"))
    for n, (y, topics, title) in enumerate(plan_rows):
        abstract = (f"{title}. We study {' and '.join(topics)}. Results show a 12% improvement in task success. "
                    "However, how agents should share memory remains unclear and future work is needed.")
        pid = service.upsert_publication({"title": title, "abstract": abstract, "year": y, "concepts": topics,
                                          "cited_by_count": (n * 7) % 90, "openalex_id": f"W{5000 + n}",
                                          "authors": [{"name": f"Author {n}"}]})
        service.link_publication(ws["id"], pid)
        pids.append(pid)
    after_ingest(pids)
    return ws, pids


# ---------------- RAG ----------------

def test_lexical_reranker_prefers_covering_passage():
    r = LexicalReranker()
    s = r.score("coral bleaching temperature", ["coral reefs are colourful", "temperature drives coral bleaching events", "bananas"])
    assert s[1] > s[0] > s[2]


def test_scoped_search_only_returns_chosen_papers():
    ws, pids = _topic_workspace()
    hits = hybrid.search(ws["id"], "language model agents tool use", k=5, publication_ids=pids[:2])
    assert hits and {h.publication_id for h in hits} <= set(pids[:2])


def test_diversity_caps_passages_per_paper():
    ws, _ = _topic_workspace()
    hits = hybrid.search(ws["id"], "language model agents", k=6, max_per_paper=1)
    assert len({h.publication_id for h in hits}) == len(hits)


def test_heuristic_followup_rewrite_uses_history():
    qp = plan("what about its limitations?", [{"role": "user", "content": "How do tool-using agents plan?"}])
    assert "tool-using agents" in qp.standalone and qp.method == "heuristic"


def test_stream_saves_conversation_and_followup_has_history():
    ws, _ = _topic_workspace()
    events = list(ask_stream(ws["id"], "How much do language model agents improve task success?", allow_acquire=False))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "start" and "citations" in kinds and "delta" in kinds and kinds[-1] == "done"
    result = events[-1]["result"]
    cid = result["conversation_id"]
    assert cid and result["retrieval"]["reranker"] == "lexical"
    follow = ask(ws["id"], "and its limitations?", allow_acquire=False, conversation_id=cid, save=True)
    assert follow["retrieval"]["plan"]["standalone"] != "and its limitations?"
    msgs = memory.messages(cid)
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[1]["payload"]["citations"]


def test_llm_query_plan_and_streamed_answer(monkeypatch):
    ws, pids = _topic_workspace()
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: {
        "standalone": "How do LLM agents use tools?", "queries": ["tool use language model agents", "agent tool calling"],
        "hypothetical": "Agents call external tools to improve task success."})
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter(["Agents use tools ", "and improve success [E1]."]))
    events = list(ask_stream(ws["id"], "how do they use tools", allow_acquire=False))
    deltas = [e["text"] for e in events if e["type"] == "delta"]
    assert deltas == ["Agents use tools ", "and improve success [E1]."]
    res = events[-1]["result"]
    assert res["retrieval"]["plan"]["method"] == "llm" and len(res["retrieval"]["plan"]["variants"]) == 2
    assert res["citations"][0]["used"]


def _use_ollama(web, monkeypatch, installed: list[str]) -> None:
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    monkeypatch.setattr(settings, "llm_model", "llama3.1:8b")
    llm._ollama_probe.update(ok=False, at=float("-inf"), models=[])
    web.on("GET", r"localhost:11434/api/tags", FakeResponse(200, {"models": [{"name": n} for n in installed]}))


def test_ollama_streams_with_room_for_the_evidence(web, monkeypatch):
    _use_ollama(web, monkeypatch, ["llama3.1:8b"])
    sent = {}

    def reply(url, params, body):
        sent.update(body)
        parts = [{"message": {"content": "Hel"}}, {"message": {"content": "lo"}}, {"message": {"content": ""}, "done": True}]
        return FakeResponse(200, content=b"".join(json.dumps(p).encode() + b"\n" for p in parts), ctype="application/x-ndjson")

    web.on("POST", r"localhost:11434/api/chat$", reply)
    assert llm.available() and llm.model_name() == "llama3.1:8b"
    assert "".join(llm.stream("sys", [{"role": "user", "content": "hi"}])) == "Hello"
    assert sent["options"]["num_ctx"] == 8192 and sent["keep_alive"] == "30m"
    assert sent["messages"][0] == {"role": "system", "content": "sys"}


def test_ollama_whole_reply_and_error(web, monkeypatch):
    _use_ollama(web, monkeypatch, ["llama3.1:8b"])
    web.on("POST", r"localhost:11434/api/chat$", FakeResponse(200, {"message": {"content": '{"a": 1}'}}))
    assert llm.complete_json("sys", "hi") == {"a": 1}
    web.on("POST", r"localhost:11434/api/chat$", FakeResponse(200, content=b'{"error": "out of memory"}\n'))
    with pytest.raises(llm.LLMUnavailable, match="out of memory"):
        list(llm.stream("sys", [{"role": "user", "content": "hi"}]))


def test_missing_ollama_model_gives_the_command_to_run(web, monkeypatch):
    _use_ollama(web, monkeypatch, ["mistral:latest"])
    assert not llm.available()
    assert "ollama pull llama3.1:8b" in llm.problem()
    monkeypatch.setattr(settings, "llm_model", "mistral")          # no tag means ":latest"
    assert llm.available()


def test_openai_style_stream(web, monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    sse = b"".join(f"data: {json.dumps({'choices': [{'delta': {'content': t}}]})}\n\n".encode() for t in ["Hel", "lo"]) + b"data: [DONE]\n\n"
    web.on("POST", r"api\.openai\.com/v1/chat/completions", FakeResponse(200, content=sse, ctype="text/event-stream"))
    assert "".join(llm.stream("sys", [{"role": "user", "content": "hi"}])) == "Hello"


def test_anthropic_stream(web, monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "anthropic")
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    events = [{"type": "message_start"}, {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hello"}}, {"type": "message_stop"}]
    sse = b"".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in events)
    web.on("POST", r"api\.anthropic\.com/v1/messages", FakeResponse(200, content=sse, ctype="text/event-stream"))
    assert "".join(llm.stream("sys", [{"role": "user", "content": "hi"}])) == "Hello"


def test_stream_endpoint_emits_sse():
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from app.main import create_app

    ws, _ = _topic_workspace()
    with TestClient(create_app()) as client:
        r = client.post(f"/api/workspaces/{ws['id']}/ask/stream", json={"question": "tool use agents", "allow_acquire": False})
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(line[5:]) for line in r.text.splitlines() if line.startswith("data:")]
        assert events[-1]["type"] == "done"
        cid = events[-1]["result"]["conversation_id"]
        convs = client.get(f"/api/workspaces/{ws['id']}/conversations").json()
        assert convs[0]["id"] == cid and convs[0]["n_messages"] == 2
        assert len(client.get(f"/api/conversations/{cid}").json()["messages"]) == 2
        assert client.delete(f"/api/conversations/{cid}").status_code == 204


# ---------------- Insights ----------------

def test_trend_radar_finds_rising_emerging_and_fading():
    ws, _ = _topic_workspace()
    radar = trends.compute(ws["id"])
    assert radar["enough_data"]
    rising = {r["term"] for r in radar["rising"]} | {r["term"] for r in radar["emerging"]}
    assert "tool use" in rising or "multi-agent" in rising
    assert "agent memory" in {r["term"] for r in radar["emerging"]} | rising
    assert "expert systems" in {r["term"] for r in radar["declining"]}
    assert radar["hot_papers"] and radar["hot_papers"][0]["year"] >= 2023
    assert "rising" in trends.narrate(ws["id"], radar)


def test_trend_radar_needs_data():
    ws = service.create_workspace("Tiny", "topic")
    assert trends.compute(ws["id"])["enough_data"] is False


def test_review_has_themes_gaps_references_and_versions():
    ws, _ = _topic_workspace()
    rv = review.build(ws["id"])
    md = rv["content_md"]
    assert md.startswith("# Literature review: Agents")
    assert "## Research gaps and opportunities" in md and "## References" in md
    assert rv["data"]["sections"] and rv["data"]["gaps"]
    assert any("remains unclear" in g["text"] for g in rv["data"]["gaps"])
    assert rv["data"]["opportunities"]
    rv2 = review.build(ws["id"])
    assert rv2["version"] == 2 and "since version 1" in rv2["diff_from_prev"]


def test_review_job_via_api():
    from fastapi.testclient import TestClient

    from app.jobs.queue import drain
    from app.main import create_app

    ws, _ = _topic_workspace()
    with TestClient(create_app()) as client:
        job = client.post(f"/api/workspaces/{ws['id']}/review").json()
        assert job["kind"] == "review"
        drain()
        assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "done"
        assert client.get(f"/api/workspaces/{ws['id']}/review").json()["latest"]["version"] == 1


def test_explainer_extractive_with_trail(web):
    ws, pids = _topic_workspace()
    service.set_publication_fields(pids[-1], referenced_works_json=json.dumps(["W5000", "W9999"]))
    from conftest import oa_work

    web.on("GET", r"api\.openalex\.org/works$", FakeResponse(200, {"results": [
        oa_work("W9999", "Foundations of planning agents", "Classic planning", 1995, [], cited=4000)], "meta": {}}))
    out = explainer.explain(pids[-1], "beginner", ws["id"])
    assert out["tldr"] and out["summary"] and out["generated_by"] == "extractive"
    assert out["glossary"]
    trail = out["trail"]["items"]
    assert [t["year"] for t in trail] == sorted(t["year"] for t in trail)
    assert any(t["title"] == "Foundations of planning agents" and t["publication_id"] for t in trail)
    assert out["related"]
    assert explainer.explain(pids[-1], "beginner", ws["id"])["cached"]
    with pytest.raises(ValueError):
        explainer.explain(pids[-1], "wizard")


def test_compare_two_papers():
    ws, pids = _topic_workspace()
    out = compare.compare(ws["id"], [pids[0], pids[-1]])
    assert len(out["papers"]) == 2 and out["aspects"][0] == "Problem"
    assert all(out["cells"][p]["Key results"]["text"] for p in (pids[0], pids[-1]))
    assert out["synthesis"]
    with pytest.raises(ValueError):
        compare.compare(ws["id"], [pids[0]])


def test_stale_index_is_repaired():
    """Full text ingested but never indexed (app closed mid-download) gets indexed on the next search."""
    from app.db import get_conn, new_id
    from app.search.index import load, stale_publications

    ws, pids = _topic_workspace()
    pid = pids[0]
    with get_conn() as c:
        c.execute("INSERT INTO chunks (id, publication_id, seq, page, section, text) VALUES (?,?,?,?,?,?)",
                  (new_id(), pid, 0, 3, "results", "Quokka benchmark accuracy rose to 91 percent with persistent agent memory."))
    service.set_publication_fields(pid, fulltext_state="ingested")
    assert stale_publications(ws["id"], load(ws["id"])) == [pid]
    hits = hybrid.search(ws["id"], "quokka benchmark accuracy", k=3)
    assert hits[0].publication_id == pid and hits[0].page == 3
    assert stale_publications(ws["id"], load(ws["id"])) == []


def test_llm_paths_for_insights(monkeypatch):
    """Review, explainer and compare with a (fake) LLM: theme names, written sections,
    opportunities, JSON explanations and per-cell summaries."""
    ws, pids = _topic_workspace()
    calls = []

    def fake_complete(system, user, **kw):
        calls.append(user[:40])
        if "theme name" in user:
            return "Tool-Using Agent Planning"
        if "Write 1–2 paragraphs" in user:
            return "Agents increasingly call tools [1]. Memory sharing remains open [2]."
        if "where do these papers agree" in user:
            return "Both report gains [P1], but P2 focuses on tools [P2]."
        return "A short briefing."

    def fake_json(system, user, **kw):
        if "opportunities" in user:
            return {"opportunities": [{"question": "How should agents share memory?", "why": "Stated open [1].", "type": "stated"}]}
        if "Explain this paper" in user:
            return {"tldr": "Agents use tools.", "summary": "Para one.\n\nPara two.", "analogy": "Like a chef with gadgets.",
                    "key_ideas": ["tools"], "method": "They benchmark agents.", "findings": ["12% better"],
                    "limitations": ["small study"], "glossary": [{"term": "tool use", "definition": "calling APIs"}],
                    "questions": ["Does it scale?"]}
        return {"Problem": "Agents need tools.", "Approach": "Benchmarking.", "Key results": "12% gain."}

    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(llm, "complete_json", fake_json)
    rv = review.build(ws["id"])
    assert any(s["title"] == "Tool-Using Agent Planning" for s in rv["data"]["sections"])
    assert "Agents increasingly call tools [" in rv["content_md"]
    assert rv["data"]["opportunities"][0]["question"] == "How should agents share memory?"

    ex = explainer.explain(pids[-1], "beginner", ws["id"], refresh=True)
    assert ex["generated_by"] == "llm" and ex["method"] == "They benchmark agents." and ex["analogy"]
    assert ex["glossary"][0]["term"] == "tool use"

    cmp_ = compare.compare(ws["id"], [pids[0], pids[-1]])
    assert cmp_["method"] == "llm" and cmp_["cells"][pids[0]]["Problem"]["text"] == "Agents need tools."
    assert "[P1]" in cmp_["synthesis"]
