import { expect, test, type Page } from '@playwright/test'

// Independent QA checks of the officer decision workflow that decision.spec.ts
// does not cover: integrity override, stale tabs, read-only record, printed
// note and the narrow layout.

async function analyse(page: Page, sample: string, draft: string) {
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample ' + sample }).click()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText(draft, { timeout: 135_000 })
  return page.url()
}

async function draftTab(page: Page) {
  await page.getByRole('tab', { name: 'Decision', exact: true }).click()
  return page.locator('.decision-panel')
}

async function fits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

test('integrity override is required to approve with open items and the record is read-only', async ({ page }) => {
  await analyse(page, 'C09', 'Refer')
  const panel = await draftTab(page)
  await panel.getByRole('radio', { name: /Approve/ }).check()
  await expect(panel.getByLabel('Reason for approving with open items')).toBeVisible()
  await panel.getByLabel(/Officer name/).fill('QA Reviewer')
  await panel.getByLabel('Rationale').fill('Statement balances were rechecked against the bank portal today.')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('alert')).toContainText('Approving with open items needs a reason of at least 20 characters')
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toHaveCount(0)
  await panel.getByLabel('Reason for approving with open items').fill('ok')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toHaveCount(0)
  await panel
    .getByLabel('Reason for approving with open items')
    .fill('The bank confirmed in writing that the printed balance was a typing error.')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toBeVisible()
  const record = panel.locator('.decision-record')
  await expect(record).toContainText('Approved with open items')
  await expect(record).toContainText('QA Reviewer')
  // Read-only: no editable controls remain for this revision.
  await expect(panel.locator('input, textarea, select')).toHaveCount(0)
  await expect(panel.getByRole('button', { name: 'Record decision' })).toHaveCount(0)

  // Printed note carries the decision and no DRAFT watermark.
  await page.emulateMedia({ media: 'print' })
  await expect(page.locator('.print-head')).toContainText('Decision note')
  await expect(page.locator('.signoff')).toContainText('QA Reviewer')
  await expect(page.locator('.signoff')).toContainText('Reason for approving with open items')
  const mark = await page.locator('.draft').evaluate((el) => getComputedStyle(el, '::before').content)
  expect(mark === 'none' || mark === 'normal' || mark === '').toBe(true)
  await expect(page.locator('.decision-panel form')).toBeHidden()
})

test('undecided print shows a DRAFT watermark and blank sign-off; 390px layout fits', async ({ page }) => {
  await analyse(page, 'C01', 'Approve')
  await draftTab(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await fits(page)
  await page.emulateMedia({ media: 'print' })
  await expect(page.locator('.print-head')).toContainText('Not a credit decision until an officer decides')
  const mark = await page.locator('.draft').evaluate((el) => getComputedStyle(el, '::before').content)
  expect(mark).toContain('DRAFT')
  await expect(page.locator('.signoff')).toContainText('Signature and date')
  await page.emulateMedia({ media: 'screen' })
  await page.goto('/')
  await fits(page)
})

test('a stale tab cannot record a decision after another tab decided or corrected', async ({ browser }) => {
  const context = await browser.newContext({
    httpCredentials: process.env.CREDITLENS_REVIEW_PASSWORD
      ? { username: 'reviewer', password: process.env.CREDITLENS_REVIEW_PASSWORD }
      : undefined,
  })
  const first = await context.newPage()
  const url = await analyse(first, 'C01', 'Approve')
  const second = await context.newPage()
  await second.goto(url)
  await expect(second.locator('.verdict .decision')).toHaveText('Approve')
  const stale = await draftTab(second)

  // Tab 1 corrects a row, creating revision 2.
  await first.getByRole('tab', { name: 'Transactions', exact: true }).click()
  await first.getByRole('button', { name: /Correct NACH EMI/ }).first().click()
  await first.getByLabel(/New classification/).selectOption('uncertain')
  await first.getByLabel('Review reason').fill('Confirm whether the debit is an active loan.')
  await first.getByRole('button', { name: 'Save and recalculate' }).click()
  await expect(first.locator('.verdict .decision')).toHaveText('Refer')

  // Tab 2 still shows revision 1 and tries to approve it.
  await stale.getByRole('radio', { name: /Approve/ }).check()
  await stale.getByLabel(/Officer name/).fill('Stale Tab')
  await stale.getByLabel('Rationale').fill('Looks fine on the numbers shown.')
  await stale.getByRole('button', { name: 'Record decision' }).click()
  await expect(stale.getByRole('alert')).toContainText(/changed|refresh/i)
  await expect(stale.getByRole('heading', { name: 'Officer decision recorded' })).toHaveCount(0)

  // Tab 1 records on revision 2; tab 2, reloaded, sees the read-only record.
  const panel = await draftTab(first)
  await panel.getByRole('radio', { name: /Refer/ }).check()
  await panel.getByLabel(/Officer name/).fill('Fresh Tab')
  await panel.getByLabel('Rationale').fill('Loan status must be confirmed first.')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toBeVisible()
  await second.reload()
  const reloaded = await draftTab(second)
  await expect(reloaded.getByRole('heading', { name: 'Officer decision recorded' })).toBeVisible()
  await expect(reloaded.locator('.decision-record')).toContainText('version 2')
  await context.close()
})
