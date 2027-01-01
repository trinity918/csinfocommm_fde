# CreditLens

An underwriting copilot for NBFC credit officers. It reads an applicant's bank statements and salary slips, checks them against a written lending policy, and drafts an Approve, Refer or Reject note. Every number links back to the line it came from, and the officer records the final decision.

- **Live:** [creditlens-fde-918.onrender.com](https://creditlens-fde-918.onrender.com). Sign in as `reviewer`; the password is shared privately. The free instance can take up to a minute to wake ([why](docs/deployment.md#slow-first-load-or-a-502)).
- **Demo video (3:25):** [creditlens-demo.mp4](https://github.com/trinity918/csinfocommm_fde/releases/download/v1.0.0/creditlens-demo.mp4)
- **Run locally:** `docker compose up --build`, then open http://localhost:8000 ([details](#run-it))

All data is synthetic. Every uploaded page must carry the visible marker `SYNTHETIC SAMPLE`.

## The problem

A mid-sized NBFC handles hundreds of personal-loan files a week. For each one a credit officer reads three months of bank statements and payslips. They work out net income, existing EMIs, average balance and returned payments, check the lending policy, and write a short note. That takes about 40 minutes a file, and tired officers make reading and arithmetic mistakes.

The goal is not an AI that approves loans. It is a first draft the officer can check line by line:

- every figure is exact and traceable to a page and line;
- anything contradictory or unreadable is flagged instead of smoothed over;
- the officer makes the decision, and the record shows what they changed and why.

## What the officer sees

1. **Queue.** Each application shows the system's draft, how many items still need checking, and the officer's decision status (pending, decided, or superseded by a later revision).
2. **Review workspace.** The left side shows the draft, a *Before you decide* checklist, the figures and the nine policy checks. The right side shows the original PDF, with the line behind whatever you select highlighted.
3. **Contradictions as numbers.** For example: "Running balance 05 Aug 2026: printed ₹57,900.00, recomputed ₹57,400.00, difference +₹500.00". The transaction is flagged, and any figure built on it is marked *Provisional*.
4. **Scanned payslips.** These include Hindi labels. Each amount is verified beside the highlighted scan, or all fields of a slip at once, together with the gross − deductions = net check. A misread amount can be corrected, and the original reading is kept in an audit trail.
5. **Corrections.** A wrong transaction label can be corrected with a reason. This creates a new version and shows a before/after diff.
6. **Simulate and counter-offer.** The officer can try other terms or the stricter policy 2.0 without changing the case. If FOIR fails, the engine offers the largest principal at the requested tenure and the shortest tenure for the requested amount. One click loads either into a simulation.
7. **Officer decision.** The officer records Approve, Refer or Reject with a rationale. Overriding the draft needs a substantive reason. Approving while items are open needs a separate integrity-override reason. Decisions are immutable per revision.
8. **Printed note.** It carries sources, version and timestamps. It is watermarked DRAFT until a decision is recorded, then carries a filled sign-off block.

## How it works

```mermaid
flowchart LR
    subgraph Read["1 · Read (code)"]
        U[PDF upload and marker check] --> X[PyMuPDF text · Tesseract OCR for scans]
        X --> P[Rows, balances and slip lines,<br/>each with a source ID and position]
    end
    subgraph Label["2 · Label (LLM, never numbers)"]
        P --> S[Screen instruction-like text<br/>flagged rows become uncertain]
        S --> L[Gemini 3.1 Flash-Lite<br/>Groq GPT-OSS as fallback]
        L --> V{Validator: every ID exactly once,<br/>known labels, real source IDs}
        V -- invalid --> R[Output rejected · retry or fallback<br/>or a visible error]
    end
    subgraph Decide["3 · Calculate and check (code)"]
        V -- valid --> E[Reconcile balances · Decimal EMI, FOIR,<br/>average balance · nine policy rules]
        E --> D[Draft: Approve / Refer / Reject<br/>plus issues and counter-offer]
    end
    subgraph Officer["4 · Officer"]
        D --> O[Review evidence and checklist]
        O -- verify or correct with a reason --> N[New revision] --> E
        O --> F[Final decision and rationale]
    end
    F --> DB[(SQLite: source PDFs, every revision, decisions)]
```

The language model does one job. It labels each transaction (salary, EMI, returned payment, transfer and so on) and points to the net-pay line on each slip, always by ID. It never writes an amount. Every number in the note is parsed from the document and computed with `Decimal` in [backend/engine.py](backend/engine.py) against the [written policy](docs/policy.md).

## Key decisions and why

| Decision | Why | Trade-off |
|---|---|---|
| The LLM returns only labels and source IDs. Code does all arithmetic and policy. | Numbers must be exact, and IDs can be validated where free text cannot. | Explanations come from rules, not from the model. |
| Reject any output that misses, repeats or invents an ID | A weak model then produces an error instead of a wrong draft. | More visible failures on bad outputs. |
| Unknown or disputed evidence gives **Refer**. A rule failing on verified inputs gives **Reject**. | A wrong approval costs more than a second look, and a clear breach should not be softened. | More referrals on messy files. |
| Every officer change creates a new revision, and decisions attach to one revision | An audit trail of who changed what and why. A later correction supersedes an earlier decision. | The officer must decide again after a correction. |
| Gemini primary, Groq fallback | Gemini made no decision errors on either held-out set (see results), and both have free tiers. | Free quotas and rate limits. |
| Scans: only cropped pay fields go to the model, and the officer verifies every scanned amount | Less data leaves the machine, and OCR errors cannot flow silently into a decision. | One extra step per scanned slip. |
| One Docker service with SQLite | A reviewer can run it with one command. | One analysis at a time and a single shared reviewer login. |

## How well it works

The expected answers were fixed before any run. All runs used commit `f4d7f57` with text-only inference and no cache or fallback. The reports are in [evaluation/holdout/](evaluation/holdout/).

| Set | Cases | Gemini 3.1 Flash-Lite | Groq GPT-OSS 120B | Groq GPT-OSS 20B |
|---|---:|---:|---:|---:|
| Original test split (C07–C12) | 6 | | | 6 / 6 |
| Held-out 1, semi-blind ([data/holdout](data/holdout/README.md)) | 21 | **21 / 21** | 19 / 21 | 18 / 21 |
| Held-out 2, blind commit-reveal ([data/holdout2](data/holdout2/COMMITMENT.txt)) | 11 | **11 / 11** | 10 / 11 | 9 / 11 |

Field and label accuracy on held-out 1:

- **Gemini:** 114/114 financial facts, 331/334 transaction labels, 50/50 net-pay lines.
- **Groq 120B:** 102/114 facts, 316/334 labels.
- **Groq 20B:** 99/114 facts, 310/334 labels.

Both held-out sets include unsupported documents and bad files. The expected outcome for those is a safe Refer or a refused upload.

**About the two sets.** Held-out 1 is semi-blind: some QA probe memos were reused in H03 and H06, and an implementing agent saw its `truth.json` before the protocol was set. Held-out 2 is fully blind. Its contents were hashed and committed before the runs, and revealed afterwards. It is the stronger evidence, but it has only 11 cases.

### Where it goes wrong

- **False Approve, Groq 120B, HB02 (blind set).** A two-wheeler loan debit narrated only as `NACH-DR-LTFS-TW-0045` was labelled a transfer in all three months. It escaped the obligation total, so FOIR read 46.10% instead of 50.03%, and a file that should be rejected was drafted as Approve. This is the most serious failure found: a lender-name-only mandate is hard to recognise as a loan.
- **Safe misses, Groq 20B.**
  - HB01 (EMIs labelled uncertain) and HB02 (EMIs labelled salary) both became Refer instead of Approve and Reject.
  - Held-out 1, H06: three loan debits labelled other, giving Refer instead of Reject.
- **Infrastructure failures, Groq, H17/H18.** An empty-schema HTTP 400 and the app's own quota guard stopped these cases; both models failed them. Retries gave the correct Refer, and are stored separately as `retry-holdout1-H17-H18-*.json`. They are not counted in the table above.
- **A right decision with wrong labels, Gemini, H01.** Three ordinary debits were labelled transfer, but the decision was still correct. A correct decision can hide a labelling error, which is why the reports score labels separately.
### After the freeze

Three fixes were made after the frozen runs, so they are not part of the table above:

- Groq now receives a valid schema when a case has no readable rows or slips (commit 1a6e7fa).
- A mandate debit that repeats the same amount to the same payee every month, but is not labelled EMI, now makes existing EMIs unknown and sends the file to review. Debits that are clearly insurance, investment, utility or a savings sweep are excluded (commit c7b0556, tests in [tests/test_regression_hidden_emi.py](tests/test_regression_hidden_emi.py)).
- Gemini became the default provider, based on the results above (commit 130251c).

A disclosed rerun at `130251c` (`evaluation/holdout/posthoc-*.json`):

| Set | Gemini 3.1 Flash-Lite | Groq GPT-OSS 120B | Groq GPT-OSS 20B |
|---|---:|---:|---:|
| Held-out 1 | 21 / 21 | 21 / 21 (H17, H18 now Refer) | not completed |
| Held-out 2 | 11 / 11 | 9 / 11 | not completed |

- The HB02 false Approve is now a safe Refer.
- Groq 120B lost one correct Approve on HB01. Its labels for that run were shifted between neighbouring rows, and the direction checks referred the file. Model output varies between runs.
- The Groq 20B rerun hit the free tier's 100-requests-per-day limit partway through. The failed cases are recorded as failures rather than retried.
- No correct Approve changed because of the new repeating-debit rule. It fired only on mislabelled loan debits.

An earlier comparison ran a local Qwen 2.5 1.5B model on CPU over the original split ([evaluation/qwen-small.json](evaluation/qwen-small.json)). It got 1/6 drafts right. The validator rejected four of its outputs, and one accepted output was a false Reject.

## Cost and response time

Figures are from the held-out reports. Elapsed time is upload-to-draft per file, including PDF reading and policy checks; a scanned slip with OCR takes longer.

| Model | Median model latency | Median elapsed per file | Tokens per file (in / out) |
|---|---:|---:|---:|
| Gemini 3.1 Flash-Lite (held-out 1 / 2) | 1.95 s / 2.24 s | 2.0 s / 2.3 s | ≈ 455 / 226 and 533 / 273 |
| Groq GPT-OSS 20B (held-out 1 / 2) | 1.59 s / 1.66 s | 1.7 s / 1.6 s | ≈ 1,211 / 244 and 1,390 / 285 |
| Groq GPT-OSS 120B (held-out 1 / 2) | 1.80 s / 1.72 s | 1.9 s / 1.7 s | ≈ 1,211 / 363 and 1,390 / 391 |

All runs stayed within the providers' free tiers, so the running cost for this exercise was ₹0. Paid-tier cost depends on current list prices; multiply the token counts above by the rates on the [Gemini pricing page](https://ai.google.dev/gemini-api/docs/pricing). The hosting is Render's free tier, which sleeps when idle, takes up to a minute to wake, and loses stored cases on restart. The comparison that matters is roughly 40 minutes of an officer reading and adding up numbers against about two seconds to produce a sourced draft, which the officer still reviews.

## What doesn't work yet

- **Lender-name-only loan mandates** (like HB02) can be mislabelled by the model. The repeating-debit rule now sends an identical monthly mandate debit to review, but a loan whose amount varies month to month, or that appears in only one month, is not caught.
- **Only known layouts.** The parser supports two statement layouts and printed English or Hindi payslips. Marathi slips, other statement layouts and other label wordings fail safely to Refer with a warning, but they are not read.
- **Officer identity is not authenticated.** There is one shared `reviewer` login, and the officer name on a decision is recorded as typed.
- **Hosted storage is temporary.** The free Render instance clears cases on restart. Use the Docker volume to keep history.
- **Local Docker was not re-run in the final round.** Docker access in WSL was unavailable on the development machine. The same Dockerfile builds and serves the Render deployment of the current code.
- **Free-tier quotas.** Groq allows 100 requests per day per model on the free tier, and Gemini's limits are set per project in AI Studio. The app caps provider calls with `INFERENCE_CALLS_PER_MINUTE` and `INFERENCE_CALLS_PER_DAY`. Google's free tier may use inputs to improve its products, which is one more reason the upload gate accepts only marked synthetic documents.
- **Only uploaded evidence.** There is no bureau, KYC or employer check: the system reads only what is uploaded.

## What's next

1. **Recognise loans named only by lender.** Add a maintained lender-mandate list (NBFC and bank names, NACH prefixes), extending the rule that already sends repeating unexplained mandates to review.
2. **Read arbitrary layouts.** Template-independent table extraction, tested on a larger blind set with unseen banks.
3. **Real officer accounts.** Maker-checker for overrides and a per-officer audit report.
4. **Bureau and KYC inputs**, with the same source linking.
5. **Measure the time saving** on consented, anonymised files instead of assuming it.

## Run it

Install Docker with Compose v2, copy `.env.example` to `.env`, and add free-tier `GEMINI_API_KEY` and `GROQ_API_KEY` values.

```sh
git clone https://github.com/trinity918/csinfocommm_fde.git
cd csinfocommm_fde
docker compose up --build
```

Open http://localhost:8000. Under **Samples**, try C01 (clean approval), C02 (FOIR too high, with a counter-offer), C09 (a printed balance that does not add up) or C12 (scanned Hindi payslip).

### Tests and evaluation

Outside Docker you need Python 3.11, Tesseract with English and Hindi language data, and Node. On Windows, set `TESSERACT_CMD=wsl.exe` if Tesseract lives in WSL.

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m evaluation.run --provider gemini --dataset data/holdout --output evaluation/local-holdout1.json
```

The browser suite builds the UI and starts its own server, with fresh storage and raised local limits. Set `CREDITLENS_URL` to test a running deployment instead ([docs/deployment.md](docs/deployment.md)).

```sh
cd frontend && npm ci && npx playwright install chromium && npm run test:e2e
```

[evaluation/README.md](evaluation/README.md) lists the command, commit and blindness protocol behind every report.

## AI use

- **ChatGPT Codex** built the original implementation: planning, code, tests, synthetic data and documentation (see the git history).
- **Claude Code (Anthropic)** was used in the final phase, running parallel audit, implementation and QA agents. It produced the independent audit, the fixes to the engine, API and UI, the two held-out sets and their runs, and documentation. The commits were made under the author's account with that assistance.
- **At runtime,** Gemini and Groq label synthetic transactions and locate payslip lines. They never produce amounts or decisions.
