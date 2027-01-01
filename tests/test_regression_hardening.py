"""Hardening: auth, configurable limits, headers, no leaked errors, schema version."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.inference import Provider, Router
from backend.main import ASSESSMENT_SCHEMA, create_app
from data.generate import generate

groq = Provider("groq", "openai/gpt-oss-20b", "private")


def echo(req):
    payload = json.loads(json.loads(req.content)["messages"][1]["content"])
    reply = {
        "labels": {k: ("salary" if v[0] == "credit" else "other") for k, v in payload["transactions"].items()},
        "net": {s: (list(c)[-1] if c else None) for s, c in payload["slips"].items()},
    }
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}],
                                     "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    root = tmp_path_factory.mktemp("samples")
    generate(root)
    return root


def upload(client, folder):
    terms = json.loads((folder / "terms.json").read_text())
    return client.post(
        "/api/cases",
        data={**terms, "synthetic": "true"},
        files=[("files", (n, (folder / n).read_bytes(), "application/pdf"))
               for n in ("statement.pdf", "salary.pdf")],
    )


def test_password_enforced_without_render_and_health_stays_public(tmp_path, monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    client = TestClient(create_app(tmp_path, Router([]), "local-secret-123"))
    assert client.get("/api/health").status_code == 200
    for path in ("/api/cases", "/api/samples", "/"):
        response = client.get(path)
        assert response.status_code == 401
        assert response.headers["www-authenticate"].startswith("Basic")
    client.auth = ("reviewer", "wrong")
    assert client.get("/api/cases").status_code == 401
    client.auth = ("reviewer", "local-secret-123")
    assert client.get("/api/cases").status_code == 200


def test_render_refuses_to_start_without_a_password(tmp_path, monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(RuntimeError, match="REVIEW_PASSWORD"):
        create_app(tmp_path, Router([groq]), "")


def test_security_headers(tmp_path):
    client = TestClient(create_app(tmp_path, Router([]), ""))
    headers = client.get("/api/health", headers={"x-forwarded-proto": "https"}).headers
    csp = headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["strict-transport-security"].startswith("max-age=")
    assert headers["cache-control"] == "no-store"


def test_upload_limit_is_configurable(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_LIMIT_PER_MINUTE", "2")
    client = TestClient(create_app(tmp_path, Router([]), ""))
    codes = [client.post("/api/cases").status_code for _ in range(3)]
    assert codes[-1] == 429 and codes[0] != 429
    assert "limit 2 per minute" in client.post("/api/cases").json()["detail"]
    monkeypatch.setenv("UPLOAD_LIMIT_PER_MINUTE", "zero")
    with pytest.raises(ValueError, match="UPLOAD_LIMIT_PER_MINUTE"):
        create_app(tmp_path / "x", Router([]), "")


def test_hourly_analysis_ceiling(tmp_path, samples, monkeypatch):
    monkeypatch.setenv("ANALYSES_PER_HOUR", "1")
    client = TestClient(create_app(tmp_path, Router([groq], httpx.MockTransport(echo)), ""))
    assert upload(client, samples / "C01").status_code == 201
    blocked = upload(client, samples / "C02")
    assert blocked.status_code == 429
    assert "Hourly analysis limit" in blocked.json()["detail"]


def test_inference_call_ceilings_are_configurable(monkeypatch):
    monkeypatch.setenv("INFERENCE_CALLS_PER_MINUTE", "1")
    router = Router([groq])
    assert router.allow(groq) and not router.allow(groq)
    monkeypatch.setenv("INFERENCE_CALLS_PER_MINUTE", "")
    monkeypatch.setenv("INFERENCE_CALLS_PER_DAY", "2")
    router = Router([groq])
    assert [router.allow(groq) for _ in range(3)] == [True, True, False]


def test_unexpected_errors_do_not_leak(tmp_path, samples, monkeypatch):
    client = TestClient(
        create_app(tmp_path, Router([groq], httpx.MockTransport(echo)), ""),
        raise_server_exceptions=False,
    )
    case = upload(client, samples / "C01").json()

    def broken(*args, **kwargs):
        raise RuntimeError("secret internal detail /app/backend/engine.py")

    monkeypatch.setattr("backend.main.assess", broken)
    response = client.post(
        f"/api/cases/{case['id']}/simulate",
        json={"principal": 100000, "annual_rate": 10, "months": 24},
    )
    assert response.status_code == 500
    assert response.json() == {"detail": "Unexpected server error. Nothing was changed."}
    assert "secret" not in response.text and "Traceback" not in response.text


def test_assessment_versions_record_schema(tmp_path, samples):
    client = TestClient(create_app(tmp_path, Router([groq], httpx.MockTransport(echo)), ""))
    case = upload(client, samples / "C01").json()
    assert case["versions"][0]["schema"] == ASSESSMENT_SCHEMA


# QA-27 ------------------------------------------------------------------

def test_error_and_refusal_responses_carry_security_headers(tmp_path, samples, monkeypatch):
    client = TestClient(
        create_app(tmp_path, Router([groq], httpx.MockTransport(echo)), "local-secret-123"),
        raise_server_exceptions=False,
    )
    refused = client.get("/api/cases")
    assert refused.status_code == 401
    assert "frame-ancestors 'none'" in refused.headers["content-security-policy"]
    client.auth = ("reviewer", "local-secret-123")
    case = upload(client, samples / "C01").json()
    monkeypatch.setattr("backend.main.assess", lambda *a, **k: 1 / 0)
    broken = client.post(f"/api/cases/{case['id']}/simulate",
                         json={"principal": 100000, "annual_rate": 10, "months": 24})
    assert broken.status_code == 500
    for header in ("content-security-policy", "x-content-type-options", "x-frame-options",
                   "referrer-policy", "cache-control"):
        assert header in broken.headers
    too_big = client.post("/api/cases", headers={"content-length": "999999999"})
    assert too_big.status_code == 413 and "x-content-type-options" in too_big.headers


def test_refused_uploads_do_not_use_the_hourly_budget(tmp_path, samples, monkeypatch):
    monkeypatch.setenv("ANALYSES_PER_HOUR", "1")
    client = TestClient(create_app(tmp_path, Router([groq], httpx.MockTransport(echo)), ""))
    folder = samples / "C01"
    terms = json.loads((folder / "terms.json").read_text())
    for _ in range(3):
        bad = client.post("/api/cases", data={**terms, "synthetic": "true"},
                          files=[("files", ("x.pdf", b"not a pdf", "application/pdf"))])
        assert bad.status_code == 422
    assert upload(client, folder).status_code == 201
    assert upload(client, samples / "C02").status_code == 429


def test_docker_command_hides_the_server_header():
    from pathlib import Path

    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text()
    assert "--no-server-header" in dockerfile
