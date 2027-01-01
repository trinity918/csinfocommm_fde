import { expect, test } from '@playwright/test'

test.use({ timezoneId: 'America/Los_Angeles' })

test('application dates stay on the original calendar day across time zones', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: /^Samples/ }).click()
  const row = page.getByRole('row').filter({ has: page.getByRole('button', { name: 'Use sample C01' }) })
  await expect(row.locator('.date')).toHaveText('1 Oct 2026')
})
