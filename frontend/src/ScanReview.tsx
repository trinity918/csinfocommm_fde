import { useState, type FormEvent } from 'react'
import { Check, PencilLine, Save, X } from 'lucide-react'
import { type Case, type Span, latest, money, post, prettyMonth, prettyTime } from './api'
import { Alert } from './shared'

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

export function ReviewForm({
  item,
  mode,
  cancel,
  saved,
}: {
  item: Case
  mode: Mode
  cancel: () => void
  saved: (c: Case) => void
}) {
  const [confirmed, setConfirmed] = useState(false)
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
    (mode.kind === 'verify' ? confirmed : Number.isFinite(value) && (!target?.row || !!field))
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
      saved(await post<Case>('/cases/' + item.id + '/corrections', body))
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
        {mode.kind === 'verify' ? (
          <label className="consent">
            <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} required />
            {many
              ? `I compared all ${mode.ids.length} scanned amounts on this slip with the page and confirm that they match.`
              : 'I compared the highlighted amount on the scan with the text above and confirm that they match.'}
          </label>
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
