"""Run a single-provider, text-only comparison against a frozen reference set.

By default it scores data/samples against evaluation/truth.json (one split).
With --dataset DIR it scores every case in DIR/truth.json, reading
DIR/cases/<ID>/{terms.json, statement.pdf, salary.pdf}.
"""

import argparse
import hashlib
import json
import statistics
import subprocess
import time
from collections import Counter
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path

from backend.inference import Provider, Router, Unavailable, configured
from backend.pipeline import analyze, read_files

ROOT = Path(__file__).resolve().parents[1]


def git_state(root=None):
    """Commit and whether scoring-relevant code differs from it. Never raises."""
    root = root or ROOT

    def run(*args):
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, timeout=10,
            check=True,
        ).stdout

    try:
        commit = run("rev-parse", "HEAD").strip() or None
        changed = run("status", "--porcelain", "--", "backend", "evaluation", "policies")
    except (OSError, subprocess.SubprocessError):
        return {"git_commit": None, "git_dirty": None}
    dirty = False
    for line in changed.splitlines():
        path = line[3:].strip().strip('"').split(" -> ")[-1]
        if path.startswith(("backend/", "policies/")) or (
            path.startswith("evaluation/") and path.endswith(".py")
        ):
            dirty = True
    return {"git_commit": commit, "git_dirty": dirty}


def ratio(n, d):
    return round(n / d, 4) if d else 0


def accuracy(n, d):
    return {"correct": n, "total": d, "accuracy": ratio(n, d)}


def score(gold, predictions):
    """Score all assigned cases, including abstentions and unavailable predictions."""
    support, predicted, hits = Counter(), Counter(), Counter()
    counts, fields = Counter(), Counter()
    decisions = net = expected_net = 0
    rule_hits = rule_total = issue_hits = issue_total = 0
    confusion = Counter()
    cases = {}
    for key, truth in gold.items():
        output = predictions.get(key, {})
        expected = truth["labels"]
        labels = output.get("labels", [])
        case = {k: v for k, v in output.items() if k not in ("labels", "facts", "net")}
        case["expected"] = truth["decision"]
        decisions += truth["decision"] == output.get("decision")
        confusion[f"{truth['decision']} -> {output.get('decision', 'Failure')}"] += 1
        # Optional per-rule statuses and issue presence, when the truth records them.
        if "rules" in truth:
            got = output.get("rules", {})
            for rule, status in truth["rules"].items():
                rule_total += 1
                if got.get(rule) == status:
                    rule_hits += 1
                elif "decision" in output:
                    case.setdefault("wrong_rules", {})[rule] = [status, got.get(rule)]
        if "issues" in truth:
            issue_total += 1
            issue_hits += "decision" in output and bool(truth["issues"]) == bool(
                output.get("issues")
            )
        support.update(expected)
        predicted.update(labels)
        wrong = {}
        for index, (target, actual) in enumerate(zip_longest(expected, labels), 1):
            if target == actual:
                hits[target] += 1
            else:
                wrong[str(index)] = [target, actual]
        if wrong and labels:
            case["wrong_rows"] = wrong
        facts = output.get("facts", {})
        for name, value in truth["facts"].items():
            counts[name] += 1
            if name in facts and value == facts[name]:
                fields[name] += 1
            elif facts:
                case.setdefault("wrong_fields", {})[name] = [value, facts.get(name)]
        selected = output.get("net", [])
        expected_net += len(truth["net"])
        net_hits = sum(a == b for a, b in zip(truth["net"], selected, strict=False))
        net += net_hits
        case["correct_net_lines"] = net_hits
        cases[key] = case

    by_class = {}
    f1s = []
    for name in sorted(support.keys() | predicted.keys()):
        total = support[name] + predicted[name]
        if support[name]:
            f1s.append(2 * hits[name] / total)
        by_class[name] = {
            "support": support[name],
            "predicted": predicted[name],
            "precision": ratio(hits[name], predicted[name]),
            "recall": ratio(hits[name], support[name]),
            "f1": ratio(2 * hits[name], total),
        }
    completed = [
        out for key, out in predictions.items() if key in gold and "decision" in out
    ]
    timings = [out["latency_ms"] for out in completed if "latency_ms" in out]
    return {
        "completed": len(completed),
        "failures": len(gold) - len(completed),
        "decisions": accuracy(decisions, len(gold)),
        "decision_confusion": dict(sorted(confusion.items())),
        "rule_status": accuracy(rule_hits, rule_total),
        "issue_presence": accuracy(issue_hits, issue_total),
        "facts": accuracy(sum(fields.values()), sum(counts.values())),
        "by_field": {k: accuracy(fields[k], counts[k]) for k in counts},
        "net_evidence": accuracy(net, expected_net),
        "transaction_labels": accuracy(sum(hits.values()), sum(support.values())),
        "macro_f1_supported_classes": round(statistics.mean(f1s), 4) if f1s else None,
        "by_class": by_class,
        "median_inference_ms": statistics.median(timings) if timings else None,
        "input_tokens": sum(item.get("input_tokens", 0) for item in completed),
        "output_tokens": sum(item.get("output_tokens", 0) for item in completed),
        "cases": cases,
    }


def evaluate(folder, router):
    terms = json.loads((folder / "terms.json").read_text(encoding="utf8"))
    files = [
        (name, (folder / name).read_bytes()) for name in ("statement.pdf", "salary.pdf")
    ]
    try:
        docs, _ = read_files(files)
    except ValueError as exc:
        # The service would answer 422. A refusal is an outcome, not a failure.
        return {"decision": "UploadRejected", "issues": [str(exc)], "rules": {},
                "facts": {}, "labels": [], "net": [], "attempt_errors": []}
    # Give both providers exactly the same text, even for an OCR page.
    output = analyze(router, docs, [], terms, cache=False)
    result = output["result"]
    records = [r for d in docs for r in d["records"]]
    rows = [row for record in records for row in record.get("rows", [])]
    slips = [r for r in records if r["kind"] == "slip"]
    return {
        "decision": result["decision"],
        "facts": {k: v["value"] for k, v in result["facts"].items()},
        "labels": [output["labels"][row["id"]] for row in rows],
        # Require the correct source and its independently expected amount.
        "net": [
            r["net"] if source == r["sources"]["net"] else None
            for r, source in zip(slips, output["net"], strict=True)
        ],
        "latency_ms": output["latency_ms"],
        "input_tokens": output["input_tokens"],
        "output_tokens": output["output_tokens"],
        "attempt_errors": output["fallback"],
        "issues": result["issues"],
        "rules": {r["id"]: r["status"] for r in result["rules"]},
        "provider": output["provider"],
        "model": output["model"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, choices=["groq", "gemini"])
    parser.add_argument("--model")
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument(
        "--dataset",
        type=Path,
        help="Folder with truth.json and cases/<ID>/. Scores every case; ignores --split.",
    )
    parser.add_argument("--pause", type=float, default=14, help="Seconds between cases")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 0 <= args.pause <= 3600:
        parser.error("--pause must be between 0 and 3600")
    provider = next((p for p in configured() if p.name == args.provider), None)
    if not provider:
        parser.error(f"Set {args.provider.upper()}_API_KEY before running.")
    if args.model:
        provider = Provider(provider.name, args.model, provider.key)
    router = Router([provider])
    if args.dataset:
        dataset = args.dataset.resolve()
        reference = (dataset / "truth.json").read_bytes()
        gold = json.loads(reference)
        folder = dataset / "cases"
        split = "all"
    else:
        reference = (ROOT / "evaluation" / "truth.json").read_bytes()
        gold = {
            key: row
            for key, row in json.loads(reference).items()
            if row["split"] == args.split
        }
        folder = ROOT / "data" / "samples"
        split = args.split
    if not all(
        (folder / key / name).is_file()
        for key in gold
        for name in ("terms.json", "statement.pdf", "salary.pdf")
    ):
        parser.error("Missing case files for the selected reference set.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    outputs = {}
    for key in gold:
        if outputs:
            time.sleep(args.pause)
        before = time.perf_counter()
        try:
            outcome = evaluate(folder / key, router)
        except (Unavailable, ValueError) as exc:
            outcome = {"error": str(exc)}
        outcome["elapsed_ms"] = round(1000 * (time.perf_counter() - before))
        outputs[key] = outcome
        print(key, outcome.get("decision") or outcome.get("error"), flush=True)
    metrics = score(gold, outputs)
    report = {
        "provider": provider.name,
        "model": provider.model,
        "dataset": str(args.dataset) if args.dataset else "data/samples",
        "split": split,
        "started_utc": started,
        **git_state(),
        "truth_sha256": hashlib.sha256(reference).hexdigest(),
        "mode": "Text only, no cache or provider fallback. Token counts cover successful responses only.",
        "estimated_free_tier_cost_inr": 0,
        "scoring": "All assigned cases count. Missing predictions score zero. Row and field errors are [expected, observed], rows start at 1.",
        **metrics,
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print(f"{metrics['completed']}/{len(gold)} completed. Results in {args.output}")
    if metrics["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
