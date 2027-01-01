"""QA-25: empty sections, the schema-rejection retry and provider fallback."""

import json

import httpx
import pytest

from backend.inference import Provider, Router, schema

groq = Provider("groq", "openai/gpt-oss-20b", "private")
gem = Provider("gemini", "gemini-3.1-flash-lite", "private")

NO_ROWS = [{"filename": "s.pdf", "records": [{"kind": "slip", "sources": {"net": "n"}}],
            "spans": [{"id": "n", "page": 1, "text": "Net pay: 30000"}]}]
NO_SLIPS = [{"filename": "b.pdf", "records": [{"kind": "statement", "rows": [
    {"id": "r0", "date": "2026-07-01", "description": "HOUSE RENT", "amount": -1}]}],
    "spans": []}]


def valid_reply(body):
    text = body["messages"][1]["content"] if "messages" in body else body["contents"][0]["parts"][0]["text"]
    payload = json.loads(text)
    return {
        "labels": {k: "other" for k in payload["transactions"]},
        "net": {s: (list(c)[-1] if c else None) for s, c in payload["slips"].items()},
    }


def groq_ok(body):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(valid_reply(body))}}],
                                     "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


def strict_like_groq(req):
    """Reject any object schema that lists "required" without properties, like Groq."""
    body = json.loads(req.content)
    shape = body["response_format"].get("json_schema", {}).get("schema")
    if shape:
        for section in shape["properties"].values():
            if "required" in section and not section.get("properties"):
                return httpx.Response(400, json={"error": {"message": "invalid JSON schema"}})
    return groq_ok(body)


@pytest.mark.parametrize("docs,expected", [(NO_ROWS, {}), (NO_SLIPS, {"r0": "other"})])
def test_empty_sections_are_accepted_in_strict_mode(docs, expected):
    formats = []

    def handle(req):
        formats.append(json.loads(req.content)["response_format"]["type"])
        return strict_like_groq(req)

    result = Router([groq], httpx.MockTransport(handle)).infer(docs)
    assert formats == ["json_schema"]
    assert result["labels"] == expected


def test_empty_section_schema_has_no_required_list():
    shape = schema({"transactions": {}, "slips": {"s0": {"f0": "Net pay: #"}}})
    assert shape["properties"]["labels"] == {"type": "object", "additionalProperties": False}
    assert shape["properties"]["net"]["required"] == ["s0"]


def test_schema_rejection_retry_does_not_use_the_call_guard(monkeypatch):
    monkeypatch.setenv("INFERENCE_CALLS_PER_MINUTE", "1")
    seen = []

    def handle(req):
        body = json.loads(req.content)
        seen.append(body["response_format"]["type"])
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400)
        return groq_ok(body)

    result = Router([groq], httpx.MockTransport(handle)).infer(NO_SLIPS)
    assert seen == ["json_schema", "json_object"]
    assert result["provider"] == "groq" and "quota guard" not in " ".join(result["fallback"])


def test_exhausted_provider_falls_back_to_the_other(monkeypatch):
    monkeypatch.setenv("INFERENCE_CALLS_PER_MINUTE", "1")
    hosts = []

    def handle(req):
        hosts.append(req.url.host)
        body = json.loads(req.content)
        if req.url.host == "api.groq.com":
            return httpx.Response(500)
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(valid_reply(body))}]}}],
            "usageMetadata": {"promptTokenCount": 1, "totalTokenCount": 2}})

    result = Router([groq, gem], httpx.MockTransport(handle)).infer(NO_SLIPS)
    assert result["provider"] == "gemini"
    assert "groq quota guard" in result["fallback"]
    assert hosts == ["api.groq.com", "generativelanguage.googleapis.com"]
