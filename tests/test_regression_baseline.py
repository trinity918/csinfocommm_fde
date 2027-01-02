"""Later UX work may only add fields. Decisions, rule statuses and facts for
the 12 gold cases (full, statement-only and salary-only, both policies) must
match the snapshot taken before that work began."""

import json
import os
import shutil
from pathlib import Path

import pytest

from backend.documents import extract
from backend.engine import assess

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "evaluation" / "truth.json").read_text(encoding="utf8"))
BASELINE = json.loads(
    (Path(__file__).parent / "regression_baseline.json").read_text(encoding="utf8")
)


def snapshot(result):
    return {
        "decision": result["decision"],
        "rules": [
            {k: rule[k] for k in ("id", "status", "effect", "threshold", "sources")}
            for rule in result["rules"]
        ],
        "facts": {
            key: {f: fact[f] for f in ("value", "unit", "sources")}
            for key, fact in result["facts"].items()
        },
        "issues": result["issues"],
    }


@pytest.mark.parametrize("applicant", GOLD)
def test_assessments_match_the_pre_change_snapshot(applicant):
    if applicant == "C12" and not shutil.which(os.getenv("TESSERACT_CMD", "tesseract")):
        pytest.skip("Tesseract required for the scanned slip")
    folder = ROOT / "data" / "samples" / applicant
    docs = [extract(p.read_bytes(), p.stem, p.name) for p in sorted(folder.glob("*.pdf"))]
    terms = json.loads((folder / "terms.json").read_text())
    ids = [r["id"] for d in docs for rec in d["records"] for r in rec.get("rows", [])]
    labels = dict(zip(ids, GOLD[applicant]["labels"], strict=True))
    for policy in ("1.0", "2.0"):
        key = f"{applicant}/{policy}"
        assert snapshot(assess(docs, labels, terms, policy)) == BASELINE[key], key
        for keep in ("statement", "salary"):
            part = [d for d in docs if d["filename"].startswith(keep)]
            result = snapshot(assess(part, labels, terms, policy))
            assert result == BASELINE[f"{key}/{keep}-only"], f"{key}/{keep}-only"
