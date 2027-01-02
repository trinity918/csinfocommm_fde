"""C-2: a required document that was never supplied is listed, counted in
the queue and blocks a casual approval, without changing the draft."""

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.documents import extract
from backend.engine import assess
from backend.inference import Provider, Router
from backend.main import create_app
from tests.e2e_server import _keyword, provider

ROOT = Path(__file__).resolve().parents[1]
C01 = ROOT / "data" / "samples" / "C01"
TERMS = json.loads((C01 / "terms.json").read_text())
GOLD = json.loads((ROOT / "evaluation" / "truth.json").read_text())["C01"]


def documents(*names):
    return [extract((C01 / n).read_bytes(), f"d{i}", n) for i, n in enumerate(names)]


def labels(docs):
    ids = [r["id"] for d in docs for rec in d["records"] for r in rec.get("rows", [])]
    return dict(zip(ids, GOLD["labels"]))


def test_statement_only_lists_three_missing_slips_and_stays_refer():
    docs = documents("statement.pdf")
    result = assess(docs, labels(docs), TERMS)
    assert result["decision"] == "Refer"
    assert result["missing_documents"] == [
        {"kind": "slip", "month": m} for m in ("2026-07", "2026-08", "2026-09")
    ]
    pol6 = next(r for r in result["rules"] if r["id"] == "POL-006")
    assert pol6["status"] == "fail"
    assert pol6["observed"] == "Statements 3 of 3 · salary slips 0 of 3"
    # Missing documents are not integrity issues.
    assert result["issues"] == []


def test_slip_only_lists_missing_statements():
    docs = documents("salary.pdf")
    result = assess(docs, {}, TERMS)
    assert [m["kind"] for m in result["missing_documents"]] == ["statement"] * 3
    pol6 = next(r for r in result["rules"] if r["id"] == "POL-006")
    assert pol6["observed"] == "Statements 0 of 3 · salary slips 3 of 3"


def test_complete_file_has_nothing_missing():
    docs = documents("statement.pdf", "salary.pdf")
    result = assess(docs, labels(docs), TERMS)
    assert result["missing_documents"] == []
    pol6 = next(r for r in result["rules"] if r["id"] == "POL-006")
    assert pol6["observed"] == "Statements 3 of 3 · salary slips 3 of 3"


@pytest.fixture
def client(tmp_path):
    stand_in = Provider("groq", "stand-in", "x")
    router = Router([stand_in], httpx.MockTransport(provider({})))
    return TestClient(create_app(tmp_path, router, ""))


def test_queue_counts_missing_documents_and_approval_needs_a_reason(client):
    response = client.post(
        "/api/cases",
        data={**TERMS, "synthetic": "true"},
        files=[("files", ("statement.pdf", (C01 / "statement.pdf").read_bytes(), "application/pdf"))],
    )
    assert response.status_code == 201, response.text
    case = response.json()
    result = case["versions"][-1]["result"]
    assert len(result["missing_documents"]) == 3
    [item] = client.get("/api/cases").json()
    assert item["missing_documents"] == 3
    assert item["open_items"] == len(result["issues"]) + 3
    body = dict(
        revision=1, final_decision="approve", officer="A. Officer",
        rationale="Approving despite the missing salary slips for now",
    )
    blocked = client.post(f"/api/cases/{case['id']}/decision", json=body)
    assert blocked.status_code == 422
    assert "missing documents" in blocked.json()["detail"]
    allowed = client.post(
        f"/api/cases/{case['id']}/decision",
        json={**body, "integrity_override_reason": "Employer letter seen in branch, slips follow"},
    )
    assert allowed.status_code == 201
    assert allowed.json()["decisions"][0]["open_issues"] == len(result["issues"]) + 3


def test_keyword_fallback_is_deterministic():
    assert _keyword("credit", "SALARY ACME") == "salary"
    assert _keyword("debit", "HOME LOAN EMI") == "emi"
