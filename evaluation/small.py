"""Optional CPU-only comparison. Install llama-cpp-python in an evaluation environment."""

import argparse
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from backend.inference import SYSTEM, Unavailable, decode, task
from evaluation.run import ROOT, evaluate, git_state, score


class SmallModel:
    def __init__(self, path, threads):
        from llama_cpp import Llama

        self.model = Llama(
            model_path=str(path), n_ctx=4096, n_threads=threads, verbose=False
        )

    def infer(self, documents, images=(), cache=False):
        payload, refs, fields = task(documents)
        start = time.monotonic()
        reply = self.model.create_chat_completion(
            messages=[
                {"role": "system", "content": SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(
                        payload, ensure_ascii=False, separators=(",", ":")
                    ),
                },
            ],
            temperature=0,
            max_tokens=900,
            response_format={"type": "json_object"},
        )
        elapsed = round((time.monotonic() - start) * 1000)
        usage = reply["usage"]
        metrics = {
            "latency_ms": elapsed,
            "input_tokens": usage["prompt_tokens"],
            "output_tokens": usage["completion_tokens"],
        }
        try:
            completion = reply["choices"][0]["message"]["content"]
            return {
                **decode(completion, payload, refs, fields),
                **metrics,
                "fallback": [],
            }
        except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
            failure = Unavailable("Structured output failed evidence validation.")
            failure.metrics = metrics
            raise failure from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=5)
    args = parser.parse_args()
    reference = (ROOT / "evaluation" / "truth.json").read_bytes()
    gold = {k: v for k, v in json.loads(reference).items() if v["split"] == "test"}
    predictions = {}
    started = datetime.now(UTC).isoformat(timespec="seconds")
    router = SmallModel(args.model, args.threads)
    for key in gold:
        start = time.monotonic()
        try:
            result = evaluate(ROOT / "data" / "samples" / key, router)
        except (Unavailable, ValueError) as exc:
            result = {"error": str(exc), **getattr(exc, "metrics", {})}
        result["elapsed_ms"] = round((time.monotonic() - start) * 1000)
        predictions[key] = result
        print(key, result.get("decision") or result["error"], flush=True)
    report = {
        "model": args.model.stem,
        "threads": args.threads,
        "started_utc": started,
        **git_state(),
        "truth_sha256": hashlib.sha256(reference).hexdigest(),
        "mode": "CPU, text only, JSON object mode. Case timings and token counts include rejected outputs.",
        **score(gold, predictions),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
