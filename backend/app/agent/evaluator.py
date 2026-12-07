"""Faithfulness evaluator: is every sentence of an answer supported by the evidence it cites?"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from ..search.embedder import tokenize

TAG_RE = re.compile(r"\[(E\d+)(?:\s*,\s*(E\d+))*\]")
INSUFFICIENT_RE = re.compile(r"(not enough evidence|evidence does not|no evidence|cannot answer|insufficient evidence|don't have enough)", re.I)


@dataclass
class Evaluation:
    score: float                       # share of claim sentences supported, 0..1
    supported: int
    total: int
    unsupported: list[str] = field(default_factory=list)
    insufficient: bool = False
    verdict: str = "ok"                # ok | weak | insufficient

    def to_dict(self) -> dict:
        return asdict(self)


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\[(])", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 3]


def support(sentence: str, evidence: str) -> float:
    s = set(tokenize(TAG_RE.sub("", sentence)))
    if not s:
        return 1.0
    e = set(tokenize(evidence))
    return len(s & e) / len(s)


def evaluate(answer: str, evidence: dict[str, str], threshold: float = 0.5) -> Evaluation:
    """evidence: {"E1": passage text, ...}"""
    if INSUFFICIENT_RE.search(answer or "") or not evidence:
        return Evaluation(0.0, 0, 0, [], True, "insufficient")
    sentences = [s for s in split_sentences(answer) if not s.endswith(":")]
    supported, unsupported = 0, []
    for sent in sentences:
        tags = re.findall(r"E\d+", " ".join(m.group(0) for m in TAG_RE.finditer(sent)))
        pool = " ".join(evidence.get(t, "") for t in tags) if tags else " ".join(evidence.values())
        sc = support(sent, pool)
        if tags and sc >= threshold:
            supported += 1
        elif not tags and sc >= 0.8:
            supported += 1  # uncited but plainly restating evidence
        else:
            unsupported.append(sent)
    total = len(sentences) or 1
    score = round(supported / total, 3)
    return Evaluation(score, supported, len(sentences), unsupported, False,
                      "ok" if score >= 0.75 else "weak")
