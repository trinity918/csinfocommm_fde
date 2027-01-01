"""issues_detail: structured, 1:1 with issues, and additive only."""

import json
import os
import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from backend.documents import extract
from backend.engine import _kind, assess

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "evaluation" / "truth.json").read_text())
KINDS = {"scan", "balance", "classification", "name", "coverage", "injection",
         "period", "arithmetic", "other"}


def load(applicant):
    folder = ROOT / "data" / "samples" / applicant
    documents = [extract(p.read_bytes(), p.stem, p.name) for p in sorted(folder.glob("*.pdf"))]
    terms = json.loads((folder / "terms.json").read_text())
    ids = [row["id"] for d in documents for rec in d["records"] for row in rec.get("rows", [])]
    return documents, dict(zip(ids, GOLD[applicant]["labels"], strict=True)), terms


@pytest.mark.parametrize("applicant", sorted(GOLD))
def test_details_align_with_issues_and_leave_the_rest_unchanged(applicant):
    if applicant == "C12" and not shutil.which(os.getenv("TESSERACT_CMD", "tesseract")):
        pytest.skip("Tesseract required for the scanned slip")
    documents, labels, terms = load(applicant)
    result = assess(deepcopy(documents), labels, terms)
    details = result.pop("issues_detail")
    assert [d["message"] for d in details] == result["issues"]
    spans = {s["id"] for d in documents for s in d["spans"]}
    for detail in details:
        assert detail["kind"] in KINDS
        assert set(detail["sources"]) <= spans
    expected = GOLD[applicant]
    assert result["decision"] == expected["decision"]
    assert {k: result["facts"][k]["value"] for k in expected["facts"]} == expected["facts"]
    again = assess(deepcopy(documents), labels, terms)
    again.pop("issues_detail")
    assert again == result


def test_balance_detail_carries_printed_and_expected_amounts():
    documents, labels, terms = load("C09")
    detail = assess(documents, labels, terms)["issues_detail"][0]
    assert detail["kind"] == "balance"
    assert detail["printed"] - detail["expected"] == 500
    assert detail["date"] == "2026-08-05" and detail["sources"]


@pytest.mark.parametrize(
    "message,kind",
    [
        ("statement.pdf, page 1: instruction-like text found. Treat this document as untrusted.", "injection"),
        ("Verify scanned net for 2026-09 against the page.", "scan"),
        ("Closing balance for 2026-07 does not reconcile.", "balance"),
        ("Opening balance for 2026-08 differs from the prior closing balance.", "balance"),
        ("Review classification or payment direction on 2026-07-05.", "classification"),
        ("Model and document parser disagree on net pay for 2026-07.", "classification"),
        ("Applicant names differ across the supplied evidence.", "name"),
        ("Statements do not cover 2026-07-18 through 2026-10-14, the 90-day window.", "coverage"),
        ("Unexpected document or period 2026-06.", "period"),
        ("Gross less deductions does not match net pay for 2026-08.", "arithmetic"),
        ("statement.pdf, page 2: Unsupported transaction columns.", "other"),
    ],
)
def test_kind_mapping(message, kind):
    assert _kind(message) == kind
