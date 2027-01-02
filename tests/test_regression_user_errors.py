"""C-12: officers see actionable copy; provider details stay in the server log."""

import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from backend.inference import Router
from backend.main import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_outage_message_is_for_officers_and_details_are_logged(tmp_path, caplog):
    client = TestClient(create_app(tmp_path, Router([]), ""))
    folder = ROOT / "data" / "samples" / "C01"
    terms = json.loads((folder / "terms.json").read_text())
    with caplog.at_level(logging.WARNING, logger="creditlens"):
        response = client.post(
            "/api/cases",
            data={**terms, "synthetic": "true"},
            files=[("files", (n, (folder / n).read_bytes(), "application/pdf")) for n in ("statement.pdf", "salary.pdf")],
        )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail.startswith("Automatic reading is unavailable right now")
    assert "Nothing was saved" in detail
    for secret in ("API_KEY", "GROQ", "GEMINI", "quota guard"):
        assert secret not in detail
    assert any("GROQ_API_KEY" in r.getMessage() for r in caplog.records)


def test_unreadable_files_message_is_plain(tmp_path):
    client = TestClient(create_app(tmp_path, Router([]), ""))
    folder = ROOT / "data" / "samples" / "C01"
    terms = json.loads((folder / "terms.json").read_text())
    blank = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
    response = client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[("files", ("blank.pdf", blank, "application/pdf"))],
    )
    assert response.status_code == 422
    assert "blank.pdf, page 1 does not show the SYNTHETIC SAMPLE marker" in response.json()["detail"]
