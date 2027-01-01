"""Pure scoring tests. No model calls, network, secrets or provider fixtures."""

from evaluation.run import score


def test_score_missing_cases_and_unknown_money():
    gold = {
        "a": {
            "decision": "Refer",
            "facts": {"income": None},
            "net": [2000],
            "labels": ["other"],
        },
        "b": {
            "decision": "Reject",
            "facts": {"income": None},
            "net": [9000],
            "labels": ["emi"],
        },
    }
    report = score(gold, {"a": gold["a"], "b": {"error": "unavailable"}})
    assert report["completed"] == report["failures"] == 1
    for k in ("decisions", "facts", "net_evidence", "transaction_labels"):
        assert report[k] == {"total": 2, "correct": 1, "accuracy": 0.5}
    assert report["macro_f1_supported_classes"] == 0.5
    assert report["by_class"]["emi"]["recall"] == 0
    assert report["cases"]["b"]["error"] == "unavailable"


def test_score_abstentions_confusions_and_cost_counters():
    gold = {
        "a": {
            "decision": "Approve",
            "facts": {"income": 2000},
            "net": [2000, 2000],
            "labels": ["salary", "emi", "emi", "other"],
        }
    }
    actual = {
        "a": {
            "decision": "Refer",
            "facts": {"income": 0},
            "net": [2000, None],
            "labels": ["salary", "other", "uncertain", "other"],
            "latency_ms": 700,
            "input_tokens": 20,
            "output_tokens": 14,
        }
    }
    report = score(gold, actual)
    assert report["by_class"]["other"]["precision"] == 0.5
    assert report["by_class"]["other"]["recall"] == 1
    assert report["by_class"]["uncertain"]["support"] == 0
    assert report["macro_f1_supported_classes"] == 0.5556
    assert report["transaction_labels"]["accuracy"] == 0.5
    assert report["cases"]["a"]["wrong_rows"]["3"] == ["emi", "uncertain"]
    assert report["cases"]["a"]["wrong_fields"]["income"] == [2000, 0]
    assert report["decisions"]["accuracy"] == 0
    assert report["net_evidence"]["accuracy"] == 0.5
    assert report["input_tokens"] == 20
    assert report["output_tokens"] == 14
    assert report["median_inference_ms"] == 700


def test_empty_output_scores_zero_even_for_unknown_expected_values():
    gold = {
        "a": {
            "decision": "Refer",
            "facts": {"income": None},
            "net": [25000],
            "labels": ["emi"],
        }
    }
    report = score(gold, {})
    assert report["facts"]["correct"] == report["decisions"]["correct"] == 0
    assert report["median_inference_ms"] is None
    assert report["failures"] == 1
