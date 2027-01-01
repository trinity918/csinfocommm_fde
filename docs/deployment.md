# Hosting CreditLens

CreditLens runs as one Docker web service. The image includes the browser client, API, English and Hindi OCR, and generated fictional PDFs. Model requests use the configured cloud endpoints.

## Render

Use this repository as the Docker build source and choose a free web service. Use the root `Dockerfile` and `/api/health` as the health check. Configure `GROQ_API_KEY`, `GEMINI_API_KEY`, and a strong `REVIEW_PASSWORD` through Render environment variables. The login username is `reviewer`. Use free-tier inference projects and share the password privately with reviewers. The Render filesystem resets when the free service restarts or sleeps. Use the local Compose volume when case history needs to persist.

Health reports provider configuration and SQLite availability. Docker marks the service healthy once SQLite responds and at least one provider is configured. Create a digital sample to verify Groq and C12 to verify Gemini's image route. The UI exposes the actual model used on the assessment. Unavailable providers return a visible error when both routes fail.

### Slow first load or a 502

Free Render instances sleep after a period without traffic. The first request after that wakes the container, which can take up to about a minute. During that time the browser may wait, show a Render loading page, or return a 502. That is a cold start, not a broken deployment. Wait 30–60 seconds and reload. Opening `/api/health` first is a quick way to wake the service; it needs no password and returns `{"status":"ok", ...}` once the app is up. In one check the first health request after sleep took about 12 seconds.

Do not redeploy to fix a cold start. A redeploy rebuilds the image and takes longer than waking the service. It also clears stored cases, as any restart does. Look at the Render runtime logs only if the service still fails after several minutes of retrying. For review, the local Compose startup is always available as an alternative.

The browser suite creates more cases than the default per-process limits allow (8 uploads a minute, 30 analyses an hour). Start a local test server with higher limits and fresh storage, for example `UPLOAD_LIMIT_PER_MINUTE=1000 ANALYSES_PER_HOUR=1000 STORAGE_DIR=/tmp/creditlens-e2e uvicorn backend.main:create_app --factory --port 8000`. Then run `npm run test:e2e` from `frontend/`, with `CREDITLENS_URL` set if you used a different port. To run the browser tests against the hosted service, set `CREDITLENS_URL` to the public URL and `CREDITLENS_REVIEW_PASSWORD` to the login password in the test process. Tests create synthetic applications and consume free-tier inference quota.

## Local and hosted limits

The upload gate allows up to six PDFs, 5 MB and 12 pages each, and 15 MB of combined file contents. Uploads require synthetic consent and the visible page marker. The application handles one analysis at a time. It limits case uploads and provider attempts per process, caches repeated requests in memory, and falls back after rate limits or request errors. Service limits reset when the process restarts. Use the free provider projects' own quota controls for account-wide limits.

Model catalogs and limits can change. Check [Groq's model list](https://console.groq.com/docs/models), [Groq's free plan limits](https://console.groq.com/docs/rate-limits), [Gemini's pricing](https://ai.google.dev/gemini-api/docs/pricing), and your [Gemini project limits](https://ai.google.dev/gemini-api/docs/rate-limits). The Groq models used in the benchmark have a published free limit of 10 requests per minute and 100 per day. Gemini limits vary by project. The checked-in defaults use the free-tier models that completed the benchmark.
