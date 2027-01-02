"""Independent QA: every number inside the engine's `working` strings must
reproduce when a reader redoes the arithmetic. The arithmetic here is written
from docs/policy.md; only the strings come from the engine."""

import json
import re
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

import pytest

from backend.engine import assess
from backend.pipeline import read_files

ROOT = Path(__file__).resolve().parents[1]
TRUTH = json.loads((ROOT / "evaluation" / "truth.json").read_text(encoding="utf8"))
PAISE = Decimal("0.01")
MONEY = r"−?₹[\d,]+\.\d{2,4}"
TEXT_SAMPLES = [f"C{n:02}" for n in range(1, 12)]  # C12 needs OCR


def rupees(text):
    return Decimal(text.replace("₹", "").replace(",", "").replace("−", "-"))


def factor(rate, months):
    with localcontext() as ctx:
        ctx.prec = 60
        rate = Decimal(str(rate))
        if not rate:
            return Decimal(months)
        r = rate / 1200
        return (1 - (1 + r) ** -months) / r


def half_up(value):
    return Decimal(value).quantize(PAISE, ROUND_HALF_UP)


@pytest.fixture(scope="module", params=TEXT_SAMPLES)
def sample(request):
    folder = ROOT / "data" / "samples" / request.param
    terms = json.loads((folder / "terms.json").read_text(encoding="utf8"))
    docs, _ = read_files([(n, (folder / n).read_bytes()) for n in ("statement.pdf", "salary.pdf")])
    rows = [r for d in docs for rec in d["records"] for r in rec.get("rows", [])]
    labels = dict(zip((r["id"] for r in rows), TRUTH[request.param]["labels"], strict=True))
    return terms, assess(docs, labels, terms)


def test_foir_working_reproduces(sample):
    _, result = sample
    fact = result["facts"]["foir"]
    if fact["value"] is None:
        assert fact.get("working") is None
        return
    existing, proposed, income = map(rupees, re.findall(MONEY, fact["working"]))
    exact = 100 * (existing + proposed) / income
    assert half_up(exact) == Decimal(str(fact["value"]))


def test_proposed_emi_working_reproduces(sample):
    terms, result = sample
    fact = result["facts"]["proposed_emi"]
    amounts = [rupees(x) for x in re.findall(MONEY, fact["working"])]
    principal, shown = amounts[0], amounts[-1]
    assert principal == Decimal(str(terms["principal"]))
    assert half_up(principal / factor(terms["annual_rate"], terms["months"])) == shown
    assert shown == Decimal(str(fact["value"]))


def test_eligible_principal_working_reproduces(sample):
    terms, result = sample
    fact = result["facts"]["eligible_principal"]
    if fact["value"] is None:
        assert fact.get("working") is None
        return
    figures = re.findall(MONEY, fact["working"])
    income, existing, budget, again, product, ceiling = map(rupees, figures)
    # The budget is floored to paise before it is multiplied (docs/policy.md).
    assert budget == again == max(Decimal(0), income * 50 / 100 - existing).quantize(
        PAISE, ROUND_DOWN
    )
    # The shown unrounded product is budget × the true annuity factor, cut to the
    # precision shown; flooring it gives the ceiling, which is the fact value.
    places = Decimal(1).scaleb(-len(figures[4].split(".")[1]))
    assert (budget * factor(terms["annual_rate"], terms["months"])).quantize(
        places, ROUND_DOWN
    ) == product
    assert product.quantize(PAISE, ROUND_DOWN) == ceiling == Decimal(str(fact["value"]))
