"""Cross-check a new fictional case through the loan and evidence APIs."""

import os
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from uuid import uuid4

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend.engine import assess
from backend.inference import Router, configured
from backend.main import create_app
from backend.pipeline import read_files

TERMS = {
    "name": "Audit Applicant 17",
    "principal": 237000,
    "annual_rate": 9,
    "months": 24,
    "application_date": "2026-10-01",
    "synthetic": "true",
}


def ledger_pdfs(july_reported_closing=17500, inference_tag=None):
    """Build a supported layout independently of the sample generator."""
    payroll = "NORTHSTAR PAYROLL"
    if inference_tag is not None:
        payroll += f" AUDIT {inference_tag}"
    entries = (
        (2, payroll, 61500),
        (5, "MOTOR FINANCE EMI", -7650),
        (7, "RENT PAYMENT", -8000),
        (13, "GROCERY MARKET", -2000),
    )
    with pymupdf.open() as ledger, pymupdf.open() as payslips:
        for month, days in ((7, 31), (8, 31), (9, 30)):
            case_entries = list(entries)
            if month == 7:
                case_entries.append((19, "PAYMENT RETURN FEE", -350))
            case_entries.append(
                (22, "TRANSFER TO OWN SAVINGS", -sum(row[2] for row in case_entries))
            )
            bank = ledger.new_page(width=612, height=792)
            slip = payslips.new_page(width=612, height=792)
            for y, caption in enumerate(
                (
                    "Savings account statement",
                    "Account holder: Audit Applicant 17",
                    f"Statement period: 01/{month:02}/2026 to {days}/{month:02}/2026",
                    "Opening balance: 17,500.00",
                ),
                start=1,
            ):
                bank.insert_text((30, y * 35), caption)
            for x, title in zip(
                (30, 120, 342, 432, 515),
                ("Date", "Narration", "Debit", "Credit", "Balance"),
                strict=True,
            ):
                bank.insert_text((x, 180), title)
            running = 17500
            for index, (day, narration, amount) in enumerate(case_entries, 1):
                running += amount
                row = (
                    f"{day:02}/{month:02}/2026",
                    narration,
                    f"{-amount:,.2f}" if amount < 0 else "-",
                    f"{amount:,.2f}" if amount > 0 else "-",
                    f"{running:,.2f}",
                )
                for x, value in zip((30, 120, 342, 432, 515), row, strict=True):
                    bank.insert_text((x, 180 + index * 30), value, fontsize=10)
            printed_closing = july_reported_closing if month == 7 else 17500
            bank.insert_text((30, 460), f"Closing balance: {printed_closing:,.2f}")
            for y, caption in enumerate(
                (
                    "Salary slip",
                    "Employee: Audit Applicant 17",
                    f"Pay month: 2026-{month:02}",
                    "Gross earnings: 65,500.00",
                    "Total deductions: 4,000.00",
                    "Net pay: 61,500.00",
                ),
                start=1,
            ):
                slip.insert_text((30, y * 45), caption)
            for page in (bank, slip):
                page.insert_text((30, 720), "SYNTHETIC SAMPLE")
        return {
            "audit-ledger.pdf": ledger.tobytes(),
            "audit-salary.pdf": payslips.tobytes(),
        }


def reference():
    """Compute the reference from the ledger calendar and an explicit discounted sum."""
    paise = Decimal("0.01")
    discount = 1 / (1 + Decimal("0.0075"))
    factor = sum(discount**month for month in range(1, 25))
    proposed = (Decimal(237000) / factor).quantize(paise, rounding=ROUND_HALF_UP)
    # Each salary remains through day 21 (20 days), and the sweep restores
    # opening balance on day 22. Other movements reduce the same surplus.
    movement_days = 3 * (61500 * 20 - 7650 * 17 - 8000 * 15 - 2000 * 9) - 350 * 3
    return {
        "income": 61500,
        "existing_emi": 7650,
        "average_balance": float(
            (17500 + Decimal(movement_days) / 92).quantize(
                paise, rounding=ROUND_HALF_UP
            )
        ),
        "bounces": 1,
        "proposed_emi": float(proposed),
        "foir": float(
            ((7650 + proposed) * 100 / 61500).quantize(paise, rounding=ROUND_HALF_UP)
        ),
        "eligible_principal": float(
            ((30750 - 7650) * factor).quantize(paise, rounding=ROUND_DOWN)
        ),
        "mismatch_pct": 0,
    }


def test_unseen_returns_and_a_failed_balance_reconcile_from_the_source():
    raw_files = ledger_pdfs(july_reported_closing=18500)
    docs, images = read_files(list(raw_files.items()))
    assert not images
    classifications = {
        "NORTHSTAR PAYROLL": "salary",
        "MOTOR FINANCE EMI": "emi",
        "RENT PAYMENT": "other",
        "GROCERY MARKET": "other",
        "PAYMENT RETURN FEE": "bounce",
        "TRANSFER TO OWN SAVINGS": "transfer",
    }
    gold = {
        row["id"]: classifications[row["description"]]
        for doc in docs
        for record in doc["records"]
        for row in record.get("rows", [])
    }
    result = assess(docs, gold, TERMS)
    assert result["decision"] == "Refer"
    assert any(
        "Closing balance for 2026-07 does not reconcile" in issue
        for issue in result["issues"]
    ), result["issues"]
    assert result["facts"]["bounces"]["value"] == 1
    assert result["facts"]["average_balance"]["value"] == reference()["average_balance"]
    assert next(r for r in result["rules"] if r["id"] == "POL-008")["status"] == "fail"

    partial = assess(docs[:1], gold, TERMS)
    assert partial["decision"] == "Refer"
    assert partial["facts"]["income"]["value"] is None
    assert next(r for r in partial["rules"] if r["id"] == "POL-006")["status"] == "fail"


def verify_case(client, provider):
    # A new fictional reference avoids serving a cached result when the public
    # test is run more than once against the same deployment.
    raw_files = ledger_pdfs(inference_tag=uuid4().hex[:8])
    response = client.post(
        "/api/cases",
        data=TERMS,
        files=[
            ("files", (name, content, "application/pdf"))
            for name, content in raw_files.items()
        ],
    )
    assert response.status_code == 201, response.text[:300]
    case = response.json()
    original = case["versions"][0]
    path = "/api/cases/" + case["id"]
    if isinstance(provider, str):
        assert original["provider"] == provider
    else:
        assert original["provider"] in provider, original["provider"]
    assert original["input_tokens"] > 0
    assert original["result"]["decision"] == "Approve", original["result"]
    facts = original["result"]["facts"]
    assert {k: v["value"] for k, v in facts.items()} == reference()
    assert [r["id"] for r in original["result"]["rules"]] == [
        f"POL-{n:03}" for n in range(1, 10)
    ]
    assert {r["status"] for r in original["result"]["rules"]} == {"pass"}
    assert "credit officer" in original["result"]["note"]
    linked = {span["id"]: span for doc in case["documents"] for span in doc["spans"]}
    for key in (
        "income",
        "existing_emi",
        "average_balance",
        "bounces",
        "foir",
        "eligible_principal",
        "mismatch_pct",
    ):
        assert facts[key]["sources"]
        assert all(i in linked for i in facts[key]["sources"])
    assert all("61,500.00" in linked[i]["text"] for i in facts["income"]["sources"])
    assert all(
        "7,650.00" in linked[i]["text"] for i in facts["existing_emi"]["sources"]
    )
    for doc in case["documents"]:
        source = client.get(f"{path}/documents/{doc['doc_id']}")
        assert source.content == raw_files[doc["filename"]]
        with pymupdf.open(stream=source.content, filetype="pdf") as original_pdf:
            for fact, amount in (("income", "61,500.00"), ("existing_emi", "7,650.00")):
                for key in facts[fact]["sources"]:
                    span = linked[key]
                    if span["doc_id"] != doc["doc_id"]:
                        continue
                    page = original_pdf[span["page"] - 1]
                    x0, y0, x1, y1 = span["bbox"]
                    width, height = page.rect.width, page.rect.height
                    crop = pymupdf.Rect(
                        x0 * width - 1, y0 * height - 1, x1 * width + 1, y1 * height + 1
                    )
                    assert amount in page.get_textbox(crop)

    key = facts["existing_emi"]["sources"][0]
    revision = {
        "version": 1,
        "row_id": key,
        "label": "uncertain",
        "reason": "Recheck the debit against the financing schedule",
    }
    updated = client.post(path + "/corrections", json=revision)
    assert updated.status_code == 200
    revised = updated.json()["versions"]
    assert revised[0] == original and revised[1]["result"]["decision"] == "Refer"
    assert revised[1]["result"]["facts"]["foir"]["value"] is None
    assert client.post(path + "/corrections", json=revision).status_code == 409
    restored = client.post(
        path + "/corrections",
        json={
            **revision,
            "version": 2,
            "label": "emi",
            "reason": "Verified motor finance installment",
        },
    )
    assert restored.status_code == 200
    current = client.get(path).json()["versions"]
    assert current[0] == original and current[2]["result"] == original["result"]


@pytest.mark.skipif(
    os.getenv("LIVE_INFERENCE") != "1", reason="Consumes a cloud request"
)
@pytest.mark.parametrize("provider", ["groq", "gemini"])
def test_unseen_loan_with_real_provider(tmp_path, provider):
    selection = [p for p in configured() if p.name == provider]
    assert selection, f"Missing {provider} credentials"
    with TestClient(create_app(tmp_path, Router(selection), "")) as client:
        verify_case(client, provider)


@pytest.mark.skipif(
    not os.getenv("CREDITLENS_PUBLIC_AUDIT_URL"),
    reason="Writes a fictional hosted audit case",
)
def test_public_unseen_loan():
    with httpx.Client(
        base_url=os.environ["CREDITLENS_PUBLIC_AUDIT_URL"],
        auth=("reviewer", os.environ["CREDITLENS_REVIEW_PASSWORD"]),
        timeout=90,
    ) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        # The hosted primary is configurable (Gemini by default, Groq as fallback).
        verify_case(client, {"gemini", "groq"} & set(health["providers"]))
