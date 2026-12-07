"""Phase 1: generic core — verifier, ingestion, hybrid search, harvest on two unrelated fields."""
from __future__ import annotations

from conftest import FIXTURES, oa_work

from app.harvesters.openalex import to_work
from app.ingest.chunker import chunk_pages
from app.ingest.pdf_parser import extract_pages
from app.ingest.pipeline import after_ingest, ingest_pdf, store_pdf
from app.search import hybrid
from app.search.hybrid import rrf
from app.verification.author_verifier import AuthorVerifier, names_match
from app.workspaces import service
from app.workspaces.rules import VerificationRules


def test_names_match_variants():
    assert names_match("Moreau, Ada", "A. Moreau")
    assert names_match("ADA MOREAU", "Ada Moreau")
    assert not names_match("Ada Moreau", "Ben Moreau")
    assert not names_match("Ada Moreau", "Ada Morel")


def test_weights_are_configurable_defaults():
    r = VerificationRules()
    assert (r.weights.affiliation, r.weights.collaborators, r.weights.topics, r.weights.name) == (0.35, 0.30, 0.15, 0.08)
    assert r.score_cutoff == 0.40
    r2 = VerificationRules.from_dict({"score_cutoff": 0.6, "weights": {"affiliation": 0.5}})
    assert r2.score_cutoff == 0.6 and r2.weights.affiliation == 0.5 and r2.weights.collaborators == 0.30


def test_verifier_accepts_true_author_and_rejects_namesake():
    for fx in FIXTURES.values():
        rules = VerificationRules.from_dict({**fx["rules"], "author_ids": []})  # no pinned IDs: evidence only
        v = AuthorVerifier(rules)
        w, t, a, y = fx["works"][0]
        good = to_work(oa_work(w, t, a, y, [(fx["name"], "X1", fx["inst"]), (fx["collab"], "X2", "")], concepts=fx["topics"]))
        res = v.verify(good)
        assert res.accepted and res.score >= 0.8, res
        w, t, a, y = fx["namesake"]
        bad = to_work(oa_work(w, t, a, y, [(fx["name"], "X3", "Other University")]))
        res = v.verify(bad)
        assert not res.accepted, res


def test_pinned_author_id_is_decisive():
    fx = FIXTURES["materials"]
    v = AuthorVerifier(VerificationRules.from_dict(fx["rules"]))
    w = to_work(oa_work("W5", "An unrelated title", "nothing in common here", 2001, [("A. M.", "A100", "")]))
    assert v.verify(w).score >= 0.9


def test_pdf_pages_and_chunks_are_page_preserving(pdf_bytes, tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(pdf_bytes([
        ["Abstract", "We image twin boundaries in alumina with electron microscopy at atomic resolution."],
        ["2. Results", "The boundary energy measured on page two is 0.4 joules per square metre in every sample."],
        ["References", "[1] Someone. A cited paper that must not be indexed. 1999."],
    ]))
    pages = extract_pages(pdf)
    assert [p for p, _ in pages] == [1, 2, 3]
    chunks = chunk_pages(pages)
    assert {c.page for c in chunks} == {1, 2}
    assert any(c.section == "results" and "boundary energy" in c.text for c in chunks)
    assert not any("must not be indexed" in c.text for c in chunks)


def test_rrf_rewards_agreement():
    fused = rrf([["a", "b", "c"], ["b", "a", "d"]])
    assert max(fused, key=fused.get) in ("a", "b")
    assert fused["d"] < fused["a"]


def test_harvest_builds_workspace_in_two_fields(fixture_workspace):
    ws, fx = fixture_workspace
    stats = service.workspace_stats(ws["id"])
    assert stats["papers"] == len(fx["works"])
    items = service.workspace_publications(ws["id"])["items"]
    assert all(i["verification_score"] >= 0.4 for i in items)
    # abstract-level search works before any full text is ingested
    hits = hybrid.search(ws["id"], fx["topics"][0], k=3)
    assert hits and hits[0].section == "abstract"


def test_fulltext_ingest_gives_page_citations(fixture_workspace, pdf_bytes):
    ws, fx = fixture_workspace
    pid = service.workspace_publications(ws["id"])["items"][0]["id"]
    topic = fx["topics"][1]
    path = store_pdf(pid, pdf_bytes([["Introduction", "Background text about the field and prior studies of samples."],
                                     ["Results", f"The key finding about {topic} appears on the second page with a value of 42."]]))
    res = ingest_pdf(pid, path)
    assert res["ok"] and res["chunks"] >= 2
    after_ingest([pid])
    hits = hybrid.search(ws["id"], f"key finding {topic} value", k=3)
    assert hits[0].publication_id == pid and hits[0].page == 2 and hits[0].is_fulltext


def test_bad_pdf_records_parse_failed(fixture_workspace, tmp_path):
    ws, _ = fixture_workspace
    pid = service.workspace_publications(ws["id"])["items"][0]["id"]
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 garbage")
    assert not ingest_pdf(pid, bad)["ok"]
    assert service.get_publication(pid)["fulltext_state"] == "parse_failed"


def test_publication_stored_once_across_workspaces(fixture_workspace):
    ws, fx = fixture_workspace
    other = service.create_workspace("Second", "library")
    pid = service.workspace_publications(ws["id"])["items"][0]["id"]
    w = service.get_publication(pid)
    again = service.upsert_publication({"doi": w["doi"], "title": w["title"]})
    assert again == pid
    service.link_publication(other["id"], pid, added_by="user")
    assert service.workspace_stats(other["id"])["papers"] == 1
