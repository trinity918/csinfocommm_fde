"""Item 6: deterministic FOIR counter-offer, additive to the assessment."""

import json
import os
import shutil
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

import pytest

import backend.engine as engine
from backend.documents import extract
from backend.engine import assess, counter_offer, emi

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "evaluation" / "truth.json").read_text())


def test_policy_worked_example():
    strict = counter_offer(30000, 5000, 240000, 0, 24, 45, (6, 60), [])
    assert strict["available"] and strict["needed"]
    assert strict["max_principal"] == {"principal": 204000.0, "months": 24, "emi": 8500.0, "foir": 45.0}
    assert strict["min_months"] == {"months": 29, "principal": 240000.0, "emi": 8275.86, "foir": 44.25}
    reference = counter_offer(30000, 5000, 240000, 0, 24, 50, (6, 60), [])
    assert reference["needed"] is False
    assert reference["min_months"]["months"] == 24


@pytest.mark.parametrize("rate", [0, 9, 12, 18.5])
@pytest.mark.parametrize("months", [6, 24, 60])
def test_options_are_tight_and_within_cap(rate, months):
    income, existing, cap = Decimal(41000), Decimal(6200), 45
    offer = counter_offer(income, existing, 900000, rate, months, cap, (6, 60), [])
    top = offer["max_principal"]
    assert (existing + emi(top["principal"], rate, months)) * 100 / income <= cap
    assert (existing + emi(Decimal(str(top["principal"])) + 1, rate, months)) * 100 / income > cap
    shortest = offer["min_months"]
    if shortest:
        assert (existing + emi(900000, rate, shortest["months"])) * 100 / income <= cap
        if shortest["months"] > 6:
            assert (existing + emi(900000, rate, shortest["months"] - 1)) * 100 / income > cap


def test_unknown_inputs_and_impossible_terms():
    assert counter_offer(None, 0, 1000, 10, 24, 50, (6, 60), [])["available"] is False
    assert counter_offer(30000, None, 1000, 10, 24, 50, (6, 60), [])["reason"]
    none = counter_offer(30000, 16000, 10_000_000, 12, 24, 50, (6, 60), [])
    assert none["max_principal"] is None and none["min_months"] is None and none["reason"]
    outside = counter_offer(30000, 0, 100000, 12, 72, 50, (6, 60), [])
    assert outside["max_principal"] is None and 6 <= outside["min_months"]["months"] <= 60


@pytest.mark.parametrize("applicant", sorted(GOLD))
def test_counter_offer_never_changes_decision_rules_or_facts(applicant, monkeypatch):
    if applicant == "C12" and not shutil.which(os.getenv("TESSERACT_CMD", "tesseract")):
        pytest.skip("Tesseract required for the scanned slip")
    folder = ROOT / "data" / "samples" / applicant
    documents = [extract(p.read_bytes(), p.stem, p.name) for p in sorted(folder.glob("*.pdf"))]
    terms = json.loads((folder / "terms.json").read_text())
    ids = [row["id"] for d in documents for rec in d["records"] for row in rec.get("rows", [])]
    labels = dict(zip(ids, GOLD[applicant]["labels"], strict=True))
    with_offer = assess(deepcopy(documents), labels, terms)
    monkeypatch.setattr(engine, "counter_offer", lambda *a, **k: None)
    without = assess(deepcopy(documents), labels, terms)
    offer = with_offer.pop("counter_offer")
    without.pop("counter_offer")
    assert with_offer == without
    assert with_offer["decision"] == GOLD[applicant]["decision"]
    foir_rule = next(r for r in with_offer["rules"] if r["id"] == "POL-002")
    if foir_rule["status"] == "fail":
        assert offer["needed"]
    if offer["available"]:
        assert offer["max_principal"]["principal"] == with_offer["facts"]["eligible_principal"]["value"]
