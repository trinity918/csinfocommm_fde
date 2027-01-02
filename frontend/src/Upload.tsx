import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight, FileText, CloudUpload, X, ShieldCheck } from 'lucide-react'
import { api, sampleFiles, type Sample, type Case, type Terms } from './api'
import { Alert, Loading, Modal } from './shared'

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

// Both policy versions need the three full calendar months before the
// application date (POL-006), with a statement and a salary slip for each.
const EVIDENCE_MONTHS = 3
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function requiredMonths(applicationDate: string) {
  const match = /^(\d{4})-(\d{2})-\d{2}$/.exec(applicationDate)
  if (!match) return ''
  const index = Number(match[1]) * 12 + Number(match[2]) - 1
  const months = Array.from({ length: EVIDENCE_MONTHS }, (_, k) => index - EVIDENCE_MONTHS + k)
  const years = new Set(months.map((m) => Math.floor(m / 12)))
  const name = (m: number) => MONTHS[m % 12] + (years.size > 1 ? ' ' + Math.floor(m / 12) : '')
  const names = months.map(name)
  return names.slice(0, -1).join(', ') + ' and ' + names.at(-1) + (years.size > 1 ? '' : ' ' + [...years][0])
}

export default function Upload({
  sample,
  close,
  open,
  offline = false,
}: {
  sample: Sample | null
  close: () => void
  open: (item: Case) => void
  // No AI provider is configured or reachable, so analysis will fail.
  offline?: boolean
}) {
  const [files, setFiles] = useState<File[]>([])
  const [applied, setApplied] = useState(sample?.terms.application_date ?? '')
  const months = requiredMonths(applied)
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
      <form onSubmit={submit}>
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
                <strong>{months || 'the 3 full months before the application date'}</strong>, and the{' '}
                {months ? 'three matching salary slips' : 'matching salary slips'}. Missing months are flagged and
                send the draft to Refer.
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
