"""Query understanding before retrieval.

1. Standalone rewrite: a follow-up like "and its limitations?" becomes a full question
   using the conversation so far.
2. Multi-query expansion: 2–3 differently worded searches (synonyms, the field's own
   terms) widen recall; their rankings are fused with RRF.
3. HyDE: a short hypothetical answer passage is searched too, because an answer-shaped
   text often lands closer to the right passages than the question does.

One LLM call does all three. Without an LLM, follow-ups are resolved heuristically."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from ..config import settings
from ..llm import client as llm
from ..search.embedder import tokenize

log = logging.getLogger(__name__)

FOLLOWUP_RE = re.compile(r"\b(it|its|they|them|their|this|that|these|those|he|she|his|her|the same|above|previous|"
                         r"earlier|more|why|how so|what about|and)\b", re.I)


@dataclass
class QueryPlan:
    original: str
    standalone: str
    variants: list[str] = field(default_factory=list)
    hypothetical: str = ""
    method: str = "none"           # llm | heuristic | none

    def search_queries(self) -> list[str]:
        out = [q for q in [*self.variants, self.hypothetical] if q and q.strip()]
        return list(dict.fromkeys(out))[:4]

    def to_dict(self) -> dict:
        return {"original": self.original, "standalone": self.standalone, "variants": self.variants,
                "hypothetical": self.hypothetical, "method": self.method}


def _heuristic_standalone(question: str, history: list[dict]) -> str:
    prev = [m["content"] for m in history if m["role"] == "user"]
    if not prev:
        return question
    short = len(tokenize(question)) <= 6
    if short or FOLLOWUP_RE.search(question):
        return f"{question} (context: {prev[-1]})"
    return question


PLAN_PROMPT = """You prepare searches over a library of research papers.

Conversation so far (may be empty):
{history}

Latest question: {question}

Return JSON with:
- "standalone": the latest question rewritten so it makes sense on its own (resolve "it", "they", "that method" from the conversation). Keep it unchanged if it already stands alone.
- "queries": 2 or 3 alternative search queries for the standalone question, each worded differently (synonyms, technical terms a paper would use). Short, no quotes.
- "hypothetical": 2-3 sentences that a paper answering the question might contain (a guess used only for search; it may be wrong).
"""


def plan(question: str, history: list[dict] | None = None, domain_prompt: str = "", *, expand: bool | None = None) -> QueryPlan:
    history = history or []
    expand = settings.query_rewrite if expand is None else expand
    if not (expand and llm.available()):
        sa = _heuristic_standalone(question, history)
        return QueryPlan(question, sa, [], "", "heuristic" if sa != question else "none")
    convo = "\n".join(f"{m['role']}: {m['content'][:400]}" for m in history[-4:]) or "(none)"
    system = "You rewrite search queries for a research assistant." + (f" Field: {domain_prompt}" if domain_prompt else "")
    try:
        data = llm.complete_json(system, PLAN_PROMPT.format(history=convo, question=question), max_tokens=400, temperature=0.1)
        standalone = str(data.get("standalone") or question).strip() or question
        variants = [str(q).strip() for q in (data.get("queries") or []) if str(q).strip()][:3]
        hypo = str(data.get("hypothetical") or "").strip()[:800]
        return QueryPlan(question, standalone, variants, hypo, "llm")
    except Exception as e:  # never let query planning break answering
        log.warning("query planning failed: %s", e)
        sa = _heuristic_standalone(question, history)
        return QueryPlan(question, sa, [], "", "heuristic")
