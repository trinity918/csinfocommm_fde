import { useState, type FormEvent } from 'react'
import { Gavel, ShieldAlert } from 'lucide-react'
import {
  type Case,
  HELP,
  type LoanTerms,
  type Officer,
  type OfficerDecision,
  latest,
  money,
  plural,
  post,
  prettyTime,
} from './api'
import { Alert } from './shared'
import { openCount } from './review'
import { type Sanctioned, type TermsChoice, SanctionTerms, choiceFor, describeTerms, deviations } from './Sanction'

const CHOICES: OfficerDecision[] = ['approve', 'refer', 'reject']
// A starter, not a finished rationale: the placeholder must be replaced.
const PLACEHOLDER = '[describe what does not reconcile]'
const VERIFY =
  'Refer for document verification: ' + PLACEHOLDER + '. Obtain the original documents from the bank or employer.'
export const title = (d: string) => d[0].toUpperCase() + d.slice(1)
const KEY = 'creditlens.officer'

// Mirrors the server rule so the officer sees the requirement before submitting.
// The server still enforces it.
const meaningful = (text: string, minimum: number) => {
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

// Approved at compliant terms other than the request, whose draft was not Approve.
export const revisedApproval = (r: Officer) =>
  r.final_decision === 'approve' && !r.override && r.approved_decision === 'approve' && r.draft_decision !== 'approve'

// "₹1,16,838.62 · 24 mo" when the approved terms differ from the request.
export function approvedTermsNote(
  terms: { principal: number; months: number; annual_rate: number },
  d: { approved_principal?: number | null; approved_months?: number | null; approved_rate?: number | null },
) {
  if (d.approved_principal == null || d.approved_months == null) return ''
  const rate = d.approved_rate ?? terms.annual_rate
  if (d.approved_principal === terms.principal && d.approved_months === terms.months && rate === terms.annual_rate)
    return ''
  return (
    money(d.approved_principal) +
    ' · ' +
    d.approved_months +
    ' mo' +
    (rate !== terms.annual_rate ? ' · ' + rate + '%' : '')
  )
}

// "Tenure longer than requested: 52 vs 24 months" (a neutral note).
export const tenureNote = (r: Officer, requested: { months: number }) =>
  r.tenure_above_request && r.approved_months != null
    ? 'Tenure longer than requested: ' + r.approved_months + ' vs ' + requested.months + ' months'
    : ''

// Shown before saving a correction on a version that already has a decision.
export function SupersedeNotice({
  item,
  confirmed,
  confirm,
}: {
  item: Case
  confirmed: boolean
  confirm: (value: boolean) => void
}) {
  const version = latest(item)
  const current = item.decisions?.find((d) => d.revision === version.number)
  if (!current) return null
  return (
    <div className={'supersede-notice' + (current.deviation ? ' deviation' : '')} role="note">
      <p>
        Saving creates version {version.number + 1} and supersedes the recorded decision ({title(current.final_decision)}
        {current.deviation ? ' · policy deviation' : ''} by {current.officer}). The case will need a new decision.
      </p>
      {current.deviation && (
        <label className="consent">
          <input type="checkbox" checked={confirmed} onChange={(e) => confirm(e.target.checked)} />
          <span>I understand this supersedes a recorded policy-deviation approval.</span>
        </label>
      )}
    </div>
  )
}

// True when a correction may be saved: no decision, or the supersede is confirmed.
export const supersedeReady = (item: Case, confirmed: boolean) => {
  const current = item.decisions?.find((d) => d.revision === latest(item).number)
  return !current?.deviation || confirmed
}

export function DecisionRecord({
  record,
  superseded = false,
  requested,
}: {
  record: Officer
  superseded?: boolean
  requested?: { principal: number; months: number }
}) {
  return (
    <div className={'decision-record' + (superseded ? ' superseded' : '')}>
      <div className="inline">
        <span className={'decision ' + title(record.final_decision)}>Officer: {title(record.final_decision)}</span>
        {record.override && (
          <span className="badge provisional">
            Overrides draft {title(record.approved_decision ?? record.draft_decision)}
          </span>
        )}
        {revisedApproval(record) && (
          <span className="badge muted-badge">
            Approved at revised terms (requested terms drafted {title(record.draft_decision)})
          </span>
        )}
        {record.deviation && <span className="badge deviation-badge">Deviation</span>}
        {record.principal_above_request && (
          <span className="badge deviation-badge" title="A larger principal than the applicant requested">
            Above requested amount
          </span>
        )}
        {record.integrity_override_reason && (
          <span className="badge alert-badge" title={HELP.openApproval}>
            Approved with open items
          </span>
        )}
        {superseded && <span className="badge muted-badge">Superseded by a later version</span>}
      </div>
      <p className="record-meta">
        {record.officer} · {prettyTime(record.recorded_at)} · version {record.revision} ·{' '}
        {plural(record.open_issues ?? 0, 'open item')} at the time
      </p>
      {record.approved_principal != null && record.approved_months != null && record.approved_rate != null && (
        <p>
          <strong>Approved terms.</strong>{' '}
          {describeTerms({
            principal: record.approved_principal,
            months: record.approved_months,
            annual_rate: record.approved_rate,
          })}
          {record.approved_emi != null && ' · EMI ' + money(record.approved_emi)}
          {record.approved_foir != null &&
            ' · FOIR ' + (record.approved_foir_display ?? record.approved_foir.toFixed(2) + '%')}
          {record.approved_decision && ' · policy draft at these terms ' + title(record.approved_decision)}
        </p>
      )}
      {record.final_decision === 'approve' && record.approved_principal == null && (
        <p>
          <strong>Approved terms.</strong> Not recorded (decision predates approved terms).
        </p>
      )}
      {record.principal_above_request && requested && record.approved_principal != null && (
        <p className="deviation-line">
          <strong>Above requested amount.</strong> {money(record.approved_principal)} approved against{' '}
          {money(requested.principal)} requested; confirmed by the officer.
        </p>
      )}
      {requested && tenureNote(record, requested) && <p>{tenureNote(record, requested)}.</p>}
      {record.deviation && (
        <p className="deviation-line">
          <strong>Policy deviation.</strong> Approved although {(record.deviation_rules ?? []).join(', ')}{' '}
          {(record.deviation_rules ?? []).length === 1 ? 'fails' : 'fail'} at the approved terms. Acknowledged by
          the officer; not independently approved.
        </p>
      )}
      <p>
        <strong>Rationale.</strong> {record.rationale}
      </p>
      {record.integrity_override_reason && (
        <p>
          <strong>Reason for approving with open items.</strong> {record.integrity_override_reason}
        </p>
      )}
    </div>
  )
}

export default function DecisionPanel({
  item,
  saved,
  preset,
}: {
  item: Case
  saved: (c: Case) => void
  // Terms handed over from Simulate or the counter-offer.
  preset?: LoanTerms
}) {
  const version = latest(item)
  const draft = version.result.decision.toLowerCase() as OfficerDecision
  const open = openCount(version.result)
  const current = item.decisions?.find((d) => d.revision === version.number)
  const previous = item.decisions?.at(-1)
  const [choice, setChoice] = useState<OfficerDecision | undefined>(preset ? 'approve' : undefined)
  const [termsChoice, setTermsChoice] = useState<TermsChoice>(() => choiceFor(item, preset))
  const [other, setOther] = useState(() => ({
    principal: String(preset?.principal ?? item.terms.principal),
    annual_rate: String(preset?.annual_rate ?? item.terms.annual_rate),
    months: String(preset?.months ?? item.terms.months),
  }))
  const [sanctioned, setSanctioned] = useState<Sanctioned>({ terms: null, checking: false, error: '' })
  const [acknowledged, setAcknowledged] = useState(false)
  const [aboveConfirmed, setAboveConfirmed] = useState(false)
  // A rationale written for one decision or set of terms is not kept for another.
  const [cleared, setCleared] = useState(false)
  const [officer, setOfficer] = useState(remembered)
  const [rationale, setRationale] = useState('')
  const [integrity, setIntegrity] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [tried, setTried] = useState(false)

  if (current)
    return (
      <section className="decision-panel recorded" aria-labelledby="decision-title">
        <h3 id="decision-title">
          <Gavel size={16} /> Officer decision recorded
        </h3>
        <DecisionRecord record={current} requested={item.terms} />
        <p className="tiny">Decisions are final for a version. A later correction creates a new version to decide.</p>
      </section>
    )

  const approving = choice === 'approve'
  const needsIntegrity = approving && open > 0
  const inconsistent = (version.result.issues_detail ?? []).some((d) =>
    ['balance', 'arithmetic', 'period'].includes(d.kind),
  )
  // An override differs from the policy draft at the decided terms: the
  // approved terms for an approval (as the server checks), else the request.
  const termsDraft = sanctioned.check?.decision.toLowerCase() as OfficerDecision | undefined
  const compared = approving && termsDraft ? termsDraft : draft
  const override = !!choice && choice !== compared
  const revised = approving && termsChoice !== 'requested'
  const deviation = approving && deviations(sanctioned.check).length > 0
  const above = approving && !!sanctioned.terms && sanctioned.terms.principal > item.terms.principal
  function resetRationale() {
    if (rationale.trim()) {
      setRationale('')
      setCleared(true)
    }
  }
  const changeChoice = (c: OfficerDecision) => {
    if (c !== choice) resetRationale()
    setChoice(c)
  }
  const changeTerms = (t: TermsChoice) => {
    if (t !== termsChoice) resetRationale()
    setTermsChoice(t)
  }
  // The server re-checks the terms; submit waits for the same check here.
  const pending = approving && (!sanctioned.check || sanctioned.checking || !!sanctioned.error)
  const problems = [
    approving && !sanctioned.terms && 'Enter valid approved terms.',
    deviation && !acknowledged && 'Acknowledge the policy deviation, or choose compliant terms.',
    above && !aboveConfirmed && 'Confirm that you are sanctioning more than the applicant requested.',
    rationale.includes(PLACEHOLDER) && 'Replace the bracketed text in the rationale with what you found.',
    !choice && 'Choose a decision.',
    officer.trim().length < 2 && 'Enter your name.',
    rationale.trim().length < 3 && 'Give a rationale.',
    override &&
      !meaningful(rationale, 20) &&
      `Overriding the draft needs a rationale of at least 20 characters and three different words.`,
    needsIntegrity &&
      !meaningful(integrity, 20) &&
      'Approving with open items needs a reason of at least 20 characters and three words.',
  ].filter((p): p is string => !!p)

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setTried(true)
    if (problems.length || busy || !choice || pending) return
    setBusy(true)
    setError('')
    try {
      const next = await post<Case>('/cases/' + item.id + '/decision', {
        revision: version.number,
        final_decision: choice,
        rationale: rationale.trim(),
        officer: officer.trim(),
        integrity_override_reason: needsIntegrity ? integrity.trim() : null,
        ...(approving && sanctioned.terms
          ? {
              approved_principal: sanctioned.terms.principal,
              approved_rate: sanctioned.terms.annual_rate,
              approved_months: sanctioned.terms.months,
              deviation_acknowledged: deviation && acknowledged,
              exceeds_acknowledged: above && aboveConfirmed,
            }
          : {}),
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
        version {version.number}.
      </p>
      {item.decision_status === 'superseded' && previous && (
        <div className="superseded-note" role="note">
          <strong>Superseded — decide again.</strong> The assessment changed after the decision recorded on
          version {previous.revision}, so that decision no longer applies. Review version {version.number} and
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
                  onChange={() => changeChoice(c)}
                />
                {title(c)}
                {c === draft && <small>System draft</small>}
              </label>
            ))}
          </fieldset>
          {approving && (
            <SanctionTerms
              item={item}
              choice={termsChoice}
              setChoice={changeTerms}
              other={other}
              setOther={setOther}
              state={sanctioned}
              setState={setSanctioned}
              acknowledged={acknowledged}
              acknowledge={setAcknowledged}
              aboveConfirmed={aboveConfirmed}
              confirmAbove={setAboveConfirmed}
            />
          )}
          {override && (
            <p className="note warn" role="status">
              You are overriding the policy draft{revised ? ' at these terms' : ''} ({title(compared)} →{' '}
              {title(choice!)}). Explain why in at least 20 characters and three different words.
            </p>
          )}
          {approving && !override && revised && termsDraft === 'approve' && draft !== 'approve' && (
            <p className="note" role="status">
              Approving at {termsChoice === 'other' ? 'revised' : 'counter-offer'} terms. The policy draft at these
              terms is Approve.
            </p>
          )}
          <label>
            Officer name (recorded as entered)
            <input
              value={officer}
              onChange={(e) => setOfficer(e.target.value)}
              maxLength={100}
              autoComplete="name"
              placeholder="Full name"
            />
          </label>
          {cleared && !rationale && (
            <p className="note" role="status">
              The rationale was cleared because the decision or the approved terms changed. Write it for this choice.
            </p>
          )}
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
          {choice === 'refer' && inconsistent && !rationale && (
            <button type="button" className="link chip" onClick={() => setRationale(VERIFY)}>
              Start from: {VERIFY}
            </button>
          )}
          {needsIntegrity && (
            <div className={'integrity' + (inconsistent ? ' inconsistent' : '')}>
              <p className="note">
                <ShieldAlert size={15} />
                <span>
                  {plural(open, 'open item')} {open === 1 ? 'remains' : 'remain'} in the checklist. Resolve{' '}
                  {open === 1 ? 'it' : 'them'} first, or record why approval is still justified.
                  {inconsistent &&
                    ' This file has figures that do not reconcile (possible document inconsistency), so approving relies on documents that may have been altered.'}
                </span>
              </p>
              <label>
                Reason for approving with open items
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
          <button className="primary" type="submit" disabled={busy || pending}>
            <Gavel size={16} />
            {busy ? 'Recording…' : pending && !sanctioned.error ? 'Checking terms…' : 'Record decision'}
          </button>
          <small>
            Final for this version and cannot be edited. The name is recorded as typed under the shared reviewer
            login; it is not verified. Deviations are not independently approved in this version.
          </small>
        </div>
      </form>
    </section>
  )
}
