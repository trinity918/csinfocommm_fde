import { expect, test, type Page } from '@playwright/test'

// C-1 and C-9: an approval records its terms. Approving while a Reject rule
// still fails at those terms is an acknowledged policy deviation, flagged in the
// queue. Counter-offer and Simulate terms can be carried into the decision.
async function analyse(page: Page, sample: string) {
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample ' + sample }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toBeVisible({ timeout: 135_000 })
  return page.url()
}

test('approving a FOIR reject at the requested terms is an acknowledged, flagged deviation', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  const url = await analyse(page, 'C02')
  const id = decodeURIComponent(url.split('/cases/')[1]).slice(0, 8)
  await page.getByRole('button', { name: 'Decide', exact: true }).click()
  const panel = page.locator('.decision-panel')
  await panel.getByRole('radio', { name: /^Approve/ }).check()
  await expect(panel.getByRole('radio', { name: /Requested terms/ })).toBeChecked()
  const box = panel.locator('.deviation-box')
  await expect(box).toContainText('Policy deviation.')
  await expect(box).toContainText('Fixed obligations ratio (POL-002) fails at these terms')
  await expect(panel.locator('.sanction-check')).toContainText('FOIR 61.04% · Policy draft at these terms: Reject')
  await expect(panel).toContainText('Deviations are not independently approved in this version.')
  await panel.getByLabel('Officer name').fill('Dev Officer')
  await panel.getByLabel('Rationale').fill('Long employer tenure and a spouse income outside the file.')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('alert').last()).toContainText('Acknowledge the policy deviation')
  await box.getByRole('checkbox', { name: 'I understand this approval is a policy deviation.' }).check()
  await panel.getByRole('button', { name: 'Record decision' }).click()
  const record = panel.locator('.decision-record')
  await expect(record.locator('.deviation-badge')).toHaveText('Deviation')
  await expect(record).toContainText('Approved terms.')
  await expect(record).toContainText('policy draft at these terms Reject')
  await expect(record).toContainText('Approved although POL-002 fails at the approved terms.')

  // UX2-16: a cold load of the queue (no Workspace styles yet) still styles the badge.
  await page.goto('/')
  await page.reload()
  const row = page.getByRole('row').filter({ has: page.getByText('#' + id, { exact: true }) })
  await expect(row.locator('.deviation-badge')).toHaveText('Deviation')
  const background = await row.locator('.deviation-badge').evaluate((el) => getComputedStyle(el).backgroundColor)
  expect(background).not.toBe('rgba(0, 0, 0, 0)')
  expect(background).not.toBe('transparent')
  expect(errors).toEqual([])
})

test('approving at compliant counter-offer terms is not a deviation', async ({ page }) => {
  const url = await analyse(page, 'C02')
  const id = decodeURIComponent(url.split('/cases/')[1]).slice(0, 8)
  await page.getByRole('tab', { name: 'Policy', exact: true }).click()
  const largest = page.locator('.finding', { hasText: 'POL-002' }).locator('.counter-option', {
    hasText: 'Largest principal',
  })
  await largest.getByRole('button', { name: 'Use these terms in the decision' }).click()
  await expect(page.getByRole('tab', { name: 'Decision', exact: true })).toHaveAttribute('aria-selected', 'true')
  const panel = page.locator('.decision-panel')
  await expect(panel.getByRole('radio', { name: /^Approve/ })).toBeChecked()
  await expect(panel.getByRole('radio', { name: /Counter-offer: largest principal/ })).toBeChecked()
  await expect(panel.locator('.sanction-check')).toContainText('Policy draft at these terms: Approve')
  await expect(panel.locator('.deviation-box')).toHaveCount(0)
  // UX2-4: not an override; only the normal rationale is needed.
  await expect(panel).toContainText('Approving at counter-offer terms. The policy draft at these terms is Approve.')
  await expect(panel).not.toContainText('You are overriding')
  await panel.getByLabel('Officer name').fill('Dev Officer')
  await panel.getByLabel('Rationale').fill('Reduced amount')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  const record = panel.locator('.decision-record')
  await expect(record).toContainText('Approved terms.')
  await expect(record).toContainText('policy draft at these terms Approve')
  await expect(record.locator('.deviation-badge')).toHaveCount(0)
  await expect(record).not.toContainText('Overrides draft')
  await expect(record).toContainText('Approved at revised terms (requested terms drafted Reject)')
  // UX2-6: terms can no longer be handed to a decided revision.
  await expect(page.getByRole('button', { name: 'Use these terms in the decision' })).toHaveCount(0)
  // UX2-5: the approved terms are visible outside the record.
  await expect(page.locator('.officer-line')).toContainText('Officer decision: Approve at ₹1,16,838.62 · 24 mo by Dev Officer')
  await page.getByRole('link', { name: 'Review queue' }).click()
  const row = page.getByRole('row').filter({ has: page.getByText('#' + id, { exact: true }) })
  await expect(row).toContainText('Decided')
  await expect(row.locator('.officer-status small')).toContainText('Approve · ₹1,16,838.62 · 24 mo · Dev Officer')
  await expect(row.locator('.deviation-badge')).toHaveCount(0)
})

test('Simulate hands its terms to the decision form as other terms', async ({ page }) => {
  await analyse(page, 'C01')
  await page.getByRole('button', { name: 'Simulate' }).click()
  const dialog = page.getByRole('dialog', { name: 'Simulate loan terms' })
  await dialog.getByLabel('Principal (₹)').fill('150000')
  await dialog.getByLabel('Tenor (months)').fill('36')
  await dialog.getByRole('button', { name: 'Compare scenario' }).click()
  await dialog.getByRole('button', { name: 'Use these terms in the decision' }).click()
  await expect(dialog).toHaveCount(0)
  const panel = page.locator('.decision-panel')
  await expect(panel.getByRole('radio', { name: /Other terms/ })).toBeChecked()
  await expect(panel.getByLabel('Principal (₹)')).toHaveValue('150000')
  await expect(panel.getByLabel('Tenor (months)')).toHaveValue('36')
  await expect(panel.locator('.sanction-check')).toContainText('Policy draft at these terms: Approve')
})
