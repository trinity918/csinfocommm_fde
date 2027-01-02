import { useState } from 'react'
import { ArrowDown, ArrowRight, ArrowUp, ArrowUpDown, FileText, Plus, Search } from 'lucide-react'
import { type CasePreview, type Sample, money, plural, prettyDate } from './api'

import { Decision, Tabs, panelProps } from './shared'
import { approvedTermsNote } from './DecisionPanel'

type Sort = 'name' | 'amount' | 'tenor' | 'date'
// Open items other than missing documents and unreadable pages, as the checklist counts them.
const rowsOpen = (c: CasePreview) =>
  (c.open_items ?? 0) - (c.missing_documents ?? 0) - (c.unreadable_documents ?? 0)
// Queue filters: draft, officer status (with deviation and duplicate), open items.
function matches(c: CasePreview, draft: string, status: string, open: string) {
  if (draft && c.decision !== draft) return false
  if (status === 'deviation' && !c.deviation_history) return false
  if (status === 'duplicate' && !c.duplicates?.length) return false
  if (['pending', 'decided', 'superseded'].includes(status) && (c.decision_status ?? 'pending') !== status)
    return false
  if (open === 'open' && !c.open_items) return false
  if (open === 'none' && !!c.open_items) return false
  return true
}

type QueueProps = { cases: CasePreview[]; samples: Sample[]; start: (sample: Sample | null) => void }
export default function Queue({ cases, samples, start }: QueueProps) {
  const [showSamples, setShowSamples] = useState(!cases.length && !!samples.length)
  const [filter, setFilter] = useState('')
  const [status, setStatus] = useState('')
  const [open, setOpen] = useState('')
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<Sort>('date')
  const [direction, setDirection] = useState(-1)
  const list: (CasePreview | Sample)[] = showSamples ? samples : cases
  const showOpen = !showSamples && cases.some((c) => c.open_items !== undefined)
  const filtered = list.filter(
    (item) =>
      (item.id + ' ' + item.name + ' ' + ('files' in item ? (item.scenario ?? '') : ''))
        .toLowerCase()
        .includes(query.toLowerCase().trim()) &&
      (showSamples || !('decision' in item) || matches(item, filter, status, open)),
  )
  function compare(a: CasePreview | Sample, b: CasePreview | Sample) {
    switch (sort) {
      case 'name':
        return a.name.localeCompare(b.name)
      case 'date':
        return a.terms.application_date.localeCompare(b.terms.application_date)
      case 'amount':
        return a.terms.principal - b.terms.principal
      case 'tenor':
        return a.terms.months - b.terms.months
    }
  }
  function heading(title: string, key: Sort) {
    const Icon = sort !== key ? ArrowUpDown : direction === 1 ? ArrowUp : ArrowDown
    return (
      <th className={key} aria-sort={sort === key ? (direction === 1 ? 'ascending' : 'descending') : 'none'}>
        <button
          onClick={() => {
            setDirection(sort === key ? -direction : 1)
            setSort(key)
          }}
        >
          {title}
          <Icon size={13} />
        </button>
      </th>
    )
  }
  const views = ['Applications', 'Samples'] as const
  function show(view: (typeof views)[number]) {
    setShowSamples(view === 'Samples')
    setQuery('')
    setFilter('')
    setStatus('')
    setOpen('')
  }
  return (
    <main className="queue">
      <div className="title spread">
        <div>
          <h1>Review queue</h1>
          <p>
            {showSamples
              ? 'Choose a synthetic application to review the source documents and check eligibility.'
              : 'Review loan applications, verify evidence and prepare a decision note.'}
          </p>
        </div>
        <button className="primary" onClick={() => start(null)}>
          <Plus size={18} />
          New application
        </button>
      </div>
      <div className="toolbar spread">
        <Tabs
          id="queue"
          label="Queue"
          tabs={views}
          value={showSamples ? 'Samples' : 'Applications'}
          change={show}
          badge={(v) => <span>{v === 'Samples' ? samples.length : cases.length}</span>}
        />
        <div className="filters">
          <div className="search">
            <Search size={16} />
            <input
              type="search"
              aria-label="Search by applicant or ID"
              placeholder="Search by applicant or ID"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          {!showSamples && (
            <select
              aria-label="Filter recommendation"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="">All drafts</option>
              {['Approve', 'Refer', 'Reject'].map((d) => (
                <option key={d} value={d}>
                  Draft {d}
                </option>
              ))}
            </select>
          )}
          {!showSamples && (
            <select aria-label="Filter officer decision" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All officer statuses</option>
              <option value="pending">Pending decision</option>
              <option value="decided">Decided</option>
              <option value="superseded">Superseded</option>
              <option value="deviation">Policy deviation</option>
              <option value="duplicate">Possible duplicate</option>
            </select>
          )}
          {!showSamples && (
            <select aria-label="Filter open items" value={open} onChange={(e) => setOpen(e.target.value)}>
              <option value="">Any open items</option>
              <option value="open">With open items</option>
              <option value="none">None open</option>
            </select>
          )}
        </div>
      </div>
      <div className="ledger" {...panelProps('queue', views, showSamples ? 'Samples' : 'Applications')}>
        <table>
          <thead>
            <tr>
              {heading('Applicant', 'name')}
              {heading('Requested', 'amount')}
              {heading('Tenor', 'tenor')}
              {heading('Applied', 'date')}
              <th>{showSamples ? 'Documents' : 'Draft'}</th>
              {!showSamples && <th>Officer decision</th>}
              {showOpen && <th>To verify</th>}
              <th aria-label="Open application"></th>
            </tr>
          </thead>
          <tbody>
            {filtered
              .sort((a, b) => compare(a, b) * direction)
              .map((item) => {
                const isCase = 'decision' in item
                const target = '#/cases/' + encodeURIComponent(item.id)
                return (
                  <tr
                    key={item.id}
                    onClick={() => {
                      if (isCase) location.hash = target
                      else start(item)
                    }}
                  >
                    <td className="who">
                      <strong>{item.name}</strong>
                      <small title={item.id}>
                        {isCase ? '#' + item.id.slice(0, 8) : item.id}
                        {!isCase && item.scenario && (
                          <span className="scenario"> · {item.scenario}</span>
                        )}
                      </small>
                      {isCase && !!item.duplicates?.length && (
                        <small
                          className="duplicate"
                          title="Same applicant name and loan terms, or an identical uploaded PDF"
                        >
                          Possible duplicate · {item.duplicates.map((d) => '#' + d.slice(0, 8)).join(', ')}
                        </small>
                      )}
                    </td>
                    <td className="amount">{money(item.terms.principal)}</td>
                    <td className="tenor">{item.terms.months} mo</td>
                    <td className="date">{prettyDate(item.terms.application_date)}</td>
                    <td className="outcome">
                      {isCase ? (
                        <Decision value={item.decision} />
                      ) : (
                        <span className="inline muted">
                          <FileText size={15} />
                          {plural(item.files.length, 'PDF')}
                        </span>
                      )}
                    </td>
                    {isCase && (
                      <td className="officer-cell">
                        <div className="officer-status">
                          <span className={'status-' + (item.decision_status ?? 'pending')}>
                            {item.decision_status === 'decided'
                              ? 'Decided'
                              : item.decision_status === 'superseded'
                                ? 'Superseded — decide again'
                                : 'Pending'}
                          </span>
                          {/* A superseded decision belongs to an older revision. It appears in History only. */}
                          {item.final_decision && item.decision_status === 'decided' && (
                            <small>
                              {item.final_decision[0].toUpperCase() + item.final_decision.slice(1)}
                              {approvedTermsNote(item.terms, item) ? ' · ' + approvedTermsNote(item.terms, item) : ''}
                              {item.decided_by ? ' · ' + item.decided_by : ''}
                            </small>
                          )}
                          {item.deviation && item.decision_status === 'decided' ? (
                            <span
                              className="badge deviation-badge"
                              title="Approved although a Reject rule fails at the approved terms"
                            >
                              Deviation
                            </span>
                          ) : (
                            item.deviation_history && (
                              <span
                                className="badge alert-badge"
                                title="An earlier decision on this case was a policy deviation; a later version superseded it"
                              >
                                Deviation (superseded)
                              </span>
                            )
                          )}
                          {item.principal_above_request && item.decision_status === 'decided' && (
                            <span className="badge deviation-badge" title="A larger principal than requested">
                              Above requested amount
                            </span>
                          )}
                        </div>
                      </td>
                    )}
                    {showOpen && (
                      <td className="open-items">
                        {isCase && item.open_items !== undefined && (
                          <span className="open-count">
                            {/* open_items counts issues plus missing documents. */}
                            {rowsOpen(item) > 0 && (
                              <span className="badge provisional">{plural(rowsOpen(item), 'open item')}</span>
                            )}
                            {!!item.unreadable_documents && (
                              <small className="missing-docs">
                                {plural(item.unreadable_documents, 'unreadable page')}
                              </small>
                            )}
                            {!!item.missing_documents && (
                              <small className="missing-docs">
                                {plural(item.missing_documents, 'document')} missing
                              </small>
                            )}
                            {!item.open_items && <span className="muted">None open</span>}
                          </span>
                        )}
                      </td>
                    )}
                    <td className="go" onClick={(e) => e.stopPropagation()}>
                      {isCase ? (
                        <a href={target} aria-label={'Open ' + item.name}>
                          Review <ArrowRight size={16} />
                        </a>
                      ) : (
                        <button aria-label={'Use sample ' + item.id} onClick={() => start(item)}>
                          Use sample <ArrowRight size={16} />
                        </button>
                      )}
                    </td>
                  </tr>
                )
              })}
          </tbody>
        </table>
        {!filtered.length && (
          <div className="empty">
            <h3>{list.length ? 'No matching applications' : 'No applications yet'}</h3>
            {list.length ? (
              <button
                className="link"
                onClick={() => {
                  setFilter('')
                  setQuery('')
                  setStatus('')
                  setOpen('')
                }}
              >
                Clear search and filters
              </button>
            ) : (
              <button className="link" onClick={() => (samples.length ? setShowSamples(true) : start(null))}>
                {samples.length ? 'Explore sample cases' : 'Start an application'}
              </button>
            )}
          </div>
        )}
        {!!filtered.length && (
          <div className="count">
            Showing {filtered.length} of {list.length} {showSamples ? 'sample' : 'application'}
            {list.length === 1 ? '' : 's'}
          </div>
        )}
      </div>
    </main>
  )
}
