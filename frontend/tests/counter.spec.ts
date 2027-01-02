import { expect, test } from '@playwright/test'

// C02 fails only the FOIR rule. The engine's counter-offer must be shown with
// the rule, and one click must load it into Simulate, where it passes POL-002.
test('FOIR counter-offer loads into Simulate and meets the cap', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C02' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Reject', { timeout: 135_000 })

  await page.getByRole('tab', { name: 'Policy', exact: true }).click()
  const rule = page.locator('.finding', { hasText: 'POL-002' })
  const offer = rule.locator('.counter-offer')
  await expect(offer).toBeVisible()
  await expect(offer).toContainText('address FOIR only')
  await expect(offer.locator('.counter-blockers')).toHaveCount(0)
  const largest = offer.locator('.counter-option', { hasText: 'Largest principal' })
  await expect(largest).toBeVisible()
  // "₹1,23,456.78 over 24 months" → 123456.78
  const shown = (await largest.locator('strong').innerText()).split(' over ')[0].replace(/[^\d.]/g, '')

  await largest.getByRole('button', { name: 'Load into Simulate' }).click()
  const dialog = page.getByRole('dialog', { name: 'Simulate loan terms' })
  await expect(dialog.getByRole('note')).toContainText('counter-offer')
  await expect(dialog.locator('.changes')).toContainText('POL-002')
  expect(Number(await dialog.getByLabel('Principal (₹)').inputValue())).toBe(Number(shown))
  // The POL-002 line must end as a pass under the loaded terms.
  await expect(dialog.locator('.changes > div', { hasText: 'POL-002' })).toContainText(/→ .*\(pass\)/)
  await expect(dialog.locator('.counter-quiet')).toContainText('FOIR is within the 50% cap at these terms. No restructure needed.')
  await dialog.getByRole('button', { name: 'Close' }).click()
  // Simulation never changes the saved case.
  await expect(page.locator('.verdict .decision')).toHaveText('Reject')
  expect(errors).toEqual([])
})
