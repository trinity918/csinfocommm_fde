# Reproducing the evaluation reports

Run from the repository root after installing the Python requirements, setting free-tier keys (`GROQ_API_KEY`, `GEMINI_API_KEY`), and installing Tesseract with English and Hindi. On Windows with Tesseract inside WSL, set `$env:TESSERACT_CMD = "wsl.exe"` in PowerShell.

Each run contacts one provider and scores every assigned case against a frozen truth file. Caching and cross-provider fallback are off. Image crops are not sent, so both providers get the same text task. No corrections or verifications are applied, so an unverified scan correctly scores as Refer.

```sh
# Development samples (data/samples + evaluation/truth.json, one split)
python -m evaluation.run --provider groq --split test --output evaluation/local-groq.json
python -m evaluation.run --provider gemini --split test --output evaluation/local-gemini.json

# Held-out set 1 (21 cases) and set 2 (11 cases): every case, --split ignored
python -m evaluation.run --provider gemini --dataset data/holdout --output out/h1-gemini.json
python -m evaluation.run --provider groq --model openai/gpt-oss-120b --dataset data/holdout --output out/h1-groq-120b.json
python -m evaluation.run --provider groq --model openai/gpt-oss-20b --dataset data/holdout2 --pause 14 --output out/h2-groq-20b.json
```

- `--dataset DIR` reads `DIR/truth.json` and `DIR/cases/<ID>/{terms.json, statement.pdf, salary.pdf}`. An upload the service would refuse (HTTP 422) is recorded as the outcome `UploadRejected` and scored. A provider outage or timeout is a failure and stays in the denominator.
- `--model` overrides the configured model. `--pause` (default 14 s) spaces cases so the in-process call guard (5 calls per minute per provider) is not hit. The runner exits with status 1 after saving a report that has failures.
- Each report header records `git_commit` (`git rev-parse HEAD`) and `git_dirty`. `git_dirty` is true when `git status` shows changes under `backend/`, `policies/` or `evaluation/*.py`, that is, when the scored code differs from the commit. It is null when git is unavailable. `truth_sha256` identifies the truth file. Compare it with `git show HEAD:<dataset>/truth.json | sha256sum`, because a Windows working copy can differ from the committed bytes.
- Per case, the report stores the decision, facts, transaction labels, selected net-pay lines, `rules` (status per rule), `issues`, provider, model, latency and tokens. The summary adds `rule_status`, `issue_presence` and `decision_confusion`.

## Protocol and the recorded reports

| Reports | Data | Code | How the truth was protected |
|---|---|---|---|
| `evaluation/groq.json`, `groq-large.json` | 6-case test split (C07–C12) | committed in a273205 | Truth fixed before the runs |
| `evaluation/gemini.json` | same split | committed in 359991c | same |
| `evaluation/qwen-small.json` | same split, local 1.5B CPU model | committed in 33effec | same |
| `evaluation/holdout/original-groq-gpt-oss-20b.json` | same split, rerun | f4d7f57 (freeze), clean | same |
| `evaluation/holdout/holdout1-*.json` | `data/holdout`, 21 cases | f4d7f57, clean | Semi-blind (see below) |
| `evaluation/holdout/holdout2-*.json` | `data/holdout2`, 11 cases | f4d7f57, clean | Commit-reveal (see below) |
| `evaluation/holdout/retry-holdout1-H17-H18-*.json` | H17 and H18 only | f4d7f57, clean | Rerun of two Groq failures |
| post-hoc reports at 130251c | both held-out sets | 130251c | Disclosed rerun after the fixes below |

- The four original reports predate the `git_commit` field. The table gives the commit that added each file. Their `truth_sha256` (5a2df20…) matches the current `evaluation/truth.json`.
- **Held-out set 1 (semi-blind).** QA wrote `data/holdout/build.py` and froze `truth.json` in 03d5bb0 before the application was run on it. The developer saw its format, expected decisions and the PDF text while adding `--dataset`, before the rule against reading it was set. No parser, screening or engine change was tuned on it, and that exposure is disclosed here. `python data/holdout/build.py --check` confirms the truth still equals the builder's hand logic.
- **Held-out set 2 (commit-reveal).** In f4d7f57, only `data/holdout2/COMMITMENT.txt` was committed: a SHA-256 of the withheld cases and truth. The files were revealed in 7b57a8e after the frozen runs. Verify with `python data/holdout2/build2.py data/holdout2 --digest`, which must print the committed hash, and `sha256sum data/holdout2/build2.py`.
- **Freeze.** All headline held-out numbers come from commit f4d7f57 with `git_dirty: false`, run from a separate worktree.
- **Post-hoc fixes.** Three changes followed the frozen runs and are reported as a separate rerun at 130251c:
  - c7b0556: flag a recurring mandate debit that is not labelled EMI;
  - 1a6e7fa: valid strict schemas for cases with no rows or no slips;
  - 130251c: Gemini as the default primary provider.
  The post-hoc numbers are not the blind result.

## Reading the numbers

- The [case definitions](../data/README.md) explain the independently prepared [reference labels](truth.json). C01–C06 provide 93 development transactions. C07–C12 provide 87 test transactions. The test split contains three returned payments, three subscriptions, one refund and one bonus. A single mistake can change a rare class score substantially.
- **Decision accuracy** counts exact draft matches over all assigned applicants (six in the development test split). **Field accuracy** counts matches across the expected values (36 in that split) covering income, existing EMI, average balance, payment returns, proposed EMI and FOIR. A deliberately unknown value counts only when the system produces that field as unknown.
- **Net evidence accuracy** requires the selected line to match the parser’s net-pay source and the extracted amount to match the independent reference. There are 18 payslips per split. The layouts use a consistent gross, deductions, net ordering, so this metric alone cannot demonstrate robustness to reordered or unfamiliar slips.
- **Classification** compares each label in transaction order. Precision divides correct predictions by predictions of that class. Recall divides them by reference examples. Macro F1 averages the harmonic means across classes present in the reference. Undefined ratios are reported as zero. An uncertain label misses the reference class.
- **Failures** remain in the denominators. Check each case’s errors and issues alongside aggregate scores. A correct decision can mask a mistaken classification. Wrong rows use one-based positions across all monthly statements in chronological order.
- **Latency** measures successful inference separately from elapsed case time, which includes PDF reading, OCR and policy assessment. Neither includes the pause between cases. Token totals reflect usage returned on successful responses. The ₹0 estimate assumes the run stays within free quotas and excludes hosting and equipment. Remote model memory is unobservable from the client.

The test cases are separated by applicant. Both splits share document formats and several transaction descriptions. The counts describe this small synthetic corpus and cannot establish performance on production applications.

## Optional 1.5B CPU comparison

Install `llama-cpp-python==0.3.16` in a separate evaluation environment and download the Q4_K_M file from the [Qwen2.5-1.5B-Instruct model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF). Neither the binding nor the weights are needed to run CreditLens or its Docker image.

```sh
python -m evaluation.small --model /path/to/qwen2.5-1.5b-instruct-q4_k_m.gguf --output evaluation/local-qwen.json
```

The recorded comparison used five CPU threads in WSL and a 4,096-token context. The six serialized text payloads matched those sent to the cloud benchmarks. The local decoder had a 900-token output ceiling and used the same source-ID validation. Per-case token counts include rejected responses. Summary token counts and median latency describe completed cases, as in the cloud reports.
