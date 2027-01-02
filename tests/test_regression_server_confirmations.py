"""Confirmations shown in the interface are also enforced by the API, so a direct
client cannot supersede a deviation approval silently or save placeholder text."""

from tests.test_regression_approved_terms import (  # noqa: F401  (fixtures)
    RATIONALE,
    answers,
    client,
    decide,
    upload,
)


def first_transaction(case):
    labels = case["versions"][-1]["labels"]
    return {"id": next(r for r, label in labels.items() if label == "other")}


def test_superseding_a_deviation_approval_needs_confirmation(client):
    case = upload(client, "C02")
    recorded = decide(
        client, case, final_decision="approve", rationale=RATIONALE, deviation_acknowledged=True
    )
    assert recorded.status_code == 201, recorded.text
    row = first_transaction(case)
    edit = {"version": 1, "row_id": row["id"], "label": "subscription", "reason": "Monthly plan."}
    blocked = client.post(f"/api/cases/{case['id']}/corrections", json=edit)
    assert blocked.status_code == 422
    assert "policy-deviation approval" in blocked.json()["detail"]
    allowed = client.post(
        f"/api/cases/{case['id']}/corrections", json={**edit, "supersede_acknowledged": True}
    )
    assert allowed.status_code == 200, allowed.text
    status = next(c for c in client.get("/api/cases").json() if c["id"] == case["id"])
    assert status["decision_status"] == "superseded"
    assert status["deviation_history"] is True


def test_corrections_without_a_deviation_need_no_confirmation(client):
    case = upload(client, "C01")
    row = first_transaction(case)
    edit = {"version": 1, "row_id": row["id"], "label": "subscription", "reason": "Monthly plan."}
    assert client.post(f"/api/cases/{case['id']}/corrections", json=edit).status_code == 200


def test_placeholder_rationale_is_refused(client):
    case = upload(client, "C09")
    response = decide(
        client,
        case,
        final_decision="refer",
        rationale="Refer for document verification: [describe what does not reconcile].",
    )
    assert response.status_code == 422
    assert "bracketed text" in response.json()["detail"]
