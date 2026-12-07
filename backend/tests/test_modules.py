"""Phase 3: ScholarLens profile, Figure Search, Claim Check."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw

from app.claims.decomposer import decompose
from app.claims.stance import heuristic_stance
from app.claims.verdict import check_claim, label
from app.db import get_conn, new_id
from app.figures import figure_index
from app.ingest.pipeline import ingest_text


def test_profile_metrics_and_coauthors(fixture_workspace):
    from app.workspaces.profile import build_profile

    ws, fx = fixture_workspace
    p = build_profile(ws["id"])
    assert p["metrics"]["papers"] == len(fx["works"])
    assert p["coauthors"][0]["name"] == fx["collab"]
    assert fx["name"] not in [c["name"] for c in p["coauthors"]]
    assert [t["year"] for t in p["timeline"]] == sorted(t["year"] for t in p["timeline"])


def _make_figure(settings, pid: str, label: str, caption: str, kind: str) -> str:
    img = Image.new("RGB", (200, 160), "white")
    d = ImageDraw.Draw(img)
    if kind == "bars":
        for i in range(5):
            d.rectangle([20 + i * 35, 140 - i * 25, 45 + i * 35, 150], fill=(30, 90, 200))
    else:
        for r in range(10, 80, 12):
            d.ellipse([100 - r, 80 - r, 100 + r, 80 + r], outline=(200, 40, 40), width=3)
    path = settings.figures_dir / f"{pid}_{label}.png"
    img.save(path)
    fid = new_id()
    with get_conn() as c:
        c.execute("INSERT INTO figures (id,publication_id,page,label,caption,image_path) VALUES (?,?,?,?,?,?)",
                  (fid, pid, 3, label, caption, str(path)))
    return fid


def test_figure_text_and_reverse_image_search(fixture_workspace):
    from app.config import settings
    from app.workspaces import service

    ws, _ = fixture_workspace
    pid = service.workspace_publications(ws["id"])["items"][0]["id"]
    bars = _make_figure(settings, pid, "Figure 1", "Bar chart of grain size versus annealing temperature", "bars")
    rings = _make_figure(settings, pid, "Figure 2", "Diffraction rings from a polycrystalline sample", "rings")
    figure_index.add_publications([pid])
    hits = figure_index.search_text("diffraction rings", workspace_id=ws["id"])
    assert hits[0]["id"] == rings and hits[0]["page"] == 3
    buf = io.BytesIO()
    Image.open(settings.figures_dir / f"{pid}_Figure 1.png").rotate(2, fillcolor="white").save(buf, "PNG")
    hits = figure_index.search_image(buf.getvalue(), workspace_id=ws["id"])
    assert hits[0]["id"] == bars


def test_decomposer_splits_compound_claim():
    parts = decompose("Coral bleaching increases with sea temperature; symbiosis recovers within months after bleaching.")
    assert len(parts) == 2


def test_stance_heuristic():
    assert heuristic_stance("Humidity increases perovskite degradation rate",
                            "We find humidity increases the degradation rate of perovskite films.")[0] == "support"
    assert heuristic_stance("Humidity increases perovskite degradation rate",
                            "Surprisingly humidity decreases the degradation rate of perovskite films.")[0] == "contradict"
    assert heuristic_stance("Humidity increases perovskite degradation", "Unrelated text about galaxies.")[0] == "neutral"


def test_verdict_labels():
    s, c, n = {"stance": "support"}, {"stance": "contradict"}, {"stance": "neutral"}
    assert label([s, s, n]) == "Supported"
    assert label([c, n]) == "Contradicted"
    assert label([s, c]) == "Mixed"
    assert label([n, n]) == "No evidence"


def test_claim_check_end_to_end(fixture_workspace):
    from app.search.index import rebuild
    from app.workspaces import service

    ws, _ = fixture_workspace
    pid = service.workspace_publications(ws["id"])["items"][0]["id"]
    ingest_text(pid, "Results. Annealing at high temperature increases the average grain size of the samples. "
                     "This effect was seen in every specimen we examined during the study.")
    rebuild(ws["id"])
    out = check_claim("Annealing at high temperature increases the average grain size", workspace_id=ws["id"],
                      allow_acquire=False)
    assert out["verdict"] == "Supported"
    ev = out["claims"][0]["evidence"][0]
    assert ev["publication_id"] == pid and "grain size" in ev["quote"]
    out2 = check_claim("Annealing at high temperature decreases the average grain size", workspace_id=ws["id"],
                       allow_acquire=False)
    assert out2["verdict"] == "Contradicted"
