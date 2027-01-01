import calendar
import json
from pathlib import Path

import pymupdf
import pytest

from data.generate import FILES, MONTHS, entries, generate

TRUTH = json.loads(
    (Path(__file__).parents[1] / "evaluation" / "truth.json").read_text()
)


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    root = tmp_path_factory.mktemp("samples")
    generate(root)
    return root


def test_files_and_splits(samples):
    assert len(TRUTH) == len(FILES) == 12
    assert {p.name for p in samples.iterdir()} == set(TRUTH)
    assert sum(item["split"] == "test" for item in TRUTH.values()) == 6
    assert {item["decision"] for item in TRUTH.values()} == {
        "Approve",
        "Refer",
        "Reject",
    }
    for key, expected in TRUTH.items():
        folder = samples / key
        terms = json.loads((folder / "terms.json").read_text())
        assert set(terms) == {
            "name",
            "principal",
            "months",
            "application_date",
            "annual_rate",
        }
        with pymupdf.open(folder / "statement.pdf") as doc:
            assert len(doc) == (2 if key == "C08" else 3)
            assert all(terms["name"] in page.get_text() for page in doc)
        with pymupdf.open(folder / "salary.pdf") as doc:
            assert len(doc) == 3
            for page, pay in zip(doc, expected["net"], strict=True):
                if key == "C12" and page.number == 2:
                    assert not page.get_text() and page.get_images()
                else:
                    assert f"{pay:,.2f}" in page.get_text()


def test_known_ledger_totals():
    for case, expected in zip(FILES, TRUTH.values(), strict=True):
        daily = []
        count = 0
        for month in MONTHS:
            if month == case.missing:
                continue
            rows = entries(case, month)
            count += len(rows)
            balance = case.reserve
            for day in range(1, calendar.monthrange(2026, month)[1] + 1):
                balance += sum(amount for d, _, amount in rows if d == day)
                daily.append(balance)
            assert balance == case.reserve
        assert count == len(expected["labels"])
        assert expected["facts"]["average_balance"] == (
            round(sum(daily) / 92, 2) if len(daily) == 92 else None
        )
