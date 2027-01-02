import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight, FileText, CloudUpload, X, ShieldCheck } from 'lucide-react'
import { api, sampleFiles, type CasePreview, type Sample, type Case, type Terms } from './api'
import { Alert, Loading, Modal } from './shared'
import { currentMonthStatement, requiredMonths } from './dates'

export function TermsFields({ terms }: { terms?: Terms }) {
  return (
    <div className="terms">
      <label>
        Principal (₹)
        <input
          name="principal"
          type="number"
          min="0.01"
          max="10000000000"
          step="0.01"
          defaultValue={terms?.principal}
          placeholder="e.g. 500000"
          required
        />
      </label>
      <label>
        Rate (% p.a.)
        <input
          name="annual_rate"
          type="number"
          min="0"
          max="100"
          step="any"
          defaultValue={terms?.annual_rate}
          placeholder="e.g. 12"
          required
        />
      </label>
      <label>
        Tenor (months)
        <input
          name="months"
          type="number"
          min="1"
          max="600"
          defaultValue={terms?.months}
          placeholder="e.g. 36"
          required
          aria-describedby="tenor-hint"
        />
      </label>
      <small id="tenor-hint" className="terms-hint">
        Both policy versions allow tenors of 6 to 60 months. Other values fail POL-009.
      </small>
    </div>
  )
}

// The server accepts application dates up to one day ahead of UTC today, so a
// reviewer in any time zone can enter today's local date. Later dates are refused.
function latestDate() {
  const d = new Date(Date.now() + 86_400_000)
  return d.toISOString().slice(0, 10)
}

function validate(files: File[]) {
  if (!files.length) return 'Add the bank statements and salary slips.'
  if (files.length > 6) return 'Select up to 6 files.'
  const other = files.find((f) => !f.name.toLowerCase().endsWith('.pdf'))
  if (other) return "'" + other.name + "' is not a PDF. Only PDF files can be uploaded."
  const empty = files.find((f) => !f.size)
  if (empty) return "'" + empty.name + "' is empty. Attach the complete PDF."
  const large = files.find((f) => f.size > 5_000_000)
  if (large) return "'" + large.name + "' is larger than 5 MB. Each PDF must be 5 MB or smaller."
  if (files.reduce((total, f) => total + f.size, 0) > 15_000_000)
    return 'The combined file size must be 15 MB or smaller.'
  return ''
}

export default function Upload({
  sample,
  close,
  open,
  offline = false,
  existing = [],
}: {
  sample: Sample | null
  close: () => void
  open: (item: Case) => void
  // No AI provider is configured or reachable, so analysis will fail.
  offline?: boolean
  // The current queue, for the duplicate-application warning.
  existing?: CasePreview[]
}) {
  const [form, setForm] = useState({
    name: sample?.name ?? '',
    principal: String(sample?.terms.principal ?? ''),
    annual_rate: String(sample?.terms.annual_rate ?? ''),
    months: String(sample?.terms.months ?? ''),
  })
  const [hashes, setHashes] = useState<string[]>([])
  const [files, setFiles] = useState<File[]>([])
  const [applied, setApplied] = useState(sample?.terms.application_date ?? '')
  const months = requiredMonths(applied)
  const current = currentMonthStatement(applied)
  const [loading, setLoading] = useState(!!sample)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [drag, setDrag] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const feedback = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!sample) return
    let active = true
    sampleFiles(sample)
      .then((items) => {
        if (active) setFiles(items)
      })
      .catch((e) => {
        if (active) setError(e.message)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [sample])
  useEffect(() => {
    if (error || busy) feedback.current?.scrollIntoView({ block: 'nearest' })
  }, [error, busy])
  // SHA-256 of each attached PDF, compared with the hashes already in the queue.
  useEffect(() => {
    let active = true
    Promise.all(
      files.map(async (f) => {
        const digest = await crypto.subtle.digest('SHA-256', await f.arrayBuffer())
        return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
      }),
    )
      .then((list) => active && setHashes(list))
      .catch(() => active && setHashes([]))
    return () => {
      active = false
    }
  }, [files])
  const sameName = (a: string) => a.toLowerCase().split(/\s+/).filter(Boolean).join(' ')
  const duplicates = existing.filter(
    (c) =>
      (form.name.trim() !== '' &&
        sameName(c.name) === sameName(form.name) &&
        c.terms.principal === Number(form.principal) &&
        c.terms.annual_rate === Number(form.annual_rate) &&
        c.terms.months === Number(form.months)) ||
      (c.document_hashes ?? []).some((h) => hashes.includes(h)),
  )
  function add(incoming: FileList | null) {
    if (!incoming?.length) return
    const updated = [...files, ...Array.from(incoming)]
    const message = validate(updated)
    if (!message) setFiles(updated)
    setError(message)
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || loading) return
    const message = validate(files)
    if (message) {
      setError(message)
      return
    }
    const data = new FormData(event.currentTarget)
    files.forEach((f) => data.append('files', f))
    setBusy(true)
    setError('')
    try {
      open(await api<Case>('/cases', { method: 'POST', body: data }))
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <Modal title={sample ? 'Review sample ' + sample.id : 'New application'} close={close} busy={busy}>
      <form
        onSubmit={submit}
        onChange={(e) => {
          const t = e.target as unknown as HTMLInputElement
          if (t.name in form) setForm({ ...form, [t.name]: t.value })
        }}
      >
        {offline && (
          <p className="outage" role="status">
            Automatic reading is unavailable right now, so analysis will fail until it is restored. Existing
            applications can still be reviewed and decided.
          </p>
        )}
        <fieldset disabled={busy}>
          <div className="pair">
            <label>
              Applicant name
              <input
                name="name"
                required
                maxLength={100}
                pattern=".*\S.*"
                defaultValue={sample?.name}
                placeholder="Full name"
              />
            </label>
            <label>
              Application date
              <input
                name="application_date"
                type="date"
                required
                min="1901-01-01"
                max={latestDate()}
                defaultValue={sample?.terms.application_date}
                onChange={(e) => setApplied(e.target.value)}
              />
            </label>
          </div>
          <TermsFields terms={sample?.terms} />
          <div>
            <h3>Bank statements and salary slips</h3>
            <ul className="requirements" aria-label="Required documents">
              <li>
                Bank statements for{' '}
                <strong>{months || 'the 3 full months before the application date'}</strong>
                {current ? ', the ' : ' and the '}
                {months ? 'three matching salary slips' : 'matching salary slips'}
                {current && (
                  <>
                    , and a statement {current.includes('through') ? 'from' : 'for'} <strong>{current}</strong> for the
                    returned-payment window
                  </>
                )}
                . Missing months are flagged and send the draft to Refer.
              </li>
              <li>
                Every page must show <strong>SYNTHETIC SAMPLE</strong>.
              </li>
              <li>PDF only. Up to 6 files, 12 pages and 5 MB each, 15 MB in total.</li>
            </ul>
            {loading ? (
              <Loading>Loading sample files…</Loading>
            ) : (
              files.map((f, i) => (
                <div className="file" key={i}>
                  <FileText size={16} />
                  <span>{f.name}</span>
                  <small>{Math.ceil(f.size / 1024)} KB</small>
                  <button
                    type="button"
                    className="icon"
                    aria-label={'Remove ' + f.name}
                    onClick={() => {
                      setFiles(files.filter((_, n) => n !== i))
                      setError('')
                    }}
                  >
                    <X size={16} />
                  </button>
                </div>
              ))
            )}
            {!loading && files.length === 1 && (
              <p className="tiny upload-warn">
                Only one file is attached. Most applications need both bank statements and salary slips.
              </p>
            )}
            {!loading && files.length < 6 && (
              <button
                className={'drop' + (drag ? ' over' : '')}
                type="button"
                onDragOver={(e) => {
                  e.preventDefault()
                  setDrag(true)
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setDrag(false)
                  add(e.dataTransfer.files)
                }}
                onClick={() => input.current?.click()}
              >
                <CloudUpload size={19} />
                Drop PDFs here or browse
              </button>
            )}
            <input
              type="file"
              hidden
              multiple
              ref={input}
              accept=".pdf,application/pdf"
              onChange={(e) => {
                add(e.target.files)
                e.target.value = ''
              }}
            />
          </div>
          {!!duplicates.length && (
            <p className="duplicate-warning" role="status">
              Possible duplicate: {duplicates.length === 1 ? 'an application' : duplicates.length + ' applications'}{' '}
              for the same applicant and terms, or with an identical PDF, already{' '}
              {duplicates.length === 1 ? 'exists' : 'exist'} (
              {duplicates.map((d) => '#' + d.id.slice(0, 8) + ' ' + d.name).join(', ')}). Continue only if this is a
              new application.
            </p>
          )}
          <label className="consent">
            <input name="synthetic" type="checkbox" value="true" required />
            <span>
              I confirm that these files contain only synthetic data. Extracted text and scanned pay fields
              may be sent to a cloud AI provider.
            </span>
          </label>
        </fieldset>
        <div ref={feedback}>
          {error && <Alert>{error}</Alert>}
          {busy && <Loading>Reading documents and checking policy…</Loading>}
          <footer className="spread">
            <span className="inline muted">
              <ShieldCheck size={16} />
              Draft for officer review
            </span>
            <button className="primary" disabled={busy || loading} type="submit">
              Analyse case <ArrowRight size={17} />
            </button>
          </footer>
        </div>
      </form>
    </Modal>
  )
}
