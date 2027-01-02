import { expect, test, type Page } from '@playwright/test'

// The officer's decision is recorded against one revision. A later correction
// supersedes it, and overriding the draft needs a real rationale.
async function openDraft(page: Page) {
  await page.getByRole('tab', { name: 'Decision', exact: true }).click()
  await expect(page.getByRole('heading', { name: /Officer decision/ })).toBeVisible()
}

function queueRow(page: Page, name: string) {
  return page.getByRole('row').filter({ has: page.getByText(name, { exact: true }) })
}

test('officer decides, a correction supersedes it, and an override needs a rationale', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C01' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Approve', { timeout: 135_000 })
  const caseUrl = page.url()

  // 1. Agree with the draft.
  await openDraft(page)
  const panel = page.locator('.decision-panel')
  await expect(panel.locator('label.choice', { hasText: 'Approve' })).toContainText('System draft')
  await panel.getByRole('radio', { name: /Approve/ }).check()
  await expect(panel.getByLabel('Reason for approving with open items')).toHaveCount(0)
  await panel.getByLabel('Officer name').fill('Asha Officer')
  await panel.getByLabel('Rationale').fill('Income, EMI and balances match the statements.')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toBeVisible()
  await expect(panel.locator('.decision-record')).toContainText('Officer: Approve')
  await expect(panel.locator('.decision-record')).toContainText('Asha Officer')
  await expect(panel.locator('.decision-record')).toContainText('version 1')
  await expect(panel.locator('.decision-record')).not.toContainText('Overrides draft')
  await expect(panel.getByRole('button', { name: 'Record decision' })).toHaveCount(0)

  await page.goto('/')
  await expect(queueRow(page, 'Ira Dev').first()).toContainText('Decided')
  await expect(queueRow(page, 'Ira Dev').first().locator('.officer-status')).toContainText('Approve')

  // 2. A correction creates revision 2 and supersedes the decision.
  await page.goto(caseUrl)
  await page.getByRole('tab', { name: 'Transactions', exact: true }).click()
  await page.getByRole('button', { name: /Correct NACH EMI/ }).first().click()
  await page.getByLabel(/New classification/).selectOption('uncertain')
  await page.getByLabel('Review reason').fill('Confirm whether the debit is an active loan.')
  await page.getByRole('button', { name: 'Save and recalculate' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Refer')
  await page.getByRole('tab', { name: 'History', exact: true }).click()
  await expect(page.locator('.history').last()).toContainText('Officer: Approve')
  await expect(page.locator('.history').last()).toContainText('Superseded')
  await expect(page.locator('.history').first()).not.toContainText('Officer:')
  await openDraft(page)
  await expect(panel.locator('.superseded-note')).toContainText('decide again')
  // The superseded decision must not look current anywhere except History.
  await expect(panel.locator('.decision-record')).toHaveCount(0)
  await expect(page.locator('.verdict')).not.toContainText('Officer decision: Approve')
  await page.goto('/')
  const superseded = queueRow(page, 'Ira Dev').first().locator('.officer-status')
  await expect(superseded).toContainText('Superseded — decide again')
  await expect(superseded).not.toContainText('Approve')

  // 3. Approving with open items asks for an integrity override reason.
  await page.goto(caseUrl)
  await openDraft(page)
  await panel.getByRole('radio', { name: /Approve/ }).check()
  await expect(panel.getByLabel('Reason for approving with open items')).toBeVisible()

  // 4. Overriding the draft with a thin rationale is blocked, then succeeds.
  await panel.getByRole('radio', { name: /Reject/ }).check()
  await expect(panel.getByLabel('Reason for approving with open items')).toHaveCount(0)
  await expect(panel.getByRole('status')).toContainText('overriding the policy draft')
  await panel.getByLabel('Officer name').fill('Asha Officer')
  await panel.getByLabel('Rationale').fill('No loan')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('alert')).toContainText('at least 20 characters')
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toHaveCount(0)
  await panel
    .getByLabel('Rationale')
    .fill('The recurring debit is an undisclosed loan, so obligations exceed policy.')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toBeVisible()
  await expect(panel.locator('.decision-record')).toContainText('Officer: Reject')
  await expect(panel.locator('.decision-record')).toContainText('Overrides draft Refer')
  await expect(panel.locator('.decision-record')).toContainText('version 2')

  await page.goto('/')
  const row = queueRow(page, 'Ira Dev').first()
  await expect(row).toContainText('Decided')
  await expect(row.locator('.officer-status')).toContainText('Reject')
  await expect(row.locator('.outcome')).toContainText('Refer')
  expect(errors).toEqual([])
})
