"""HTTP API smoke tests (need fastapi + its TestClient: pip install -r requirements.txt)."""
from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from conftest import FIXTURES, install_openalex_researcher  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.jobs.queue import drain  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def test_workspace_lifecycle(client, web):
    fx = FIXTURES["biology"]
    install_openalex_researcher(web, fx)
    r = client.post("/api/workspaces", json={"name": fx["name"], "type": "researcher", "rules": fx["rules"]})
    assert r.status_code == 201, r.text
    ws = r.json()
    assert ws["job"]["kind"] == "harvest"
    drain()
    assert client.get(f"/api/jobs/{ws['job']['id']}").json()["status"] == "done"
    assert client.get(f"/api/workspaces/{ws['id']}").json()["stats"]["papers"] == 2
    pubs = client.get(f"/api/workspaces/{ws['id']}/publications").json()
    assert pubs["total"] == 2
    assert client.get(f"/api/workspaces/{ws['id']}/profile").json()["metrics"]["papers"] == 2
    ans = client.post(f"/api/workspaces/{ws['id']}/ask", json={"question": "coral bleaching symbiosis", "allow_acquire": False}).json()
    assert ans["citations"]
    assert client.patch(f"/api/workspaces/{ws['id']}", json={"refresh_schedule": "weekly"}).json()["refresh_schedule"] == "weekly"
    assert client.delete(f"/api/workspaces/{ws['id']}").status_code == 204
    assert client.get(f"/api/workspaces/{ws['id']}").status_code == 404


def test_validation_errors(client):
    assert client.post("/api/workspaces", json={"name": "x", "type": "nonsense"}).status_code == 422
    assert client.get("/api/jobs/nope").status_code == 404


def test_upload_rejects_non_pdf(client):
    ws = client.post("/api/workspaces", json={"name": "Lib", "type": "library"}).json()
    r = client.post(f"/api/workspaces/{ws['id']}/sources/upload", files={"file": ("a.pdf", b"hello", "application/pdf")})
    assert r.status_code == 415


def test_upload_pdf_and_read(client, pdf_bytes):
    ws = client.post("/api/workspaces", json={"name": "Lib", "type": "library"}).json()
    pdf = pdf_bytes([["Introduction", "A paper about graphene oxide membranes for water filtration."],
                     ["Results", "Membranes rejected 97 percent of salt ions at two bar of pressure."]])
    r = client.post(f"/api/workspaces/{ws['id']}/sources/upload", files={"file": ("membranes.pdf", pdf, "application/pdf")})
    assert r.status_code == 201, r.text
    drain()
    pid = r.json()["publication_id"]
    paper = client.get(f"/api/papers/{pid}").json()
    assert paper["fulltext_state"] == "ingested" and [p["page"] for p in paper["pages"]] == [1, 2]
    hits = client.get(f"/api/workspaces/{ws['id']}/search", params={"q": "salt rejection pressure"}).json()
    assert hits[0]["page"] == 2
    assert client.get(f"/api/papers/{pid}/pdf").status_code == 200
