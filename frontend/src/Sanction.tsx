import { useEffect } from 'react'
import { ShieldAlert } from 'lucide-react'
import { type Assessment, type Case, type LoanTerms, type Rule, latest, money, plural, post } from './api'

export type TermsChoice = 'requested' | 'max_principal' | 'min_months' | 'other'
export type Sanctioned = {
  terms: LoanTerms | null
  // Server re-assessment at the terms (the /simulate call), when it has arrived.
  check?: Assessment
  checking: boolean
  error: string
}

// Reject-effect rules that fail at the chosen terms. The server applies the
// same test when the decision is recorded.
export const deviations = (result?: Assessment): Rule[] =>
  result?.rules.filter((r) => r.effect === 'Reject' && r.status === 'fail') ?? []

export const describeTerms = (t: LoanTerms) =>
  money(t.principal) + ' · ' + plural(t.months, 'month') + ' · ' + t.annual_rate + '% p.a.'

// Match preset terms to one of the offered options, else "Other terms".
export function choiceFor(item: Case, terms?: LoanTerms): TermsChoice {
  if (!terms) return 'requested'
  const offer = latest(item).result.counter_offer
  const same = (p: number, m: number, r: number) =>
    p === terms.principal && m === terms.months && r === terms.annual_rate
  const rate = item.terms.annual_rate
  if (same(item.terms.principal, item.terms.months, rate)) return 'requested'
  if (offer?.max_principal && same(offer.max_principal.principal, offer.max_principal.months, rate))
    return 'max_principal'
  if (offer?.min_months && same(offer.min_months.principal, offer.min_months.months, rate)) return 'min_months'
  return 'other'
}

export function SanctionTerms({
  item,
  choice,
  setChoice,
  other,
  setOther,
  state,
  setState,
  acknowledged,
  acknowledge,
  aboveConfirmed,
  confirmAbove,
}: {
  item: Case
  choice: TermsChoice
  setChoice: (c: TermsChoice) => void
  other: Record<keyof LoanTerms, string>
  setOther: (o: Record<keyof LoanTerms, string>) => void
  state: Sanctioned
  setState: (s: Sanctioned) => void
  acknowledged: boolean
  acknowledge: (value: boolean) => void
  aboveConfirmed: boolean
  confirmAbove: (value: boolean) => void
}) {
  const version = latest(item)
  const offer = version.result.counter_offer
  const rate = item.terms.annual_rate
  const requested = { principal: item.terms.principal, months: item.terms.months, annual_rate: rate }
  const options: { id: TermsChoice; label: string; terms: LoanTerms | null }[] = [
    { id: 'requested', label: 'Requested terms', terms: requested },
  ]
  if (offer?.needed && offer.available) {
    if (offer.max_principal)
      options.push({
        id: 'max_principal',
        label: 'Counter-offer: largest principal',
        terms: { principal: offer.max_principal.principal, months: offer.max_principal.months, annual_rate: rate },
      })
    if (offer.min_months)
      options.push({
        id: 'min_months',
        label: 'Counter-offer: shortest tenure',
        terms: { principal: offer.min_months.principal, months: offer.min_months.months, annual_rate: rate },
      })
  }
  const custom = {
    principal: Number(other.principal),
    annual_rate: Number(other.annual_rate),
    months: Number(other.months),
  }
  const customValid =
    other.principal !== '' &&
    other.annual_rate !== '' &&
    other.months !== '' &&
    custom.principal > 0 &&
    custom.principal <= 1e10 &&
    Math.round(custom.principal * 100) === custom.principal * 100 &&
    custom.annual_rate >= 0 &&
    custom.annual_rate <= 100 &&
    Number.isInteger(custom.months) &&
    custom.months >= 1 &&
    custom.months <= 600
  options.push({ id: 'other', label: 'Other terms', terms: customValid ? custom : null })
  const terms = options.find((o) => o.id === choice)?.terms ?? null
  const key = terms ? [terms.principal, terms.annual_rate, terms.months].join('|') : ''

  // Re-assess at the chosen terms with the case's own policy, as the server will.
  useEffect(() => {
    if (!terms) {
      setState({ terms: null, checking: false, error: '' })
      return
    }
    let active = true
    setState({ terms, checking: true, error: '' })
    const timer = setTimeout(() => {
      post<Assessment>('/cases/' + item.id + '/simulate', {
        ...terms,
        policy_version: version.result.policy_version,
      })
        .then((check) => active && setState({ terms, check, checking: false, error: '' }))
        .catch((e) => active && setState({ terms, checking: false, error: (e as Error).message }))
    }, 250)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [key, item.id, version.number])

  const failing = deviations(state.check)
  // Same display-only definition as the Policy tab's near-limit flag.
  const nearLimit = !!state.check?.rules.find((r) => r.id === 'POL-002')?.borderline
  // The engine's own FOIR text keeps the strict comparison ("> 50.00%").
  const foir = state.check?.rules.find((r) => r.id === 'POL-002')?.observed
  return (
    <div className="sanction">
      <fieldset className="sanction-options">
        <legend>Approved terms</legend>
        {options.map((o) => (
          <label key={o.id} className={'term-option' + (choice === o.id ? ' selected' : '')}>
            <input
              type="radio"
              name="approved_terms"
              value={o.id}
              checked={choice === o.id}
              onChange={() => {
                setChoice(o.id)
                acknowledge(false)
              }}
            />
            <span>
              {o.label}
              {o.id !== 'other' && o.terms && <small>{describeTerms(o.terms)}</small>}
            </span>
          </label>
        ))}
      </fieldset>
      {choice === 'other' && (
        <div className="terms sanction-fields">
          {(
            [
              ['principal', 'Principal (₹)', '0.01'],
              ['annual_rate', 'Rate (% p.a.)', 'any'],
              ['months', 'Tenor (months)', '1'],
            ] as const
          ).map(([name, label, step]) => (
            <label key={name}>
              {label}
              <input
                type="number"
                step={step}
                min={name === 'annual_rate' ? 0 : step}
                value={other[name]}
                onChange={(e) => {
                  setOther({ ...other, [name]: e.target.value })
                  acknowledge(false)
                }}
              />
            </label>
          ))}
        </div>
      )}
      <p className="sanction-check" role="status" aria-live="polite">
        {!state.terms
          ? 'Enter a principal above ₹0 in rupees and paise, a rate from 0 to 100% and a whole number of months from 1 to 600.'
          : state.checking
            ? 'Checking policy at these terms…'
            : state.error
              ? 'Could not check these terms: ' + state.error
              : state.check &&
                'EMI ' +
                  (state.check.facts.proposed_emi.value === null
                    ? 'unknown'
                    : money(state.check.facts.proposed_emi.value)) +
                  ' · FOIR ' +
                  (foir && foir !== 'Unknown' ? foir : 'unknown') +
                  ' · Policy draft at these terms: ' +
                  state.check.decision}
        {state.check && !state.checking && nearLimit && (
          <span className="badge muted-badge near-limit" title="FOIR is within 5% of the cap. Display only.">
            Near limit
          </span>
        )}
      </p>
      {state.terms && state.terms.months > item.terms.months && (
        <p className="sanction-note">
          Tenure longer than requested: {state.terms.months} vs {item.terms.months} months. This lowers the EMI.
        </p>
      )}
      {state.terms && state.terms.principal > item.terms.principal && (
        <div className="deviation-box above-box">
          <p>
            <ShieldAlert size={15} />
            <span>
              <strong>Above the requested amount.</strong> {money(state.terms.principal)} is more than the{' '}
              {money(item.terms.principal)} the applicant asked for. It will be recorded and flagged.
            </span>
          </p>
          <label className="consent">
            <input type="checkbox" checked={aboveConfirmed} onChange={(e) => confirmAbove(e.target.checked)} />
            <span>I confirm sanctioning more than the applicant requested.</span>
          </label>
        </div>
      )}
      {!!failing.length && !state.checking && (
        <div className="deviation-box" role="alert">
          <p>
            <ShieldAlert size={15} />
            <span>
              <strong>Policy deviation.</strong> You are approving although{' '}
              {failing.map((r, i) => (
                <span key={r.id}>
                  {i > 0 && (i === failing.length - 1 ? ' and ' : ', ')}
                  {r.title} ({r.id}) fails at these terms ({r.observed}, limit {r.threshold})
                </span>
              ))}
              . It will be recorded as a policy deviation and flagged in the queue and on the printed note.
            </span>
          </p>
          <label className="consent">
            <input type="checkbox" checked={acknowledged} onChange={(e) => acknowledge(e.target.checked)} />
            <span>I understand this approval is a policy deviation.</span>
          </label>
        </div>
      )}
    </div>
  )
}
