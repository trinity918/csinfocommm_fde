// Display-side review state derived from the saved assessment. Nothing here
// changes a decision: the backend engine owns every policy outcome. These
// helpers only explain the engine's findings next to the evidence.
import { type Assessment, type Case, type Doc, type Fact, type IssueDetail, type Rule, type Span, type Version, prettyMonth } from './api'

type DocRecord = Doc['records'][number]
export type Discrepancy = {
  source: string
  kind: 'running' | 'opening' | 'closing'
  date: string
  printed: number
  expected: number
  delta: number
}
export type OpenItem = {
  key: string
  text: string
  kind: 'scan' | 'balance' | 'classification' | 'missing' | 'other'
  // Short category shown beside the item, e.g. "Name" or "Coverage".
  tag: string
  sources: string[]
  discrepancy?: Discrepancy
  // Extra guidance shown under the item text.
  detail?: string
  // Documents this item stands for (missing items group several months).
  count?: number
}
const TAGS: Record<IssueDetail['kind'], string> = {
  injection: 'Text',
  scan: 'Scan',
  balance: 'Balance',
  classification: 'Label',
  name: 'Name',
  coverage: 'Coverage',
  period: 'Period',
  arithmetic: 'Slip',
  other: 'Check',
}

const INTEGRITY = 'POL-008'
const paise = (value: number) => Math.round(value * 100)

export const integrityRule = (rules: Rule[]) => rules.find((r) => r.id === INTEGRITY)

function statements(item: Case) {
  return item.documents
    .flatMap((doc) => doc.records)
    .filter((r): r is DocRecord & { start: string; opening: number; closing: number; rows: NonNullable<DocRecord['rows']> } =>
      r.kind === 'statement' && !!r.start && r.opening != null && r.closing != null && !!r.rows,
    )
    .sort((a, b) => a.start.localeCompare(b.start))
}

// Rebuild running balances from the printed opening balance and signed
// movements, in printed order, the same way the engine does. Integer paise
// avoid floating-point drift. Only sources the engine itself flagged are shown.
function reconcile(item: Case, flagged: Set<string>): Discrepancy[] {
  const found: Discrepancy[] = []
  let previous: number | undefined
  for (const record of statements(item)) {
    const opening = paise(record.opening)
    const openingSource = record.sources.opening
    if (previous !== undefined && previous !== opening && openingSource)
      found.push({
        source: openingSource,
        kind: 'opening',
        date: record.start,
        printed: opening / 100,
        expected: previous / 100,
        delta: (opening - previous) / 100,
      })
    let running = opening
    for (const row of record.rows) {
      running += paise(row.amount)
      const printed = paise(row.balance)
      if (printed !== running)
        found.push({
          source: row.id,
          kind: 'running',
          date: row.date,
          printed: printed / 100,
          expected: running / 100,
          delta: (printed - running) / 100,
        })
    }
    const closing = paise(record.closing)
    if (closing !== running && record.sources.closing)
      found.push({
        source: record.sources.closing,
        kind: 'closing',
        date: record.end ?? record.start,
        printed: closing / 100,
        expected: running / 100,
        delta: (closing - running) / 100,
      })
    previous = running
  }
  return found.filter((d) => flagged.has(d.source))
}

export function pendingScans(item: Case, spans: Map<string, Span>) {
  const pending = new Set<string>()
  for (const doc of item.documents)
    for (const record of doc.records) {
      const ids = [
        record.sources.opening,
        record.sources.closing,
        record.sources.gross,
        record.sources.deductions,
        record.sources.net,
        ...(record.rows ?? []).map((row) => row.id),
      ]
      for (const id of ids) if (spans.get(id)?.ocr && !doc.verified?.includes(id)) pending.add(id)
    }
  return pending
}

// Sources that an unresolved integrity finding or an unverified scan touches.
export function flaggedSources(version: Version, pending: Set<string>) {
  const rule = integrityRule(version.result.rules)
  const flagged = new Set(pending)
  if (rule && rule.status !== 'pass') rule.sources.forEach((s) => flagged.add(s))
  return flagged
}

export const isProvisional = (fact: Fact, flagged: Set<string>) =>
  fact.value !== null && fact.sources.some((s) => flagged.has(s))

function detailItems(details: IssueDetail[], pending: Set<string>): OpenItem[] {
  return details.map((d, index) => {
    const key = index + ':' + d.message
    const sources = d.kind === 'scan' ? d.sources.filter((s) => pending.has(s)) : d.sources
    const kind: OpenItem['kind'] =
      d.kind === 'scan' || d.kind === 'balance' || d.kind === 'classification' ? d.kind : 'other'
    let discrepancy: Discrepancy | undefined
    if (d.kind === 'balance' && d.printed != null && d.expected != null && d.sources[0]) {
      const p = paise(d.printed)
      const e = paise(d.expected)
      discrepancy = {
        source: d.sources[0],
        kind: /^opening/i.test(d.message) ? 'opening' : /^closing/i.test(d.message) ? 'closing' : 'running',
        date: d.date ?? '',
        printed: p / 100,
        expected: e / 100,
        delta: (p - e) / 100,
      }
    }
    return { key, text: d.message, kind, tag: TAGS[d.kind] ?? 'Check', sources, discrepancy }
  })
}

// Older stored assessments have only message strings. Match their known
// wording to evidence so the checklist still links to the right lines.
function legacyItems(item: Case, version: Version, pending: Set<string>): OpenItem[] {
  const rule = integrityRule(version.result.rules)
  const flagged = new Set(rule && rule.status !== 'pass' ? rule.sources : [])
  const discrepancies = reconcile(item, flagged)
  const records = item.documents.flatMap((d) => d.records)
  const rows = records.flatMap((r) => r.rows ?? [])
  return version.result.issues.map((text, index): OpenItem => {
    const key = index + ':' + text
    let match = text.match(/^Verify scanned (.+) for (\d{4}-\d{2}) /)
    if (match) {
      const [, field, month] = match
      const source = field.startsWith('transaction ')
        ? field.slice(12)
        : records.find((r) => r.month === month && r.sources[field])?.sources[field]
      return { key, text, kind: 'scan', tag: 'Scan', sources: source && pending.has(source) ? [source] : [] }
    }
    match = text.match(/^Running balance on (\d{4}-\d{2}-\d{2}) /)
    if (match) {
      const d = discrepancies.find((x) => x.kind === 'running' && x.date === match![1])
      return { key, text, kind: 'balance', tag: 'Balance', sources: d ? [d.source] : [], discrepancy: d }
    }
    match = text.match(/^(Opening|Closing) balance for (\d{4}-\d{2}) /)
    if (match) {
      const kind = match[1] === 'Opening' ? 'opening' : 'closing'
      const d = discrepancies.find((x) => x.kind === kind && x.date.startsWith(match![2]))
      return { key, text, kind: 'balance', tag: 'Balance', sources: d ? [d.source] : [], discrepancy: d }
    }
    match = text.match(/^Review classification or payment direction on (\d{4}-\d{2}-\d{2})/)
    if (match) {
      const ids = rows.filter((r) => r.date === match![1] && flagged.has(r.id)).map((r) => r.id)
      return { key, text, kind: 'classification', tag: 'Label', sources: ids }
    }
    // Messages without a specific locator point at the integrity rule's evidence.
    return { key, text, kind: 'other', tag: 'Check', sources: [...flagged] }
  })
}

const issueDetails = (version: Version) => {
  const details = version.result.issues_detail
  return details && details.length === version.result.issues.length ? details : undefined
}

// "Jul, Aug and Sep 2026"; the year is repeated only when the months span years.
export function monthList(months: string[]) {
  const sorted = [...months].sort()
  const oneYear = new Set(sorted.map((m) => m.slice(0, 4))).size === 1
  const names = sorted.map((m) => (oneYear ? prettyMonth(m).slice(0, 3) : prettyMonth(m)))
  const joined = names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names.at(-1) : names[0]
  return joined + (oneYear ? ' ' + sorted[0].slice(0, 4) : '')
}

const MISSING = {
  statement: {
    title: 'Bank statements',
    effect: 'Balance, EMI, returned-payment and salary-credit checks cannot be assessed without them.',
  },
  slip: {
    title: 'Salary slips',
    effect: 'Income, FOIR and salary checks cannot be assessed without them.',
  },
} as const

// One sentence per document type, e.g. "Salary slips missing for Jul, Aug and Sep 2026."
export function missingSummaries(result: Assessment) {
  const missing = result.missing_documents ?? []
  return (['slip', 'statement'] as const).flatMap((kind) => {
    const months = missing.filter((m) => m.kind === kind).map((m) => m.month)
    if (!months.length) return []
    return [
      {
        kind,
        count: months.length,
        text: MISSING[kind].title + ' missing for ' + monthList(months) + '.',
        action:
          'Request them from the applicant, then upload the complete set as a new application. ' +
          MISSING[kind].effect,
      },
    ]
  })
}

export const openCount = (result: Assessment) =>
  result.issues.length + (result.missing_documents?.length ?? 0)

// Map each engine issue to the evidence it concerns so the officer can act on it.
export function openItems(item: Case, version: Version, pending: Set<string>): OpenItem[] {
  const details = issueDetails(version)
  const items: OpenItem[] = missingSummaries(version.result).map((m) => ({
    key: 'missing:' + m.kind,
    text: m.text,
    detail: m.action,
    kind: 'missing',
    tag: 'Missing',
    sources: [],
    count: m.count,
  }))
  items.push(...(details ? detailItems(details, pending) : legacyItems(item, version, pending)))
  // A page read warning says which required document it appears to be.
  for (const entry of version.result.unreadable_documents ?? []) {
    const prefix = entry.file + ', page ' + entry.page + ': '
    const warning = items.find((i) => i.text.startsWith(prefix))
    if (!warning) continue
    const name = entry.kind === 'slip' ? 'salary slip' : 'bank statement'
    warning.tag = 'Unreadable'
    warning.detail =
      'This page appears to be the ' + name + ' for ' + monthList([entry.month]) +
      ' and could not be read. Check the upload, or request a clearer copy from the applicant.'
  }
  // Scans that no engine message mentions still need an officer check.
  const covered = new Set(items.flatMap((i) => (i.kind === 'scan' ? i.sources : [])))
  for (const source of pending)
    if (!covered.has(source))
      items.push({
        key: 'scan:' + source,
        text: 'Verify a scanned amount against the page.',
        kind: 'scan',
        tag: 'Scan',
        sources: [source],
      })
  return items
}

// Balance discrepancies for the integrity rule: from the engine when it gives
// them, otherwise rebuilt from the statement for older stored cases.
export function discrepanciesFor(item: Case, version: Version, items: OpenItem[]) {
  if (issueDetails(version)) return items.flatMap((i) => (i.discrepancy ? [i.discrepancy] : []))
  const rule = integrityRule(version.result.rules)
  return reconcile(item, new Set(rule && rule.status !== 'pass' ? rule.sources : []))
}

type RowFlag = { discrepancy?: Discrepancy; review?: boolean; scan?: boolean }
export function rowFlags(items: OpenItem[]) {
  const flags = new Map<string, RowFlag>()
  for (const i of items)
    for (const s of i.sources) {
      const flag = flags.get(s) ?? {}
      if (i.discrepancy) flag.discrepancy = i.discrepancy
      if (i.kind === 'classification') flag.review = true
      if (i.kind === 'scan') flag.scan = true
      flags.set(s, flag)
    }
  return flags
}

export function counts(rules: Rule[]) {
  return {
    pass: rules.filter((r) => r.status === 'pass').length,
    fail: rules.filter((r) => r.status === 'fail').length,
    unknown: rules.filter((r) => r.status === 'unknown').length,
  }
}
