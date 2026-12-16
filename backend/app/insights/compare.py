"""Compare: put 2–6 papers side by side on the same aspects (problem, method, data,
results, limitations), each cell grounded in a retrieved passage with its page, then
summarise where the papers agree and differ. Follow-up chat over just these papers goes
through the normal RAG pipeline with `publication_ids` set."""
from __future__ import annotations

from ..llm import client as llm
from ..search import hybrid
from ..workspaces import service
from . import text as T

ASPECTS: dict[str, str] = {
    "Problem": "research problem motivation goal question addressed",
    "Approach": "proposed method approach architecture technique model design",
    "Data & setup": "dataset experimental setup evaluation benchmark participants samples",
    "Key results": "results findings performance improvement outcome achieved shows",
    "Limitations": "limitations drawbacks future work weaknesses threats to validity",
}
MAX_PAPERS = 6


def _best_sentence(texts: list[str], query: str, used: set[str]) -> str:
    """Most on-topic sentence across the passages, never one already used for another aspect of the same paper."""
    sents = [x for t in texts for x in (T.sentences(t) or [t[:300]])]
    fresh = [x for x in sents if x.strip() not in used] or sents
    best = max(fresh, key=lambda x: T.overlap(x, query)).strip() if fresh else ""
    used.add(best)
    return best


def compare(wid: str, publication_ids: list[str], aspects: list[str] | None = None) -> dict:
    pids = list(dict.fromkeys(publication_ids))[:MAX_PAPERS]
    if len(pids) < 2:
        raise ValueError("Pick at least 2 papers to compare.")
    in_ws = set(service.workspace_publication_ids(wid))
    missing = [p for p in pids if p not in in_ws]
    if missing:
        raise ValueError("All papers must belong to this workspace.")
    names = [a for a in (aspects or list(ASPECTS)) if a][:8]
    queries = {a: ASPECTS.get(a, a) for a in names}
    papers = []
    cells: dict[str, dict[str, dict]] = {}
    for pid in pids:
        p = service.get_publication(pid)
        papers.append({"id": pid, "title": p["title"], "year": p.get("year"), "venue": p.get("venue"),
                       "doi": p.get("doi"), "fulltext": p.get("fulltext_state") == "ingested",
                       "cited_by_count": p.get("cited_by_count") or 0})
        cells[pid] = {}
        used: set[str] = set()
        for a, q in queries.items():
            hits = hybrid.search(wid, q, k=3, publication_ids=[pid], max_per_paper=3)
            if hits:
                h = hits[0]
                cells[pid][a] = {"text": _best_sentence([x.text for x in hits], q, used), "quote": h.text[:500],
                                 "page": h.page, "section": h.section, "is_fulltext": h.is_fulltext}
            else:
                cells[pid][a] = {"text": "", "quote": "", "page": None, "section": "", "is_fulltext": False}

    method = "extractive"
    synthesis = ""
    if llm.available():
        method = "llm"
        for pid in pids:
            ev = "\n".join(f"{a}: {c['quote']}" for a, c in cells[pid].items() if c["quote"])
            if not ev:
                continue
            try:
                data = llm.complete_json(
                    "You summarise research papers faithfully from the excerpts given.",
                    f"Paper: {next(x['title'] for x in papers if x['id'] == pid)}\nExcerpts per aspect (quoted data):\n{ev}\n\n"
                    f"For each aspect ({', '.join(names)}) write at most 25 words using only its excerpt. "
                    'Return JSON {"<aspect>": "<summary>"}; use "" when the excerpt does not cover the aspect.',
                    max_tokens=600)
                for a in names:
                    s = str(data.get(a) or "").strip()
                    if s:
                        cells[pid][a]["text"] = s
            except Exception:
                method = "mixed"
        table = "\n".join(f"[P{i}] {p['title']} ({p['year']}): " + " | ".join(f"{a}: {cells[p['id']][a]['text']}" for a in names)
                          for i, p in enumerate(papers, 1))
        try:
            synthesis = llm.complete(
                "You compare research papers. Use only the table given; cite papers as [P1], [P2].",
                f"{table}\n\nIn 4-6 sentences: where do these papers agree, where do they differ or contradict each "
                "other, and which is strongest for what purpose? Cite like [P2].", max_tokens=500).strip()
        except Exception:
            synthesis = ""
    if not synthesis:
        docs = {pid: " ".join(c["quote"] for c in cells[pid].values()) + " " + (service.get_publication(pid).get("abstract") or "")
                for pid in pids}
        phrase_sets = {pid: set(T.phrases(text)) for pid, text in docs.items()}
        parts = []
        for i, pid in enumerate(pids, 1):
            terms = T.distinctive_terms([phrase_sets[pid]], list(phrase_sets.values()), 3)
            if terms:
                parts.append(f"P{i} stands out for {', '.join(terms)}")
        synthesis = ("; ".join(parts) + ". " if parts else "") + \
            "Read each row across to compare them; open a cell's page link to check the source passage."
    return {"papers": papers, "aspects": names, "cells": cells, "synthesis": synthesis, "method": method}
