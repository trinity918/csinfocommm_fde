import json
import os
import pytest
from fastapi.testclient import TestClient

from backend.inference import Router, configured
from backend.main import create_app
from data.generate import generate


@pytest.fixture
def samples(tmp_path, monkeypatch):
    folder = tmp_path / "samples"
    generate(folder)
    monkeypatch.setattr("backend.main.SAMPLES", folder)
    return folder


def send(client, folder, consent=True, extra=None):
    data = json.loads((folder / "terms.json").read_text())
    files = [
        ("files", (name, (folder / name).read_bytes(), "application/pdf"))
        for name in ("statement.pdf", "salary.pdf")
    ]
    if extra:
        files.append(("files", ("extra.pdf", extra, "application/pdf")))
    return client.post(
        "/api/cases", data={**data, "synthetic": str(consent)}, files=files
    )


def test_access_and_upload_guards(samples, tmp_path):
    client = TestClient(create_app(tmp_path, Router([]), "review-test"))
    assert client.get("/api/health").json()["providers"] == []
    assert client.get("/api/cases").status_code == 401
    client.auth = ("reviewer", "review-test")
    assert client.get("/api/cases").json() == []
    assert client.get("/api/samples/C01/terms.json").status_code == 404
    assert client.get("/api/samples/C01/salary.pdf").content.startswith(b"%PDF-")
    folder = samples / "C01"
    assert send(client, folder, False).status_code == 422
    assert send(client, folder, extra=b"broken").status_code == 422
    assert (
        send(client, folder, extra=(folder / "salary.pdf").read_bytes()).status_code
        == 422
    )
    assert send(client, folder, extra=b"0" * 5_000_001).status_code == 413
    assert send(client, folder).status_code == 503
    assert client.get("/api/cases").json() == []
    assert (
        client.post("/api/cases", headers={"Sec-Fetch-Site": "cross-site"}).status_code
        == 403
    )
    for _ in range(4):
        response = client.post("/api/cases")
    assert response.status_code == 429


@pytest.mark.skipif(
    os.getenv("LIVE_INFERENCE") != "1",
    reason="Consumes a cloud request. Set LIVE_INFERENCE=1.",
)
def test_persist_and_replay_with_cloud(samples, tmp_path):
    assert configured()
    client = TestClient(create_app(tmp_path, password=""))
    folder = samples / "C01"
    response = send(client, folder)
    assert response.status_code == 201, response.text[:200]
    case = response.json()
    path = "/api/cases/" + case["id"]
    first = case["versions"][0]
    assert first["result"]["decision"] == "Approve"
    assert first["input_tokens"] > 0
    assert (
        client.get(path + "/documents/d0").content
        == (folder / "statement.pdf").read_bytes()
    )
    what_if = client.post(
        path + "/simulate",
        json=dict(principal=2000000, months=24, annual_rate=12, policy_version="2.0"),
    )
    assert what_if.json()["decision"] == "Reject"
    source = next(k for k, v in first["labels"].items() if v == "emi")
    edit = dict(
        row_id=source,
        label="uncertain",
        reason="Verify this debit with the officer",
        version=1,
    )
    assert (
        client.post(
            path + "/corrections", json={**edit, "row_id": "unknown"}
        ).status_code
        == 422
    )
    assert (
        client.post(path + "/corrections", json={**edit, "reason": " "}).status_code
        == 422
    )
    updated = client.post(path + "/corrections", json=edit)
    assert updated.json()["versions"][-1]["result"]["decision"] == "Refer"
    assert client.get("/api/cases").json() == [{
        **{key: case[key] for key in ("id", "name", "created_at", "terms")},
        "decision": "Refer",
        "decision_status": "pending",
        "final_decision": None,
        "decided_by": None,
        "decided_at": None,
        "decided_revision": None,
    }]
    assert client.post(path + "/corrections", json=edit).status_code == 409
    restore = {
        **edit,
        "version": 2,
        "label": "emi",
        "reason": "Loan debit confirmed against the statement",
    }
    assert client.post(path + "/corrections", json=restore).status_code == 200
    reopened = TestClient(create_app(tmp_path, password="")).get(path).json()
    assert reopened["versions"][0] == first
    assert reopened["versions"][-1]["result"] == first["result"]
