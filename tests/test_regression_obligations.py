"""ENG-1: a loan debit the model mislabels must never lower FOIR silently."""

from calendar import monthrange

import pytest

from backend.engine import assess
from data.generate import FILES, MONTHS, entries


def build(memo, label, amount=-5000):
    """Three clean months with one debit whose memo and label are under test."""
    terms = {
        "principal": 120000,
        "annual_rate": 0,
        "months": 24,
        "application_date": "2026-10-01",
    }
    records, labels, spans = [], {}, []
    for month in (7, 8, 9):
        prefix = f"2026-{month:02}"
        common = {"applicant": "Sample", "month": prefix}
        records.append(
            {**common, "kind": "slip", "net": 60000, "sources": {"net": prefix + "-net"}}
        )
        rows, balance = [], 5000
        for day, key, text, value, kind in (
            (3, "salary", "NEFT CREDIT EMPLOYER", 60000, "salary"),
            (5, "debit", memo, amount, label),
            (8, "sweep", "TRANSFER TO OWN SAVINGS", -60000 - amount, "transfer"),
        ):
            balance += value
            row_id = f"{prefix}-{key}"
            labels[row_id] = kind
            rows.append(
                {
                    "id": row_id,
                    "date": f"{prefix}-{day:02}",
                    "description": text,
                    "amount": value,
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
    spans = [{"id": k} for k in labels] + [
        {"id": ref} for r in records for ref in r["sources"].values()
    ]
    return [{"records": records, "spans": spans}], labels, terms


def sample_loan_memos():
    memos = set()
    for case in FILES:
        for month in MONTHS:
            memos.update(
                memo for _, memo, amount in entries(case, month) if amount == -case.emi
            )
    return sorted(memos)


HELD_OUT = [
    "HOME LOAN INSTALLMENT",
    "EQUATED MONTHLY INSTALMENT",
    "NACH DR HDFC PERSONAL LOAN",
    "ACH D- BAJAJ FIN LTD",
    "NACH-DR-TATA CAPITAL FINANCE",
    "ECS HOUSING 00123",
    "E-MANDATE TWO WHEELER",
    "LOAN A/C REPAYMENT",
    "MORTGAGE PAYMENT",
    "STANDING INSTRUCTION VEHICLE",
]


def test_every_generator_loan_memo_is_covered():
    assert len(sample_loan_memos()) >= 5


@pytest.mark.parametrize("memo", sample_loan_memos() + HELD_OUT)
@pytest.mark.parametrize("label", ["other", "transfer", "subscription"])
def test_mislabelled_obligation_never_clean_approves(memo, label):
    baseline = assess(*build(memo, "emi"))
    assert baseline["decision"] == "Approve", baseline["issues"]
    assert baseline["facts"]["existing_emi"]["value"] == 5000
    result = assess(*build(memo, label))
    assert result["decision"] != "Approve"
    assert result["facts"]["existing_emi"]["value"] != 0
    assert any("classification" in issue for issue in result["issues"])


@pytest.mark.parametrize(
    "memo",
    [
        "HOUSE RENT",
        "POS GROCERY MARKET",
        "STREAMING SUBSCRIPTION",
        "AUTO DEBIT / SAVINGS SWEEP",
        "ACH AUTO DEBIT SIP",
        "ELECTRICITY BILL",
    ],
)
def test_ordinary_debits_are_not_flagged(memo):
    assert assess(*build(memo, "other"))["decision"] == "Approve"


def test_loan_credit_is_not_an_obligation():
    # Direction matters: a loan disbursal credited to the account is not an EMI.
    result = assess(*build("PERSONAL LOAN DISBURSAL", "refund", amount=5000))
    assert not any("classification" in issue for issue in result["issues"])


def test_reviewed_reclassification_is_respected():
    docs, labels, terms = build("ECS CAR INSTALMENT", "other")
    docs[0]["reviewed"] = [k for k in labels if k.endswith("-debit")]
    assert assess(docs, labels, terms)["decision"] == "Approve"


# QA-17: lender shorthands, mandates in either order, abbreviated instalments.
QA17 = [
    "NACH DR BAJAJ FINSERV",
    "NACH-DR-BAJAJFIN",
    "ACH D- TATA CAPITAL LTD",
    "AUTO DEBIT HDB FINANCIAL SERVICES",
    "SI HDFC BANK AUTO LN",
    "EQ MONTHLY INSTL 0042",
    "TWO WHEELER FINANCE NACH",
]


@pytest.mark.parametrize("memo", QA17)
def test_qa17_shorthand_obligations_need_review(memo):
    result = assess(*build(memo, "other"))
    assert result["decision"] != "Approve"
    assert any("classification" in issue for issue in result["issues"])


# QA-18: insurance, society and similar mandates are not credit obligations.
@pytest.mark.parametrize(
    "memo",
    [
        "ECS CAR INSURANCE RENEWAL",
        "NACH HOME INSURANCE POLICY",
        "NACH HOUSING SOCIETY MAINTENANCE",
        "NACH LIC PREMIUM",
        "SI HOME BROADBAND",
        "ACH SIP MUTUAL FUND",
    ],
)
def test_qa18_non_credit_mandates_are_not_flagged(memo):
    assert assess(*build(memo, "other"))["decision"] == "Approve"


def test_explicit_loan_word_wins_over_insurance_word():
    result = assess(*build("HOME LOAN EMI INCL INSURANCE", "other"))
    assert result["decision"] != "Approve"


def test_credit_card_bill_is_reviewed_but_not_counted():
    flagged = assess(*build("CREDIT CARD BILL PAYMENT", "other"))
    assert flagged["decision"] != "Approve"
    docs, labels, terms = build("CREDIT CARD BILL PAYMENT", "other")
    docs[0]["reviewed"] = [k for k in labels if k.endswith("-debit")]
    confirmed = assess(docs, labels, terms)
    assert confirmed["decision"] == "Approve"
    assert confirmed["facts"]["existing_emi"]["value"] == 0


# QA-19: instant transfers and cover or membership mandates are not loans.
@pytest.mark.parametrize(
    "memo",
    ["IMPS INST TRANSFER TO SELF", "AUTO DEBIT PERSONAL ACCIDENT COVER", "ECS HOME GYM MEMBERSHIP"],
)
def test_qa19_false_positives(memo):
    assert assess(*build(memo, "other"))["decision"] == "Approve"


# QA-21: the return window never starts before the evidence months, so a
# policy whose window is longer than the shortest run of months is refused.
def test_qa21_policy_window_must_fit_the_evidence_months(monkeypatch):
    import backend.engine as engine

    original = engine.yaml.safe_load

    def longer(text):
        policy = original(text)
        policy["rules"]["POL-003"]["days"] = 91
        return policy

    monkeypatch.setattr(engine.yaml, "safe_load", longer)
    with pytest.raises(ValueError, match="Return window"):
        engine.load_policy("1.0")
