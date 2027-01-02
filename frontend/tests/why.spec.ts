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

// C-5 and C-6: Overview says why the draft is what it is, never shows green
// on an exception, and counts open items as "to resolve", not "failed".
test('Reject explains the failing rule with its limit and the counter-offer, without green', async ({ page }) => {
  await analyse(page, 'C02')
  await expect(page.locator('.verdict .decision')).toHaveText('Reject')
  const why = page.getByRole('region', { name: 'Why Reject' })
  await expect(why).toContainText('Fixed obligations ratio')
  await expect(why).toContainText('limit ≤ 50%')
  await expect(why).toContainText('Reject rule')
  await expect(why).toContainText('(POL-002)')
  await expect(why.locator('.why-offer')).toContainText('Counter-offer:')
  await expect(page.locator('.checklist.done')).toHaveCount(0)
  await expect(page.locator('.checklist')).toContainText('The draft is Reject because of the policy result below.')
  await expect(page.locator('.check-count')).toContainText('1 failed')
  await expect(page.locator('.check-count')).toContainText('0 to resolve')
  await why.getByRole('button', { name: 'Load into Simulate' }).click()
  await expect(page.getByRole('dialog', { name: 'Simulate loan terms' }).getByRole('note')).toContainText('counter-offer')
})

test('open scans count as to resolve, not failed, and the Decide button opens the Decision tab', async ({ page }) => {
  await analyse(page, 'C12')
  await expect(page.locator('.check-count')).toContainText('0 failed')
  await expect(page.locator('.check-count')).toContainText('1 to resolve')
  const why = page.getByRole('region', { name: 'Why Refer' })
  await expect(why).toContainText('Evidence integrity · 3 scanned amounts to verify · verify or correct them in the checklist to clear it (POL-008)')
  await expect(why).not.toContainText('open item')
  await expect(page.locator('.counter-quiet')).toHaveCount(0)
  await page.getByRole('button', { name: 'Decide', exact: true }).click()
  await expect(page.getByRole('tab', { name: 'Decision', exact: true })).toHaveAttribute('aria-selected', 'true')
  // FOIR passes but open items remain, so the "within the cap" line is withheld.
  await expect(page.locator('.counter-quiet')).toHaveCount(0)
})

test('Approve shows the all-checks-passed summary', async ({ page }) => {
  await analyse(page, 'C01')
  await expect(page.getByRole('region', { name: 'Why Approve' })).toContainText('All 9 checks passed under policy 1.0.')
})
