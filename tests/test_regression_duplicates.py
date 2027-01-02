"""C-7: the queue flags possible duplicate applications. A warning only."""

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.inference import Provider, Router
from backend.main import create_app
from tests.e2e_server import provider

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path):
    router = Router([Provider("groq", "stand-in", "x")], httpx.MockTransport(provider({})))
    return TestClient(create_app(tmp_path, router, ""))


def upload(client, sample, **changes):
    folder = ROOT / "data" / "samples" / sample
    terms = {**json.loads((folder / "terms.json").read_text()), **changes}
    response = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[("files", (n, (folder / n).read_bytes(), "application/pdf")) for n in ("statement.pdf", "salary.pdf")],
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_same_applicant_and_terms_or_same_pdfs_are_flagged(client):
    first = upload(client, "C01")
    # Same PDFs, different terms: flagged by document hash.
    second = upload(client, "C01", principal=250000)
    # Same name (case and spacing differ) and terms, other documents.
    third_terms = json.loads((ROOT / "data" / "samples" / "C01" / "terms.json").read_text())
    folder = ROOT / "data" / "samples" / "C02"
    response = client.post(
        "/api/cases",
        data={**third_terms, "name": "  " + third_terms["name"].upper() + " ", "synthetic": "true"},
        files=[("files", (n, (folder / n).read_bytes(), "application/pdf")) for n in ("statement.pdf", "salary.pdf")],
    )
    third = response.json()
    unrelated = upload(client, "C03")
    queue = {item["id"]: item for item in client.get("/api/cases").json()}
    assert set(queue[first["id"]]["duplicates"]) == {second["id"], third["id"]}
    assert queue[second["id"]]["duplicates"] == [first["id"]]
    assert queue[third["id"]]["duplicates"] == [first["id"]]
    assert queue[unrelated["id"]]["duplicates"] == []
    assert len(queue[first["id"]]["document_hashes"]) == 2
