# CreditLens

CreditLens helps a credit officer review a fictional personal-loan application. Upload synthetic bank statements and payslips to inspect income, existing EMIs, daily balances, returned payments, and the findings behind a draft approval, rejection, or referral. A source-backed correction creates a new assessment and keeps the original decision history.

**Live review workspace** · [CreditLens on Render](https://creditlens-fde-918.onrender.com). Sign in as `reviewer` using the password shared privately. The free service can take about a minute to wake and clears stored cases on restart. See the [deployment guide](docs/deployment.md).

**Demo** · [Download the 3:25 walkthrough](https://github.com/trinity918/csinfocommm_fde/releases/download/v1.0.0/creditlens-demo.mp4).

## Run locally

Install Docker with Compose v2. Clone this repository and copy `.env.example` to `.env`. Set `GROQ_API_KEY` and `GEMINI_API_KEY` from free-tier projects.

```sh
git clone https://github.com/trinity918/csinfocommm_fde.git
cd csinfocommm_fde
docker compose up --build
```

Open [localhost:8000](http://localhost:8000). Under **Samples**, try C01 for a complete review or C12 for a Hindi scan that requires verification. Each uploaded PDF page must carry the visible marker `SYNTHETIC SAMPLE`. Use fictional documents only. The Docker volume preserves PDFs and assessment history between runs.

## How it works

```mermaid
flowchart LR
    A[React review desk] --> B[FastAPI]
    B --> C[PyMuPDF and Tesseract]
    C --> D[Groq or Gemini: source IDs and labels]
    D --> E[Balance checks, Decimal math, nine policy rules]
    E --> F[(SQLite: PDFs and assessment versions)]
    F --> A
```

Groq GPT-OSS 20B handles text classification. Gemini 3.1 Flash-Lite handles scanned pay fields and can take over if Groq fails. Numeric values come from document evidence. The engine reconciles monthly statements, computes EMI and FOIR, evaluates the [fictional policy](docs/policy.md), and renders the note. Scan verification and transaction corrections require an officer and produce a new revision. Simulations leave the saved application intact.

## Tests and evaluation

For tests outside Docker, use Python 3.11, Tesseract with English and Hindi language packs, and Node 24 for the browser suite. Set `TESSERACT_CMD=wsl.exe` on Windows if Tesseract is installed under the default WSL distribution.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
python data/generate.py
python -m evaluation.run --provider groq --output evaluation/groq.json
python -m evaluation.run --provider gemini --output evaluation/gemini.json
```

Set `LIVE_INFERENCE=1` to include the real cloud API test. With the app running and disposable case storage, run the browser workflow.

```sh
cd frontend
npm ci
npx playwright install chromium
npm run test:e2e
```

| Held-out model | Drafts | Transaction labels | Macro F1 | Median inference | Input / output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Groq GPT-OSS 20B | 6 / 6 | 87 / 87 | 1.00 | 1.30 s | 3,299 / 1,607 |
| Gemini 3.1 Flash-Lite | 6 / 6 | 87 / 87 | 1.00 | 3.66 s | 2,670 / 1,117 |
| Groq GPT-OSS 120B | 6 / 6 | 87 / 87 | 1.00 | 1.22 s | 3,299 / 1,743 |
| Qwen 2.5 1.5B, CPU only | 1 / 6 | 26 / 87 | 0.346 | 27.73 s | 984 / 307 |

All three cloud runs matched 36 financial fields and 18 net-pay source lines. The 1.5B decoder failed source validation on four cases. Its two accepted outputs include a false Reject from mislabeled returned payments. The table shows token usage and median latency for completed cases. The [evaluation reports](evaluation/) include per-class precision and recall, rejected responses, timings, and token usage.

Cloud runs fit within free quotas. The local Docker service used 155–169 MiB at idle in two test runs. The image reported 215 MB of registry content. The separate CPU benchmark used approximately 2 GiB RSS while generating responses.

## Limits

Two synthetic statement layouts and printed English and Hindi slips have been tested. The dataset contains six held-out applicants and repeats several transaction descriptions. Handwritten documents, arbitrary bank templates, and real underwriting are outside the evaluated scope. Discrepancy checks can identify inconsistent evidence. A credit officer must verify it and make the final decision.

AI-use disclosure. ChatGPT Codex assisted with planning, implementation, tests, synthetic cases, and documentation. Groq and Gemini classify synthetic evidence at runtime.
