import { expect, test } from '@playwright/test'

// C09 has one printed running balance inflated by ₹500. The officer must see
// the printed and recomputed values, the difference, and the affected line.
test('a balance discrepancy shows printed, recomputed and difference with the line flagged', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C09' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Refer', { timeout: 135_000 })

  const checklist = page.getByRole('region', { name: 'Before you decide' })
  const card = checklist.locator('.discrepancy')
  await expect(card).toHaveCount(1)
  // C-4: framed as a possible document inconsistency, not a routine check.
  const row = checklist.locator('li.inconsistency')
  await expect(row.locator('.kind')).toHaveText('Inconsistency')
  await expect(row).toContainText('It is not proof of fraud. Obtain the original statement from the bank')
  await expect(card).toContainText('05 Aug 2026')
  await expect(card.locator('dd').nth(0)).toHaveText('₹57,900.00')
  await expect(card.locator('dd').nth(1)).toHaveText('₹57,400.00')
  await expect(card.locator('dd').nth(2)).toHaveText('+₹500.00')
  // Figures built on that statement line are marked provisional.
  await expect(page.locator('details.fact', { hasText: 'Average balance' }).locator('.badge')).toHaveText(
    'Provisional',
  )

  await checklist.getByRole('button', { name: 'View evidence' }).first().click()
  const panel = page.getByRole('complementary', { name: 'Source documents' })
  await expect(panel.locator('.highlight')).toBeVisible()
  await expect(panel.locator('.excerpt')).toContainText('57,900')

  await page.getByRole('tab', { name: 'Transactions', exact: true }).click()
  const flagged = page.locator('.transaction.flagged')
  await expect(flagged).toHaveCount(1)
  await expect(flagged).toContainText('05 Aug 2026')
  await expect(flagged).toContainText('Balance printed ₹57,900.00, recomputed ₹57,400.00')
  // C-14: running balance with a true minus sign on debits.
  await expect(flagged.locator('.balance-mismatch')).toHaveText('Balance ₹57,900.00')
  await expect(page.locator('.transaction').first().locator('.amounts')).toContainText('Balance')
  await expect(page.locator('.transaction .amounts strong', { hasText: '−₹' }).first()).toBeVisible()
  expect(errors).toEqual([])
})
