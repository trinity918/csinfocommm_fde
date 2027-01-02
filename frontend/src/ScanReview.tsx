import { useState, type FormEvent } from 'react'
import { Check, PencilLine, Save, X } from 'lucide-react'
import { type Case, type Span, latest, money, post, prettyMonth, prettyTime } from './api'
import { Alert } from './shared'
import { SupersedeNotice, supersedeReady } from './DecisionPanel'

export const PAY = ['gross', 'deductions', 'net'] as const
const AMOUNTS = ['gross', 'deductions', 'net', 'opening', 'closing'] as const

export function slipOf(item: Case, span: Span) {
  return item.documents
    .flatMap((d) => d.records)
    .find((r) => r.kind === 'slip' && PAY.some((f) => r.sources[f] === span.id))
}

// Payslip arithmetic shown beside a scanned pay field: gross less deductions
// should equal net. Integer paise avoid floating-point rounding.
export function SlipCheck({ item, span }: { item: Case; span: Span }) {
  const record = slipOf(item, span)
  if (!record || record.gross == null || record.deductions == null || record.net == null) return null
  const p = (n: number) => Math.round(n * 100)
  const ok = p(record.gross) - p(record.deductions) === p(record.net)
  return (
    <p className={'slip-check ' + (ok ? 'ok' : 'bad')}>
      {ok ? <Check size={14} /> : <X size={14} />}
      {prettyMonth(record.month)} slip as read: gross {money(record.gross)} − deductions {money(record.deductions)}{' '}
      {ok ? '=' : '≠'} net {money(record.net)}
    </p>
  )
}

// The value the engine currently uses for a scanned source.
function scannedValue(item: Case, id: string, field?: 'amount' | 'balance') {
  for (const record of item.documents.flatMap((d) => d.records)) {
    for (const name of AMOUNTS) if (record.sources[name] === id) return { value: record[name], row: false }
    const row = record.rows?.find((r) => r.id === id)
    if (row) return { value: field ? row[field] : undefined, row: true }
  }
  return { value: undefined, row: false }
}

export type Mode = { kind: 'verify'; ids: string[] } | { kind: 'correct'; id: string }

// OCR below this confidence gets an explicit "read carefully" prompt.
export const LOW_CONFIDENCE = 0.85
const FIELD = { gross: 'Gross', deductions: 'Deductions', net: 'Net pay', opening: 'Opening balance', closing: 'Closing balance' }

function spanOf(item: Case, id: string) {
  return item.documents.flatMap((d) => d.spans).find((s) => s.id === id)
}

// "Net pay", "Gross" … for a scanned source, else the transaction wording.
function fieldLabel(item: Case, id: string) {
  for (const record of item.documents.flatMap((d) => d.records))
    for (const name of AMOUNTS) if (record.sources[name] === id) return FIELD[name]
  return 'Transaction line'
}

export function ReviewForm({
  item,
  mode,
  cancel,
  saved,
  show,
}: {
  item: Case
  mode: Mode
  cancel: () => void
  saved: (c: Case) => void
  // Moves the page highlight to one source while it is being checked.
  show?: (id: string) => void
}) {
  const [confirmed, setConfirmed] = useState(false)
  const [ticked, setTicked] = useState<Set<string>>(new Set())
  const [supersede, setSupersede] = useState(false)
  const [reason, setReason] = useState('')
  const [amount, setAmount] = useState('')
  const [field, setField] = useState<'amount' | 'balance' | ''>('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const target = mode.kind === 'correct' ? scannedValue(item, mode.id, field || undefined) : undefined
  const value = amount.trim() === '' ? NaN : Number(amount)
  const many = mode.kind === 'verify' && mode.ids.length > 1
  const ready =
    reason.trim().length >= 5 &&
    supersedeReady(item, supersede) &&
    (mode.kind === 'verify'
      ? many
        ? mode.ids.every((id) => ticked.has(id))
        : confirmed
      : Number.isFinite(value) && (!target?.row || !!field))
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!ready || busy) return
    setBusy(true)
    setError('')
    const version = latest(item).number
    const text = reason.trim()
    const body =
      mode.kind === 'verify'
        ? many
          ? { version, row_ids: mode.ids, label: 'verified', reason: text }
          : { version, row_id: mode.ids[0], label: 'verified', reason: text }
        : {
            version,
            row_id: mode.id,
            label: 'corrected',
            value: Math.round(value * 100) / 100,
            ...(target?.row ? { field } : {}),
            reason: text,
          }
    try {
      saved(
        await post<Case>('/cases/' + item.id + '/corrections', {
          ...body,
          ...(supersede ? { supersede_acknowledged: true } : {}),
        }),
      )
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <form
      className="verify-form"
      onSubmit={submit}
      aria-label={mode.kind === 'verify' ? 'Verify scanned amount' : 'Correct scanned amount'}
    >
      <fieldset disabled={busy}>
        {mode.kind === 'verify' && many ? (
          <fieldset className="field-checks">
            <legend>Tick each amount after comparing it with the highlighted scan</legend>
            {mode.ids.map((id) => {
              const span = spanOf(item, id)
              const read = scannedValue(item, id).value
              return (
                <label key={id} className="consent">
                  <input
                    type="checkbox"
                    checked={ticked.has(id)}
                    onFocus={() => show?.(id)}
                    onChange={(e) => {
                      const next = new Set(ticked)
                      if (e.target.checked) next.add(id)
                      else next.delete(id)
                      setTicked(next)
                      // Move on to the next field still to compare.
                      const todo = mode.ids.find((other) => !next.has(other))
                      show?.(e.target.checked && todo ? todo : id)
                    }}
                  />
                  <span
                    onMouseDown={(e) => {
                      // Clicking the text shows the field on the page without ticking it.
                      e.preventDefault()
                      show?.(id)
                    }}
                    onClick={(e) => e.preventDefault()}
                    className="field-text"
                  >
                    {fieldLabel(item, id)} {read != null ? money(read) : ''} matches the scan
                    {span && <small> · “{span.text}”</small>}
                    {span && span.confidence < LOW_CONFIDENCE && (
                      <small className="low-confidence">
                        {' '}
                        · Low OCR confidence ({Math.round(span.confidence * 100)}%). Read this amount carefully.
                      </small>
                    )}
                  </span>
                </label>
              )
            })}
            <small className="tiny">
              {ticked.size} of {mode.ids.length} checked. Saving needs every amount ticked.
            </small>
          </fieldset>
        ) : mode.kind === 'verify' ? (
          <>
            {(spanOf(item, mode.ids[0])?.confidence ?? 1) < LOW_CONFIDENCE && (
              <p className="low-confidence">Low OCR confidence. Read this amount carefully.</p>
            )}
            <label className="consent">
              <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} required />
              I compared the highlighted amount on the scan with the text above and confirm that they match.
            </label>
          </>
        ) : (
          <>
            {target?.row && (
              <label>
                Which amount on this line
                <select value={field} onChange={(e) => setField(e.target.value as 'amount' | 'balance')} required>
                  <option value="">Choose amount or balance</option>
                  <option value="amount">Transaction amount</option>
                  <option value="balance">Running balance</option>
                </select>
              </label>
            )}
            <label>
              Correct amount (₹)
              <input
                type="number"
                step="0.01"
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                required
                aria-describedby="scan-read"
              />
            </label>
            <small id="scan-read">
              {target?.value != null ? 'Currently used: ' + money(target.value) + '. ' : ''}
              Enter the amount printed on the page. The original reading stays in the audit trail.
            </small>
          </>
        )}
        <label>
          Review reason
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
            maxLength={500}
            minLength={5}
            rows={2}
            placeholder={
              mode.kind === 'verify'
                ? 'For example: matches the September payroll scan'
                : 'For example: OCR read 8 as 3 in the net pay line'
            }
          />
        </label>
        <SupersedeNotice item={item} confirmed={supersede} confirm={setSupersede} />
        <p className="tiny">Saving creates one new version and recalculates the draft.</p>
      </fieldset>
      {error && <Alert>{error}</Alert>}
      <div className="inline">
        <button type="button" className="secondary" onClick={cancel} disabled={busy}>
          Cancel
        </button>
        <button className="primary" type="submit" disabled={busy || !ready}>
          <Save size={16} />
          {busy ? 'Saving…' : 'Save and recalculate'}
        </button>
      </div>
    </form>
  )
}

export const correctionsFor = (item: Case, id: string) =>
  item.documents.flatMap((d) => d.corrections ?? []).filter((c) => c.source === id)

export function Audit({ item, id }: { item: Case; id: string }) {
  const entries = correctionsFor(item, id)
  if (!entries.length) return null
  return (
    <ul className="audit" aria-label="Correction history">
      {entries.map((c, i) => (
        <li key={i}>
          <PencilLine size={13} />
          <span>
            {c.field} corrected from {money(c.original)} to <strong>{money(c.value)}</strong> · {c.reason} · version{' '}
            {c.revision} · {prettyTime(c.created_at)}
          </span>
        </li>
      ))}
    </ul>
  )
}
