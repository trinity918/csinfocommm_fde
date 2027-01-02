"""C-8: every figure carries its numeric substitution, computed in code from the
same Decimals, and borderline passes are flagged for display only."""

import json
from pathlib import Path

import pytest

from backend.documents import extract
from backend.engine import assess

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "evaluation" / "truth.json").read_text(encoding="utf8"))


def gold(sample, policy="1.0", **changes):
    folder = ROOT / "data" / "samples" / sample
    docs = [
        extract(p.read_bytes(), p.stem, p.name)
        for p in sorted(folder.glob("*.pdf"))
        if sample != "C12" or p.stem == "statement"
    ]
    terms = {**json.loads((folder / "terms.json").read_text()), **changes}
    ids = [r["id"] for d in docs for rec in d["records"] for r in rec.get("rows", [])]
    labels = dict(zip(ids, GOLD[sample]["labels"], strict=True))
    return assess(docs, labels, terms, policy)


def test_foir_working_substitutes_the_numbers():
    facts = gold("C01")["facts"]
    assert facts["foir"]["working"] == (
        "100 × (₹8,500.00 + ₹14,122.04) ÷ ₹68,000.00 = 33.27%; limit 50%"
    )
    assert facts["income"]["working"] == (
        "Median of ₹68,000.00 (2026-07), ₹68,000.00 (2026-08), ₹68,000.00 (2026-09) = ₹68,000.00"
    )
    assert facts["existing_emi"]["working"].endswith("= ₹8,500.00 a month")
    assert "÷" in facts["average_balance"]["working"]
    assert facts["proposed_emi"]["working"].endswith("= ₹14,122.04")


def test_indian_digit_grouping_in_working():
    facts = gold("C02")["facts"]
    assert "₹2,20,000.00" in facts["proposed_emi"]["working"]


def test_unknown_figures_have_no_working():
    facts = gold("C12")["facts"]  # no slips: income unknown
    assert facts["income"]["value"] is None and facts["income"]["working"] is None
    assert facts["foir"]["working"] is None


def test_borderline_passes_are_flagged_and_failures_are_not():
    c01 = {r["id"]: r for r in gold("C01")["rules"]}
    assert all(r["borderline"] is False for r in c01.values())
    c02 = gold("C02")
    offer = c02["counter_offer"]["max_principal"]
    at_cap = {r["id"]: r for r in gold("C02", principal=offer["principal"])["rules"]}
    assert at_cap["POL-002"]["status"] == "pass" and at_cap["POL-002"]["borderline"] is True
    failed = {r["id"]: r for r in c02["rules"]}
    assert failed["POL-002"]["status"] == "fail" and failed["POL-002"]["borderline"] is False


@pytest.mark.parametrize("months, expected", [(6, True), (60, True), (24, False)])
def test_tenure_at_the_policy_limit_is_borderline(months, expected):
    rules = {r["id"]: r for r in gold("C01", months=months)["rules"]}
    assert rules["POL-009"]["borderline"] is expected


@pytest.mark.parametrize("sample", [s for s in GOLD if s != "C12"])
def test_ceiling_can_be_re_derived_from_its_working(sample):
    """QA2-12: the shown budget is the floored one, and flooring the shown
    product gives the shown ceiling."""
    import re
    from decimal import ROUND_DOWN, Decimal

    fact = gold(sample)["facts"]["eligible_principal"]
    if fact["value"] is None:
        # No ceiling without income and existing EMIs, so no working either.
        assert fact["working"] is None
        return
    amounts = [Decimal(a.replace(",", "")) for a in re.findall(r"₹([\d,]+\.\d+)", fact["working"])]
    income, existing, budget, budget_again, product, ceiling = amounts
    assert budget == budget_again
    cap = 50
    assert budget == max(Decimal(0), income * cap / 100 - existing).quantize(Decimal("0.01"), ROUND_DOWN)
    assert product.quantize(Decimal("0.01"), ROUND_DOWN) == ceiling == Decimal(str(fact["value"]))


def test_foir_working_never_prints_a_comparison_sign():
    """QA2-13: at the cap the working shows four decimals instead of "= >"."""
    offer = gold("C02")["counter_offer"]["max_principal"]
    foir = gold("C02", principal=offer["principal"] + 1)["facts"]["foir"]["working"]
    assert "= >" not in foir and "= <" not in foir
    assert "(above the 50% limit)" in foir
