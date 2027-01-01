import { useState, type FormEvent } from 'react'
import { ArrowRight, Save, SlidersHorizontal } from 'lucide-react'
import {
  type Assessment,
  type Case,
  type Span,
  type Row,
  type Correction,
  latest,
  post,
  fieldName,
  valueOf,
} from './api'
import { TermsFields } from './Upload'
import { Alert, Decision, Modal } from './shared'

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
      before.facts[key]?.value !== after.facts[key].value ||
      (simulation && ['foir', 'eligible_principal', 'proposed_emi'].includes(key)),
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
                  {prior.observed} ({prior.status}) →{' '}
                </>
              )}
              {rule.observed} ({rule.status})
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

export function Simulate({ item, close }: { item: Case; close: () => void }) {
  const [result, setResult] = useState<Assessment>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const base = latest(item).result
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
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Simulate loan terms" close={close}>
      <form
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
          <TermsFields terms={item.terms} />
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
            </div>
          )}
        </fieldset>
        {error && <Alert>{error}</Alert>}
      </form>
    </Modal>
  )
}

export type Edit = { span: Span; row?: Row }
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
  const [label, setLabel] = useState(row ? '' : 'verified')
  const [reason, setReason] = useState('')
  const file = item.documents.find((d) => d.doc_id === span.doc_id)
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!reason.trim() || !label || busy) return
    setBusy(true)
    setError('')
    const correction: Correction = { row_id: span.id, label, reason: reason.trim() }
    try {
      saved(
        await post<Case>('/cases/' + item.id + '/corrections', { version: version.number, ...correction }),
      )
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  const labels = row
    ? [
        ...(row.amount > 0 ? ['salary', 'bonus', 'refund'] : ['emi', 'bounce', 'subscription']),
        'transfer',
        'other',
        'uncertain',
      ]
    : []
  return (
    <Modal title={row ? 'Correct classification' : 'Verify scanned amount'} close={close} busy={busy}>
      <form onSubmit={submit}>
        <fieldset disabled={busy}>
          <div className="quote">
            <small>
              {file?.filename} · Page {span.page}
            </small>
            <p>{span.text}</p>
          </div>
          {row ? (
            <label>
              New classification · Currently {current}
              <select value={label} onChange={(e) => setLabel(e.target.value)} required>
                <option value="">Select a classification</option>
                {labels
                  .filter((l) => l !== current)
                  .map((l) => (
                    <option value={l} key={l}>
                      {l === 'emi' ? 'EMI' : l[0].toUpperCase() + l.slice(1)}
                    </option>
                  ))}
              </select>
            </label>
          ) : (
            <label className="consent">
              <input type="checkbox" required />I compared this amount with the original scan and confirm that
              it matches.
            </label>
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
          <p className="tiny">
            Saving creates a new version and recalculates the draft. The original evidence is preserved.
          </p>
        </fieldset>
        {error && <Alert>{error}</Alert>}
        <footer className="spread">
          <button type="button" className="secondary" onClick={close} disabled={busy}>
            Cancel
          </button>
          <button className="primary" type="submit" disabled={busy || !label || reason.trim().length < 5}>
            <Save size={16} />
            {busy ? 'Saving…' : 'Save and recalculate'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
