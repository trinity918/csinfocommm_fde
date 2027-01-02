# CreditLens

An underwriting copilot for NBFC credit officers. It reads an applicant's bank statements and salary slips, checks them against a written lending policy, and drafts an Approve, Refer or Reject note. Every number links back to the line it came from, and the officer records the final decision.

- **Live:** [creditlens-fde-918.onrender.com](https://creditlens-fde-918.onrender.com). Sign in as `reviewer`; the password is shared privately. The free instance can take up to a minute to wake ([why](docs/deployment.md#slow-first-load-or-a-502)).
- **Demo video (3:25):** [creditlens-demo.mp4](https://github.com/trinity918/csinfocommm_fde/releases/download/v1.0.0/creditlens-demo.mp4). It was recorded before the approved-terms, deviation and review-checklist changes described below.
- **Run locally:** `docker compose up --build`, then open http://localhost:8000 ([details](#run-it))

All data is synthetic. Every uploaded page must carry the visible marker `SYNTHETIC SAMPLE`.

## The problem

A mid-sized NBFC handles hundreds of personal-loan files a week. For each one a credit officer reads three months of bank statements and payslips. They work out net income, existing EMIs, average balance and returned payments, check the lending policy, and write a short note. That takes about 40 minutes a file, and tired officers make reading and arithmetic mistakes.

The goal is not an AI that approves loans. It is a first draft the officer can check line by line:

- every figure is exact and traceable to a page and line;
- anything contradictory or unreadable is flagged instead of smoothed over;
- the officer makes the decision, and the record shows what they changed and why.

## What the officer sees

1. **Upload.** The form lists the documents needed for the application date, including the current-month statement when the date is after the 1st. It warns when automatic reading is unavailable, and when the applicant, terms or a PDF match an existing case.
2. **Queue.** Each application shows the system's draft, its open items (missing documents, unreadable pages, checks), the officer's decision with approved terms, and badges for deviations and possible duplicates. It can be filtered by draft, officer status and open items.
3. **Why this draft.** The overview states each blocking rule with its observed value, limit and effect: for example "Fixed obligations ratio 61.04% · limit ≤ 50% · Reject rule (POL-002)". It also shows the FOIR counter-offer where one exists. A green all-clear appears only for an Approve with nothing open.
4. **Before you decide.** The checklist names missing statements or slips, unreadable pages, and possible document inconsistencies (printed balances or pay arithmetic that do not reconcile). Inconsistencies are worded as a reason to obtain the original, not as proof of fraud. Figures built on open items are marked *Provisional*.
5. **Worked arithmetic.** Every figure shows its formula with the numbers substituted, for example "100 × (₹8,500.00 + ₹14,122.04) ÷ ₹68,000.00 = 33.27%; limit 50%". Passes within 5% of a limit carry a display-only *Near limit* chip.
6. **Evidence and corrections.** Selecting a figure highlights its source line in the PDF. A label correction can apply to every matching transaction in one version. Scanned payslip amounts, including Hindi labels, are verified field by field beside the scan, and misreads are corrected with an audit trail. The officer stays on the same tab after saving.
7. **Simulate and counter-offer.** The officer can try other terms or the stricter policy 2.0 without changing the case, and carry those terms into the decision.
8. **Officer decision.** The officer records Approve, Refer or Reject with a rationale. An approval records the sanctioned principal, rate and tenure, which are re-checked against the policy. If a reject rule still fails at those terms, it is a *deviation*: it must be acknowledged, and it is badged on the record and in the queue. The queue keeps showing it after a later correction supersedes it. Sanctioning more than the requested principal needs its own confirmation. Approving with open items needs a separate reason. Decisions are immutable per version, and a correction warns before it supersedes one.
9. **Printed note.** It is watermarked DRAFT until a decision is recorded. After that it becomes a decision note with a filled sign-off: officer, decision, approved terms, deviation status, reasons, time and version. When the approved terms differ from the request, the note separates the checks at the requested terms from an assessment at the approved terms.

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
| An override means the decision differs from the policy draft *at the approved terms*. An approval where a reject rule still fails is recorded as a deviation. | Approving at a compliant counter-offer should not look like a breach, and a real breach should never look routine. | Deviations are acknowledged by the officer but not independently approved (see limits). |
| Missing, unreadable and inconsistent documents are reported separately from the draft logic | The officer learns what to request without the engine changing any decision. A snapshot test over the gold cases guards this. | Some information appears in both the checklist and the policy table. |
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

**Final rerun after the review-workflow changes** (commit `6089510`, no cache, `evaluation/holdout/final-*.json`). The workflow changes only add information for the officer. A snapshot test over the gold cases, plus an offline replay of all 44 labelled cases, shows no change to any draft, rule status or figure.

| Set | Gemini 3.1 Flash-Lite | Groq GPT-OSS 120B |
|---|---:|---:|
| Held-out 1 | 21 / 21, identical to the frozen run | not re-run |
| Held-out 2 | 11 / 11, identical to the frozen run | 9 / 11, both misses drafted Refer |

On HB01 and HB02, Groq 120B again labelled a lender debit without loan wording ("TVS CREDIT") as a transfer. The repeating-debit check put existing EMIs in doubt, so both files were referred instead of wrongly approved.

An earlier comparison ran a local Qwen 2.5 1.5B model on CPU over the original split ([evaluation/qwen-small.json](evaluation/qwen-small.json)). It got 1/6 drafts right. The validator rejected four of its outputs, and one accepted output was a false Reject.

### The review workflow, measured

An independent usability critique found 19 problems in the officer workflow. Examples: a file with no salary slips showed a green all-clear; an approval did not record the terms actually sanctioned; approving a failed Reject left no trace in the queue. The same Playwright script ran 12 officer tasks against the build before the fixes (`8cc7177`) and after them (`6089510`), counting clicks and keystrokes.

| Task | Before | After |
|---|---|---|
| See the draft and why | 5 clicks, reason only on a later tab | 3 clicks, reason on the first screen |
| Trace income and FOIR to source | 12 clicks, no arithmetic shown | 3 clicks, working shown inline |
| Find what to check on a file with no slips | not possible (green all-clear) | the missing months are named |
| Verify three scanned amounts | 18 clicks, 120 keys, 3 versions | 7 clicks, 40 keys, 1 version |
| Fix a mislabel repeated in 3 months | 17 clicks, 138 keys, 3 versions | 7 clicks, 46 keys, 1 version |
| Approve at counter-offer terms | not possible (stored at requested terms) | stored at ₹1,16,838.62 · 24 months |
| Approve a failed Reject | recorded, not flagged | recorded as a deviation and badged |
| Find a duplicate, filter to pending | not possible | flagged and filterable |
| Upload while AI is unavailable | developer error after filling the form | plain notice before filling |

Across all 12 tasks: 7 → 12 possible, 86 → 55 clicks, 640 → 380 keystrokes. Every task finishes in under about 2 seconds of app time in both builds, so clicks, keystrokes and whether the task is possible are the meaningful measures, not a human reading time.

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
- **Help text is hover-only.** Explanations of FOIR, rule ids and similar terms are tooltips, so they do not appear on touch screens or keyboard focus.
- **Free-tier quotas.** Groq allows 100 requests per day per model on the free tier, and Gemini's limits are set per project in AI Studio. The app caps provider calls with `INFERENCE_CALLS_PER_MINUTE` and `INFERENCE_CALLS_PER_DAY`. Google's free tier may use inputs to improve its products, which is one more reason the upload gate accepts only marked synthetic documents.
- **Only uploaded evidence.** There is no bureau, KYC or employer check: the system reads only what is uploaded.
- **No adding documents to an existing case.** If documents are missing, the officer uploads the complete set as a new application. The incomplete case cannot be closed or linked to the new one; it stays pending, flagged as a possible duplicate.
- **History flags are partial.** A superseded deviation stays visible in the queue, but a superseded above-request approval does not, and there is no filter for above-request sanctions. Both remain in the case history.
- **Inconsistencies have no resolve action.** A balance that does not reconcile can be inspected and the file referred or approved with a reason, but it cannot be marked resolved.

**What an enterprise deployment would still need.** These are deliberately not built. Partial versions would give false assurance:

- **Multi-level approval and authority limits.** A deviation is acknowledged by the deciding officer only; there is no maker-checker or second approver, and no sanction limits by amount or role.
- **Fraud escalation.** Possible document inconsistencies are flagged with guidance, but there is no referral workflow to a fraud or risk team.
- **Operational queues.** There is no assignment, ageing or SLA tracking, and no bulk work allocation. The queue suits tens of files, not thousands.
- **Integration.** There is no export to a loan origination system and no sanctioned-terms hand-off.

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

This was verified from a fresh clone: the image builds, passes its health check, runs as a non-root user with English and Hindi OCR, and keeps cases in the `cases` volume across restarts. Open http://localhost:8000. Under **Samples**, try C01 (clean approval), C02 (FOIR too high, with a counter-offer), C09 (a printed balance that does not add up) or C12 (scanned Hindi payslip).

### Tests and evaluation

Outside Docker you need Python 3.11, Tesseract with English and Hindi language data, and Node. On Windows, set `TESSERACT_CMD=wsl.exe` if Tesseract lives in WSL.

```sh
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m evaluation.run --provider gemini --dataset data/holdout --output evaluation/local-holdout1.json
```

The browser suite builds the UI and starts its own server, with fresh storage and raised local limits. That server's provider is a deterministic stand-in, so the suite spends no AI quota; the parser, engine and API are real. Set `E2E_LIVE=1` to use real providers, or `CREDITLENS_URL` to test a running deployment ([docs/deployment.md](docs/deployment.md)).

```sh
cd frontend && npm ci && npx playwright install chromium && npm run test:e2e
```

[evaluation/README.md](evaluation/README.md) lists the command, commit and blindness protocol behind every report.

## AI use

- **ChatGPT Codex** built the original implementation: planning, code, tests, synthetic data and documentation (see the git history).
- **Claude Code (Anthropic)** was used in the final phase, running parallel audit, implementation and QA agents. It produced the independent audit, the fixes to the engine, API and UI, the two held-out sets and their runs, and documentation. The commits were made under the author's account with that assistance.
- **At runtime,** Gemini and Groq label synthetic transactions and locate payslip lines. They never produce amounts or decisions.
