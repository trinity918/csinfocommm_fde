import { expect, test, type Page } from '@playwright/test'

async function analyse(page: Page, sample: string) {
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample ' + sample }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toBeVisible({ timeout: 135_000 })
}

// C-8: each figure shows its numbers substituted; passes show their observed
// value; passes close to a limit are marked, for display only.
test('figures show worked arithmetic and pass rows show the observed value', async ({ page }) => {
  await analyse(page, 'C01')
  const foir = page.locator('details.fact', { has: page.locator('summary > span', { hasText: /^FOIR$/ }) })
  await foir.locator('summary').click()
  await expect(foir.locator('.working')).toHaveText('100 × (₹8,500.00 + ₹14,122.04) ÷ ₹68,000.00 = 33.27%; limit 50%')
  const income = page.locator('details.fact', { hasText: 'Monthly income' })
  await income.locator('summary').click()
  await expect(income.locator('.working')).toContainText('(Jul 2026)')
  await page.getByRole('tab', { name: 'Policy', exact: true }).click()
  await expect(page.locator('.finding', { hasText: 'POL-002' }).locator('.rule-observed')).toHaveText('33.27% (≤ 50%)')
  await expect(page.locator('.near-limit')).toHaveCount(0)
})

test('a pass at the FOIR cap is marked near the limit without changing the draft', async ({ page }) => {
  await analyse(page, 'C05')
  await expect(page.locator('.verdict .decision')).toHaveText('Approve')
  await expect(page.getByRole('region', { name: 'Why Approve' })).toContainText(
    'Near the limit: Fixed obligations ratio 50.00% (≤ 50%).',
  )
  // Shown on the first screen too, on the figure the rule checks.
  await expect(page.locator('details.fact', { has: page.locator('summary > span', { hasText: /^FOIR$/ }) }).locator('.near-limit')).toHaveText('Near limit')
  await expect(page.locator('details.fact .near-limit')).toHaveCount(1)
  await page.getByRole('tab', { name: 'Policy', exact: true }).click()
  await expect(page.locator('.finding', { hasText: 'POL-002' }).locator('.near-limit')).toHaveText('Near limit')
})
