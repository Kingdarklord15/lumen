"""Split a pasted claim into atomic, independently checkable claims."""
from __future__ import annotations

import re

from ..llm import client as llm

SPLIT_RE = re.compile(r"\s*(?:;|\.\s+|,?\s+(?:and also|whereas|while|but|and(?= [a-z]+ (?:is|are|was|were|has|have|can|does|do|increase|decrease|improve|reduce)))\s+)\s*", re.I)


def decompose(text: str, max_claims: int = 6) -> list[str]:
    text = " ".join(text.split())
    if llm.available():
        try:
            data = llm.complete_json(
                "Split the user's text into atomic factual claims that can each be checked against the literature. "
                "Keep each claim self-contained (resolve pronouns). Return a JSON list of strings.",
                text, max_tokens=500)
            claims = [c.strip() for c in data if isinstance(c, str) and c.strip()]
            if claims:
                return claims[:max_claims]
        except Exception:
            pass
    parts = [p.strip(" .") for p in SPLIT_RE.split(text) if p and len(p.strip()) > 12]
    return (parts or [text.strip(" .")])[:max_claims]
