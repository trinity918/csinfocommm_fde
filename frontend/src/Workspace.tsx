import { useMemo, useState } from 'react'
import {
  ArrowLeft,
  Check,
  ChevronDown,
  CircleHelp,
  FileSearch,
  PencilLine,
  Printer,
  ScanLine,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import {
  type Case,
  type Version,
  type Span,
  type Rule,
  fieldName,
  latest,
  money,
  prettyDate,
  valueOf,
} from './api'
import { Decision } from './shared'
import Evidence, { type EvidenceSelection, type FocusSources } from './Evidence'
import { Correct, Difference, Simulate, type Edit } from './Actions'
import './workspace.css'

function RuleLine({ rule, focus }: { rule: Rule; focus: FocusSources }) {
  const Icon = rule.status === 'pass' ? Check : rule.status === 'fail' ? X : CircleHelp
  return (
    <details className="finding" open={rule.status !== 'pass'}>
      <summary>
        <span className={'status ' + rule.status}>
          <Icon size={15} />
          {rule.status}
        </span>
        <div>
          <small>{rule.id}</small>
          <strong>{rule.title}</strong>
        </div>
        <ChevronDown size={16} />
      </summary>
      <div className="detail">
        <div className="pair">
          <div>
            <small>Observed</small>
            <p>{rule.observed}</p>
          </div>
          <div>
            <small>Required</small>
            <p>{rule.threshold}</p>
          </div>
        </div>
        <p>{rule.reason}</p>
        <p className="tiny">If failed · {rule.effect}</p>
        {!!rule.sources.length && (
          <button className="link" onClick={() => focus(rule.id, rule.sources)}>
            <FileSearch size={15} />
            View evidence ({rule.sources.length})
          </button>
        )}
      </div>
    </details>
  )
}

function Draft({ item, version }: { item: Case; version: Version }) {
  const { result } = version
  const data = [
    'CreditLens · Officer review required',
    item.name + ' · ' + item.id + ' · Version ' + version.number,
    money(item.terms.principal) +
      ' · ' +
      item.terms.months +
      ' months · ' +
      item.terms.annual_rate +
      '% p.a. · ' +
      prettyDate(item.terms.application_date),
    '',
    result.note,
    '',
    ...result.rules.map((r) => [r.id, r.title, r.status, r.observed, 'Required ' + r.threshold].join(' · ')),
    ...result.issues,
  ].join('\n')
  return (
    <section className="draft">
      <h2>Draft decision note</h2>
      <small>
        {item.name} · #{item.id.slice(0, 8)} · Version {version.number} · Policy {result.policy_version}
      </small>
      <p>{result.note}</p>
      {result.issues.length > 0 && (
        <ul>
          {result.issues.map((issue, i) => (
            <li key={i}>{issue}</li>
          ))}
        </ul>
      )}
      <section className="print-policy">
        <h3>Policy checks</h3>
        <ul>
          {result.rules.map((rule) => (
            <li key={rule.id}>
              {rule.id} · {rule.title} · {rule.status} · {rule.observed} (required {rule.threshold})
            </li>
          ))}
        </ul>
      </section>
      <div className="inline">
        <button className="primary" onClick={() => window.print()}>
          <Printer size={16} />
          Print / PDF
        </button>
        <a
          className="secondary"
          href={'data:text/plain;charset=utf-8,' + encodeURIComponent(data)}
          download={'creditlens-' + item.id + '-v' + version.number + '.txt'}
        >
          Download text
        </a>
      </div>
    </section>
  )
}

const tabs = ['Overview', 'Policy', 'Transactions', 'History', 'Draft'] as const

function pendingScans(item: Case, spans: Map<string, Span>) {
  const pending = new Set<string>()
  for (const doc of item.documents)
    for (const record of doc.records) {
      const ids = [
        record.sources.opening,
        record.sources.closing,
        record.sources.gross,
        record.sources.deductions,
        record.sources.net,
        ...(record.rows ?? []).map((row) => row.id),
      ]
      for (const id of ids) if (spans.get(id)?.ocr && !doc.verified?.includes(id)) pending.add(id)
    }
  return pending
}

export default function Workspace({ item, update }: { item: Case; update: (item: Case) => void }) {
  const [tab, changeTab] = useState<(typeof tabs)[number]>('Overview')
  const [simulate, setSimulate] = useState(false)
  const [edit, setEdit] = useState<Edit>()
  const [label, setLabel] = useState('')
  const spans = useMemo(
    () => new Map(item.documents.flatMap((doc) => doc.spans).map((span) => [span.id, span])),
    [item],
  )
  const pending = useMemo(() => pendingScans(item, spans), [item, spans])
  const version = latest(item)
  const { terms } = item
  const { result } = version
  const exceptions = result.rules.filter((r) => r.status !== 'pass')
  const [selection, select] = useState<EvidenceSelection | null>(null)
  const rows = item.documents.flatMap((doc) => doc.records.flatMap((record) => record.rows ?? []))
  const focus: FocusSources = (title, ids) => {
    const selected = ids.map((id) => spans.get(id)).filter((s): s is Span => !!s)
    if (!selected.length) return
    select({ title, spans: selected, index: 0 })
    if (window.matchMedia('(max-width: 900px)').matches) {
      // The newly mounted source excerpt changes the page height.
      requestAnimationFrame(() => document.getElementById('evidence')?.scrollIntoView())
    }
  }
  const labels = Array.from(new Set(rows.map((row) => version.labels[row.id] ?? 'uncertain')))
  function setTab(next: (typeof tabs)[number], entry = version) {
    if (next === 'History' && entry.correction) {
      const source = spans.get(entry.correction.row_id)
      select(source ? { title: 'Version ' + entry.number, spans: [source], index: 0 } : null)
    } else if (next !== tab) select(null)
    changeTab(next)
  }
  function saved(next: Case) {
    setEdit(undefined)
    update(next)
    setTab('History', latest(next))
    setLabel('')
    window.scrollTo(0, 0)
  }
  return (
    <main className="workspace">
      <section className="case-header">
        <a href="#/" className="link">
          <ArrowLeft size={15} />
          Review queue
        </a>
        <div className="spread">
          <div>
            <h1>{item.name}</h1>
            <p>
              <strong>{money(terms.principal)}</strong> · {terms.annual_rate}% p.a. · {terms.months} months ·
              Applied {prettyDate(terms.application_date)}
            </p>
          </div>
          <div className="inline actions">
            <button className="secondary" onClick={() => setSimulate(true)}>
              <SlidersHorizontal size={16} />
              Simulate
            </button>
            <button className="primary" onClick={() => setTab('Draft')}>
              Decision note
            </button>
          </div>
        </div>
      </section>
      <div className="split">
        <section className="review" id="review">
          <div className="verdict spread">
            <div>
              <div className="inline">
                <strong>Draft recommendation</strong>
                <Decision value={result.decision} />
              </div>
              <p className="tiny">
                Policy {result.policy_version} · Version {version.number} · Officer review required
              </p>
            </div>
            <button className="check-count" onClick={() => setTab('Policy')}>
              <strong>
                {result.rules.length - exceptions.length} / {result.rules.length}
              </strong>{' '}
              checks passed
            </button>
          </div>
          <nav className="tabs" aria-label="Assessment sections">
            {tabs.map((t) => (
              <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>
                {t}
              </button>
            ))}
          </nav>
          <div className="review-content" key={tab}>
            {tab === 'Overview' && (
              <>
                {!!pending.size && (
                  <button className="scan" onClick={() => focus('Check scanned amount', [...pending])}>
                    <ScanLine size={16} />
                    Review scanned amounts ({pending.size})
                  </button>
                )}
                {!!exceptions.length && (
                  <section className="attention">
                    <h3>Needs attention</h3>
                    {exceptions.map((rule) => (
                      <button key={rule.id} onClick={() => setTab('Policy')}>
                        {rule.id} · {rule.title} — {rule.observed}
                      </button>
                    ))}
                  </section>
                )}
                <div className="section-heading">
                  <h3>Financial assessment</h3>
                  <small>Expand a figure to inspect its calculation and sources.</small>
                </div>
                {Object.entries(result.facts).map(([key, fact]) => (
                  <details
                    key={key}
                    className="fact"
                    name="fact"
                    onToggle={(event) => {
                      if (
                        event.currentTarget.open &&
                        fact.sources.length &&
                        matchMedia('(min-width:901px)').matches
                      )
                        focus(fieldName(key), fact.sources)
                    }}
                  >
                    <summary>
                      <span>{fieldName(key)}</span>
                      <strong>{valueOf(fact)}</strong>
                      <ChevronDown size={15} />
                    </summary>
                    <div className="detail">
                      <p>{fact.formula}</p>
                      {!!fact.sources.length && (
                        <button className="link" onClick={() => focus(fieldName(key), fact.sources)}>
                          <FileSearch size={15} />
                          View evidence ({fact.sources.length})
                        </button>
                      )}
                    </div>
                  </details>
                ))}
                <p className="meta">
                  Original classification · {version.provider} · {version.model}
                </p>
              </>
            )}
            {tab === 'Policy' && (
              <>
                <div className="section-heading">
                  <h3>Policy {result.policy_version}</h3>
                  <small>Review unresolved checks before relying on a draft.</small>
                </div>
                {[...exceptions, ...result.rules.filter((r) => r.status === 'pass')].map((rule) => (
                  <RuleLine key={rule.id} rule={rule} focus={focus} />
                ))}
              </>
            )}
            {tab === 'Transactions' && (
              <>
                <div className="spread section-heading">
                  <h3>Transactions ({rows.length})</h3>
                  <select
                    aria-label="Filter by classification"
                    value={label}
                    onChange={(e) => setLabel(e.target.value)}
                  >
                    <option value="">All labels</option>
                    {labels.map((l) => (
                      <option key={l}>{l}</option>
                    ))}
                  </select>
                </div>
                {!rows.length && <p>No statement transactions were extracted.</p>}
                {rows
                  .filter((row) => !label || (version.labels[row.id] ?? 'uncertain') === label)
                  .map((row) => {
                    const span = spans.get(row.id)
                    const kind = version.labels[row.id] ?? 'uncertain'
                    return (
                      <div className="transaction" key={row.id}>
                        <button disabled={!span} onClick={() => focus('Transaction · ' + kind, [row.id])}>
                          <span>
                            <strong>{row.description}</strong>
                            <small>
                              {prettyDate(row.date)} · {kind === 'emi' ? 'EMI' : kind}
                            </small>
                          </span>
                          <strong>{money(row.amount)}</strong>
                        </button>
                        <button
                          className="icon"
                          title="Correct classification"
                          aria-label={'Correct ' + row.description + ' ' + row.date}
                          disabled={!span}
                          onClick={() => {
                            if (span) {
                              select({ title: 'Transaction', spans: [span], index: 0 })
                              setEdit({ span, row })
                            }
                          }}
                        >
                          <PencilLine size={16} />
                        </button>
                      </div>
                    )
                  })}
              </>
            )}
            {tab === 'History' &&
              item.versions
                .map((entry, index) => {
                  const previous = item.versions[index - 1]
                  const c = entry.correction
                  return (
                    <article className="history" key={entry.number}>
                      <h3>
                        Version {entry.number}
                        {entry.number === version.number ? ' · Current' : ''}
                      </h3>
                      <small>{new Date(entry.created_at).toLocaleString('en-IN')}</small>
                      {c && previous ? (
                        <>
                          <p>
                            <strong>
                              {c.label === 'verified'
                                ? 'Scanned amount verified'
                                : (previous.labels[c.row_id] ?? 'uncertain') + ' → ' + c.label}
                            </strong>{' '}
                            · {c.reason}
                          </p>
                          <button
                            className="link"
                            onClick={() => focus('Version ' + entry.number, [c.row_id])}
                          >
                            <FileSearch size={15} />
                            View evidence
                          </button>
                          <Difference before={previous.result} after={entry.result} />
                        </>
                      ) : (
                        <p>
                          Original assessment · {entry.provider} · {entry.model}
                        </p>
                      )}
                      <details>
                        <summary>
                          Draft at version {entry.number}
                          <ChevronDown size={14} />
                        </summary>
                        <p>{entry.result.note}</p>
                      </details>
                    </article>
                  )
                })
                .reverse()}
            {tab === 'Draft' && <Draft item={item} version={version} />}
          </div>
        </section>
        <Evidence
          item={item}
          selection={selection}
          select={select}
          pending={pending}
          verify={(span) => setEdit({ span })}
        />
      </div>
      {simulate && <Simulate item={item} close={() => setSimulate(false)} />}
      {edit && <Correct item={item} edit={edit} close={() => setEdit(undefined)} saved={saved} />}
    </main>
  )
}
