# Hosting CreditLens

CreditLens runs as one Docker web service. The image includes the browser client, API, English and Hindi OCR, and generated fictional PDFs. Model requests use the configured cloud endpoints.

## Render

Use this repository as the Docker build source and choose a free web service. Use the root `Dockerfile` and `/api/health` as the health check. Configure `GROQ_API_KEY`, `GEMINI_API_KEY`, and a strong `REVIEW_PASSWORD` through Render environment variables. The login username is `reviewer`. Use free-tier inference projects and share the password privately with reviewers. The Render filesystem resets when the free service restarts or sleeps. Use the local Compose volume when case history needs to persist.

Health reports provider configuration and SQLite availability. Create a digital sample to verify Groq and C12 to verify Gemini's image route. The UI exposes the actual model used on the assessment. Unavailable providers return a visible error when both routes fail.

## Local and hosted limits

The upload gate allows up to six PDFs, 5 MB and 12 pages each, and 15 MB of combined file contents. Uploads require synthetic consent and the visible page marker. The application handles one analysis at a time. It limits case uploads and provider attempts per process, caches repeated requests in memory, and falls back after rate limits or request errors. Service limits reset when the process restarts. Use the free provider projects' own quota controls for account-wide limits.

Model catalogs and limits can change. Check [Groq's model list](https://console.groq.com/docs/models), [Groq's free plan limits](https://console.groq.com/docs/rate-limits), [Gemini's pricing](https://ai.google.dev/gemini-api/docs/pricing), and your [Gemini project limits](https://ai.google.dev/gemini-api/docs/rate-limits). The Groq models used in the benchmark have a published free limit of 10 requests per minute and 100 per day. Gemini limits vary by project. The checked-in defaults use the free-tier models that completed the benchmark.
