import { expect, test } from '@playwright/test'

// C-2: a statement-only file must never look clean. The missing salary slips
// lead the checklist, count in the queue and appear in POL-006.
test('missing salary slips are listed, counted and never shown as all clear', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C01' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Remove salary.pdf' }).click()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Refer', { timeout: 135_000 })

  const checklist = page.locator('.checklist')
  await expect(checklist).not.toHaveClass(/done/)
  const missing = checklist.locator('li.missing')
  await expect(missing).toContainText('Salary slips missing for Jul, Aug and Sep 2026.')
  await expect(missing).toContainText('Request them from the applicant')
  await expect(checklist.locator('.spread small')).toHaveText('3 open items')

  await page.getByRole('tab', { name: 'Policy', exact: true }).click()
  await expect(page.locator('.finding', { hasText: 'POL-006' })).toContainText(
    'Statements 3 of 3 · salary slips 0 of 3',
  )

  await page.getByRole('link', { name: 'Review queue' }).click()
  const row = page.getByRole('row').filter({ hasText: 'Ira Dev' }).filter({ hasText: 'missing document' }).first()
  await expect(row.locator('.open-items')).toContainText('3 open items')
  await expect(row.locator('.open-items')).toContainText('incl. 3 missing documents')
  expect(errors).toEqual([])
})
