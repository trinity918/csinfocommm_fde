"""Independent QA: deviation boundaries on C02 with arithmetic re-derived here
from docs/policy.md (no backend arithmetic is imported)."""

import json
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.inference import Provider, Router
from backend.main import create_app
from tests.e2e_server import _gold_answers, provider

SAMPLES = Path(__file__).resolve().parents[1] / "data" / "samples"
RATIONALE = "Approving on documented officer judgement for QA boundary checks"
PAISE = Decimal("0.01")
INCOME, EXISTING, CAP = Decimal(44000), Decimal(16500), Decimal(50)


def factor(rate, months):
    with localcontext() as ctx:
        ctx.prec = 60
        rate = Decimal(str(rate))
        if not rate:
            return Decimal(months)
        r = rate / 1200
        return (1 - (1 + r) ** -months) / r


def qa_emi(principal, rate, months):
    return (Decimal(str(principal)) / factor(rate, months)).quantize(PAISE, ROUND_HALF_UP)


def qa_ceiling(rate, months):
    budget = (INCOME * CAP / 100 - EXISTING).quantize(PAISE, ROUND_DOWN)
    return (budget * factor(rate, months)).quantize(PAISE, ROUND_DOWN)


def qa_fails(principal, rate, months):
    return (EXISTING + qa_emi(principal, rate, months)) * 100 / INCOME > CAP or not 6 <= months <= 60


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    router = Router([Provider("groq", "stand-in", "x")], httpx.MockTransport(provider(_gold_answers())))
    with pytest.MonkeyPatch.context() as env:
        env.setenv("UPLOAD_LIMIT_PER_MINUTE", "100")
        env.setenv("ANALYSES_PER_HOUR", "100")
        app = create_app(tmp_path_factory.mktemp("qa"), router, "")
    return TestClient(app)


def upload(client):
    folder = SAMPLES / "C02"
    terms = json.loads((folder / "terms.json").read_text())
    r = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[("files", (n, (folder / n).read_bytes(), "application/pdf"))
               for n in ("statement.pdf", "salary.pdf")],
    )
    assert r.status_code == 201, r.text
    return r.json()


CEILING = qa_ceiling(12, 24)
CASES = [
    (220000, 12, 24),
    (float(CEILING), 12, 24),
    (float(CEILING + 1), 12, 24),
    (220000, 12, 52),
    (220000, 12, 51),
    (float(CEILING), 11.99, 24),
    (float(CEILING), 12.01, 24),
    (220000, 0, 24),
    (50000, 12, 61),
    (50000, 12, 60),
    (20000, 12, 5),
]


def test_ceiling_is_the_documented_counter_offer():
    assert CEILING == Decimal("116838.62")
    assert qa_emi(CEILING, 12, 24) == Decimal("5500.00")


@pytest.mark.parametrize("principal,rate,months", CASES)
def test_deviation_exactly_when_a_reject_rule_fails(client, principal, rate, months):
    case = upload(client)
    expect = qa_fails(principal, rate, months)
    body = dict(revision=1, final_decision="approve", rationale=RATIONALE, officer="QA Officer",
                approved_principal=principal, approved_rate=rate, approved_months=months)
    first = client.post(f"/api/cases/{case['id']}/decision", json=body)
    if expect:
        assert first.status_code == 422 and "deviation" in first.json()["detail"]
        first = client.post(f"/api/cases/{case['id']}/decision",
                            json={**body, "deviation_acknowledged": True})
    assert first.status_code == 201, first.text
    record = first.json()["decisions"][-1]
    assert record["deviation"] is expect
    assert Decimal(str(record["approved_emi"])) == qa_emi(principal, rate, months)
    again = client.post(f"/api/cases/{case['id']}/decision", json={**body, "deviation_acknowledged": True})
    assert again.status_code == 409
    queued = next(i for i in client.get("/api/cases").json() if i["id"] == case["id"])
    assert queued["deviation"] is expect
