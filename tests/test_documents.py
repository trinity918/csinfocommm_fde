"""Real PDF round trips, independent formats and optional system OCR integration."""

import os
import shutil

import pymupdf
import pytest

from backend.documents import extract
from backend.pipeline import read_files
from data.generate import generate


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    root = tmp_path_factory.mktemp("documents")
    generate(root)
    return root


def read(path):
    return extract(path.read_bytes(), path.stem, path.name)


def independent_pdf(*pages):
    # Build an external-style PDF without relying on generator templates.
    with pymupdf.open() as doc:
        for lines in pages:
            page = doc.new_page()
            for i, line in enumerate(lines):
                page.insert_text((36, 40 + 24 * i), line, fontsize=11)
        return doc.tobytes()


def test_new_column_order_name_and_currency_formats():
    statement = [
        "SYNTHETIC SAMPLE",
        "Name: Nira Beam",
        "Period: 01-05-2026 through 31-05-2026",
        "Opening balance: INR 2,000",
        "Date Particulars Credit Debit Balance",
        "04-05-2026 TREASURY PAY MAY 1,20,000.50 0 1,22,000.50",
        "08-05-2026 BIKE FINANCE AUTO COLLECTION 0 4,001 1,17,999.50",
        "Closing balance: Rs. 1,17,999.50",
    ]
    slip = [
        "SYNTHETIC SAMPLE",
        "Employee name: Nira Beam",
        "Pay month: 2026-05",
        "Gross pay: 125000.50",
        "Deductions: 5,000",
        "Net salary: 120000.50",
    ]
    doc = extract(independent_pdf(statement, slip), "both", "new.pdf")
    assert not doc["warnings"]
    bank, payroll = doc["records"]
    assert bank["opening"] == 2000 and bank["closing"] == 117999.5
    assert payroll["applicant"] == bank["applicant"] == "Nira Beam"
    assert payroll["net"] == payroll["gross"] - payroll["deductions"] == 120000.5
    assert [r["amount"] for r in bank["rows"]] == [120000.50, -4001]
    assert bank["rows"][1]["description"] == "BIKE FINANCE AUTO COLLECTION"
    assert bank["rows"][1]["date"] == "2026-05-08"
    assert payroll["sources"]["net"].startswith("both:p2:")


@pytest.mark.parametrize(
    "case,credit,debit", [("C01", 68000, -8500), ("C02", 44000, -16500)]
)
def test_positions_and_lineage(samples, case, credit, debit):
    bank = read(samples / case / "statement.pdf")
    assert bank["pages"] == len(bank["records"]) == 3
    spans = {s["id"]: s for s in bank["spans"]}
    assert len(spans) == len(bank["spans"])
    for i, record in enumerate(bank["records"], 1):
        assert (
            record["rows"][0]["amount"] == credit
            and record["rows"][1]["amount"] == debit
        )
        for source in [
            *record["sources"].values(),
            *[row["id"] for row in record["rows"]],
        ]:
            span = spans[source]
            assert span["page"] == i and not span["ocr"]
            left, top, right, bottom = span["bbox"]
            assert 0 <= left < right <= 1 and 0 <= top < bottom <= 1
        assert (
            record["rows"][1]["description"] in spans[record["rows"][1]["id"]]["text"]
        )


@pytest.mark.parametrize(
    "bad_row",
    [
        "03/08/2026 BAD 100 200 300",
        "03/08/2026 BAD - 12,00 300",
        "31/02/2026 BAD - 100 300",
        "partial transaction",
    ],
)
def test_never_drop_uncertain_transactions(bad_row):
    bank = [
        "Account holder: Demo",
        "Statement period: 01/08/2026 to 31/08/2026",
        "Opening balance: 0",
        "Date Description Debit Credit Balance",
        "01/08/2026 PAY - 200 200",
        bad_row,
        "Closing balance: 300",
    ]
    doc = extract(independent_pdf(bank), "x", "broken.pdf")
    assert doc["warnings"] and doc["spans"] and not doc["records"]


def test_duplicate_amounts_and_unrelated_documents():
    slip = [
        "Employee: Example",
        "Pay month: 2026-07",
        "Net pay: 22000",
        "Net pay: 27000",
        "Gross earnings: 30000",
        "Total deductions: 3000",
    ]
    doc = extract(
        independent_pdf(slip, ["Newsletter", "Celebrations"]), "x", "ambiguous.pdf"
    )
    assert len(doc["warnings"]) == 2 and not doc["records"]
    assert "ambiguous net" in doc["warnings"][0]


@pytest.mark.parametrize("data", [b"", b"%PDF-not-a-document", b"arbitrary text"])
def test_invalid_file(data):
    with pytest.raises(ValueError):
        extract(data, "bad", "fake.pdf")


def test_missing_ocr_is_explicit_and_other_pages_survive(samples, monkeypatch):
    monkeypatch.setenv("TESSERACT_CMD", "nonexistent-ocr-command")
    doc = read(samples / "C12" / "salary.pdf")
    assert len(doc["records"]) == 2
    assert "page 3" in doc["warnings"][0] and "OCR unavailable" in doc["warnings"][0]


def test_upload_shares_one_extraction_deadline_across_pdfs(samples, monkeypatch):
    clock = iter((0, 19, 20, 21, 25))
    monkeypatch.setattr("backend.pipeline.monotonic", lambda: next(clock))
    monkeypatch.setattr("backend.documents.monotonic", lambda: next(clock))
    folder = samples / "C01"
    with pytest.raises(ValueError, match="Upload fewer scans"):
        read_files(
            [(name, (folder / name).read_bytes()) for name in ("salary.pdf", "statement.pdf")]
        )


@pytest.mark.skipif(
    not shutil.which(os.getenv("TESSERACT_CMD", "tesseract")),
    reason="Install Tesseract with eng and hin",
)
def test_real_hindi_ocr(samples):
    doc = read(samples / "C12" / "salary.pdf")
    assert not doc["warnings"]
    record = doc["records"][2]
    assert (
        record["gross"] == 62000
        and record["deductions"] == 4000
        and record["net"] == 58000
    )
    spans = {s["id"]: s for s in doc["spans"]}
    net = spans[record["sources"]["net"]]
    assert net["ocr"] and 0 <= net["confidence"] <= 1
    assert "शुद्ध वेतन" in net["text"]
    assert any(s["ocr"] and "SYNTHETIC SAMPLE" in s["text"] for s in spans.values())
