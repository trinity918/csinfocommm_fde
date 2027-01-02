export type Terms = { principal: number; annual_rate: number; months: number; application_date: string }
export type Sample = { id: string; name: string; terms: Terms; files: string[]; scenario?: string }
export type Span = {
  id: string
  doc_id: string
  page: number
  text: string
  bbox: [number, number, number, number]
  ocr: boolean
  confidence: number
}
export type Row = { id: string; date: string; description: string; amount: number; balance: number }
export type Doc = {
  doc_id: string
  filename: string
  pages: number
  spans: Span[]
  verified?: string[]
  warnings: string[]
  corrections?: ScanCorrection[]
  records: {
    kind: 'statement' | 'slip'
    month: string
    start?: string
    end?: string
    opening?: number
    closing?: number
    gross?: number
    deductions?: number
    net?: number
    rows?: Row[]
    sources: Record<string, string>
  }[]
}
// Officer-entered replacement for a misread scanned amount. Original is kept.
export type ScanCorrection = {
  source: string
  field: string
  original: number
  value: number
  reason: string
  revision: number
  created_at: string
}
export type Fact = {
  value: number | null
  unit: 'INR' | '%' | 'count'
  formula: string
  sources: string[]
  // The formula with the numbers substituted (absent on older stored cases).
  working?: string | null
}
export type Rule = {
  id: string
  title: string
  status: 'pass' | 'fail' | 'unknown'
  effect: 'Reject' | 'Refer'
  observed: string
  threshold: string
  reason: string
  sources: string[]
  // A pass close to its limit. Display only (absent on older stored cases).
  borderline?: boolean
}
export type Assessment = {
  decision: 'Approve' | 'Refer' | 'Reject'
  policy_version: '1.0' | '2.0'
  facts: Record<string, Fact>
  rules: Rule[]
  issues: string[]
  note: string
  counter_offer?: CounterOffer
  // One structured finding per entry in `issues` (absent on older stored cases).
  issues_detail?: IssueDetail[]
  // Required documents that were not supplied (absent on older stored cases).
  missing_documents?: MissingDocument[]
  // Required documents that appear to be on pages that could not be read.
  unreadable_documents?: (MissingDocument & { file: string; page: number })[]
}
export type MissingDocument = { kind: 'statement' | 'slip'; month: string }
export type IssueDetail = {
  message: string
  kind: 'injection' | 'scan' | 'balance' | 'classification' | 'name' | 'coverage' | 'period' | 'arithmetic' | 'other'
  sources: string[]
  printed?: number | null
  expected?: number | null
  date?: string | null
}
export type CounterOption = { principal: number; months: number; emi: number; foir: number }
// Deterministic FOIR restructure from the engine. It addresses POL-002 only.
export type CounterOffer = {
  available: boolean
  reason: string | null
  needed: boolean
  cap_pct: number
  max_principal: CounterOption | null
  min_months: CounterOption | null
  other_blockers: string[]
  formula: string
  sources: string[]
}
export type Correction = {
  row_id?: string
  row_ids?: string[]
  label: string
  reason: string
  value?: number
  field?: 'amount' | 'balance'
}
export type Version = {
  number: number
  created_at: string
  provider: string
  model: string
  labels: Record<string, string>
  result: Assessment
  correction: Correction | null
}
export type OfficerDecision = 'approve' | 'refer' | 'reject'
export type Officer = {
  id: number
  case_id: string
  revision: number
  final_decision: OfficerDecision
  draft_decision: OfficerDecision
  override: boolean
  rationale: string
  integrity_override_reason: string | null
  open_issues: number | null
  officer: string
  recorded_at: string
  current: boolean
  // Approvals only; absent or null on decisions recorded before terms were kept.
  approved_principal?: number | null
  approved_rate?: number | null
  approved_months?: number | null
  approved_emi?: number | null
  approved_foir?: number | null
  // The engine's POL-002 observed text at the approved terms, e.g. "> 50.00%".
  approved_foir_display?: string | null
  approved_decision?: OfficerDecision | null
  deviation?: boolean | null
  deviation_rules?: string[] | null
  deviation_acknowledged?: boolean | null
  // Every rule at the approved terms (absent on older decisions).
  approved_rules?: Pick<Rule, 'id' | 'title' | 'effect' | 'status' | 'observed' | 'threshold'>[] | null
  principal_above_request?: boolean | null
  tenure_above_request?: boolean | null
}
// Loan terms an officer can sanction: requested, a counter-offer or their own.
export type LoanTerms = { principal: number; annual_rate: number; months: number }
export type DecisionState = {
  decision_status?: 'pending' | 'decided' | 'superseded'
  final_decision?: OfficerDecision | null
  decided_by?: string | null
  decided_at?: string | null
  decided_revision?: number | null
  // The current decision approves although a Reject rule fails at its terms.
  deviation?: boolean
  // Any decision on the case, current or superseded, was a deviation.
  deviation_history?: boolean
  // The current decision sanctions a larger principal than requested.
  principal_above_request?: boolean
  approved_principal?: number | null
  approved_rate?: number | null
  approved_months?: number | null
}
export type Case = DecisionState & {
  id: string
  name: string
  created_at: string
  terms: Terms
  documents: Doc[]
  versions: Version[]
  decisions?: Officer[]
}
export type CasePreview = Pick<Case, 'id' | 'name' | 'created_at' | 'terms'> &
  DecisionState & {
  decision: Assessment['decision']
  // Optional until the backend queue projection provides it. Includes missing documents.
  open_items?: number
  missing_documents?: number
  // Issues that are unreadable pages of required documents (part of open_items).
  unreadable_documents?: number
  // Other cases with the same applicant and terms, or an identical PDF.
  duplicates?: string[]
  document_hashes?: string[]
}
export type Health = { status: string; providers: string[]; version?: string }

async function request(path: string, init?: RequestInit) {
  let response: Response
  try {
    response = await fetch('/api' + path, init)
  } catch {
    throw new Error('Cannot reach CreditLens. Check your connection and try again.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    // Validation errors arrive as a list of {loc, msg, type}; business rules as a string.
    if (Array.isArray(detail))
      throw new Error(
        detail
          .map((d: { msg?: string }) => String(d?.msg ?? '').replace(/^Value error, /, ''))
          .filter(Boolean)
          .join(' ') || 'The request was not accepted. Check the values and try again.',
      )
    throw new Error(
      typeof detail === 'string' ? detail : 'Request failed (' + response.status + '). Try again.',
    )
  }
  return response
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  return (await request(path, init)).json()
}
export const post = <T>(path: string, data: unknown) =>
  api<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
export async function sampleFiles(sample: Sample) {
  return Promise.all(
    sample.files.map(async (name) => {
      const response = await request(
        '/samples/' + encodeURIComponent(sample.id) + '/' + encodeURIComponent(name),
      )
      return new File([await response.blob()], name, { type: 'application/pdf' })
    }),
  )
}
export const latest = (item: Case) => item.versions.at(-1)!
const inr = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})
export const money = (amount: number) => inr.format(amount)
// Signed amount with a true minus sign: −₹8,500.00.
export const signed = (amount: number) => (amount < 0 ? '−' : '') + inr.format(Math.abs(amount))
export const valueOf = (fact: Fact) =>
  fact.value === null
    ? 'Unknown'
    : fact.unit === 'INR'
      ? money(fact.value)
      : fact.unit === '%'
        ? fact.value.toFixed(2) + '%'
        : String(fact.value)
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const pad = (n: number) => String(n).padStart(2, '0')
// Calendar dates are stored as ISO days. Read them in UTC so the day never shifts.
export const prettyDate = (date: string) => {
  const d = new Date(date)
  return pad(d.getUTCDate()) + ' ' + MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear()
}
export const prettyMonth = (month: string) => {
  const d = new Date(month + '-01')
  return MONTHS[d.getUTCMonth()] + ' ' + d.getUTCFullYear()
}
// Event timestamps render in the reviewer's local time zone, 24-hour clock.
export const prettyTime = (stamp: string) => {
  const d = new Date(stamp)
  return (
    pad(d.getDate()) + ' ' + MONTHS[d.getMonth()] + ' ' + d.getFullYear() + ', ' +
    pad(d.getHours()) + ':' + pad(d.getMinutes())
  )
}
export const plural = (count: number, one: string, many = one + 's') =>
  count + ' ' + (count === 1 ? one : many)
// Backend messages use ISO dates. Show them in the same style as the rest of the page.
export const readable = (text: string) =>
  text
    .replace(/\b\d{4}-\d{2}-\d{2}\b/g, (d) => prettyDate(d))
    .replace(/\b\d{4}-(0[1-9]|1[0-2])\b/g, (m) => prettyMonth(m))
    .replace(/\b1 unresolved issues\b/g, '1 unresolved issue')
// Officer-facing names for transaction classifications.
const LABEL_NAMES: Record<string, string> = {
  salary: 'Salary',
  bonus: 'Bonus',
  refund: 'Refund',
  emi: 'EMI',
  bounce: 'Returned payment',
  subscription: 'Subscription',
  transfer: 'Transfer',
  other: 'Other',
  uncertain: 'Uncertain',
}
export const displayLabel = (label: string) => LABEL_NAMES[label] ?? label

// Plain explanations for terms of art, shown as tooltips next to them.
export const HELP: Record<string, string> = {
  foir: 'Fixed obligations to income ratio: all monthly loan EMIs, including the new one, as a share of monthly net income.',
  eligible_principal:
    'The largest principal that keeps FOIR within the cap at the requested rate and tenure. Not an approved limit.',
  provisional: 'Relies on evidence with an open item in the checklist. Resolve it before relying on this figure.',
  rule: 'Policy rule ID. Each rule is listed on the Policy tab and in the policy document.',
  counter: 'Terms that would meet the FOIR cap: a smaller amount at the same tenure, or a longer tenure.',
  openApproval: 'The officer approved while checklist items were unresolved and recorded why.',
}

export const fieldName = (key: string) =>
  (
    ({
      income: 'Monthly income',
      existing_emi: 'Existing EMIs',
      average_balance: 'Average balance',
      bounces: 'Bounced payments',
      proposed_emi: 'Proposed EMI',
      foir: 'FOIR',
      eligible_principal: 'FOIR-based maximum loan',
      mismatch_pct: 'Salary mismatch',
    }) as Record<string, string>
  )[key] ?? key.replaceAll('_', ' ')
