import { expect, test } from '@playwright/test'

// One action verifies every scanned field on a slip in one revision, and a
// misread amount can be corrected with the original kept in the audit trail.
test('verify a whole scanned slip at once, then correct a misread amount', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C12' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Refer', { timeout: 135_000 })

  const panel = page.getByRole('complementary', { name: 'Source documents' })
  await page.getByRole('button', { name: /Review scanned amounts \(3\)/ }).click()
  await expect(panel.locator('.slip-check')).toContainText('= net ₹58,000.00')
  await panel.getByRole('button', { name: 'Verify all 3 fields on this slip' }).click()
  const form = panel.getByRole('form', { name: 'Verify scanned amount' })
  // C-10: each amount is ticked on its own; Save waits for all three.
  await form.getByLabel('Review reason').fill('All three pay lines match the September scan.')
  const boxes = form.getByRole('checkbox')
  await expect(boxes).toHaveCount(3)
  await expect(form).toContainText('Gross ₹62,000.00 matches the scan')
  await expect(form).toContainText('Net pay ₹58,000.00 matches the scan')
  // UX2-14: clicking a row's text highlights that field without ticking it,
  // and ticking a field moves on to the next unticked one.
  await form.locator('.field-text').nth(2).click()
  await expect(panel.locator('.excerpt > p').first()).toContainText('58,000')
  await expect(boxes.nth(2)).not.toBeChecked()
  await boxes.nth(0).check()
  await expect(panel.locator('.excerpt > p').first()).toContainText('4,000')
  await boxes.nth(1).check()
  await expect(form.getByRole('button', { name: 'Save and recalculate' })).toBeDisabled()
  // Ticking a field moves the page highlight to it.
  await boxes.nth(2).check()
  await expect(panel.locator('.excerpt > p').first()).toContainText('58,000')
  await expect(form).toContainText('3 of 3 checked')
  await form.getByRole('button', { name: 'Save and recalculate' }).click()
  await expect(page.locator('.verdict .decision')).toHaveText('Approve')
  // One revision for the whole slip. The officer stays on Overview.
  await expect(page.locator('.saved-notice')).toContainText('Saved as version 2. Draft Refer → Approve.')
  await page.getByRole('tab', { name: 'History', exact: true }).click()
  await expect(page.locator('.history')).toHaveCount(2)
  await expect(page.locator('.history').first()).toContainText('3 scanned amounts verified')
  await expect(page.getByRole('button', { name: /Review scanned amounts/ })).toHaveCount(0)

  // Correct the net pay line. An unchanged value is refused by the server.
  await page.getByRole('tab', { name: 'Overview', exact: true }).click()
  await page.getByText('Monthly income', { exact: true }).click()
  await page.getByRole('button', { name: /View evidence/ }).first().click()
  const excerpt = panel.locator('.excerpt')
  for (let i = 0; i < 3 && !(await excerpt.innerText()).includes('Scanned text'); i++)
    await panel.getByRole('button', { name: 'Next source' }).click()
  await expect(excerpt).toContainText('58,000')
  await expect(excerpt).toContainText('Verified by reviewer')
  await panel.getByRole('button', { name: 'Correct amount' }).click()
  const fix = panel.getByRole('form', { name: 'Correct scanned amount' })
  await expect(fix).toContainText('Currently used: ₹58,000.00')
  await fix.getByLabel('Correct amount (₹)').fill('58000')
  await fix.getByLabel('Review reason').fill('Checking the unchanged value is refused.')
  await fix.getByRole('button', { name: 'Save and recalculate' }).click()
  await expect(fix.getByRole('alert')).toContainText('matches the scanned value')
  await fix.getByLabel('Correct amount (₹)').fill('57000')
  await fix.getByLabel('Review reason').fill('The printed net pay reads 57,000 on the scan.')
  await fix.getByRole('button', { name: 'Save and recalculate' }).click()
  await expect(page.locator('.saved-notice')).toContainText('Saved as version 3.')
  await page.getByRole('tab', { name: 'History', exact: true }).click()
  await expect(page.locator('.history')).toHaveCount(3)
  await expect(page.locator('.history').first()).toContainText(
    'Scanned net corrected: ₹58,000.00 → ₹57,000.00',
  )
  await expect(panel.locator('.audit')).toContainText('net corrected from ₹58,000.00 to ₹57,000.00')
  await expect(excerpt).toContainText('Corrected by reviewer')
  // The corrected slip no longer adds up, and the engine sees the new value.
  await expect(panel.locator('.slip-check')).toContainText('≠ net ₹57,000.00')
  expect(errors).toEqual([])
})
