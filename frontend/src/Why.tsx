import { SlidersHorizontal } from 'lucide-react'
import { type Assessment, type IssueDetail, type Rule, money, plural, readable } from './api'
import type { Preset } from './CounterOffer'
import { monthList } from './review'

const INTEGRITY = 'POL-008'

// A rule that needs evidence or officer checks rather than a policy outcome.
export const toResolve = (rule: Rule) =>
  rule.status === 'unknown' || (rule.status === 'fail' && rule.id === INTEGRITY)

export function tally(rules: Rule[]) {
  return {
    pass: rules.filter((r) => r.status === 'pass').length,
    fail: rules.filter((r) => r.status === 'fail' && !toResolve(r)).length,
    resolve: rules.filter(toResolve).length,
  }
}

// Documents each rule reads, per the policy (docs/policy.md).
const READS: Record<string, ('statement' | 'slip')[]> = {
  'POL-001': ['slip'],
  'POL-002': ['slip', 'statement'],
  'POL-003': ['statement'],
  'POL-004': ['statement'],
  'POL-005': ['slip', 'statement'],
  'POL-007': ['statement'],
}
const NAMES = {
  statement: ['bank statement', 'bank statements'],
  slip: ['salary slip', 'salary slips'],
} as const

// "needs the salary slips for Jul, Aug and Sep 2026", naming the input that
// is missing or unreadable, or the open items that dispute it.
function needs(rule: Rule, result: Assessment) {
  const kinds = READS[rule.id] ?? []
  const parts = kinds.flatMap((kind) => {
    const missing = (result.missing_documents ?? []).filter((m) => m.kind === kind).map((m) => m.month)
    const unread = (result.unreadable_documents ?? []).filter((m) => m.kind === kind).map((m) => m.month)
    return [
      ...(missing.length
        ? ['the ' + NAMES[kind][missing.length === 1 ? 0 : 1] + ' for ' + monthList(missing)]
        : []),
      ...(unread.length
        ? [
            (unread.length === 1 ? 'a readable ' + NAMES[kind][0] : 'readable ' + NAMES[kind][1]) +
              ' for ' +
              monthList(unread),
          ]
        : []),
    ]
  })
  if (parts.length) return 'needs ' + parts.join(' and ')
  const disputed = rule.reason.match(/^Would fail at (.+), but an open issue disputes/)
  if (disputed) return 'would fail at ' + disputed[1] + ' once the open items are resolved'
  if (result.issues.length) return 'needs the open items resolved first'
  return readable(rule.reason).replace(/\.$/, '').toLowerCase()
}

const PHRASES: Record<IssueDetail['kind'], [string, string]> = {
  scan: ['scanned amount to verify', 'scanned amounts to verify'],
  balance: ['balance that does not reconcile', 'balances that do not reconcile'],
  classification: ['label to review', 'labels to review'],
  name: ['name mismatch', 'name mismatches'],
  coverage: ['coverage gap', 'coverage gaps'],
  period: ['period or date problem', 'period or date problems'],
  arithmetic: ['slip total that does not add up', 'slip totals that do not add up'],
  injection: ['instruction-like text to check', 'instruction-like texts to check'],
  other: ['document check', 'document checks'],
}

// "3 scanned amounts to verify, 1 label to review", from the engine's details.
export function integrityPhrase(result: Assessment) {
  const details = result.issues_detail
  if (!details || details.length !== result.issues.length) return plural(result.issues.length, 'unresolved issue')
  const counts = new Map<IssueDetail['kind'], number>()
  for (const d of details) counts.set(d.kind, (counts.get(d.kind) ?? 0) + 1)
  return [...counts].map(([kind, n]) => n + ' ' + PHRASES[kind][n === 1 ? 0 : 1]).join(', ')
}

// Overview summary of exactly which rules make the draft what it is.
export default function Why({
  result,
  rule: show,
  load,
}: {
  result: Assessment
  rule: (rule: Rule) => void
  load: (preset: Preset) => void
}) {
  const blockers = result.rules.filter((r) => r.status !== 'pass')
  const near = result.rules.filter((r) => r.borderline)
  if (!blockers.length)
    return (
      <section className="why why-approve" aria-labelledby="why-title">
        <h3 id="why-title">Why Approve</h3>
        <p>
          All {result.rules.length} checks passed under policy {result.policy_version}. The officer still makes the
          final decision.
        </p>
        {!!near.length && (
          <p className="why-near">
            Near the limit:{' '}
            {near.map((r) => r.title + ' ' + readable(r.observed) + ' (' + r.threshold + ')').join('; ')}.
          </p>
        )}
      </section>
    )
  // A verified Reject rule decides the draft; list those first.
  const ordered = [
    ...blockers.filter((r) => r.status === 'fail' && !toResolve(r)),
    ...blockers.filter(toResolve),
  ]
  const offer = result.counter_offer
  const options = offer?.needed && offer.available ? [offer.max_principal, offer.min_months] : []
  return (
    <section className={'why why-' + result.decision.toLowerCase()} aria-labelledby="why-title">
      <h3 id="why-title">Why {result.decision}</h3>
      <ul>
        {ordered.map((rule) => (
          <li key={rule.id}>
            <button className="link" onClick={() => show(rule)}>
              <strong>{rule.title}</strong>
            </button>{' '}
            {rule.id === INTEGRITY ? (
              <>
                · <span className="why-observed">{integrityPhrase(result)}</span> ·{' '}
                <em>verify or correct {result.issues.length === 1 ? 'it' : 'them'} in the checklist to clear it</em>{' '}
              </>
            ) : (
              <>
                ·{' '}
                <span className="why-observed">
                  {rule.status === 'unknown' ? "can't assess yet, " + needs(rule, result) : readable(rule.observed)}
                </span>{' '}
                · limit {rule.threshold} · <em>{rule.effect} rule</em>{' '}
              </>
            )}
            <small>({rule.id})</small>
          </li>
        ))}
      </ul>
      {options.some(Boolean) && (
        <p className="why-offer">
          <span>
            <strong>Counter-offer:</strong>{' '}
            {options
              .filter((o) => !!o)
              .map((o) => money(o!.principal) + ' over ' + o!.months + ' months')
              .join(', or ')}
            {' '}meets the {offer!.cap_pct}% FOIR cap.
          </span>
          <button
            className="link"
            onClick={() => {
              const first = (offer!.max_principal ?? offer!.min_months)!
              load({
                principal: first.principal,
                months: first.months,
                label: offer!.max_principal
                  ? 'Largest principal at the requested tenure'
                  : 'Shortest tenure for the requested principal',
              })
            }}
          >
            <SlidersHorizontal size={15} />
            Load into Simulate
          </button>
        </p>
      )}
    </section>
  )
}
