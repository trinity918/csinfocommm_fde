// Evidence periods implied by an application date, for the upload hint and the
// checklist. The engine decides; these only tell the officer what to ask for.

// Both policy versions need the three full calendar months before the
// application date (POL-006), with a statement and a salary slip for each.
export const EVIDENCE_MONTHS = 3
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function parts(applicationDate: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(applicationDate)
  if (!match) return undefined
  const [year, month, day] = match.slice(1).map(Number)
  if (month < 1 || month > 12 || day < 1 || day > 31) return undefined
  return { year, month, day }
}

// "Jul, Aug and Sep 2026", or "Nov 2026, Dec 2026 and Jan 2027" across a year end.
export function requiredMonths(applicationDate: string) {
  const date = parts(applicationDate)
  if (!date) return ''
  const index = date.year * 12 + date.month - 1
  const months = Array.from({ length: EVIDENCE_MONTHS }, (_, k) => index - EVIDENCE_MONTHS + k)
  const years = new Set(months.map((m) => Math.floor(m / 12)))
  const names = months.map((m) => MONTHS[m % 12] + (years.size > 1 ? ' ' + Math.floor(m / 12) : ''))
  return names.slice(0, -1).join(', ') + ' and ' + names.at(-1) + (years.size > 1 ? '' : ' ' + [...years][0])
}

// The return window runs to the application date, so when it is after the
// 1st, the current month's statement from the 1st to the day before is
// needed too: "1 Oct through 14 Oct 2026", or "1 Oct 2026" on the 2nd.
// Empty on the 1st.
export function currentMonthStatement(applicationDate: string) {
  const date = parts(applicationDate)
  if (!date || date.day === 1) return ''
  const name = MONTHS[date.month - 1]
  if (date.day === 2) return '1 ' + name + ' ' + date.year
  return '1 ' + name + ' through ' + (date.day - 1) + ' ' + name + ' ' + date.year
}
