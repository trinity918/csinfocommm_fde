"""C-12: officers see actionable copy; provider details stay in the server log."""

import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient

from backend.inference import Router
from backend.main import create_app

ROOT = Path(__file__).resolve().parents[1]


def send(client, files):
    folder = ROOT / "data" / "samples" / "C01"
    terms = json.loads((folder / "terms.json").read_text())
    return client.post("/api/cases", data={**terms, "synthetic": "true"}, files=files)


def c01_files():
    folder = ROOT / "data" / "samples" / "C01"
    return [("files", (n, (folder / n).read_bytes(), "application/pdf")) for n in ("statement.pdf", "salary.pdf")]


def test_no_provider_says_not_set_up(tmp_path):
    """QA2-14."""
    client = TestClient(create_app(tmp_path, Router([]), ""))
    detail = send(client, c01_files()).json()["detail"]
    assert detail.startswith("Automatic reading is not set up on this server")
    assert "Ask your administrator" in detail


def test_file_errors_name_the_file(tmp_path):
    """QA2-16."""
    client = TestClient(create_app(tmp_path, Router([]), ""))
    statement = c01_files()[0]
    assert send(client, [statement, statement]).json()["detail"] == (
        "statement.pdf is identical to another attached file. Remove the duplicate."
    )
    fake = ("files", ("notes.pdf", b"hello", "application/pdf"))
    assert send(client, [fake]).json()["detail"].startswith("notes.pdf is not a PDF file.")
    broken = ("files", ("broken.pdf", b"%PDF-1.4 nonsense", "application/pdf"))
    assert send(client, [broken]).json()["detail"].startswith("broken.pdf")


def test_outage_message_is_for_officers_and_details_are_logged(tmp_path, caplog):
    import httpx

    from backend.inference import Provider

    down = httpx.MockTransport(lambda request: httpx.Response(503))
    client = TestClient(create_app(tmp_path, Router([Provider("groq", "m", "k")], down), ""))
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
    assert any("groq HTTP 503" in r.getMessage() for r in caplog.records)


def test_own_call_limit_is_not_blamed_on_the_provider(tmp_path, monkeypatch):
    """A refusal by this server's call guard must not say the AI service is down."""
    from backend.inference import Provider

    router = Router([Provider("gemini", "m", "k")])
    monkeypatch.setattr(router, "allow", lambda provider: False)
    client = TestClient(create_app(tmp_path, router, ""))
    response = send(client, c01_files())
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail.startswith("This server has reached its own limit")
    assert "out of quota" not in detail and "quota guard" not in detail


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
