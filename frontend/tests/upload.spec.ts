import { expect, test } from '@playwright/test'

// C-13: the form says which documents are needed before anything is uploaded.
test('the upload form lists the required documents for the application date', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'New application' }).click()
  const needs = page.getByRole('list', { name: 'Required documents' })
  await expect(needs).toContainText('the 3 full months before the application date')
  await page.getByLabel('Application date').fill('2026-10-01')
  await expect(needs).toContainText('Bank statements for Jul, Aug and Sep 2026 and the three matching salary slips.')
  await page.getByLabel('Application date').fill('2027-02-15')
  await expect(needs).toContainText('Nov 2026, Dec 2026 and Jan 2027')
  await expect(needs).toContainText('SYNTHETIC SAMPLE')
  await expect(needs).toContainText('PDF only. Up to 6 files, 12 pages and 5 MB each, 15 MB in total.')
  await page.locator('input[type=file]').setInputFiles({
    name: 'notes.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('x'),
  })
  await expect(page.getByRole('alert')).toHaveText("'notes.txt' is not a PDF. Only PDF files can be uploaded.")
  await page.locator('input[type=file]').setInputFiles('../data/samples/C01/statement.pdf')
  await expect(page.getByText('Only one file is attached.')).toBeVisible()
  // The provider is configured in this run, so there is no outage notice.
  await expect(page.locator('.outage')).toHaveCount(0)
})

// C-12: an outage is announced before the officer fills in the form.
test('the upload form warns when automatic reading is unavailable', async ({ page }) => {
  await page.route('**/api/health', (route) =>
    route.fulfill({ json: { status: 'unconfigured', providers: [], version: 'test' } }),
  )
  await page.goto('/')
  await page.getByRole('button', { name: 'New application' }).click()
  await expect(page.locator('.outage')).toContainText('Automatic reading is unavailable right now')
})

// QA2-15: after the 1st, the return window needs the current month's statement
// up to the day before; the hint and the checklist both say which one.
test('a mid-month application asks for the current month statement', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C01' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByLabel('Application date').fill('2026-10-15')
  await expect(page.getByRole('list', { name: 'Required documents' })).toContainText(
    'Bank statements for Jul, Aug and Sep 2026, the three matching salary slips, and a statement from 1 Oct through 14 Oct 2026 for the returned-payment window.',
  )
  await page.getByLabel('Application date').fill('2026-10-02')
  await expect(page.getByRole('list', { name: 'Required documents' })).toContainText(
    'and a statement for 1 Oct 2026 for the returned-payment window.',
  )
  await page.getByLabel('Application date').fill('2026-10-15')
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Refer', { timeout: 135_000 })
  await expect(page.locator('.checklist')).toContainText(
    'Request the statement for 1 Oct through 14 Oct 2026 so the returned-payment window is fully covered.',
  )
})
