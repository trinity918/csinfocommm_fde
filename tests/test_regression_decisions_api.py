"""Item 5: the credit officer records the final, immutable decision."""

import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.inference import Provider, Router
from backend.main import create_app
from data.generate import generate

groq = Provider("groq", "openai/gpt-oss-20b", "private")


def keyword_provider(req):
    """Deterministic stand-in for a provider: labels by memo keywords."""
    payload = json.loads(json.loads(req.content)["messages"][1]["content"])

    def label(direction, text):
        if re.search(r"salary|payroll", text, re.I):
            return "salary"
        if re.search(r"emi|instal|loan", text, re.I) and direction == "debit":
            return "emi"
        if re.search(r"transfer|sweep", text, re.I):
            return "transfer"
        return "other"

    reply = {
        "labels": {k: label(*v) for k, v in payload["transactions"].items()},
        "net": {
            s: next((f for f, t in c.items() if re.search(r"net|take home", t, re.I)), None)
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
def client(tmp_path):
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


def decide(client, case, **body):
    payload = {
        "revision": case["versions"][-1]["number"],
        "officer": "A. Officer",
        **body,
    }
    return client.post(f"/api/cases/{case['id']}/decision", json=payload)


def test_confirming_the_draft_records_an_immutable_decision(client, samples):
    case = upload(client, samples / "C01")
    assert case["versions"][0]["result"]["decision"] == "Approve"
    assert case["decision_status"] == "pending" and case["decisions"] == []
    assert client.get("/api/cases").json()[0]["decision_status"] == "pending"
    response = decide(client, case, final_decision="approve", rationale="Matches draft")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["decision_status"] == "decided"
    record = body["decisions"][0]
    assert record["final_decision"] == "approve" and record["override"] is False
    assert record["revision"] == 1 and record["current"] is True
    assert record["officer"] == "A. Officer" and record["recorded_at"]
    listed = client.get("/api/cases").json()[0]
    assert listed["decision_status"] == "decided"
    assert listed["final_decision"] == "approve" and listed["decided_by"] == "A. Officer"
    again = decide(client, case, final_decision="reject", rationale="Changed my mind now")
    assert again.status_code == 409
    assert client.get(f"/api/cases/{case['id']}").json()["decisions"] == body["decisions"]


def test_override_requires_a_real_rationale(client, samples):
    case = upload(client, samples / "C02")  # draft Reject on FOIR
    assert case["versions"][0]["result"]["decision"] == "Reject"
    assert decide(client, case, final_decision="approve", rationale="ok ok ok").status_code == 422
    assert decide(client, case, final_decision="refer", rationale="aaaaaaaaaaaaaaaaaaaaaaa").status_code == 422
    response = decide(
        client,
        case,
        final_decision="refer",
        rationale="Applicant says one loan closed last month; request closure letter.",
    )
    assert response.status_code == 201
    assert response.json()["decisions"][0]["override"] is True
    assert response.json()["decisions"][0]["draft_decision"] == "reject"


def test_approval_with_open_issues_needs_integrity_override(client, samples):
    case = upload(client, samples / "C09")  # tampered balance, draft Refer
    result = case["versions"][0]["result"]
    assert result["decision"] == "Refer" and result["issues"]
    rationale = "Balance difference explained by the bank's corrected statement."
    blocked = decide(client, case, final_decision="approve", rationale=rationale)
    assert blocked.status_code == 422
    assert "reason for approving with open items" in blocked.json()["detail"]
    allowed = decide(
        client,
        case,
        final_decision="approve",
        rationale=rationale,
        integrity_override_reason="Bank confirmed the printed balance error by email.",
    )
    assert allowed.status_code == 201
    record = allowed.json()["decisions"][0]
    assert record["integrity_override_reason"] and record["open_issues"] == len(result["issues"])


def test_new_revision_supersedes_an_older_decision(client, samples):
    case = upload(client, samples / "C01")
    assert decide(client, case, final_decision="approve", rationale="Matches draft").status_code == 201
    emi_row = next(k for k, v in case["versions"][0]["labels"].items() if v == "emi")
    edit = {"version": 1, "row_id": emi_row, "label": "uncertain", "reason": "Check this debit"}
    revised = client.post(f"/api/cases/{case['id']}/corrections", json=edit).json()
    assert revised["decision_status"] == "superseded"
    assert revised["decisions"][0]["current"] is False
    assert client.get("/api/cases").json()[0]["decision_status"] == "superseded"
    stale = decide(client, case, final_decision="approve", rationale="Matches draft")
    assert stale.status_code == 409
    fresh = decide(
        client,
        revised,
        final_decision="refer",
        rationale="Debit needs confirmation from the lender.",
    )
    assert fresh.status_code == 201
    history = fresh.json()["decisions"]
    assert [d["revision"] for d in history] == [1, 2]
    assert [d["current"] for d in history] == [False, True]
    assert fresh.json()["decision_status"] == "decided"


def test_decision_validation(client, samples):
    case = upload(client, samples / "C01")
    path = f"/api/cases/{case['id']}/decision"
    base = {"revision": 1, "officer": "A. Officer", "rationale": "Matches draft"}
    assert client.post(path, json={**base, "final_decision": "maybe"}).status_code == 422
    assert client.post(path, json={**base, "final_decision": "approve", "officer": ""}).status_code == 422
    assert client.post(path, json={**base, "final_decision": "approve", "extra": 1}).status_code == 422
    assert client.post("/api/cases/missing/decision", json={**base, "final_decision": "approve"}).status_code == 404
