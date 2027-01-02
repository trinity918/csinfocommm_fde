"""QA2-1: a supplied document whose pages could not be read is not reported as
missing (request from the applicant) and is not counted twice in the queue.
The page's read warning stays the open item; the engine only says which
document it appears to be."""

import json
from pathlib import Path

import pytest

from backend.documents import extract
from backend.engine import assess

ROOT = Path(__file__).resolve().parents[1]
HOLDOUT = ROOT / "data" / "holdout" / "cases"


def load(case):
    folder = HOLDOUT / case
    terms = json.loads((folder / "terms.json").read_text())
    docs = [extract(p.read_bytes(), p.stem, p.name) for p in sorted(folder.glob("*.pdf"))]
    return docs, terms


@pytest.mark.parametrize(
    "case, kind, file",
    [("H16", "slip", "salary.pdf"), ("H17", "statement", "statement.pdf"), ("H18", "slip", "salary.pdf")],
)
def test_unreadable_pages_are_not_missing_documents(case, kind, file):
    docs, terms = load(case)
    result = assess(docs, {}, terms)
    assert result["missing_documents"] == []
    unreadable = result["unreadable_documents"]
    assert len(unreadable) == 3
    assert {u["kind"] for u in unreadable} == {kind}
    assert {u["file"] for u in unreadable} == {file}
    assert sorted(u["page"] for u in unreadable) == [1, 2, 3]
    # Each page's read warning is still exactly one open issue.
    warnings = [i for i in result["issues"] if i.startswith(file + ", page ")]
    assert len(warnings) == 3


def test_h17_statement_months_are_identified_from_the_failed_pages():
    docs, terms = load("H17")
    months = [u["month"] for u in assess(docs, {}, terms)["unreadable_documents"]]
    assert months == ["2026-10", "2026-11", "2026-12"]


def test_a_truly_absent_file_is_still_missing_next_to_an_unreadable_one():
    docs, terms = load("H17")
    statement_only = [d for d in docs if d["filename"] == "statement.pdf"]
    result = assess(statement_only, {}, terms)
    assert [m["kind"] for m in result["missing_documents"]] == ["slip"] * 3
    assert [u["kind"] for u in result["unreadable_documents"]] == ["statement"] * 3


def test_decisions_are_unchanged_by_the_attribution():
    for case in ("H16", "H17", "H18"):
        docs, terms = load(case)
        assert assess(docs, {}, terms)["decision"] == "Refer"


def test_single_open_item_message_is_grammatical(tmp_path):
    """QA2-3: "1 open item ... remains. Resolve it"."""
    import httpx
    from fastapi.testclient import TestClient

    from backend.inference import Provider, Router
    from backend.main import create_app
    from tests.e2e_server import provider

    router = Router([Provider("groq", "stand-in", "x")], httpx.MockTransport(provider({})))
    client = TestClient(create_app(tmp_path, router, ""))
    folder = ROOT / "data" / "samples" / "C09"  # one balance issue
    terms = json.loads((folder / "terms.json").read_text())
    case = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[("files", (n, (folder / n).read_bytes(), "application/pdf")) for n in ("statement.pdf", "salary.pdf")],
    ).json()
    assert len(case["versions"][0]["result"]["issues"]) == 1
    detail = client.post(
        f"/api/cases/{case['id']}/decision",
        json=dict(revision=1, final_decision="approve", officer="A. Officer",
                  rationale="Balance difference explained by the bank statement."),
    ).json()["detail"]
    assert "1 open item" in detail and "remains. Resolve it," in detail


def _c01_without_september_statement():
    folder = ROOT / "data" / "samples" / "C01"
    terms = json.loads((folder / "terms.json").read_text())
    docs = [extract(p.read_bytes(), p.stem, p.name) for p in sorted(folder.glob("*.pdf"))]
    statement = next(d for d in docs if d["filename"] == "statement.pdf")
    statement["records"] = [r for r in statement["records"] if r["month"] != "2026-09"]
    # A screening warning on a page that did parse.
    statement["warnings"].append(
        "statement.pdf, page 1: instruction-like text found and excluded from the model."
    )
    return docs, terms


def test_extract_always_lists_unread_pages():
    """QA2-8 (a): an empty list when every page parses."""
    folder = ROOT / "data" / "samples" / "C01"
    doc = extract((folder / "statement.pdf").read_bytes(), "d0", "statement.pdf")
    assert doc["unread"] == []


@pytest.mark.parametrize("legacy", [False, True])
def test_screening_warning_never_hides_a_missing_document(legacy):
    """QA2-8 (b, c): the absent September statement is still requested."""
    docs, terms = _c01_without_september_statement()
    if legacy:
        for doc in docs:
            doc.pop("unread", None)
    result = assess(docs, {}, terms)
    assert {"kind": "statement", "month": "2026-09"} in result["missing_documents"]
    assert result["unreadable_documents"] == []


def test_legacy_fallback_counts_only_pages_without_a_record():
    docs, terms = load("H17")
    for doc in docs:
        doc.pop("unread")
    unreadable = assess(docs, {}, terms)["unreadable_documents"]
    assert [u["page"] for u in unreadable] == [1, 2, 3]


def test_queue_reports_unreadable_pages_separately(tmp_path):
    """UX2-11: the queue can show "1 open item · 3 unreadable pages"."""
    import httpx
    from fastapi.testclient import TestClient

    from backend.inference import Provider, Router
    from backend.main import create_app
    from tests.e2e_server import provider

    router = Router([Provider("groq", "stand-in", "x")], httpx.MockTransport(provider({})))
    client = TestClient(create_app(tmp_path, router, ""))
    folder = HOLDOUT / "H17"
    terms = json.loads((folder / "terms.json").read_text())
    response = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[("files", (n, (folder / n).read_bytes(), "application/pdf")) for n in ("statement.pdf", "salary.pdf")],
    )
    assert response.status_code == 201, response.text
    [item] = client.get("/api/cases").json()
    assert item["unreadable_documents"] == 3 and item["missing_documents"] == 0
    assert item["open_items"] == len(response.json()["versions"][0]["result"]["issues"])
