import json
import os
import shutil
from calendar import monthrange
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from backend.documents import extract
from backend.engine import affordability, assess, emi, load_policy


def test_interest_and_zero_rate():
    assert emi(100_000, 12, 12) == Decimal("8884.88")
    assert emi(240_000, 0, 24) == 10_000
    assert emi("1.01", 0, 2) == Decimal("0.51")


@pytest.mark.parametrize(
    "inputs",
    [
        (0, 12, 12),
        (-1, 12, 12),
        (1, -1, 12),
        (1, 12, 0),
        (1, 12, 1.5),
        ("NaN", 12, 12),
        (10.001, 12, 12),
    ],
)
def test_invalid_terms(inputs):
    with pytest.raises(ValueError):
        emi(*inputs)


def test_capacity_and_policy_selection():
    v1 = load_policy("1.0")["POL-002"]["max"]
    v2 = load_policy("2.0")["POL-002"]["max"]
    assert affordability(30_000, 5000, 10_000, 0, 24, v1) == (50, 240_000)
    assert affordability(30_000, 5000, 10_000, 0, 24, v2) == (50, 204_000)
    assert affordability(30_000, 20_000, 10_000, 12, 24, v1) == (100, 0)
    with pytest.raises(ValueError):
        affordability(0, 0, 1, 12, 24, v1)
    with pytest.raises(ValueError):
        load_policy("../1.0")


def test_inverse_emi_stays_inside_cap():
    foir, limit = affordability(30_000, 5000, "10000.01", 12, 24, 50)
    assert foir > 50
    assert emi(limit, 12, 24) <= 10_000


@given(st.integers(1, 10_000_000), st.integers(0, 60), st.integers(6, 60))
def test_affordability_forward_check(budget_paise, rate, months):
    budget = Decimal(budget_paise) / 100
    _, limit = affordability(2 * budget, 0, budget, rate, months, 50)
    assert emi(limit, rate, months) <= budget


@pytest.fixture
def case():
    # Each month starts and ends at ₹5,000. Only the 3rd has ₹30,000 overnight.
    terms = {
        "principal": 240000,
        "annual_rate": 0,
        "months": 24,
        "application_date": "2026-10-01",
    }
    records, labels = [], {}
    for month in (7, 8, 9):
        prefix = f"2026-{month:02}"
        common = {"applicant": "Sample", "month": prefix}
        records.append(
            {
                **common,
                "kind": "slip",
                "net": 30000,
                "sources": {"net": prefix + "-net"},
            }
        )
        rows = []
        for day, label, amount, balance in [
            (3, "salary", 30000, 35000),
            (3, "emi", -5000, 30000),
            (4, "transfer", -25000, 5000),
        ]:
            key = prefix + "-" + label
            labels[key] = label
            rows.append(
                {
                    "id": key,
                    "date": f"{prefix}-{day:02}",
                    "amount": amount,
                    "balance": balance,
                }
            )
        records.append(
            {
                **common,
                "kind": "statement",
                "start": prefix + "-01",
                "end": f"{prefix}-{monthrange(2026, month)[1]}",
                "opening": 5000,
                "closing": 5000,
                "rows": rows,
                "sources": {"opening": prefix + "-open", "closing": prefix + "-close"},
            }
        )
    ids = list(labels) + [ref for r in records for ref in r["sources"].values()]
    return [{"records": records, "spans": [{"id": key} for key in ids]}], labels, terms


def test_boundary_policy_replay_and_provenance(case):
    original = deepcopy(case)
    result = assess(*case)
    assert result["decision"] == "Approve"
    assert result["facts"]["average_balance"]["value"] == 5815.22
    assert result["facts"]["eligible_principal"]["value"] == 240000
    assert result["facts"]["foir"]["value"] == 50
    assert result["facts"]["bounces"]["value"] == 0
    ids = {s["id"] for s in case[0][0]["spans"]}
    for name, fact in result["facts"].items():
        assert fact["sources"] or name == "proposed_emi"
        assert set(fact["sources"]) <= ids
    strict = assess(*case, policy_version="2.0")
    assert strict["decision"] == "Reject"
    assert strict["facts"]["eligible_principal"]["value"] == 204000
    assert "POL-002" in strict["note"]
    assert case == original


def test_unresolved_attention_beats_rejection_and_replay(case):
    documents, labels, terms = case
    edited = {**labels, "2026-08-emi": "uncertain"}
    first = assess(documents, edited, terms, "2.0")
    assert first["decision"] == "Refer"
    assert first["facts"]["foir"]["value"] is None
    assert assess(*case, policy_version="2.0")["decision"] == "Reject"
    assert first["decision"] == "Refer"
    documents[0]["records"][1]["rows"][1]["balance"] += 1
    assert assess(*case, policy_version="2.0")["decision"] == "Refer"


def test_missing_statement_never_implies_zero(case):
    case[0][0]["records"].pop(3)
    result = assess(*case)
    assert result["decision"] == "Refer"
    for name in (
        "existing_emi",
        "average_balance",
        "bounces",
        "foir",
        "eligible_principal",
    ):
        assert result["facts"][name]["value"] is None
    assert result["rules"][5]["status"] == "fail"


def test_wrong_name_duplicate_and_incomplete_window(case):
    documents, labels, terms = case
    assert (
        assess(documents, labels, {**terms, "name": "Another"})["decision"] == "Refer"
    )
    later = assess(documents, labels, {**terms, "application_date": "2026-10-02"})
    assert later["facts"]["bounces"]["value"] is None
    assert later["decision"] == "Refer"
    documents[0]["records"].append(documents[0]["records"][0])
    assert assess(*case)["decision"] == "Refer"


def test_ocr_requires_explicit_verification(case):
    doc = case[0][0]
    span = next(s for s in doc["spans"] if s["id"] == "2026-07-net")
    span["ocr"] = True
    assert assess(*case)["decision"] == "Refer"
    doc["verified"] = [span["id"]]
    assert assess(*case)["decision"] == "Approve"
    doc["records"][0]["net"] = 20000
    result = assess(*case)
    assert result["decision"] == "Refer"
    assert result["rules"][4]["status"] == "fail"


def test_returns_and_ambiguous_emi(case):
    case[1]["2026-07-transfer"] = "bounce"
    assert assess(*case)["decision"] == "Approve"
    case[1]["2026-08-transfer"] = "bounce"
    assert assess(*case)["decision"] == "Reject"
    case[1]["2026-09-emi"] = "other"
    # ENG-3: two verified returns still reject; the ambiguous EMI is listed as unknown.
    result = assess(*case)
    assert result["decision"] == "Reject"
    assert result["rules"][1]["status"] == "unknown"
    assert "Unknown: POL-002" in result["note"]


@pytest.mark.parametrize("label", ["salary", "invalid", "uncertain", None])
def test_invalid_debit_classification(case, label):
    case[1]["2026-09-transfer"] = label
    result = assess(*case)
    assert result["decision"] == "Refer"
    assert result["rules"][7]["status"] == "fail"


def test_obvious_contradiction_needs_documented_review(case):
    doc = case[0][0]
    for statement in doc["records"][1::2]:
        row = statement["rows"][1]
        row["description"] = "EMI CAR LOAN"
        case[1][row["id"]] = "other"
    assert assess(*case)["decision"] == "Refer"
    doc["reviewed"] = [r["rows"][1]["id"] for r in doc["records"][1::2]]
    assert assess(*case)["decision"] == "Approve"
    doc["records"][1]["rows"][2]["description"] = "NACH RETURN CHARGE"
    assert assess(*case)["decision"] == "Refer"


def test_missing_sources_and_broken_slip_equation(case):
    doc = case[0][0]
    doc["records"][0].update(gross=34000, deductions=4001)
    assert assess(*case)["decision"] == "Refer"
    doc["records"][0]["deductions"] = 4000
    assert assess(*case)["decision"] == "Approve"
    doc["spans"].pop()
    assert assess(*case)["decision"] == "Refer"


def test_supplemental_statement_updates_window_only(case):
    docs, labels, terms = case
    terms["application_date"] = "2026-10-05"
    assert assess(*case)["decision"] == "Refer"
    docs[0]["spans"].extend({"id": k} for k in ["new", "start", "end"])
    docs[0]["records"].append(
        {
            "kind": "statement",
            "applicant": "Sample",
            "month": "2026-10",
            "start": "2026-10-01",
            "end": "2026-10-04",
            "sources": {"opening": "start", "closing": "end"},
            "opening": 5000,
            "closing": 4900,
            "rows": [
                {"id": "new", "amount": -100, "balance": 4900, "date": "2026-10-03"}
            ],
        }
    )
    labels["new"] = "bounce"
    result = assess(*case)
    assert result["decision"] == "Approve"
    assert result["facts"]["average_balance"]["value"] == 5815.22
    assert result["facts"]["bounces"]["value"] == 1
    assert result["facts"]["bounces"]["sources"] == ["new"]
    for key in ("average_balance", "existing_emi", "mismatch_pct"):
        assert not {"new", "start", "end"}.intersection(result["facts"][key]["sources"])
    labels["new"] = "uncertain"
    referred = assess(*case)
    assert referred["decision"] == "Refer"
    assert referred["facts"]["bounces"]["value"] is None
    assert referred["facts"]["bounces"]["sources"][-1] == "new"
    assert referred["facts"]["existing_emi"] == result["facts"]["existing_emi"]
    assert referred["facts"]["mismatch_pct"] == result["facts"]["mismatch_pct"]


def test_unrounded_ratio_changes_decision(case):
    case[2]["principal"] = 240000.24
    result = assess(*case)
    assert result["decision"] == "Reject"
    assert result["rules"][1]["observed"] == "> 50.00%"
    assert "POL-002" in result["note"]


def test_short_quarter_is_covered_by_the_inclusive_window(case):
    # ENG-2: on 2026-05-01 the window is 2026-02-01..2026-05-01, which
    # February to April statements cover without a January day.
    documents, labels, terms = case
    terms["application_date"] = "2026-05-01"
    for i, record in enumerate(documents[0]["records"]):
        month = 2 + i // 2
        prefix = f"2026-{month:02}"
        record["month"] = prefix
        if record["kind"] == "statement":
            record["start"] = prefix + "-01"
            record["end"] = f"{prefix}-{monthrange(2026, month)[1]}"
            for row in record["rows"]:
                row["date"] = prefix + row["date"][7:]
    result = assess(*case)
    assert result["decision"] == "Approve"
    assert result["facts"]["bounces"]["value"] == 0
    assert "2026-02-01" in result["facts"]["bounces"]["formula"]


def test_return_sources_obey_ninety_day_boundary(case):
    documents, labels, _ = case
    july = documents[0]["records"][1]
    labels.update({"old-return": "bounce", "old-reversal": "refund"})
    documents[0]["spans"].extend({"id": key} for key in ("old-return", "old-reversal"))
    july["rows"][:0] = [
        {"id": "old-return", "date": "2026-07-02", "amount": -100, "balance": 4900},
        {"id": "old-reversal", "date": "2026-07-02", "amount": 100, "balance": 5000},
    ]
    result = assess(*case)
    assert result["facts"]["bounces"]["value"] == 0
    assert "old-return" not in result["facts"]["bounces"]["sources"]
    assert "old-return" in result["facts"]["average_balance"]["sources"]
    for row in july["rows"][:2]:
        row["date"] = "2026-07-03"
    # ENG-2: the window is [D-89, D] = 2026-07-04..2026-10-01, so the 3rd is outside.
    assert assess(*case)["facts"]["bounces"]["value"] == 0
    moved = july["rows"][:2]
    del july["rows"][:2]
    for row, balance in zip(moved, (29900, 30000), strict=True):
        row.update(date="2026-07-04", balance=balance)
    july["rows"][2:2] = moved  # after the 3rd's salary and EMI, before the sweep
    result = assess(*case)
    assert result["facts"]["bounces"]["value"] == 1
    assert result["facts"]["bounces"]["sources"] == ["old-return"]


ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "evaluation" / "truth.json").read_text())


@pytest.mark.parametrize("applicant", GOLD)
def test_pdf_to_decision_isolating_classification_with_gold_labels(applicant):
    """Real parser + real policy. This test does not measure inference accuracy."""
    if applicant == "C12" and not shutil.which(os.getenv("TESSERACT_CMD", "tesseract")):
        pytest.skip("Tesseract required for the scanned slip")
    folder = ROOT / "data" / "samples" / applicant
    documents = [
        extract(p.read_bytes(), p.stem, p.name) for p in sorted(folder.glob("*.pdf"))
    ]
    expected = GOLD[applicant]
    terms = json.loads((folder / "terms.json").read_text())
    ids = [
        row["id"]
        for d in documents
        for rec in d["records"]
        for row in rec.get("rows", [])
    ]
    labels = dict(zip(ids, expected["labels"], strict=True))
    result = assess(documents, labels, terms)
    assert result["decision"] == expected["decision"]
    assert result["decision"] in result["note"]
    assert len(result["rules"]) == 9
    for key, value in expected["facts"].items():
        assert result["facts"][key]["value"] == value
    if applicant == "C12":
        assert len(result["issues"]) == 3
        for doc in documents:
            doc["verified"] = [s["id"] for s in doc["spans"] if s["ocr"]]
        assert assess(documents, labels, terms)["decision"] == "Approve"
