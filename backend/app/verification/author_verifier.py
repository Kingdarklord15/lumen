"""Decides whether a work belongs to a Researcher workspace.

The verifier takes a VerificationRules object; it reads no constants.
Score = weighted evidence (affiliation, collaborators, topics, name, active years)
minus negative-domain penalties. A pinned OpenAlex author ID is decisive."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from ..harvesters.base import Work
from ..workspaces.rules import VerificationRules

NEGATIVE_PENALTY = 0.25


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split())


def name_key(name: str) -> tuple[str, str]:
    """(surname, first initial) — tolerant of 'C. B. Carter', 'Carter, C. Barry'."""
    name = name or ""
    if "," in name:
        last, _, first = name.partition(",")
        parts = _fold(first).split() + _fold(last).split()
    else:
        parts = _fold(name).split()
    if not parts:
        return ("", "")
    return (parts[-1], parts[0][0] if len(parts) > 1 else "")


def names_match(a: str, b: str) -> bool:
    ka, kb = name_key(a), name_key(b)
    if not ka[0] or ka[0] != kb[0]:
        return False
    return not ka[1] or not kb[1] or ka[1] == kb[1]


def _contains_any(haystack: str, needles: list[str]) -> list[str]:
    h = f" {_fold(haystack)} "
    return [n for n in needles if _fold(n) and f" {_fold(n)} " in h]


@dataclass
class Verdict:
    score: float
    accepted: bool
    reasons: list[str] = field(default_factory=list)
    matched_author: str | None = None


class AuthorVerifier:
    def __init__(self, rules: VerificationRules):
        self.rules = rules

    def _find_author(self, work: Work):
        for a in work.get("authors") or []:
            if a.get("openalex_id") and a["openalex_id"] in self.rules.author_ids:
                return a, True
        for a in work.get("authors") or []:
            if any(names_match(a.get("name", ""), v) for v in self.rules.name_variants):
                return a, False
        return None, False

    def verify(self, work: Work) -> Verdict:
        r, w = self.rules, self.rules.weights
        author, pinned = self._find_author(work)
        if author is None:
            return Verdict(0.0, False, ["no author on the paper matches the researcher's names or IDs"])
        reasons: list[str] = []
        score = 0.0
        if pinned:
            reasons.append("pinned OpenAlex author ID")
        score += w.name
        reasons.append(f"name match: {author.get('name')}")

        insts = " ; ".join(author.get("institutions") or [])
        inst_ids = set(author.get("institution_ids") or [])
        if (r.institution_ids and inst_ids & set(r.institution_ids)) or _contains_any(insts, r.affiliations):
            score += w.affiliation
            reasons.append("affiliation match")

        coauthors = [a.get("name", "") for a in work.get("authors") or [] if a is not author]
        hits = [c for c in r.collaborators if any(names_match(c, x) for x in coauthors)]
        if hits:
            score += w.collaborators * min(1.0, len(hits) / 2)
            reasons.append(f"known collaborators: {', '.join(hits[:3])}")

        text = " ".join([work.get("title", ""), work.get("abstract", ""), " ".join(work.get("concepts") or []), work.get("venue", "")])
        topic_hits = _contains_any(text, r.domain_topics)
        if topic_hits:
            score += w.topics * min(1.0, len(topic_hits) / 2)
            reasons.append(f"domain topics: {', '.join(topic_hits[:3])}")

        yr = work.get("year")
        if r.active_years and yr and r.active_years[0] - 1 <= yr <= r.active_years[1] + 1:
            score += w.active_years
            reasons.append("within active years")

        neg = _contains_any(text, r.negative_terms)
        if neg:
            score -= NEGATIVE_PENALTY * len(neg)
            reasons.append(f"negative-domain terms: {', '.join(neg[:3])}")

        if pinned and not neg:
            score = max(score, 0.9)
        score = round(max(0.0, min(1.0, score)), 3)
        return Verdict(score, score >= r.score_cutoff, reasons, author.get("name"))
