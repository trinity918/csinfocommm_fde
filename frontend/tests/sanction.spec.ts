import { expect, test, type Page } from '@playwright/test'

async function analyse(page: Page, sample: string) {
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample ' + sample }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toBeVisible({ timeout: 135_000 })
  return decodeURIComponent(page.url().split('/cases/')[1]).slice(0, 8)
}

const row = (page: Page, id: string) =>
  page.getByRole('row').filter({ has: page.getByText('#' + id, { exact: true }) })

// N-1, N-2, N-3: an approval above the request and outside policy is confirmed,
// the note reports the approved-terms result, and a later correction warns
// before superseding it and leaves a trace in the queue.
test('an above-request deviation is confirmed, reported in the note and survives a correction', async ({ page }) => {
  const id = await analyse(page, 'C01')
  await expect(page.locator('.verdict .decision')).toHaveText('Approve')
  await page.getByRole('button', { name: 'Decide', exact: true }).click()
  const panel = page.locator('.decision-panel')
  await panel.getByRole('radio', { name: /^Approve/ }).check()
  await panel.getByRole('radio', { name: /Other terms/ }).check()
  await panel.getByLabel('Principal (₹)').fill('600000')
  await expect(panel.locator('.above-box')).toContainText('Above the requested amount.')
  await expect(panel.locator('.sanction-check')).toContainText('Policy draft at these terms: Reject')
  await panel.getByLabel('Officer name').fill('Sanction Officer')
  await panel.getByLabel('Rationale').fill('Strong employer letter and collateral outside this file.')
  await panel.getByRole('checkbox', { name: 'I understand this approval is a policy deviation.' }).check()
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('alert').last()).toContainText('Confirm that you are sanctioning more')
  await panel.getByRole('checkbox', { name: 'I confirm sanctioning more than the applicant requested.' }).check()
  await panel.getByRole('button', { name: 'Record decision' }).click()
  const record = panel.locator('.decision-record')
  await expect(record).toContainText('Above requested amount')
  await expect(record).toContainText('₹6,00,000.00 approved against ₹3,00,000.00 requested')

  // The note no longer says "All 9 checks passed" without qualification.
  const draft = page.locator('.draft')
  await expect(draft.locator('.note-heading')).toHaveText('System draft at the requested terms')
  await expect(draft.locator('.system-note')).toContainText('At the requested terms, all 9 checks passed')
  const block = draft.locator('.approved-block')
  await expect(block).toContainText('At the approved terms')
  await expect(block).toContainText('Policy draft at these terms: Reject')
  await expect(block).toContainText('POL-002 Fixed obligations ratio: fails')
  const text = decodeURIComponent((await page.getByRole('link', { name: 'Download text' }).getAttribute('href'))!)
  expect(text).toContain('AT THE APPROVED TERMS')
  expect(text).toContain('POLICY CHECKS AT THE REQUESTED TERMS')
  expect(text).not.toMatch(/^All \d+ checks passed/m)
  expect(text).toContain('Above requested amount: ₹6,00,000.00 approved against ₹3,00,000.00 requested')
  await page.emulateMedia({ media: 'print' })
  await expect(draft.locator('.approved-block')).toBeVisible()
  await expect(page.locator('.print-table').last()).toBeVisible()
  await expect(draft.locator('h3', { hasText: 'Policy checks at the requested terms' })).toBeVisible()
  await page.emulateMedia({ media: 'screen' })

  // N-3 (b): a correction warns and needs a tick before superseding a deviation.
  await page.getByRole('tab', { name: 'Transactions', exact: true }).click()
  await page.getByRole('button', { name: 'Correct POS GROCERY MARKET 2026-07-13' }).click()
  const dialog = page.getByRole('dialog', { name: 'Correct classification' })
  await expect(dialog.locator('.supersede-notice')).toContainText(
    'Saving creates version 2 and supersedes the recorded decision (Approve · policy deviation by Sanction Officer)',
  )
  await dialog.getByLabel(/New classification/).selectOption('transfer')
  await dialog.getByLabel('Review reason').fill('Paid to own account.')
  const save = dialog.getByRole('button', { name: 'Save and recalculate' })
  await expect(save).toBeDisabled()
  await dialog.getByRole('checkbox', { name: /supersedes a recorded policy-deviation approval/ }).check()
  await save.click()
  await expect(dialog).toHaveCount(0)

  // N-3 (a): the queue still shows the deviation, as superseded, and filters it.
  await page.goto('/')
  await expect(row(page, id).locator('.officer-status')).toContainText('Deviation (superseded)')
  await page.getByLabel('Filter officer decision').selectOption('deviation')
  await expect(row(page, id)).toHaveCount(1)
})

test('a longer tenure is a neutral note and a FOIR at the cap is flagged near the limit', async ({ page }) => {
  await analyse(page, 'C02')
  await page.getByRole('button', { name: 'Decide', exact: true }).click()
  const panel = page.locator('.decision-panel')
  await panel.getByRole('radio', { name: /^Approve/ }).check()
  await panel.getByRole('radio', { name: /Counter-offer: largest principal/ }).check()
  await expect(panel.locator('.sanction-check .near-limit')).toHaveText('Near limit')
  await panel.getByRole('radio', { name: /Counter-offer: shortest tenure/ }).check()
  await expect(panel.locator('.sanction-note')).toContainText('Tenure longer than requested: 52 vs 24 months')
  await expect(panel.locator('.above-box')).toHaveCount(0)
})

// N-5: a rationale is not carried across a change of decision or terms, and
// the Refer starter text must be completed before saving.
test('the rationale resets on a change and the Refer starter must be edited', async ({ page }) => {
  await analyse(page, 'C09')
  await page.getByRole('button', { name: 'Decide', exact: true }).click()
  const panel = page.locator('.decision-panel')
  await panel.getByRole('radio', { name: /^Approve/ }).check()
  await panel.getByLabel('Rationale').fill('Written for approving this file.')
  await panel.getByRole('radio', { name: /^Refer/ }).check()
  await expect(panel.getByLabel('Rationale')).toHaveValue('')
  await expect(panel).toContainText('The rationale was cleared because the decision or the approved terms changed.')
  await panel.getByRole('button', { name: /Start from: Refer for document verification/ }).click()
  await panel.getByLabel('Officer name').fill('Starter Officer')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('alert').last()).toContainText('Replace the bracketed text')
  const rationale = panel.getByLabel('Rationale')
  await rationale.fill((await rationale.inputValue()).replace('[describe what does not reconcile]', 'the 05 Aug balance is ₹500 high'))
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toBeVisible()
})
