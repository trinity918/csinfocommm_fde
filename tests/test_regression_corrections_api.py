"""Item D, batch verification, health version and queue fields."""

import json
import os
import re
import shutil

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.inference import Provider, Router
from backend.main import create_app
from data.generate import SCENARIOS, generate

groq = Provider("groq", "openai/gpt-oss-20b", "private")
needs_ocr = pytest.mark.skipif(
    not shutil.which(os.getenv("TESSERACT_CMD", "tesseract")), reason="Tesseract required"
)


def keyword_provider(req):
    payload = json.loads(json.loads(req.content)["messages"][1]["content"])

    def label(direction, text):
        if re.search(r"salary|payroll", text, re.I):
            return "salary"
        if direction == "debit" and re.search(r"emi|instal|loan", text, re.I):
            return "emi"
        if re.search(r"transfer|sweep", text, re.I):
            return "transfer"
        return "other"

    reply = {
        "labels": {k: label(*v) for k, v in payload["transactions"].items()},
        "net": {
            s: next(
                (f for f, t in c.items() if re.search(r"net|take home|शुद्ध", t, re.I)), None
            )
            for s, c in payload["slips"].items()
        },
    }
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(reply)}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
    )


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    root = tmp_path_factory.mktemp("samples")
    generate(root)
    return root


@pytest.fixture
def client(tmp_path, samples, monkeypatch):
    monkeypatch.setattr("backend.main.SAMPLES", samples)
    app = create_app(tmp_path, Router([groq], httpx.MockTransport(keyword_provider)), "")
    return TestClient(app)


def upload(client, folder):
    terms = json.loads((folder / "terms.json").read_text())
    response = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[
            ("files", (n, (folder / n).read_bytes(), "application/pdf"))
            for n in ("statement.pdf", "salary.pdf")
        ],
    )
    assert response.status_code == 201, response.text
    return response.json()


def scanned_amounts(case):
    spans = {s["id"]: s for d in case["documents"] for s in d["spans"]}
    return [
        r["sources"][k]
        for d in case["documents"]
        for r in d["records"]
        if r["kind"] == "slip"
        for k in ("gross", "deductions", "net")
        if spans[r["sources"][k]]["ocr"]
    ]


@needs_ocr
def test_batch_verification_creates_one_revision(client, samples):
    case = upload(client, samples / "C12")
    ids = scanned_amounts(case)
    assert len(ids) == 3 and case["versions"][0]["result"]["decision"] == "Refer"
    path = f"/api/cases/{case['id']}/corrections"
    body = {"version": 1, "row_ids": ids, "label": "verified", "reason": "Checked against the scan"}
    assert client.post(path, json={**body, "row_ids": ids + ids[:1]}).status_code == 422
    assert client.post(path, json={**body, "label": "other"}).status_code == 422
    assert client.post(path, json={**body, "row_id": ids[0]}).status_code == 422
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    versions = response.json()["versions"]
    assert len(versions) == 2
    assert versions[1]["result"]["decision"] == "Approve"
    assert versions[1]["correction"]["row_ids"] == ids
    again = client.post(path, json={**body, "version": 2})
    assert again.status_code == 422  # already verified


@needs_ocr
def test_scanned_amount_can_be_corrected_with_a_reason(client, samples):
    case = upload(client, samples / "C12")
    gross, deductions, net = scanned_amounts(case)
    path = f"/api/cases/{case['id']}/corrections"
    base = {"version": 1, "row_id": net, "label": "corrected", "reason": "Scan shows 57,000"}
    assert client.post(path, json={**base, "value": None}).status_code == 422
    assert client.post(path, json={**base, "value": 58000}).status_code == 422  # unchanged
    assert client.post(path, json={**base, "value": -1}).status_code == 422
    digital = next(
        s["id"] for d in case["documents"] for s in d["spans"] if not s["ocr"]
    )
    assert client.post(path, json={**base, "row_id": digital, "value": 1}).status_code == 422
    response = client.post(path, json={**base, "value": 57000})
    assert response.status_code == 200, response.text
    body = response.json()
    doc = next(d for d in body["documents"] if d.get("corrections"))
    entry = doc["corrections"][0]
    assert entry["source"] == net and entry["field"] == "net"
    assert entry["original"] == 58000 and entry["value"] == 57000
    assert net in doc["verified"]
    result = body["versions"][1]["result"]
    # Gross less deductions no longer equals the corrected net: still Refer.
    assert any("Gross less deductions" in issue for issue in result["issues"])
    assert body["versions"][0]["result"]["decision"] == "Refer"


def test_health_reports_version_and_queue_fields(client, samples, monkeypatch):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    monkeypatch.delenv("APP_VERSION", raising=False)
    assert client.get("/api/health").json()["version"] == "dev"
    monkeypatch.setenv("APP_VERSION", "1.2.3")
    assert client.get("/api/health").json()["version"] == "1.2.3"
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123")
    assert client.get("/api/health").json()["version"] == "abc123"
    catalogue = client.get("/api/samples").json()
    assert catalogue[0]["scenario"] == SCENARIOS[catalogue[0]["name"]]
    case = upload(client, samples / "C09")
    item = client.get("/api/cases").json()[0]
    assert item["scenario"] == SCENARIOS["Tara Rai"]
    assert item["open_items"] == len(case["versions"][0]["result"]["issues"]) > 0
