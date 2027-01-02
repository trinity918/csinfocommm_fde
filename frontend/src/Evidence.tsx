import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Check, CheckCheck, ChevronLeft, ChevronRight, FileText, Minus, PencilLine, Plus, ScanLine } from 'lucide-react'
import { getDocument, GlobalWorkerOptions, type PDFDocumentProxy } from 'pdfjs-dist'
import worker from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import type { Case, Span } from './api'
import { Audit, PAY, ReviewForm, SlipCheck, correctionsFor, slipOf, type Mode } from './ScanReview'
import { Loading, Alert } from './shared'

GlobalWorkerOptions.workerSrc = worker
type Selection = { title: string; spans: Span[]; index: number }
export type EvidenceSelection = Selection
export type FocusSources = (title: string, ids: string[]) => void

function Page({
  pdf,
  num,
  focus,
  zoom,
  compact,
}: {
  pdf: PDFDocumentProxy
  num: number
  focus?: Span
  zoom: number
  compact: boolean
}) {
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
    // Re-centre when the viewer shrinks for an open review form.
  }, [ready, focus, zoom, compact])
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

function Document({
  url,
  page,
  focus,
  zoom,
  compact,
}: {
  url: string
  page: number
  focus?: Span
  zoom: number
  compact: boolean
}) {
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
        <Page pdf={pdf} num={page} focus={focus} zoom={zoom} compact={compact} />
      ) : (
        <Loading>Opening document…</Loading>
      )}
    </div>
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
  const [mode, setMode] = useState<Mode>()
  const active = selection?.spans[selection.index]
  const slip = active ? slipOf(item, active) : undefined
  const slipPending = slip
    ? PAY.map((f) => slip.sources[f]).filter((id): id is string => !!id && pending.has(id))
    : []
  // A new assessment ends any open form. Moving between the fields being
  // verified together keeps it; moving elsewhere closes it.
  useEffect(() => setMode(undefined), [item])
  useEffect(
    () => setMode((m) => (m?.kind === 'verify' && active && m.ids.includes(active.id) ? m : undefined)),
    [active?.id],
  )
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
      <Document key={url} url={url} page={page} focus={active} zoom={zoom} compact={!!mode} />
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
                {pending.has(active.id) ? (
                  !mode && (
                    <button className="link" onClick={() => setMode({ kind: 'verify', ids: [active.id] })}>
                      <ScanLine size={15} />
                      Verify amount
                    </button>
                  )
                ) : (
                  <small className="verified">
                    <Check size={13} /> {correctionsFor(item, active.id).length ? 'Corrected' : 'Verified'} by reviewer
                  </small>
                )}
              </div>
              <SlipCheck item={item} span={active} />
              <Audit item={item} id={active.id} />
              {!mode && (
                <div className="inline scan-actions">
                  {slipPending.length > 1 && (
                    <button
                      className="link secondary-action"
                      onClick={() => {
                        // Step through exactly the fields being verified.
                        const spans = slipPending
                          .map((id) => item.documents.flatMap((d) => d.spans).find((s) => s.id === id))
                          .filter((s): s is Span => !!s)
                        setMode({ kind: 'verify', ids: slipPending })
                        select({
                          title: 'Verify scanned slip',
                          spans,
                          index: Math.max(0, spans.findIndex((s) => s.id === active.id)),
                        })
                      }}
                    >
                      <CheckCheck size={15} />
                      Verify all {slipPending.length} fields on this slip
                    </button>
                  )}
                  <button className="link" onClick={() => setMode({ kind: 'correct', id: active.id })}>
                    <PencilLine size={15} />
                    Correct amount
                  </button>
                </div>
              )}
              {mode && (
                <ReviewForm
                  key={JSON.stringify(mode)}
                  item={item}
                  mode={mode}
                  cancel={() => setMode(undefined)}
                  saved={saved}
                  show={(id) => {
                    const index = selection.spans.findIndex((s) => s.id === id)
                    if (index >= 0 && index !== selection.index) select({ ...selection, index })
                  }}
                />
              )}
            </>
          )}
        </div>
      )}
    </aside>
  )
}
