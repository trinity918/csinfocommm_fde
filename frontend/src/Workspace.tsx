import { useMemo, useState, type ReactNode } from 'react'
import {
  ArrowLeft,
  Check,
  ChevronDown,
  CircleHelp,
  FileSearch,
  PencilLine,
  ScanLine,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import {
  type Case,
  type Correction,
  type LoanTerms,
  type Span,
  type Rule,
  fieldName,
  latest,
  money,
  plural,
  prettyDate,
  prettyTime,
  readable,
  signed,
  valueOf,
  displayLabel,
  HELP,
} from './api'
import { Decision, Tabs, panelProps } from './shared'
import Evidence, { type EvidenceSelection, type FocusSources } from './Evidence'
import { Correct, Difference, Simulate, type Edit } from './Actions'
import { Checklist, DiscrepancyCard } from './Checks'
import Draft from './Draft'
import CounterOfferCard, { type Preset, settled } from './CounterOffer'
import Why, { tally as countRules } from './Why'
import { DecisionRecord, approvedTermsNote, title } from './DecisionPanel'
import {
  type Discrepancy,
  discrepanciesFor,
  flaggedSources,
  integrityRule,
  isProvisional,
  openItems,
  pendingScans,
  rowFlags,
} from './review'
import './workspace.css'

const targets = (c: Correction) => c.row_ids ?? (c.row_id ? [c.row_id] : [])

// One line per revision describing what the reviewer changed.
function changeSummary(item: Case, revision: number, c: Correction, before: Record<string, string>) {
  const ids = targets(c)
  if (c.label === 'verified')
    return ids.length > 1 ? plural(ids.length, 'scanned amount') + ' verified' : 'Scanned amount verified'
  if (c.label === 'corrected') {
    const entry = item.documents
      .flatMap((d) => d.corrections ?? [])
      .find((x) => x.revision === revision && x.source === ids[0])
    return entry
      ? 'Scanned ' + entry.field + ' corrected: ' + money(entry.original) + ' → ' + money(entry.value)
      : 'Scanned amount corrected'
  }
  const change = displayLabel(before[ids[0]] ?? 'uncertain') + ' → ' + displayLabel(c.label)
  return ids.length > 1 ? plural(ids.length, 'transaction') + ': ' + change : change
}

// The rule each figure is checked against, for the Overview near-limit chip.
const RULE_OF: Record<string, string> = {
  income: 'POL-001',
  foir: 'POL-002',
  bounces: 'POL-003',
  average_balance: 'POL-004',
  mismatch_pct: 'POL-005',
}

export const NearLimit = () => (
  <span
    className="badge muted-badge near-limit"
    title="Passes, but within 5% of the limit (or exactly at it, for counts and tenure). Display only; it does not change the decision."
  >
    Near limit
  </span>
)

const statusLabel = { pass: 'Pass', fail: 'Fail', unknown: "Can't assess yet" } as const

function RuleLine({
  rule,
  focus,
  discrepancies,
  children,
}: {
  rule: Rule
  focus: FocusSources
  discrepancies: Discrepancy[]
  children?: ReactNode
}) {
  const Icon = rule.status === 'pass' ? Check : rule.status === 'fail' ? X : CircleHelp
  return (
    <details className="finding" open={rule.status !== 'pass'}>
      <summary>
        <span className={'status ' + rule.status}>
          <Icon size={15} />
          {statusLabel[rule.status]}
        </span>
        <div>
          <small title={rule.id + ' · ' + rule.title + ' ' + rule.threshold + ' · ' + rule.effect + ' rule'}>
            {rule.id}
          </small>
          <strong>{rule.title}</strong>
          {rule.status === 'pass' && (
            <small className="rule-observed">
              {readable(rule.observed)} ({rule.threshold})
            </small>
          )}
        </div>
        {rule.borderline && <NearLimit />}
        <ChevronDown size={16} />
      </summary>
      <div className="detail">
        <div className="pair">
          <div>
            <small>Observed</small>
            <p>{readable(rule.observed)}</p>
          </div>
          <div>
            <small>Required</small>
            <p>{rule.threshold}</p>
          </div>
        </div>
        <p>{readable(rule.reason)}</p>
        {discrepancies.map((d) => (
          <DiscrepancyCard key={d.source} d={d} view={() => focus(rule.id + ' · ' + rule.title, [d.source])} />
        ))}
        {children}
        <p className="tiny">If failed · {rule.effect}</p>
        {!!rule.sources.length && (
          <button className="link" onClick={() => focus(rule.id + ' · ' + rule.title, rule.sources)}>
            <FileSearch size={15} />
            View evidence ({rule.sources.length})
          </button>
        )}
      </div>
    </details>
  )
}

const tabs = ['Overview', 'Policy', 'Transactions', 'History', 'Decision'] as const
type Tab = (typeof tabs)[number]

export default function Workspace({ item, update }: { item: Case; update: (item: Case) => void }) {
  const [tab, changeTab] = useState<Tab>('Overview')
  const [simulate, setSimulate] = useState<Preset | boolean>(false)
  // Terms handed to the decision form; the key remounts it with them.
  // Terms can only be handed to an undecided revision.
  const decidedNow = item.decision_status === 'decided'
  const [decisionTerms, setDecisionTerms] = useState<{ terms: LoanTerms; key: number }>()
  const [edit, setEdit] = useState<Edit>()
  const [label, setLabel] = useState('')
  const spans = useMemo(
    () => new Map(item.documents.flatMap((doc) => doc.spans).map((span) => [span.id, span])),
    [item],
  )
  const version = latest(item)
  const pending = useMemo(() => pendingScans(item, spans), [item, spans])
  const flagged = useMemo(() => flaggedSources(version, pending), [version, pending])
  const items = useMemo(() => openItems(item, version, pending), [item, version, pending])
  const flags = useMemo(() => rowFlags(items), [items])
  const integrity = integrityRule(version.result.rules)
  const discrepancies = useMemo(() => discrepanciesFor(item, version, items), [item, version, items])
  const { terms } = item
  const { result } = version
  const tally = countRules(result.rules)
  const exceptions = result.rules.filter((r) => r.status !== 'pass')
  const provisional = Object.values(result.facts).some((f) => isProvisional(f, flagged))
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
  function correct(id: string) {
    const span = spans.get(id)
    const row = rows.find((r) => r.id === id)
    if (!span || !row) return
    select({ title: 'Transaction', spans: [span], index: 0 })
    setEdit({ span, row })
  }
  const labels = Array.from(new Set(rows.map((row) => version.labels[row.id] ?? 'uncertain')))
  function setTab(next: Tab, entry = version) {
    if (next === 'History' && entry.correction) {
      const sources = targets(entry.correction)
        .map((id) => spans.get(id))
        .filter((s): s is Span => !!s)
      select(sources.length ? { title: 'Version ' + entry.number, spans: sources, index: 0 } : null)
    } else if (next !== tab) select(null)
    changeTab(next)
  }
  function takeTerms(terms: LoanTerms) {
    setSimulate(false)
    setDecisionTerms({ terms, key: Date.now() })
    setTab('Decision')
  }
  const takeOffer = (p: Preset) =>
    takeTerms({ principal: p.principal, months: p.months, annual_rate: item.terms.annual_rate })
  // After a correction the officer stays where they were; a short notice
  // links to the change in History.
  const [notice, setNotice] = useState<{ number: number; before: string; after: string }>()
  function saved(next: Case) {
    setEdit(undefined)
    const after = latest(next)
    setNotice({ number: after.number, before: version.result.decision, after: after.result.decision })
    update(next)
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
              Requested <strong>{money(terms.principal)}</strong> · {terms.annual_rate}% p.a. · {terms.months} months ·
              Applied {prettyDate(terms.application_date)}
            </p>
          </div>
          <div className="inline actions">
            <button className="secondary" onClick={() => setSimulate(true)}>
              <SlidersHorizontal size={16} />
              Simulate
            </button>
            <button className="primary" onClick={() => setTab('Decision')}>
              Decide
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
                Policy {result.policy_version} · Version {version.number} ·{' '}
                {item.decision_status === 'decided' && item.final_decision ? (
                  <span className="officer-line decided">
                    Officer decision: {title(item.final_decision)}
                    {approvedTermsNote(item.terms, item) && ' at ' + approvedTermsNote(item.terms, item)} by{' '}
                    {item.decided_by}
                  </span>
                ) : item.decision_status === 'superseded' ? (
                  <span className="officer-line superseded">Earlier decision superseded · decide again</span>
                ) : (
                  'Awaiting officer decision'
                )}
              </p>
            </div>
            <button
              className="check-count"
              onClick={() => setTab('Policy')}
              aria-label={`Policy checks: ${tally.pass} passed, ${tally.fail} failed, ${tally.resolve} to resolve`}
            >
              <span className="pass">
                <strong>{tally.pass}</strong> passed
              </span>
              <span className={tally.fail ? 'fail' : ''}>
                <strong>{tally.fail}</strong> failed
              </span>
              <span className={tally.resolve ? 'unknown' : ''}>
                <strong>{tally.resolve}</strong> to resolve
              </span>
            </button>
          </div>
          {notice && notice.number === version.number && (
            <p className="saved-notice" role="status">
              <Check size={15} />
              <span>
                Saved as version {notice.number}.{' '}
                {notice.before === notice.after
                  ? 'Draft unchanged (' + notice.after + ').'
                  : 'Draft ' + notice.before + ' → ' + notice.after + '.'}
              </span>
              <button className="link" onClick={() => setTab('History')}>
                View changes
              </button>
              <button className="icon" aria-label="Dismiss" onClick={() => setNotice(undefined)}>
                <X size={14} />
              </button>
            </p>
          )}
          <Tabs id="assessment" label="Assessment sections" tabs={tabs} value={tab} change={(t) => setTab(t)} />
          <div className="review-content" key={tab} {...panelProps('assessment', tabs, tab)}>
            {tab === 'Overview' && (
              <>
                {!!pending.size && (
                  <button className="scan" onClick={() => focus('Check scanned amount', [...pending])}>
                    <ScanLine size={16} />
                    Review scanned amounts ({pending.size})
                  </button>
                )}
                <Checklist items={items} focus={focus} correct={correct} draft={result.decision} />
                <Why
                  result={result}
                  load={setSimulate}
                  rule={(rule) => {
                    setTab('Policy')
                    if (rule.sources.length) focus(rule.title + ' · ' + rule.id, rule.sources)
                  }}
                />
                <div className="section-heading">
                  <h3>Financial assessment</h3>
                  <small>
                    {provisional
                      ? 'Figures marked provisional rely on evidence with an open item. Resolve it before relying on them.'
                      : 'Expand a figure to inspect its calculation and sources.'}
                  </small>
                </div>
                {Object.entries(result.facts).map(([key, fact]) => {
                  const tentative = isProvisional(fact, flagged)
                  return (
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
                        <span title={HELP[key]} className={HELP[key] ? 'term' : undefined}>
                          {fieldName(key)}
                        </span>
                        {tentative && (
                          <span className="badge provisional" title={HELP.provisional}>
                            Provisional
                          </span>
                        )}
                        {result.rules.some((r) => r.id === RULE_OF[key] && r.borderline) && <NearLimit />}
                        <strong className={fact.value === null ? 'unknown-value' : ''}>{valueOf(fact)}</strong>
                        <ChevronDown size={15} />
                      </summary>
                      <div className="detail">
                        <p>{fact.formula}</p>
                        {fact.working && <p className="working">{readable(fact.working)}</p>}
                        {tentative && (
                          <p className="tiny warn">
                            At least one source behind this figure has an open item in the checklist above.
                          </p>
                        )}
                        {!!fact.sources.length && (
                          <button className="link" onClick={() => focus(fieldName(key), fact.sources)}>
                            <FileSearch size={15} />
                            View evidence ({fact.sources.length})
                          </button>
                        )}
                      </div>
                    </details>
                  )
                })}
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
                  <RuleLine
                    key={rule.id}
                    rule={rule}
                    focus={focus}
                    discrepancies={rule === integrity ? discrepancies : []}
                  >
                    {rule.id === 'POL-002' && result.counter_offer?.needed && (
                      <CounterOfferCard
                        offer={result.counter_offer}
                        passes={false}
                        load={setSimulate}
                        use={decidedNow ? undefined : takeOffer}
                        focus={focus}
                      />
                    )}
                  </RuleLine>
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
                      <option key={l} value={l}>
                        {displayLabel(l)}
                      </option>
                    ))}
                  </select>
                </div>
                {!rows.length && <p>No statement transactions were extracted.</p>}
                {rows
                  .filter((row) => !label || (version.labels[row.id] ?? 'uncertain') === label)
                  .map((row) => {
                    const span = spans.get(row.id)
                    const kind = version.labels[row.id] ?? 'uncertain'
                    const flag = flags.get(row.id)
                    return (
                      <div className={'transaction' + (flag ? ' flagged' : '')} key={row.id}>
                        <button disabled={!span} onClick={() => focus('Transaction · ' + displayLabel(kind), [row.id])}>
                          <span>
                            <strong>{row.description}</strong>
                            <small>
                              {prettyDate(row.date)} · {displayLabel(kind)}
                            </small>
                            {flag && (
                              <span className="chips">
                                {flag.discrepancy && (
                                  <span className="badge provisional">
                                    Balance printed {money(flag.discrepancy.printed)}, recomputed{' '}
                                    {money(flag.discrepancy.expected)}
                                  </span>
                                )}
                                {flag.review && <span className="badge provisional">Label needs review</span>}
                                {flag.scan && <span className="badge provisional">Scan not verified</span>}
                              </span>
                            )}
                          </span>
                          <span className="amounts">
                            <strong>{signed(row.amount)}</strong>
                            <small className={flag?.discrepancy ? 'balance-mismatch' : undefined}>
                              Balance {signed(row.balance)}
                            </small>
                          </span>
                        </button>
                        <button
                          className="icon"
                          title="Correct classification"
                          aria-label={'Correct ' + row.description + ' ' + row.date}
                          disabled={!span}
                          onClick={() => correct(row.id)}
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
                      <small>
                        <time dateTime={entry.created_at}>{prettyTime(entry.created_at)}</time>
                      </small>
                      {c && previous ? (
                        <>
                          <p>
                            <strong>{changeSummary(item, entry.number, c, previous.labels)}</strong> · {c.reason}
                          </p>
                          <button
                            className="link"
                            onClick={() => focus('Version ' + entry.number, targets(c))}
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
                      {item.decisions
                        ?.filter((d) => d.revision === entry.number)
                        .map((d) => (
                          <DecisionRecord key={d.id} record={d} superseded={!d.current} requested={item.terms} />
                        ))}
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
            {tab === 'Decision' && (
              <Draft item={item} version={version} spans={spans} saved={update} preset={decisionTerms}>
                <Checklist items={items} focus={focus} correct={correct} compact draft={result.decision} />
                <CounterOfferCard
                  offer={result.counter_offer}
                  passes={settled(result)}
                  load={setSimulate}
                  use={decidedNow ? undefined : takeOffer}
                  focus={focus}
                />
              </Draft>
            )}
          </div>
        </section>
        <Evidence
          item={item}
          selection={selection}
          select={select}
          pending={pending}
          saved={saved}
        />
      </div>
      {simulate && (
        <Simulate
          item={item}
          preset={typeof simulate === 'object' ? simulate : undefined}
          close={() => setSimulate(false)}
          use={decidedNow ? undefined : takeTerms}
        />
      )}
      {edit && <Correct item={item} edit={edit} close={() => setEdit(undefined)} saved={saved} />}
    </main>
  )
}
