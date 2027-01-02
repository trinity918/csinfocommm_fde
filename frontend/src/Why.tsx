import { SlidersHorizontal } from 'lucide-react'
import { type Assessment, type Rule, money, plural, readable } from './api'
import type { Preset } from './CounterOffer'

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

function effect(rule: Rule) {
  if (rule.id === INTEGRITY) return 'resolve the open items to clear it'
  if (rule.status === 'unknown') return rule.effect + ' rule · cannot be assessed yet'
  return rule.effect + ' rule'
}

// Overview summary of exactly which rules make the draft what it is.
export default function Why({
  result,
  open,
  rule: show,
  load,
}: {
  result: Assessment
  open: number
  rule: (rule: Rule) => void
  load: (preset: Preset) => void
}) {
  const blockers = result.rules.filter((r) => r.status !== 'pass')
  if (!blockers.length)
    return (
      <section className="why why-approve" aria-labelledby="why-title">
        <h3 id="why-title">Why Approve</h3>
        <p>
          All {result.rules.length} checks passed under policy {result.policy_version}. The officer still makes the
          final decision.
        </p>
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
            <span className="why-observed">
              {rule.status === 'unknown' ? "can't assess yet" : readable(rule.observed)}
            </span>{' '}
            · {rule.id === INTEGRITY ? plural(open, 'open item') + ' · ' : 'limit ' + rule.threshold + ' · '}
            <em>{effect(rule)}</em> <small>({rule.id})</small>
            {rule.status === 'unknown' && <span className="why-reason">{readable(rule.reason)}</span>}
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
