import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUp, Check, ChevronLeft, ChevronRight, FileText, Minus, Plus, Save, ScanLine, X } from 'lucide-react'
import { getDocument, GlobalWorkerOptions, type PDFDocumentProxy } from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { type Case, type Span, latest, money, post, prettyMonth } from './api'
import { Loading, Alert } from './shared'

GlobalWorkerOptions.workerSrc = worker
type Selection = { title: string; spans: Span[]; index: number }
export type EvidenceSelection = Selection
export type FocusSources = (title: string, ids: string[]) => void

function Page({ pdf, num, focus, zoom }: { pdf: PDFDocumentProxy; num: number; focus?: Span; zoom: number }) {
  const [error, setError] = useState(false)
  const [ready, setReady] = useState(false)
  const canvas = useRef<HTMLCanvasElement>(null)
  const mark = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let active = true
    let cancel: (() => void) | undefined
    pdf
      .getPage(num)
      .then(async (page) => {
        if (!active || !canvas.current) return
        const surface = canvas.current
        const size = page.getViewport({ scale: 1 })
        const viewport = page.getViewport({ scale: Math.min(2200 / size.width, 3000 / size.height) })
        surface.width = Math.ceil(viewport.width)
        surface.height = Math.ceil(viewport.height)
        const job = page.render({ canvas: surface, viewport })
        cancel = () => job.cancel()
        await job.promise
        if (active) setReady(true)
      })
      .catch(() => {
        if (active) setError(true)
      })
    return () => {
      active = false
      cancel?.()
    }
  }, [pdf, num])
  useEffect(() => {
    if (!ready || !mark.current) return
    const region = mark.current.closest('.document')!
    region.scrollTop = mark.current.offsetTop - region.clientHeight / 2
    region.scrollLeft = mark.current.offsetLeft - 18
  }, [ready, focus, zoom])
  if (error) return <Alert>Page rendering failed. Check the original PDF before confirming any amount.</Alert>
  const [x, y, x2, y2] = focus?.bbox ?? [0, 0, 0, 0]
  return (
    <>
      {!ready && <Loading>Rendering page…</Loading>}
      <div className="paper" style={{ width: zoom + '%' }} hidden={!ready}>
        <canvas ref={canvas} aria-label={'Source page ' + num} />
        {focus && (
          <div
            className="highlight"
            ref={mark}
            style={{
              left: x * 100 + '%',
              top: y * 100 + '%',
              width: (x2 - x) * 100 + '%',
              height: (y2 - y) * 100 + '%',
            }}
          />
        )}
      </div>
    </>
  )
}

function Document({ url, page, focus, zoom }: { url: string; page: number; focus?: Span; zoom: number }) {
  const [pdf, setPdf] = useState<PDFDocumentProxy>()
  const [error, setError] = useState(false)
  useEffect(() => {
    let active = true
    const task = getDocument({ url, enableXfa: false })
    task.promise
      .then((result) => {
        if (active) setPdf(result)
      })
      .catch(() => {
        if (active) setError(true)
      })
    return () => {
      active = false
      void task.destroy()
    }
  }, [url])
  return (
    <div className="document" key={page}>
      {error ? (
        <Alert>
          The PDF could not be opened.{' '}
          <a href={url} target="_blank" rel="noreferrer">
            Open original
          </a>
        </Alert>
      ) : pdf ? (
        <Page pdf={pdf} num={page} focus={focus} zoom={zoom} />
      ) : (
        <Loading>Opening document…</Loading>
      )}
    </div>
  )
}
// Payslip arithmetic shown beside a scanned pay field: gross less deductions
// should equal net. Integer paise avoid floating-point rounding.
function SlipCheck({ item, span }: { item: Case; span: Span }) {
  const record = item.documents
    .flatMap((d) => d.records)
    .find((r) => r.kind === 'slip' && Object.values(r.sources).includes(span.id))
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

function VerifyForm({
  item,
  span,
  cancel,
  saved,
}: {
  item: Case
  span: Span
  cancel: () => void
  saved: (c: Case) => void
}) {
  const [confirmed, setConfirmed] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (!confirmed || reason.trim().length < 5 || busy) return
    setBusy(true)
    setError('')
    try {
      saved(
        await post<Case>('/cases/' + item.id + '/corrections', {
          version: latest(item).number,
          row_id: span.id,
          label: 'verified',
          reason: reason.trim(),
        }),
      )
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <form className="verify-form" onSubmit={submit} aria-label="Verify scanned amount">
      <fieldset disabled={busy}>
        <label className="consent">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} required />
          I compared the highlighted amount on the scan with the text above and confirm that they match.
        </label>
        <label>
          Review reason
          <textarea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            required
            maxLength={500}
            minLength={5}
            rows={2}
            placeholder="For example: matches the September payroll scan"
          />
        </label>
        <p className="tiny">Saving creates a new version and recalculates the draft.</p>
      </fieldset>
      {error && <Alert>{error}</Alert>}
      <div className="inline">
        <button type="button" className="secondary" onClick={cancel} disabled={busy}>
          Cancel
        </button>
        <button className="primary" type="submit" disabled={busy || !confirmed || reason.trim().length < 5}>
          <Save size={16} />
          {busy ? 'Saving…' : 'Save and recalculate'}
        </button>
      </div>
    </form>
  )
}

type Props = {
  item: Case
  selection: Selection | null
  select: (s: Selection | null) => void
  saved: (c: Case) => void
  pending: Set<string>
}
export default function Evidence({ item, selection, select, saved, pending }: Props) {
  const [browse, setBrowse] = useState({ doc: item.documents[0].doc_id, page: 1 })
  const [zoom, setZoom] = useState(100)
  const [verifying, setVerifying] = useState<string>()
  const active = selection?.spans[selection.index]
  useEffect(() => setVerifying(undefined), [active?.id, item])
  const doc = item.documents.find((d) => d.doc_id === (active?.doc_id ?? browse.doc))!
  const page = active?.page ?? browse.page
  const url = '/api/cases/' + item.id + '/documents/' + encodeURIComponent(doc.doc_id)
  function move(page: number, id = doc.doc_id) {
    select(null)
    setBrowse({ doc: id, page })
  }
  return (
    <aside className="evidence" id="evidence" aria-label="Source documents">
      <div className="filename">
        <FileText size={17} />
        <select aria-label="Document" value={doc.doc_id} onChange={(e) => move(1, e.target.value)}>
          {item.documents.map((d) => (
            <option key={d.doc_id} value={d.doc_id}>
              {d.filename}
            </option>
          ))}
        </select>
        <a href={url} target="_blank" rel="noreferrer" className="link" aria-label="Original PDF">
          Original
        </a>
        <a
          href="#review"
          className="icon mobile"
          onClick={(e) => {
            e.preventDefault()
            document.getElementById('review')?.scrollIntoView()
          }}
          aria-label="Back to review"
        >
          <ArrowUp size={16} />
        </a>
      </div>
      <div className="spread controls">
        <div className="inline">
          <button
            className="icon"
            aria-label="Previous page"
            disabled={page <= 1}
            onClick={() => move(page - 1)}
          >
            <ChevronLeft size={15} />
          </button>
          {page} / {doc.pages}
          <button
            className="icon"
            aria-label="Next page"
            disabled={page >= doc.pages}
            onClick={() => move(page + 1)}
          >
            <ChevronRight size={15} />
          </button>
        </div>
        <div className="inline">
          <button
            className="icon"
            aria-label="Zoom out"
            disabled={zoom <= 75}
            onClick={() => setZoom(zoom - 25)}
          >
            <Minus size={15} />
          </button>
          <button onClick={() => setZoom(100)} title="Fit width">
            {zoom}%
          </button>
          <button
            className="icon"
            aria-label="Zoom in"
            disabled={zoom >= 275}
            onClick={() => setZoom(zoom + 25)}
          >
            <Plus size={15} />
          </button>
        </div>
      </div>
      <Document key={url} url={url} page={page} focus={active} zoom={zoom} />
      {selection && active && (
        <div className="excerpt" aria-live="polite">
          <div className="spread">
            <strong>{selection.title}</strong>
            {selection.spans.length > 1 && (
              <div className="inline">
                <button
                  className="icon"
                  aria-label="Previous source"
                  disabled={!selection.index}
                  onClick={() => select({ ...selection, index: selection.index - 1 })}
                >
                  <ChevronLeft size={16} />
                </button>
                {selection.index + 1} / {selection.spans.length}
                <button
                  className="icon"
                  aria-label="Next source"
                  disabled={selection.index === selection.spans.length - 1}
                  onClick={() => select({ ...selection, index: selection.index + 1 })}
                >
                  <ChevronRight size={16} />
                </button>
              </div>
            )}
          </div>
          <p>{active.text}</p>
          {active.ocr && (
            <>
              <div className="spread">
                <small>Scanned text · {Math.round(active.confidence * 100)}% OCR confidence</small>
                {pending.has(active.id) && verifying !== active.id && (
                  <button className="link" onClick={() => setVerifying(active.id)}>
                    <ScanLine size={15} />
                    Verify amount
                  </button>
                )}
                {!pending.has(active.id) && (
                  <small className="verified">
                    <Check size={13} /> Verified by reviewer
                  </small>
                )}
              </div>
              <SlipCheck item={item} span={active} />
              {verifying === active.id && (
                <VerifyForm
                  key={active.id}
                  item={item}
                  span={active}
                  cancel={() => setVerifying(undefined)}
                  saved={saved}
                />
              )}
            </>
          )}
        </div>
      )}
    </aside>
  )
}
