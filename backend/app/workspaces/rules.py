"""Per-workspace verification rules (what decides membership)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

WORKSPACE_TYPES = ("researcher", "topic", "lab", "library", "patent_watch")


@dataclass
class Weights:
    affiliation: float = 0.35
    collaborators: float = 0.30
    topics: float = 0.15
    name: float = 0.08
    active_years: float = 0.12


@dataclass
class VerificationRules:
    name_variants: list[str] = field(default_factory=list)
    author_ids: list[str] = field(default_factory=list)          # pinned OpenAlex author IDs
    affiliations: list[str] = field(default_factory=list)
    institution_ids: list[str] = field(default_factory=list)
    collaborators: list[str] = field(default_factory=list)
    domain_topics: list[str] = field(default_factory=list)
    negative_terms: list[str] = field(default_factory=list)
    active_years: list[int] | None = None                         # [first, last]
    score_cutoff: float = 0.40
    weights: Weights = field(default_factory=Weights)
    # topic workspaces
    min_similarity: float = 0.25

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> "VerificationRules":
        d = dict(d or {})
        w = d.pop("weights", None) or {}
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known, weights=Weights(**{k: v for k, v in w.items() if k in Weights.__dataclass_fields__}))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
