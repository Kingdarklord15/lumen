"""Optional JSON seeds: a ready-made workspace (rules + a starter catalog of DOIs/works).

Seed file format (see seeds/example_researcher.json):
{
  "name": "...", "type": "researcher", "description": "...", "domain_prompt": "...",
  "rules": {...VerificationRules...},
  "works": [{"doi": "..."} | {full Work record}]
}
"""
from __future__ import annotations

import json
from pathlib import Path

from . import service

SEEDS_DIR = Path(__file__).resolve().parents[2] / "seeds"


def available_seeds() -> list[dict]:
    out = []
    for f in sorted(SEEDS_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            out.append({"file": f.name, "name": d.get("name"), "type": d.get("type"), "description": d.get("description", "")})
        except json.JSONDecodeError:
            continue
    return out


def load_seed(file_name: str) -> dict:
    path = (SEEDS_DIR / file_name).resolve()
    if path.parent != SEEDS_DIR.resolve() or not path.is_file():
        raise FileNotFoundError(file_name)
    d = json.loads(path.read_text(encoding="utf-8"))
    ws = service.create_workspace(d["name"], d["type"], description=d.get("description", ""),
                                  seed=d.get("seed") or {}, rules=d.get("rules"),
                                  domain_prompt=d.get("domain_prompt", ""))
    added = 0
    for w in d.get("works", []):
        if w.get("title"):
            pid = service.upsert_publication(w)  # type: ignore[arg-type]
            added += service.link_publication(ws["id"], pid, added_by="seed")
    ws["seeded_works"] = added
    ws["seed_dois"] = [w["doi"] for w in d.get("works", []) if w.get("doi") and not w.get("title")]
    return ws
