"""QA-26: a recurring mandate debit that is not labelled EMI needs review."""

from calendar import monthrange

import pytest

from backend.engine import assess


def build(memos, label, amounts=(7400, 7400, 7400), net=60000):
    """Three clean months. memos and amounts give the mandate debit for each month."""
    terms = {"principal": 200000, "annual_rate": 12, "months": 36,
             "application_date": "2026-10-01"}
    records, labels = [], {}
    for index, month in enumerate((7, 8, 9)):
        prefix = f"2026-{month:02}"
        records.append({"kind": "slip", "applicant": "Sample", "month": prefix,
                        "net": net, "sources": {"net": prefix + "-net"}})
        debit = -amounts[index]
        entries = [
            (3, "NEFT CREDIT EMPLOYER", net, "salary"),
            (6, memos[index], debit, label),
            (9, "HOUSE RENT", -12000, "other"),
            (20, "TRANSFER TO OWN SAVINGS", -(net + debit - 12000), "transfer"),
        ]
        rows, balance = [], 9000
        for i, (day, memo, amount, kind) in enumerate(entries):
            balance += amount
            row_id = f"{prefix}-r{i}"
            labels[row_id] = kind
            rows.append({"id": row_id, "date": f"{prefix}-{day:02}", "description": memo,
                         "amount": amount, "balance": balance})
        records.append({"kind": "statement", "applicant": "Sample", "month": prefix,
                        "start": prefix + "-01", "end": f"{prefix}-{monthrange(2026, month)[1]}",
                        "opening": 9000, "closing": 9000, "rows": rows,
                        "sources": {"opening": prefix + "-o", "closing": prefix + "-c"}})
    ids = list(labels) + [ref for r in records for ref in r["sources"].values()]
    return [{"records": records, "spans": [{"id": k} for k in ids]}], labels, terms


def same(memo):
    return (memo, memo, memo)


def rule(result, key):
    return next(r for r in result["rules"] if r["id"] == key)


# Invented memos: a mandate marker and a payee code, but no loan or lender word.
HIDDEN = [
    same("NACH DR ZX9Q 0045"),
    ("NACH-DR-QRLX-0045", "NACH-DR-QRLX-0046", "NACH-DR-QRLX-0047"),
    same("ACH/DR/PELICAN/0917"),
    same("ECS DR MORIVA 22"),
    same("E-MANDATE KESTREL"),
    same("SI DR BLUEOAK 881"),
    ("AUTO DEBIT NORVANE 01", "AUTO DEBIT NORVANE 02", "AUTO DEBIT NORVANE 03"),
]


@pytest.mark.parametrize("memos", HIDDEN)
@pytest.mark.parametrize("label", ["transfer", "other", "subscription"])
def test_recurring_mandate_debit_needs_review(memos, label):
    baseline = assess(*build(memos, "emi"))
    assert baseline["decision"] == "Approve", baseline["issues"]
    result = assess(*build(memos, label))
    assert result["decision"] == "Refer"
    assert rule(result, "POL-008")["status"] == "fail"
    assert result["facts"]["existing_emi"]["value"] is None  # never silently 0
    assert any("Recurring mandate debit" in i for i in result["issues"])
    # It never creates an EMI label or an EMI amount.
    assert result["facts"]["foir"]["value"] is None


@pytest.mark.parametrize(
    "memos",
    [
        same("ACH DR SIP MUTUAL FUND 0021"),
        same("NACH DR LIFE INSURANCE PREMIUM 77"),
        same("ECS GYM MEMBERSHIP 09"),
        same("SI OTT STREAMING PLAN"),
        same("AUTO DEBIT RECURRING DEPOSIT 4"),
        same("NACH HOUSING SOCIETY MAINTENANCE"),
    ],
)
def test_ordinary_recurring_mandates_do_not_flag(memos):
    assert assess(*build(memos, "other"))["decision"] == "Approve"


def test_amount_or_payee_must_recur_every_month():
    varied = assess(*build(same("NACH DR ZX9Q 0045"), "other", amounts=(7400, 7400, 7399)))
    assert not any("Recurring mandate debit" in i for i in varied["issues"])
    changed = ("NACH DR ZX9Q 1", "NACH DR ZX9Q 2", "NACH DR WRENFOLD 3")
    result = assess(*build(changed, "other"))
    assert not any("Recurring mandate debit" in i for i in result["issues"])


def test_reviewed_label_is_respected():
    docs, labels, terms = build(same("NACH DR ZX9Q 0045"), "other")
    docs[0]["reviewed"] = [k for k in labels if k.endswith("-r1")]
    assert assess(docs, labels, terms)["decision"] == "Approve"


def test_lender_hints_after_a_mandate():
    for memo in ("NACH-DR-QRLX-TW-0045", "ACH/DR/ORBIT CREDIT/0417"):
        docs, labels, terms = build(("HOUSE RENT",) * 3, "other")
        row = docs[0]["records"][1]["rows"][1]
        row["description"] = memo
        assert any("classification" in i for i in assess(docs, labels, terms)["issues"])
