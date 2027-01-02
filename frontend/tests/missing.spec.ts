import { readFileSync } from 'node:fs'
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
  await expect(checklist.locator('.spread small')).toHaveText('3 documents missing')

  // Unknown rules name the missing input once, with no generic trailing line.
  const why = page.getByRole('region', { name: 'Why Refer' })
  await expect(why).toContainText("Monthly net income · can't assess yet, needs the salary slips for Jul, Aug and Sep 2026")
  await expect(why).not.toContainText('Insufficient verified evidence')
  await page.getByRole('tab', { name: 'Policy', exact: true }).click()
  await expect(page.locator('.finding', { hasText: 'POL-006' })).toContainText(
    'Statements 3 of 3 · salary slips 0 of 3',
  )

  await page.getByRole('link', { name: 'Review queue' }).click()
  const row = page.getByRole('row').filter({ hasText: 'Ira Dev' }).filter({ hasText: 'documents missing' }).first()
  await expect(row.locator('.open-items .badge')).toHaveCount(0)
  await expect(row.locator('.open-items')).toContainText('3 documents missing')
  expect(errors).toEqual([])
})

// QA2-1: pages that could not be read are not "missing, request them"; the
// read warning stays the open item and says which document it appears to be.
test('an unreadable statement is flagged as unreadable, not missing', async ({ page }) => {
  const folder = '../data/holdout/cases/H17/'
  const terms = JSON.parse(readFileSync(folder + 'terms.json', 'utf8'))
  await page.goto('/')
  await page.getByRole('button', { name: 'New application' }).click()
  await page.getByLabel('Applicant name').fill(terms.name)
  await page.getByLabel('Application date').fill(terms.application_date)
  await page.getByLabel('Principal (₹)').fill(String(terms.principal))
  await page.getByLabel('Rate (% p.a.)').fill(String(terms.annual_rate))
  await page.getByLabel('Tenor (months)').fill(String(terms.months))
  await page.locator('input[type=file]').setInputFiles([folder + 'statement.pdf', folder + 'salary.pdf'])
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Refer', { timeout: 135_000 })
  const checklist = page.locator('.checklist')
  await expect(checklist.locator('li.missing')).toHaveCount(0)
  // UX2-9: one row per unreadable file, in plain words, raw reason as a tooltip.
  const row = checklist.locator('li', { has: page.locator('.kind', { hasText: 'Unreadable' }) })
  await expect(row).toHaveCount(1)
  await expect(row).toContainText(
    'statement.pdf pages 1–3 (Oct–Dec 2026) could not be read: the statement layout is not supported.',
  )
  await expect(row).toContainText('Request a statement in a standard format, or check the upload.')
  await expect(row.locator('p[title]')).toHaveAttribute('title', 'Unsupported transaction columns.')
  // The header still counts the three page issues, as the queue does.
  await expect(checklist.locator('.spread small')).toHaveText('1 open item · 3 unreadable pages')
})
