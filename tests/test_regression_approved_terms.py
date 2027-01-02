"""C-1 and C-9: an approval records the sanctioned terms, the server
re-assesses at them, and approving while a Reject rule still fails at those
terms is a recorded, acknowledged policy deviation."""

import json
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from backend.inference import Provider, Router
from backend.main import create_app
from tests.e2e_server import _gold_answers, provider

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"
RATIONALE = "Income verified with employer and existing loan statement reviewed."


@pytest.fixture(scope="module")
def answers():
    return _gold_answers()


@pytest.fixture
def client(tmp_path, answers):
    router = Router([Provider("groq", "stand-in", "x")], httpx.MockTransport(provider(answers)))
    return TestClient(create_app(tmp_path, router, ""))


def upload(client, sample):
    folder = SAMPLES / sample
    terms = json.loads((folder / "terms.json").read_text())
    response = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[
            ("files", (n, (folder / n).read_bytes(), "application/pdf"))
            for n in ("statement.pdf", "salary.pdf")
        ],
    )
    assert response.status_code == 201, response.text
    return response.json()


def decide(client, case, **body):
    payload = {"revision": case["versions"][-1]["number"], "officer": "A. Officer", **body}
    return client.post(f"/api/cases/{case['id']}/decision", json=payload)


def test_approving_a_verified_reject_at_requested_terms_is_an_acknowledged_deviation(client):
    case = upload(client, "C02")
    assert case["versions"][0]["result"]["decision"] == "Reject"
    blocked = decide(client, case, final_decision="approve", rationale=RATIONALE)
    assert blocked.status_code == 422
    assert "POL-002" in blocked.json()["detail"] and "deviation" in blocked.json()["detail"]
    response = decide(
        client, case, final_decision="approve", rationale=RATIONALE, deviation_acknowledged=True
    )
    assert response.status_code == 201, response.text
    record = response.json()["decisions"][0]
    terms = case["terms"]
    assert record["approved_principal"] == terms["principal"]
    assert record["approved_months"] == terms["months"]
    assert record["approved_rate"] == terms["annual_rate"]
    assert record["approved_decision"] == "reject"
    assert record["approved_foir"] > 50
    assert record["deviation"] is True
    assert record["deviation_rules"] == ["POL-002"]
    assert record["deviation_acknowledged"] is True
    [item] = client.get("/api/cases").json()
    assert item["deviation"] is True


def test_approving_at_compliant_counter_offer_terms_is_not_a_deviation(client):
    case = upload(client, "C02")
    offer = case["versions"][0]["result"]["counter_offer"]["max_principal"]
    response = decide(
        client,
        case,
        final_decision="approve",
        rationale=RATIONALE,
        approved_principal=offer["principal"],
        approved_months=offer["months"],
        approved_rate=case["terms"]["annual_rate"],
    )
    assert response.status_code == 201, response.text
    record = response.json()["decisions"][0]
    assert record["deviation"] is False and record["deviation_rules"] == []
    assert record["approved_decision"] == "approve"
    assert record["approved_foir"] <= 50
    assert record["approved_emi"] == offer["emi"]
    # Not an override: the policy draft at the approved terms is Approve. The
    # requested-terms draft is kept for the "revised terms" label.
    assert record["override"] is False and record["draft_decision"] == "reject"
    listed = client.get("/api/cases").json()[0]
    assert listed["deviation"] is False
    assert listed["approved_principal"] == offer["principal"]
    assert listed["approved_months"] == offer["months"]


def test_counter_offer_approval_needs_only_the_normal_rationale(client):
    case = upload(client, "C02")
    offer = case["versions"][0]["result"]["counter_offer"]["min_months"]
    response = decide(
        client, case, final_decision="approve", rationale="Longer tenure",
        approved_principal=offer["principal"], approved_months=offer["months"],
    )
    assert response.status_code == 201, response.text
    assert response.json()["decisions"][0]["override"] is False


def test_foir_display_keeps_the_strict_comparison(client):
    """QA2-5: one rupee over the ceiling fails POL-002 although FOIR rounds to 50.00%."""
    case = upload(client, "C02")
    offer = case["versions"][0]["result"]["counter_offer"]["max_principal"]
    response = decide(
        client, case, final_decision="approve", rationale=RATIONALE,
        approved_principal=offer["principal"] + 1, approved_months=offer["months"],
        deviation_acknowledged=True,
    )
    record = response.json()["decisions"][0]
    assert record["deviation_rules"] == ["POL-002"]
    assert record["approved_foir_display"] == "> 50.00%"


def test_invalid_terms_get_field_named_messages(client):
    """QA2-7: readable messages instead of pydantic's error list."""
    case = upload(client, "C01")
    response = decide(
        client, case, final_decision="approve", rationale="Matches draft", approved_months=0
    )
    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Approved tenure must be a whole number of months from 1 to 600."
    )


def test_approval_terms_are_validated(client):
    case = upload(client, "C01")
    for bad in (
        dict(approved_principal=0),
        dict(approved_months=0),
        dict(approved_rate=-1),
        dict(approved_months=2.5),
    ):
        response = decide(client, case, final_decision="approve", rationale="Matches draft", **bad)
        assert response.status_code == 422, bad


def test_approving_outside_the_tenure_range_is_a_deviation_on_pol_009(client):
    case = upload(client, "C01")
    body = dict(
        final_decision="approve", rationale=RATIONALE,
        approved_principal=100000, approved_months=72,
        approved_rate=case["terms"]["annual_rate"],
    )
    blocked = decide(client, case, **body)
    assert blocked.status_code == 422 and "POL-009" in blocked.json()["detail"]
    record = decide(client, case, **body, deviation_acknowledged=True).json()["decisions"][0]
    assert record["deviation_rules"] == ["POL-009"]
    assert record["approved_decision"] == "reject"


def test_approving_over_a_refer_rule_is_not_a_deviation_but_needs_a_reason(client):
    case = upload(client, "C03")  # fails POL-005, a Refer rule
    assert case["versions"][0]["result"]["decision"] == "Refer"
    short = decide(client, case, final_decision="approve", rationale="ok fine")
    assert short.status_code == 422
    response = decide(client, case, final_decision="approve", rationale=RATIONALE)
    assert response.status_code == 201, response.text
    record = response.json()["decisions"][0]
    assert record["approved_decision"] == "refer"
    assert record["deviation"] is False and record["deviation_rules"] == []
    assert record["override"] is True


def test_refer_and_reject_record_no_terms(client):
    case = upload(client, "C02")
    response = decide(
        client, case, final_decision="reject", rationale="FOIR above cap",
        approved_principal=1000, approved_months=12, approved_rate=10,
    )
    assert response.status_code == 201
    record = response.json()["decisions"][0]
    assert record["approved_principal"] is None and record["deviation"] is False


def test_decisions_stored_before_terms_existed_still_load(tmp_path, answers):
    """An older database without the new columns is migrated in place."""
    router = Router([Provider("groq", "stand-in", "x")], httpx.MockTransport(provider(answers)))
    engine = sa.create_engine(sa.URL.create("sqlite", database=str(tmp_path / "cases.sqlite")))
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE decisions (id INTEGER PRIMARY KEY AUTOINCREMENT, case_id VARCHAR NOT NULL,"
            " revision INTEGER NOT NULL, final_decision VARCHAR NOT NULL, draft_decision VARCHAR"
            " NOT NULL, override BOOLEAN NOT NULL, rationale VARCHAR NOT NULL,"
            " integrity_override_reason VARCHAR, open_issues INTEGER NOT NULL, officer VARCHAR"
            " NOT NULL, recorded_at VARCHAR NOT NULL, UNIQUE (case_id, revision))"
        )
        conn.exec_driver_sql(
            "INSERT INTO decisions (case_id, revision, final_decision, draft_decision, override,"
            " rationale, open_issues, officer, recorded_at) VALUES ('old', 1, 'approve',"
            " 'approve', 0, 'Matches draft', 0, 'B. Officer', '2026-12-01T00:00:00+00:00')"
        )
    engine.dispose()
    client = TestClient(create_app(tmp_path, router, ""))
    case = upload(client, "C01")
    assert decide(client, case, final_decision="approve", rationale="Matches draft").status_code == 201
    with sa.create_engine(sa.URL.create("sqlite", database=str(tmp_path / "cases.sqlite"))).connect() as conn:
        old = conn.exec_driver_sql(
            "SELECT approved_principal, deviation FROM decisions WHERE case_id='old'"
        ).one()
    assert old == (None, None)


def test_approved_rules_are_stored_for_the_note(client):
    """N-1: the note can show every rule at the approved terms."""
    case = upload(client, "C01")
    record = decide(
        client, case, final_decision="approve", rationale=RATIONALE,
        approved_principal=case["terms"]["principal"], approved_months=case["terms"]["months"] + 0,
    ).json()["decisions"][0]
    assert [r["id"] for r in record["approved_rules"]] == [f"POL-{n:03}" for n in range(1, 10)]
    assert all(r["status"] == "pass" for r in record["approved_rules"])


def test_a_larger_principal_needs_confirmation_and_is_flagged(client):
    """N-2: sanctioning more money than requested is confirmed and recorded."""
    case = upload(client, "C01")
    body = dict(
        final_decision="approve", rationale=RATIONALE,
        approved_principal=case["terms"]["principal"] + 10000,
        approved_months=case["terms"]["months"],
    )
    blocked = decide(client, case, **body)
    assert blocked.status_code == 422
    assert "larger than the applicant requested" in blocked.json()["detail"]
    record = decide(client, case, **body, exceeds_acknowledged=True).json()["decisions"][0]
    assert record["principal_above_request"] is True and record["tenure_above_request"] is False
    assert client.get("/api/cases").json()[0]["principal_above_request"] is True


def test_a_longer_tenure_is_noted_without_confirmation(client):
    case = upload(client, "C02")
    offer = case["versions"][0]["result"]["counter_offer"]["min_months"]
    response = decide(
        client, case, final_decision="approve", rationale="Longer tenure",
        approved_principal=offer["principal"], approved_months=offer["months"],
    )
    assert response.status_code == 201, response.text
    record = response.json()["decisions"][0]
    assert record["tenure_above_request"] is True and record["principal_above_request"] is False
    assert client.get("/api/cases").json()[0]["principal_above_request"] is False


def test_a_superseded_deviation_stays_visible_in_the_queue(client):
    """N-3: a later correction does not erase the deviation from the queue."""
    case = upload(client, "C02")
    decide(client, case, final_decision="approve", rationale=RATIONALE, deviation_acknowledged=True)
    row = next(
        r["id"] for d in case["documents"] for rec in d["records"] for r in rec.get("rows", [])
        if case["versions"][0]["labels"][r["id"]] == "other"
    )
    corrected = client.post(
        f"/api/cases/{case['id']}/corrections",
        json={
            "version": 1,
            "row_id": row,
            "label": "transfer",
            "reason": "Own account",
            "supersede_acknowledged": True,
        },
    )
    assert corrected.status_code == 200
    [item] = client.get("/api/cases").json()
    assert item["decision_status"] == "superseded"
    assert item["deviation"] is False and item["deviation_history"] is True
