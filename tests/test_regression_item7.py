"""Item 7: distinct-day returns, application-date bound, clear validation, one page limit."""

import json
from datetime import UTC, datetime, timedelta

import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.documents import MAX_PAGES, extract
from backend.engine import assess
from backend.inference import Router
from backend.main import create_app
from backend.pipeline import read_files
from data.generate import generate


def three_months(extra_rows):
    """Clean July–September evidence; extra_rows maps month -> [(day, memo, amount, label)]."""
    terms = {"principal": 120000, "annual_rate": 0, "months": 24,
             "application_date": "2026-10-01"}
    records, labels = [], {}
    for month, last in ((7, 31), (8, 31), (9, 30)):
        prefix = f"2026-{month:02}"
        records.append({"kind": "slip", "applicant": "Sample", "month": prefix,
                        "net": 60000, "sources": {"net": prefix + "-net"}})
        entries = [(3, "NEFT CREDIT EMPLOYER", 60000, "salary")]
        entries += extra_rows.get(month, [])
        entries.append((25, "TRANSFER TO OWN SAVINGS", -sum(e[2] for e in entries), "transfer"))
        rows, balance = [], 5000
        for i, (day, memo, amount, label) in enumerate(entries):
            balance += amount
            row_id = f"{prefix}-r{i}"
            labels[row_id] = label
            rows.append({"id": row_id, "date": f"{prefix}-{day:02}", "description": memo,
                         "amount": amount, "balance": balance})
        records.append({"kind": "statement", "applicant": "Sample", "month": prefix,
                        "start": prefix + "-01", "end": f"{prefix}-{last}",
                        "opening": 5000, "closing": 5000, "rows": rows,
                        "sources": {"opening": prefix + "-o", "closing": prefix + "-c"}})
    ids = list(labels) + [ref for r in records for ref in r["sources"].values()]
    return [{"records": records, "spans": [{"id": k} for k in ids]}], labels, terms


def test_return_and_charge_on_one_day_count_once():
    same_day = {8: [(19, "NACH EMI RETURNED", -1, "bounce"),
                    (19, "NACH RETURN CHARGE", -350, "bounce")]}
    result = assess(*three_months(same_day))
    assert result["facts"]["bounces"]["value"] == 1
    assert len(result["facts"]["bounces"]["sources"]) == 2
    assert result["decision"] == "Approve"
    two_days = {8: [(19, "NACH RETURN CHARGE", -350, "bounce")],
                9: [(19, "NACH RETURN CHARGE", -350, "bounce")]}
    result = assess(*three_months(two_days))
    assert result["facts"]["bounces"]["value"] == 2
    assert result["decision"] == "Reject"


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    root = tmp_path_factory.mktemp("samples")
    generate(root)
    return root


def post(client, folder, **overrides):
    data = {**json.loads((folder / "terms.json").read_text()), "synthetic": "true", **overrides}
    return client.post(
        "/api/cases",
        data=data,
        files=[
            ("files", (n, (folder / n).read_bytes(), "application/pdf"))
            for n in ("statement.pdf", "salary.pdf")
        ],
    )


def test_future_application_date_and_readable_term_errors(samples, tmp_path):
    client = TestClient(create_app(tmp_path, Router([]), ""))
    folder = samples / "C01"
    future = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    response = post(client, folder, application_date=future)
    assert response.status_code == 422
    assert "no later than" in response.json()["detail"]
    response = post(client, folder, annual_rate="150")
    assert response.status_code == 422
    assert response.json()["detail"] == "Annual interest rate must be between 0 and 100%."
    response = post(client, folder, months="0")
    assert response.json()["detail"] == "Tenure must be a whole number of months from 1 to 600."
    response = post(client, folder, principal="1000.005")
    assert response.json()["detail"].startswith("Loan terms:")
    assert "validation error" not in response.text


def test_single_page_limit_applies_everywhere():
    with pymupdf.open() as doc:
        for _ in range(MAX_PAGES + 1):
            doc.new_page().insert_text((50, 50), "SYNTHETIC SAMPLE")
        content = doc.tobytes()
    with pytest.raises(ValueError, match=f"1–{MAX_PAGES} pages"):
        extract(content, "d0", "long.pdf")
    with pytest.raises(ValueError, match=f"1–{MAX_PAGES} pages"):
        read_files([("long.pdf", content)])
