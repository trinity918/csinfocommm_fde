"""Item B: generic dataset scoring, upload refusals and per-rule statuses."""

import json

import pymupdf

from evaluation.run import evaluate, score


def test_rules_issues_and_upload_refusals_are_scored():
    gold = {
        "a": {"decision": "Refer", "facts": {}, "net": [], "labels": [],
              "rules": {"POL-001": "pass", "POL-008": "fail"}, "issues": ["x"]},
        "b": {"decision": "UploadRejected", "facts": {}, "net": [], "labels": [],
              "rules": {}, "issues": ["bad file"]},
        "c": {"decision": "Approve", "facts": {}, "net": [], "labels": [],
              "rules": {"POL-001": "pass"}, "issues": []},
    }
    predictions = {
        "a": {"decision": "Refer", "rules": {"POL-001": "pass", "POL-008": "unknown"},
              "issues": ["y"]},
        "b": {"decision": "UploadRejected", "rules": {}, "issues": ["Could not read"]},
        "c": {"error": "Inference unavailable."},
    }
    report = score(gold, predictions)
    assert report["decisions"] == {"correct": 2, "total": 3, "accuracy": 0.6667}
    assert report["rule_status"] == {"correct": 1, "total": 3, "accuracy": 0.3333}
    assert report["issue_presence"]["correct"] == 2
    assert report["failures"] == 1
    assert report["cases"]["a"]["wrong_rules"] == {"POL-008": ["fail", "unknown"]}
    assert report["decision_confusion"]["Approve -> Failure"] == 1


def test_unreadable_upload_becomes_an_outcome(tmp_path):
    (tmp_path / "terms.json").write_text(json.dumps({
        "name": "X", "principal": 1000, "annual_rate": 10, "months": 12,
        "application_date": "2026-10-01",
    }))
    (tmp_path / "statement.pdf").write_bytes(b"not a pdf")
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), "SYNTHETIC SAMPLE")
        (tmp_path / "salary.pdf").write_bytes(doc.tobytes())
    result = evaluate(tmp_path, router=None)
    assert result["decision"] == "UploadRejected" and result["issues"]
