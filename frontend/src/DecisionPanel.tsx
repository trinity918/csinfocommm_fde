import { useState, type FormEvent } from 'react'
import { Gavel, ShieldAlert } from 'lucide-react'
import { type Case, type Officer, type OfficerDecision, latest, plural, post, prettyTime } from './api'
import { Alert } from './shared'

const CHOICES: OfficerDecision[] = ['approve', 'refer', 'reject']
export const title = (d: string) => d[0].toUpperCase() + d.slice(1)
const KEY = 'creditlens.officer'

// Mirrors the server rule so the officer sees the requirement before submitting.
// The server still enforces it.
export const meaningful = (text: string, minimum: number) => {
  const clean = text.split(/\s+/).filter(Boolean).join(' ')
  return clean.length >= minimum && new Set(clean.toLowerCase().split(' ')).size >= 3
}

function remembered() {
  try {
    return localStorage.getItem(KEY) ?? ''
  } catch {
    return ''
  }
}
function remember(name: string) {
  try {
    localStorage.setItem(KEY, name)
  } catch {
    // Private windows can block storage. The name is then simply not remembered.
  }
}

export function DecisionRecord({ record, superseded = false }: { record: Officer; superseded?: boolean }) {
  return (
    <div className={'decision-record' + (superseded ? ' superseded' : '')}>
      <div className="inline">
        <span className={'decision ' + title(record.final_decision)}>Officer: {title(record.final_decision)}</span>
        {record.override && <span className="badge provisional">Overrides draft {title(record.draft_decision)}</span>}
        {record.integrity_override_reason && <span className="badge alert-badge">Integrity override</span>}
        {superseded && <span className="badge muted-badge">Superseded by a later revision</span>}
      </div>
      <p className="record-meta">
        {record.officer} · {prettyTime(record.recorded_at)} · revision {record.revision} ·{' '}
        {plural(record.open_issues ?? 0, 'open item')} at the time
      </p>
      <p>
        <strong>Rationale.</strong> {record.rationale}
      </p>
      {record.integrity_override_reason && (
        <p>
          <strong>Integrity override.</strong> {record.integrity_override_reason}
        </p>
      )}
    </div>
  )
}

export default function DecisionPanel({ item, saved }: { item: Case; saved: (c: Case) => void }) {
  const version = latest(item)
  const draft = version.result.decision.toLowerCase() as OfficerDecision
  const open = version.result.issues.length
  const current = item.decisions?.find((d) => d.revision === version.number)
  const previous = item.decisions?.at(-1)
  const [choice, setChoice] = useState<OfficerDecision>()
  const [officer, setOfficer] = useState(remembered)
  const [rationale, setRationale] = useState('')
  const [integrity, setIntegrity] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [tried, setTried] = useState(false)

  if (current)
    return (
      <section className="decision-panel" aria-labelledby="decision-title">
        <h3 id="decision-title">
          <Gavel size={16} /> Officer decision recorded
        </h3>
        <DecisionRecord record={current} />
        <p className="tiny">Decisions are final for a revision. A later correction creates a new revision to decide.</p>
      </section>
    )

  const override = !!choice && choice !== draft
  const needsIntegrity = choice === 'approve' && open > 0
  const problems = [
    !choice && 'Choose a decision.',
    officer.trim().length < 2 && 'Enter your name.',
    rationale.trim().length < 3 && 'Give a rationale.',
    override &&
      !meaningful(rationale, 20) &&
      `Overriding the draft needs a rationale of at least 20 characters and three different words.`,
    needsIntegrity &&
      !meaningful(integrity, 20) &&
      'Approving with open items needs an integrity override reason of at least 20 characters and three words.',
  ].filter((p): p is string => !!p)

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setTried(true)
    if (problems.length || busy || !choice) return
    setBusy(true)
    setError('')
    try {
      const next = await post<Case>('/cases/' + item.id + '/decision', {
        revision: version.number,
        final_decision: choice,
        rationale: rationale.trim(),
        officer: officer.trim(),
        integrity_override_reason: needsIntegrity ? integrity.trim() : null,
      })
      remember(officer.trim())
      saved(next)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  return (
    <section className="decision-panel" aria-labelledby="decision-title">
      <h3 id="decision-title">
        <Gavel size={16} /> Officer decision
      </h3>
      <p className="tiny">
        The recommendation above is the system draft. You make the final decision, and it is recorded against
        revision {version.number}.
      </p>
      {item.decision_status === 'superseded' && previous && (
        <div className="superseded-note" role="note">
          <strong>Superseded — decide again.</strong> The assessment changed after the decision recorded on
          revision {previous.revision}, so that decision no longer applies. Review revision {version.number} and
          record a new decision. The earlier one stays in History.
        </div>
      )}
      <form onSubmit={submit} noValidate>
        <fieldset disabled={busy}>
          <fieldset className="choices">
            <legend>Final decision</legend>
            {CHOICES.map((c) => (
              <label key={c} className={'choice' + (choice === c ? ' selected' : '')}>
                <input
                  type="radio"
                  name="final_decision"
                  value={c}
                  checked={choice === c}
                  onChange={() => setChoice(c)}
                />
                {title(c)}
                {c === draft && <small>System draft</small>}
              </label>
            ))}
          </fieldset>
          {override && (
            <p className="note warn" role="status">
              You are overriding the system draft ({title(draft)} → {title(choice!)}). Explain why in at least 20
              characters and three different words.
            </p>
          )}
          <label>
            Officer name (recorded as entered)
            <input
              value={officer}
              onChange={(e) => setOfficer(e.target.value)}
              maxLength={100}
              autoComplete="name"
              placeholder="Your name as it should appear on the note"
            />
          </label>
          <label>
            Rationale
            <textarea
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
              maxLength={2000}
              rows={3}
              placeholder="What you checked and why you reached this decision"
            />
          </label>
          {needsIntegrity && (
            <div className="integrity">
              <p className="note">
                <ShieldAlert size={15} />
                {plural(open, 'open item')} {open === 1 ? 'remains' : 'remain'} in the checklist. Resolve{' '}
                {open === 1 ? 'it' : 'them'} first, or record why approval is still justified.
              </p>
              <label>
                Integrity override reason
                <textarea
                  value={integrity}
                  onChange={(e) => setIntegrity(e.target.value)}
                  maxLength={2000}
                  rows={2}
                  placeholder="Why these open items do not change the decision"
                />
              </label>
            </div>
          )}
        </fieldset>
        {tried && !!problems.length && (
          <Alert>
            {problems.map((p) => (
              <div key={p}>{p}</div>
            ))}
          </Alert>
        )}
        {error && <Alert>{error}</Alert>}
        <div className="inline decision-actions">
          <button className="primary" type="submit" disabled={busy}>
            <Gavel size={16} />
            {busy ? 'Recording…' : 'Record decision'}
          </button>
          <small>
            Final for this revision and cannot be edited. The name is recorded as typed under the shared reviewer
            login; it is not verified.
          </small>
        </div>
      </form>
    </section>
  )
}
