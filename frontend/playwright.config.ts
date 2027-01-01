import { defineConfig } from '@playwright/test'

const baseURL = process.env.CREDITLENS_URL ?? 'http://127.0.0.1:8000'
const password = process.env.CREDITLENS_REVIEW_PASSWORD

export default defineConfig({
  testDir: 'tests',
  timeout: 180_000,
  workers: 1,
  expect: { timeout: 12_000 },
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
