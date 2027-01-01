import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  timeout: 180_000,
  workers: 1,
  expect: { timeout: 12_000 },
  use: {
    baseURL: process.env.CREDITLENS_URL ?? 'http://127.0.0.1:8000',
    channel: process.env.BROWSER_CHANNEL,
    screenshot: 'only-on-failure',
    viewport: { width: 1400, height: 920 },
  },
})
