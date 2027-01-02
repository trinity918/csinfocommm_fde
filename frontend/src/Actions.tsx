import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight, Gavel, Save, SlidersHorizontal } from 'lucide-react'
import {
  type Assessment,
  type Case,
  type LoanTerms,
  type Span,
  type Row,
  type Correction,
  latest,
  post,
  fieldName,
  valueOf,
  readable,
  plural,
  prettyDate,
  signed,
  displayLabel,
} from './api'
import { TermsFields } from './Upload'
import CounterOfferCard, { type Preset, settled } from './CounterOffer'
import { Alert, Decision, Modal } from './shared'
import { SupersedeNotice, supersedeReady } from './DecisionPanel'

export function Difference({
  before,
  after,
  simulation = false,
}: {
  before: Assessment
  after: Assessment
  simulation?: boolean
}) {
  const changed = Object.keys(after.facts).filter(
    (key) =>
      before.facts[key]?.value !== after.facts[key].value,
  )
  const findings = after.rules.filter((rule) => {
    const prior = before.rules.find((item) => item.id === rule.id)
    return (
      prior?.status !== rule.status || prior.observed !== rule.observed || prior.threshold !== rule.threshold
    )
  })
  return (
    <section className="changes">
      <div className="spread">
        <strong>{simulation ? 'Current → Scenario' : 'Before → After'}</strong>
        <div className="inline">
          <Decision value={before.decision} />
          <ArrowRight size={13} />
          <Decision value={after.decision} />
        </div>
      </div>
      {changed.map((key) => (
        <div className="spread" key={key}>
          <span>{fieldName(key)}</span>
          <span>
            {valueOf(before.facts[key])} → <strong>{valueOf(after.facts[key])}</strong>
          </span>
        </div>
      ))}
      {findings.map((rule) => {
        const prior = before.rules.find((item) => item.id === rule.id)
        return (
          <div key={rule.id}>
            <strong>
              {rule.id} · {rule.title}
            </strong>
            <p>
              {prior && (
                <>
                  {readable(prior.observed)} ({prior.status}) →{' '}
                </>
              )}
              {readable(rule.observed)} ({rule.status})
            </p>
            {prior?.threshold !== rule.threshold && (
              <p>
                Threshold {prior?.threshold} → {rule.threshold}
              </p>
            )}
          </div>
        )
      })}
      {!changed.length && !findings.length && <p>The figures and policy findings are unchanged.</p>}
    </section>
  )
}

export function Simulate({
  item,
  close,
  preset,
  use,
}: {
  item: Case
  close: () => void
  preset?: Preset
  // Carries the compared terms into the decision form.
  use?: (terms: LoanTerms) => void
}) {
  const [result, setResult] = useState<Assessment>()
  const [scenario, setScenario] = useState<LoanTerms & { policy_version: string }>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const form = useRef<HTMLFormElement>(null)
  const base = latest(item).result
  // A loaded counter-offer is compared straight away so one click shows the outcome.
  useEffect(() => {
    if (preset) form.current?.requestSubmit()
  }, [preset])
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    const payload = {
      principal: Number(data.get('principal')),
      months: Number(data.get('months')),
      annual_rate: Number(data.get('annual_rate')),
      policy_version: data.get('policy_version'),
    }
    setBusy(true)
    setError('')
    setResult(undefined)
    try {
      setResult(await post<Assessment>('/cases/' + item.id + '/simulate', payload))
      setScenario({ ...payload, policy_version: String(payload.policy_version) })
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Simulate loan terms" close={close}>
      <form
        ref={form}
        onSubmit={submit}
        onChange={() => {
          setError('')
          setResult(undefined)
        }}
      >
        <fieldset disabled={busy}>
          <p>
            Compare a scenario with the current assessment. The application and its history will stay
            unchanged.
          </p>
          {preset && (
            <p className="preset-note" role="note">
              Loaded from the FOIR counter-offer: {preset.label.toLowerCase()}.
            </p>
          )}
          <TermsFields terms={preset ? { ...item.terms, principal: preset.principal, months: preset.months } : item.terms} />
          <label>
            Policy version
            <select name="policy_version" defaultValue={base.policy_version}>
              <option value="1.0">1.0 · Standard</option>
              <option value="2.0">2.0 · Lower FOIR ceiling</option>
            </select>
          </label>
          <button type="submit" className="primary">
            <SlidersHorizontal size={16} />
            {busy ? 'Comparing…' : 'Compare scenario'}
          </button>
          {result && (
            <div aria-live="polite">
              <Difference before={base} after={result} simulation />
              <CounterOfferCard
                offer={result.counter_offer}
                passes={settled(result)}
              />
              {use &&
                scenario &&
                (scenario.policy_version === base.policy_version ? (
                  <button
                    type="button"
                    className="secondary use-terms"
                    onClick={() =>
                      use({ principal: scenario.principal, annual_rate: scenario.annual_rate, months: scenario.months })
                    }
                  >
                    <Gavel size={16} />
                    Use these terms in the decision
                  </button>
                ) : (
                  <p className="tiny">
                    Decisions are checked under the case policy {base.policy_version}. Compare under policy{' '}
                    {base.policy_version} to use these terms in the decision.
                  </p>
                ))}
            </div>
          )}
        </fieldset>
        {error && <Alert>{error}</Alert>}
      </form>
    </Modal>
  )
}

export type Edit = { span: Span; row: Row }

// The engine's payee key: letters only, with -, /, _ and | as word breaks.
export const counterparty = (text: string) =>
  text
    .replace(/[-/_|]+/g, ' ')
    .toUpperCase()
    .replace(/[^A-Z]+/g, ' ')
    .trim()
    .split(/\s+/)
    .join(' ')

// Other rows with the same payee, direction and exact amount: the same
// recurring payment in other months.
export function matchingRows(item: Case, row: Row) {
  const key = counterparty(row.description)
  return item.documents
    .flatMap((d) => d.records.flatMap((r) => r.rows ?? []))
    .filter((r) => r.id !== row.id && key !== '' && counterparty(r.description) === key && r.amount === row.amount)
}
export function Correct({
  item,
  edit,
  close,
  saved,
}: {
  item: Case
  edit: Edit
  close: () => void
  saved: (c: Case) => void
}) {
  const { span, row } = edit
  const version = latest(item)
  const current = version.labels[span.id] ?? 'uncertain'
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [label, setLabel] = useState('')
  const [reason, setReason] = useState('')
  const [supersede, setSupersede] = useState(false)
  const matches = matchingRows(item, row)
  const [others, setOthers] = useState<Set<string>>(() => new Set(matches.map((m) => m.id)))
  // Rows that already carry the chosen label are left as they are.
  const extra = matches.filter((m) => others.has(m.id) && (version.labels[m.id] ?? 'uncertain') !== label)
  const file = item.documents.find((d) => d.doc_id === span.doc_id)
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!reason.trim() || !label || busy || !supersedeReady(item, supersede)) return
    setBusy(true)
    setError('')
    const correction: Correction = extra.length
      ? { row_ids: [span.id, ...extra.map((m) => m.id)], label, reason: reason.trim() }
      : { row_id: span.id, label, reason: reason.trim() }
    try {
      saved(
        await post<Case>('/cases/' + item.id + '/corrections', {
          version: version.number,
          ...correction,
          ...(supersede ? { supersede_acknowledged: true } : {}),
        }),
      )
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  const labels = [
    ...(row.amount > 0 ? ['salary', 'bonus', 'refund'] : ['emi', 'bounce', 'subscription']),
    'transfer',
    'other',
    'uncertain',
  ]
  return (
    <Modal title="Correct classification" close={close} busy={busy}>
      <form onSubmit={submit}>
        <fieldset disabled={busy}>
          <div className="quote">
            <small>
              {file?.filename} · Page {span.page}
            </small>
            <p>{span.text}</p>
          </div>
          <label>
            New classification · Currently {displayLabel(current)}
            <select value={label} onChange={(e) => setLabel(e.target.value)} required>
              <option value="">Select a classification</option>
              {labels
                .filter((l) => l !== current)
                .map((l) => (
                  <option value={l} key={l}>
                    {displayLabel(l)}
                  </option>
                ))}
            </select>
          </label>
          {!!matches.length && (
            <fieldset className="matches">
              <legend>
                Apply to all {matches.length + 1} matching rows (same payee and amount)
              </legend>
              {matches.map((m) => {
                const current = version.labels[m.id] ?? 'uncertain'
                return (
                  <label key={m.id} className="match">
                    <input
                      type="checkbox"
                      checked={others.has(m.id)}
                      onChange={(e) => {
                        const next = new Set(others)
                        if (e.target.checked) next.add(m.id)
                        else next.delete(m.id)
                        setOthers(next)
                      }}
                    />
                    <span>
                      {prettyDate(m.date)} · {m.description} · {signed(m.amount)}
                      <small> · currently {displayLabel(current)}</small>
                    </span>
                  </label>
                )
              })}
              <small className="tiny">
                {extra.length
                  ? 'One reason and one new version for ' + plural(extra.length + 1, 'transaction') + '.'
                  : 'Only this transaction will change.'}
              </small>
            </fieldset>
          )}
          <label>
            Review reason
            <textarea
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
              maxLength={500}
              minLength={5}
              rows={3}
              placeholder="Describe the supporting evidence"
            />
          </label>
          <SupersedeNotice item={item} confirmed={supersede} confirm={setSupersede} />
          <p className="tiny">
            Saving creates a new version and recalculates the draft. The original evidence is preserved.
          </p>
        </fieldset>
        {error && <Alert>{error}</Alert>}
        <footer className="spread">
          <button type="button" className="secondary" onClick={close} disabled={busy}>
            Cancel
          </button>
          <button
            className="primary"
            type="submit"
            disabled={busy || !label || reason.trim().length < 5 || !supersedeReady(item, supersede)}
          >
            <Save size={16} />
            {busy ? 'Saving…' : 'Save and recalculate'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
