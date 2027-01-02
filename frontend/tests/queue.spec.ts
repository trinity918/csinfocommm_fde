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

// C-7: a repeated application is flagged at upload and in the queue, and the
// queue filters by officer status, draft and open items.
test('duplicate applications are flagged and the queue filters work', async ({ page }) => {
  const first = await analyse(page, 'C11')
  await page.goto('/')
  await page.getByRole('tab', { name: /^Samples/ }).click()
  await page.getByRole('button', { name: 'Use sample C11' }).click()
  await expect(page.getByText('salary.pdf', { exact: true })).toBeVisible()
  await expect(page.locator('.duplicate-warning')).toContainText('Possible duplicate')
  await expect(page.locator('.duplicate-warning')).toContainText('#' + first)
  await page.getByRole('checkbox').check()
  await page.getByRole('button', { name: 'Analyse case' }).click()
  await expect(page.locator('.verdict .decision')).toBeVisible({ timeout: 135_000 })
  const second = decodeURIComponent(page.url().split('/cases/')[1]).slice(0, 8)
  await page.goto('/')
  const row = page.getByRole('row').filter({ has: page.getByText('#' + second, { exact: true }) })
  await expect(row.locator('.duplicate')).toContainText('Possible duplicate of #' + first)

  const status = page.getByLabel('Filter officer decision')
  await status.selectOption('duplicate')
  await expect(page.getByRole('row').filter({ has: page.getByText('#' + first, { exact: true }) })).toHaveCount(1)
  await status.selectOption('decided')
  await expect(page.getByRole('row').filter({ has: page.getByText('#' + first, { exact: true }) })).toHaveCount(0)
  await status.selectOption('pending')
  await expect(page.getByRole('row').filter({ has: page.getByText('#' + first, { exact: true }) })).toHaveCount(1)
  await page.getByLabel('Filter recommendation').selectOption('Reject')
  await expect(page.getByRole('row').filter({ has: page.getByText('#' + first, { exact: true }) })).toHaveCount(0)
  await page.getByLabel('Filter recommendation').selectOption('')
  await page.getByLabel('Filter open items').selectOption('open')
  await expect(page.getByRole('row').filter({ has: page.getByText('#' + first, { exact: true }) })).toHaveCount(0)
  await page.getByLabel('Filter open items').selectOption('none')
  await expect(page.getByRole('row').filter({ has: page.getByText('#' + first, { exact: true }) })).toHaveCount(1)
})
