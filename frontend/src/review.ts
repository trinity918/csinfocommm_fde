// Display-side review state derived from the saved assessment. Nothing here
// changes a decision: the backend engine owns every policy outcome. These
// helpers only explain the engine's findings next to the evidence.
import type { Case, Doc, Fact, Rule, Span, Version } from './api'

export type DocRecord = Doc['records'][number]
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
  kind: 'scan' | 'balance' | 'classification' | 'other'
  sources: string[]
  discrepancy?: Discrepancy
}

const INTEGRITY = 'POL-008'
const paise = (value: number) => Math.round(value * 100)

export const integrityRule = (rules: Rule[]) => rules.find((r) => r.id === INTEGRITY)

export function statements(item: Case) {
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
export function reconcile(item: Case, flagged: Set<string>): Discrepancy[] {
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

// Map each engine issue to the evidence it concerns so the officer can act on it.
export function openItems(item: Case, version: Version, pending: Set<string>): OpenItem[] {
  const rule = integrityRule(version.result.rules)
  const flagged = new Set(rule && rule.status !== 'pass' ? rule.sources : [])
  const discrepancies = reconcile(item, flagged)
  const records = item.documents.flatMap((d) => d.records)
  const rows = records.flatMap((r) => r.rows ?? [])
  const items: OpenItem[] = version.result.issues.map((text, index) => {
    const key = index + ':' + text
    let match = text.match(/^Verify scanned (.+) for (\d{4}-\d{2}) /)
    if (match) {
      const [, field, month] = match
      const source = field.startsWith('transaction ')
        ? field.slice(12)
        : records.find((r) => r.month === month && r.sources[field])?.sources[field]
      return { key, text, kind: 'scan', sources: source && pending.has(source) ? [source] : [] }
    }
    match = text.match(/^Running balance on (\d{4}-\d{2}-\d{2}) /)
    if (match) {
      const d = discrepancies.find((x) => x.kind === 'running' && x.date === match![1])
      return { key, text, kind: 'balance', sources: d ? [d.source] : [], discrepancy: d }
    }
    match = text.match(/^(Opening|Closing) balance for (\d{4}-\d{2}) /)
    if (match) {
      const kind = match[1] === 'Opening' ? 'opening' : 'closing'
      const d = discrepancies.find((x) => x.kind === kind && x.date.startsWith(match![2]))
      return { key, text, kind: 'balance', sources: d ? [d.source] : [], discrepancy: d }
    }
    match = text.match(/^Review classification or payment direction on (\d{4}-\d{2}-\d{2})/)
    if (match) {
      const ids = rows.filter((r) => r.date === match![1] && flagged.has(r.id)).map((r) => r.id)
      return { key, text, kind: 'classification', sources: ids }
    }
    // Messages without a specific locator point at the integrity rule's evidence.
    return { key, text, kind: 'other', sources: [...flagged] }
  })
  // Scans that no engine message mentions still need an officer check.
  const covered = new Set(items.flatMap((i) => (i.kind === 'scan' ? i.sources : [])))
  for (const source of pending)
    if (!covered.has(source))
      items.push({ key: 'scan:' + source, text: 'Verify a scanned amount against the page.', kind: 'scan', sources: [source] })
  return items
}

export type RowFlag = { discrepancy?: Discrepancy; review?: boolean; scan?: boolean }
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
