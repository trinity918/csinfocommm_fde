export type Terms = { principal: number; annual_rate: number; months: number; application_date: string }
export type Sample = { id: string; name: string; terms: Terms; files: string[] }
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
  records: { kind: 'statement' | 'slip'; rows?: Row[]; sources: Record<string, string> }[]
}
export type Fact = { value: number | null; unit: 'INR' | '%' | 'count'; formula: string; sources: string[] }
export type Rule = {
  id: string
  title: string
  status: 'pass' | 'fail' | 'unknown'
  effect: 'Reject' | 'Refer'
  observed: string
  threshold: string
  reason: string
  sources: string[]
}
export type Assessment = {
  decision: 'Approve' | 'Refer' | 'Reject'
  policy_version: '1.0' | '2.0'
  facts: Record<string, Fact>
  rules: Rule[]
  issues: string[]
  note: string
}
export type Correction = { row_id: string; label: string; reason: string }
export type Version = {
  number: number
  created_at: string
  provider: string
  model: string
  labels: Record<string, string>
  result: Assessment
  correction: Correction | null
}
export type Case = {
  id: string
  name: string
  created_at: string
  terms: Terms
  documents: Doc[]
  versions: Version[]
}
export type CasePreview = Pick<Case, 'id' | 'name' | 'created_at' | 'terms'> & {
  decision: Assessment['decision']
}
export type Health = { status: string; providers: string[] }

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
    if (Array.isArray(detail))
      throw new Error(detail.map((d) => [d.loc?.at(-1), d.msg].join(' — ')).join('. '))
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
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
})
export const money = (amount: number) => inr.format(amount)
export const valueOf = (fact: Fact) =>
  fact.value === null
    ? 'Unknown'
    : fact.unit === 'INR'
      ? money(fact.value)
      : String(fact.value) + (fact.unit === '%' ? '%' : '')
export const prettyDate = (date: string) =>
  new Date(date).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  })
export const fieldName = (key: string) =>
  (
    ({
      income: 'Monthly income',
      existing_emi: 'Existing EMIs',
      average_balance: 'Average balance',
      bounces: 'Bounced payments',
      proposed_emi: 'Proposed EMI',
      foir: 'FOIR',
      eligible_principal: 'Eligible principal',
      mismatch_pct: 'Salary mismatch',
    }) as Record<string, string>
  )[key] ?? key.replaceAll('_', ' ')
