"""Deterministic API server for the Playwright suite. Never calls a real model.

The stand-in provider answers with the gold labels for the 12 bundled samples
(matched on their exact transaction memos) and falls back to memo keywords for
any other upload. It exercises the real parser, router, decoder and engine.

    python -m uvicorn tests.e2e_server:app --factory --port 8123
"""

import json
import os
import re
from pathlib import Path

import httpx

from backend.documents import extract
from backend.inference import Provider, Router, task
from backend.main import create_app

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "evaluation" / "truth.json").read_text(encoding="utf8"))


def _gold_answers():
    """Transaction memos in prompt order -> gold label per prompt key."""
    answers = {}
    for applicant, truth in GOLD.items():
        folder = ROOT / "data" / "samples" / applicant
        docs = [
            extract(p.read_bytes(), p.stem, p.name)
            for p in sorted(folder.glob("*.pdf"))
            if p.stem == "statement"
        ]
        ids = [r["id"] for d in docs for rec in d["records"] for r in rec.get("rows", [])]
        by_id = dict(zip(ids, truth["labels"], strict=True))
        payload, refs, _ = task(docs)
        memos = tuple(text for _, text in payload["transactions"].values())
        answers[memos] = [by_id[refs[k]] for k in payload["transactions"]]
    return answers


def _keyword(direction, text):
    if re.search(r"salary|payroll", text, re.I):
        return "salary" if direction == "credit" else "other"
    if re.search(r"return|bounce", text, re.I):
        return "bounce" if direction == "debit" else "other"
    if re.search(r"\bemi\b|instal|loan", text, re.I) and direction == "debit":
        return "emi"
    if re.search(r"transfer|sweep", text, re.I):
        return "transfer"
    return "other"


def provider(answers):
    def reply(request):
        body = json.loads(request.content)
        payload = json.loads(body["messages"][1]["content"])
        rows = payload["transactions"]
        gold = answers.get(tuple(text for _, text in rows.values()))
        labels = (
            dict(zip(rows, gold))
            if gold
            else {k: _keyword(*v) for k, v in rows.items()}
        )
        net = {
            sid: next(
                (f for f, text in fields.items() if re.search(r"net|take home|शुद्ध", text, re.I)),
                None,
            )
            for sid, fields in payload["slips"].items()
        }
        content = json.dumps({"labels": labels, "net": net})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            },
        )

    return reply


def app():
    if os.getenv("E2E_NO_PROVIDER") == "1":
        # Simulates an outage: no provider configured.
        return create_app(router=Router([]))
    stand_in = Provider("groq", "e2e-stand-in", "not-a-key")
    return create_app(router=Router([stand_in], httpx.MockTransport(provider(_gold_answers()))))
