"""Trend Radar: which subtopics of a workspace are rising, fading or brand new.

Signals come from the workspace's own papers:
- terms = OpenAlex topics + key phrases mined from titles and abstracts
- share of papers mentioning a term in the recent window vs the window before it
  (shares, not raw counts, so a field that is simply growing doesn't make everything "rise")
- citation velocity (citations per year since publication) for hot papers

Growth uses additive smoothing so a term going from 0 → 1 paper doesn't look infinite."""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from ..llm import client as llm
from ..workspaces import service
from . import text as T

RECENT_YEARS = 2       # recent window: the last 2 publication years in the workspace
PRIOR_YEARS = 3        # compared against the 3 years before that


def _items(wid: str) -> list[dict]:
    return [p for p in service.workspace_publications(wid, limit=5000)["items"] if p.get("year")]


def _term_docs(items: list[dict]) -> tuple[list[set[str]], dict[str, str]]:
    """Per paper, the set of terms it mentions; and each term's source (topic | phrase)."""
    texts = [f"{p['title']}. {p.get('abstract') or ''}" for p in items]
    min_df = 2 if len(items) < 60 else 3
    mined = T.doc_phrases(texts, min_df=min_df)
    source: dict[str, str] = {}
    docs: list[set[str]] = []
    for p, ph in zip(items, mined):
        topics = {c.lower() for c in (p.get("concepts") or [])[:6]}
        for t in topics:
            source[t] = "topic"
        for t in ph:
            source.setdefault(t, "phrase")
        docs.append(topics | ph)
    return docs, source


def compute(wid: str, top: int = 12) -> dict:
    items = _items(wid)
    if len(items) < 8:
        return {"enough_data": False, "papers": len(items),
                "message": "Trend Radar needs at least 8 dated papers. Build or grow the workspace first."}
    years = sorted({p["year"] for p in items})
    last = years[-1]
    recent = (last - RECENT_YEARS + 1, last)
    prior = (recent[0] - PRIOR_YEARS, recent[0] - 1)
    in_r = [i for i, p in enumerate(items) if recent[0] <= p["year"] <= recent[1]]
    in_p = [i for i, p in enumerate(items) if prior[0] <= p["year"] <= prior[1]]
    if len(in_r) < 3 or len(in_p) < 3:
        # sparse workspace: split its own history in half instead
        mid = years[len(years) // 2]
        recent, prior = (mid, last), (years[0], mid - 1)
        in_r = [i for i, p in enumerate(items) if p["year"] >= mid]
        in_p = [i for i, p in enumerate(items) if p["year"] < mid]

    docs, source = _term_docs(items)
    n_r, n_p = max(1, len(in_r)), max(1, len(in_p))
    cnt_r: Counter = Counter(t for i in in_r for t in docs[i])
    cnt_p: Counter = Counter(t for i in in_p for t in docs[i])
    by_year: dict[str, Counter] = defaultdict(Counter)
    papers_of: dict[str, list[int]] = defaultdict(list)
    for i, (p, d) in enumerate(zip(items, docs)):
        for t in d:
            by_year[t][p["year"]] += 1
            papers_of[t].append(i)

    span = list(range(max(years[0], last - 9), last + 1))
    volume = Counter(p["year"] for p in items)
    alpha = 0.5
    rows = []
    for t in sorted(set(cnt_r) | set(cnt_p)):
        r, q = cnt_r[t], cnt_p[t]
        if r + q < 3:
            continue
        share_r, share_p = (r + alpha) / (n_r + alpha), (q + alpha) / (n_p + alpha)
        growth = share_r / share_p
        # multi-word phrases and curated topics are more informative than single words
        weight = 1.0 if source.get(t) == "topic" or " " in t else 0.75
        momentum = math.log2(growth) * math.sqrt(r + q) * weight
        top_papers = sorted(papers_of[t], key=lambda i: -(items[i].get("cited_by_count") or 0))[:3]
        rows.append({
            "term": t, "source": source.get(t, "phrase"), "recent": r, "prior": q,
            "share_recent": round(r / n_r, 3), "share_prior": round(q / n_p, 3),
            "growth": round(growth, 2), "momentum": round(momentum, 3),
            "first_year": min(by_year[t]), "total": sum(by_year[t].values()),
            "series": [{"year": y, "count": by_year[t].get(y, 0)} for y in span],
            "papers": [{"id": items[i]["id"], "title": items[i]["title"], "year": items[i]["year"],
                        "cited_by_count": items[i].get("cited_by_count") or 0} for i in top_papers],
        })

    def overlaps(a: str, b: str) -> bool:
        wa, wb = set(a.split()), set(b.split())
        return wa <= wb or wb <= wa

    def tie(r: dict) -> tuple:
        # on equal scores prefer curated topics, then the more specific (longer) term, then alphabetical
        return (r["source"] != "topic", -len(r["term"].split()), r["term"])

    def dedupe(rs: list[dict]) -> list[dict]:
        out: list[dict] = []
        for row in rs:
            if any(overlaps(row["term"], o["term"]) for o in out):
                continue
            out.append(row)
        return out

    emerging = dedupe(sorted([r for r in rows if r["prior"] == 0 and r["recent"] >= 3 and r["first_year"] >= recent[0]],
                             key=lambda r: (-r["recent"], *tie(r))))[:8]
    emerging_terms = {r["term"] for r in emerging}
    rising = dedupe(sorted([r for r in rows if r["growth"] >= 1.25 and r["term"] not in emerging_terms],
                           key=lambda r: (-r["momentum"], *tie(r))))[:top]
    declining = dedupe(sorted([r for r in rows if r["growth"] <= 0.7 and r["prior"] >= 3],
                              key=lambda r: (r["momentum"], *tie(r))))[:8]
    steady = dedupe(sorted([r for r in rows if 0.7 < r["growth"] < 1.25], key=lambda r: (-r["total"], *tie(r))))[:8]

    hot = []
    for p in items:
        if p["year"] >= last - 2:
            age = max(1, last - p["year"] + 1)
            hot.append({"id": p["id"], "title": p["title"], "year": p["year"], "venue": p.get("venue"),
                        "cited_by_count": p.get("cited_by_count") or 0,
                        "velocity": round((p.get("cited_by_count") or 0) / age, 1), "doi": p.get("doi")})
    hot.sort(key=lambda h: -h["velocity"])

    return {"enough_data": True, "papers": len(items),
            "windows": {"recent": list(recent), "prior": list(prior), "recent_papers": len(in_r), "prior_papers": len(in_p)},
            "volume": [{"year": y, "count": volume.get(y, 0)} for y in span],
            "rising": rising, "emerging": emerging, "declining": declining, "steady": steady, "hot_papers": hot[:10],
            "partial_year": last}


def narrate(wid: str, radar: dict) -> str:
    """A short 'what is moving' briefing. LLM when available, otherwise a templated one."""
    if not radar.get("enough_data"):
        return radar.get("message", "")
    ws = service.get_workspace(wid)
    w = radar["windows"]

    def names(key: str, n: int = 5) -> str:
        return ", ".join(r["term"] for r in radar[key][:n]) or "none"

    facts = (f"Workspace: {ws['name']}. Papers: {radar['papers']}. Recent window {w['recent'][0]}–{w['recent'][1]} "
             f"({w['recent_papers']} papers) vs {w['prior'][0]}–{w['prior'][1]} ({w['prior_papers']} papers).\n"
             f"Rising: " + "; ".join(f"{r['term']} ({r['prior']}→{r['recent']} papers, x{r['growth']})" for r in radar["rising"][:8]) +
             "\nEmerging (new): " + "; ".join(f"{r['term']} ({r['recent']} papers)" for r in radar["emerging"][:6]) +
             "\nFading: " + "; ".join(f"{r['term']} ({r['prior']}→{r['recent']})" for r in radar["declining"][:6]) +
             "\nHot papers: " + "; ".join(f"{h['title']} ({h['year']}, {h['velocity']} cites/yr)" for h in radar["hot_papers"][:5]))
    if llm.available():
        try:
            return llm.complete(
                "You are a research analyst. Use only the numbers given; do not invent facts or papers.",
                facts + "\n\nWrite a 4-6 sentence briefing on where this area is heading: what is gaining "
                "attention, what is new, what is fading, and which papers are driving it. Plain prose, no headings.",
                max_tokens=400).strip()
        except Exception:
            pass
    return (f"Comparing {w['recent'][0]}–{w['recent'][1]} with {w['prior'][0]}–{w['prior'][1]}, the fastest-rising "
            f"subtopics are {names('rising')}. New this period: {names('emerging')}. Losing share: {names('declining')}. "
            + (f"The fastest-cited recent paper is “{radar['hot_papers'][0]['title']}”." if radar["hot_papers"] else ""))
