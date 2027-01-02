import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig } from '@playwright/test'

// Two modes:
// 1. CREDITLENS_URL set: test that running service (local or hosted). Nothing is started.
// 2. CREDITLENS_URL unset: build the UI and start a disposable local API on port 8123
//    with fresh case storage and usage limits raised for the test run.
//    From frontend/:  npm ci && npx playwright install chromium && npm run test:e2e
//    The local API uses a deterministic stand-in provider (tests/e2e_server.py), so no
//    model is called and no key is needed. E2E_LIVE=1 uses the configured real providers.
//    Needs the Python requirements and Tesseract (set TESSERACT_CMD=wsl.exe on Windows
//    if Tesseract lives in WSL).
//    CREDITLENS_PYTHON picks the interpreter (default "python").
const external = process.env.CREDITLENS_URL
const baseURL = external ?? 'http://127.0.0.1:8123'
const password = external ? process.env.CREDITLENS_REVIEW_PASSWORD : undefined
const python = process.env.CREDITLENS_PYTHON ?? 'python'
const factory = process.env.E2E_LIVE === '1' ? 'backend.main:create_app' : 'tests.e2e_server:app'

export default defineConfig({
  testDir: 'tests',
  timeout: 180_000,
  workers: 1,
  expect: { timeout: 12_000 },
  webServer: external
    ? undefined
    : {
        command: `npm --prefix frontend run build && "${python}" -m uvicorn ${factory} --factory --host 127.0.0.1 --port 8123 --no-access-log`,
        cwd: '..',
        url: 'http://127.0.0.1:8123/api/health',
        reuseExistingServer: false,
        timeout: 240_000,
        stdout: 'ignore',
        stderr: 'pipe',
        env: {
          ...(process.env as Record<string, string>),
          STORAGE_DIR: join(tmpdir(), `creditlens-e2e-${Date.now()}`),
          REVIEW_PASSWORD: '',
          UPLOAD_LIMIT_PER_MINUTE: '1000',
          ANALYSES_PER_HOUR: '1000',
          INFERENCE_CALLS_PER_MINUTE: process.env.E2E_LIVE === '1' ? '20' : '1000',
        },
      },
  use: {
    baseURL,
    httpCredentials: password
      ? { origin: new URL(baseURL).origin, username: 'reviewer', password }
      : undefined,
    channel: process.env.BROWSER_CHANNEL,
    screenshot: 'only-on-failure',
    viewport: { width: 1400, height: 920 },
  },
})
