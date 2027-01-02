"""C-3: one reason relabels every matching transaction in ONE new revision."""

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.inference import Provider, Router
from backend.main import create_app
from tests.e2e_server import _gold_answers, provider

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def answers():
    return _gold_answers()


@pytest.fixture
def client(tmp_path, answers):
    router = Router([Provider("groq", "stand-in", "x")], httpx.MockTransport(provider(answers)))
    return TestClient(create_app(tmp_path, router, ""))


def upload(client, sample):
    folder = ROOT / "data" / "samples" / sample
    terms = json.loads((folder / "terms.json").read_text())
    response = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[("files", (n, (folder / n).read_bytes(), "application/pdf")) for n in ("statement.pdf", "salary.pdf")],
    )
    assert response.status_code == 201, response.text
    return response.json()


def rows(case):
    return [
        row
        for d in case["documents"]
        for record in d["records"]
        for row in record.get("rows", [])
    ]


def test_relabelling_every_rent_debit_is_one_revision(client):
    case = upload(client, "C01")
    rent = [r["id"] for r in rows(case) if "RENT" in r["description"].upper()]
    assert len(rent) == 3
    path = f"/api/cases/{case['id']}/corrections"
    response = client.post(
        path,
        json={"version": 1, "row_ids": rent, "label": "emi", "reason": "Rent is a lease EMI"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert [v["number"] for v in body["versions"]] == [1, 2]
    latest = body["versions"][-1]
    assert all(latest["labels"][r] == "emi" for r in rent)
    assert latest["correction"]["row_ids"] == rent
    assert latest["result"]["facts"]["foir"]["value"] == 45.03
    reviewed = {s for d in body["documents"] for s in d.get("reviewed", [])}
    assert set(rent) <= reviewed


def test_bulk_relabel_refuses_mixed_directions_and_unchanged_rows(client):
    case = upload(client, "C01")
    all_rows = rows(case)
    credit = next(r["id"] for r in all_rows if r["amount"] > 0)
    debit = next(r["id"] for r in all_rows if r["amount"] < 0 and case["versions"][0]["labels"][r["id"]] == "other")
    path = f"/api/cases/{case['id']}/corrections"
    mixed = client.post(path, json={"version": 1, "row_ids": [credit, debit], "label": "transfer", "reason": "Own account"})
    assert mixed.status_code == 422 and "separately" in mixed.json()["detail"]
    emi = next(r for r, label in case["versions"][0]["labels"].items() if label == "emi")
    same = client.post(path, json={"version": 1, "row_ids": [debit, emi], "label": "emi", "reason": "Loan debits"})
    assert same.status_code == 422
    corrected = client.post(
        path, json={"version": 1, "row_ids": [debit], "label": "corrected", "value": 1, "reason": "Typed"}
    )
    assert corrected.status_code == 422
    assert client.get(f"/api/cases/{case['id']}").json()["versions"][-1]["number"] == 1


def test_malformed_json_gets_a_plain_message(client):
    """QA2-10."""
    case = upload(client, "C01")
    response = client.post(
        f"/api/cases/{case['id']}/decision",
        content=b"{bad",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "The request body is not valid JSON."


def test_row_id_count_message_is_readable(client):
    case = upload(client, "C01")
    path = f"/api/cases/{case['id']}/corrections"
    for ids in ([], [f"x{n}" for n in range(25)]):
        response = client.post(path, json={"version": 1, "row_ids": ids, "label": "emi", "reason": "Loan debits"})
        assert response.status_code == 422
        assert response.json()["detail"] == "Select between 1 and 24 transactions."
