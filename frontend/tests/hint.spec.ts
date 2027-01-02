import { expect, test } from '@playwright/test'
import { currentMonthStatement, requiredMonths } from '../src/dates'

// QA2-15: the upload hint's month logic, without a browser.
test('required statement months, including a year boundary and the current month', () => {
  expect(requiredMonths('2026-10-01')).toBe('Jul, Aug and Sep 2026')
  expect(requiredMonths('2027-01-01')).toBe('Oct, Nov and Dec 2026')
  expect(requiredMonths('2027-02-15')).toBe('Nov 2026, Dec 2026 and Jan 2027')
  expect(requiredMonths('2027-03-31')).toBe('Dec 2026, Jan 2027 and Feb 2027')
  expect(requiredMonths('not a date')).toBe('')
  expect(currentMonthStatement('2026-10-01')).toBe('')
  expect(currentMonthStatement('2026-10-15')).toBe('1 Oct through 14 Oct 2026')
  expect(currentMonthStatement('2027-01-02')).toBe('1 Jan 2027')
  expect(currentMonthStatement('2027-01-03')).toBe('1 Jan through 2 Jan 2027')
})
