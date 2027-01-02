import { expect, test } from '@playwright/test'

// C-11: once decided, the printed note and the text export carry the recorded
// decision, terms and deviation instead of a blank draft sign-off.
test('the printed note and text export reflect the recorded decision', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C02' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Reject', { timeout: 135_000 })
  await page.getByRole('button', { name: 'Decide', exact: true }).click()

  const download = page.getByRole('link', { name: 'Download text' })
  const before = decodeURIComponent((await download.getAttribute('href'))!)
  expect(before).toContain('Officer name: ______________________')
  await expect(page.locator('.draft h2')).toHaveText('Draft decision note')

  const panel = page.locator('.decision-panel')
  await panel.getByRole('radio', { name: /^Approve/ }).check()
  await panel.getByRole('checkbox', { name: 'I understand this approval is a policy deviation.' }).check()
  await panel.getByLabel('Officer name').fill('Note Officer')
  await panel.getByLabel('Rationale').fill('Long employer tenure and a spouse income outside the file.')
  await panel.getByRole('button', { name: 'Record decision' }).click()
  await expect(panel.getByRole('heading', { name: 'Officer decision recorded' })).toBeVisible()

  await expect(page.locator('.draft h2')).toHaveText('Decision note')
  await expect(page.locator('.draft .system-label')).toContainText('System draft (for reference)')
  const text = decodeURIComponent((await download.getAttribute('href'))!)
  expect(text).not.toContain('______')
  expect(text).toContain('Officer: Note Officer')
  expect(text).toContain('Decision: Approve (overrides the policy draft Reject at the approved terms)')
  expect(text).toContain('Approved terms: ₹2,20,000.00 · 24 months · 12% p.a.')
  expect(text).toContain('FOIR 61.04%')
  expect(text).toContain('Policy deviation: yes, POL-002 fails at the approved terms (acknowledged; not independently approved)')
  expect(text).toContain('Rationale: Long employer tenure')
  expect(text).toMatch(/Recorded: \d{2} \w{3} \d{4}, \d{2}:\d{2} · version 1/)

  await page.emulateMedia({ media: 'print' })
  // UX2-12: the sign-off carries the decision, so the on-screen card and the
  // case header are not printed.
  await expect(page.locator('.draft .decision-record')).toBeHidden()
  await expect(page.locator('.decision-panel')).toBeHidden()
  await expect(page.locator('.case-header')).toBeHidden()
  await expect(page.locator('.print-head')).toContainText('Decision note')
  await expect(page.locator('.print-head')).not.toContainText('Draft')
  await expect(page.locator('.print-head')).toContainText('Officer decision: Approve · Note Officer')
  const signoff = page.locator('.signoff')
  await expect(signoff).toContainText('Approved terms')
  await expect(signoff).toContainText('₹2,20,000.00 · 24 months · 12% p.a.')
  await expect(signoff).toContainText('Policy deviation')
  await expect(signoff).toContainText('POL-002')
  // The engine's "an officer must decide" line is not printed once decided.
  await expect(page.locator('.draft .system-note')).not.toContainText('A credit officer must review')
  await expect(page.locator('.print-legend')).toContainText('Line numbers count printed text lines')
})
