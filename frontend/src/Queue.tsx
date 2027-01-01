import { useState } from 'react'
import { ArrowDown, ArrowRight, ArrowUp, ArrowUpDown, FileText, Plus, Search } from 'lucide-react'
import { type Case, type Sample, latest, money, prettyDate } from './api'
import { Decision } from './shared'

type Sort = 'name' | 'amount' | 'tenor' | 'date'
type QueueProps = { cases: Case[]; samples: Sample[]; start: (sample: Sample | null) => void }
export default function Queue({ cases, samples, start }: QueueProps) {
  const [showSamples, setShowSamples] = useState(!cases.length && !!samples.length)
  const [filter, setFilter] = useState('')
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<Sort>('date')
  const [direction, setDirection] = useState(-1)
  const list: (Case | Sample)[] = showSamples ? samples : cases
  const filtered = list.filter(
    (item) =>
      (item.id + ' ' + item.name).toLowerCase().includes(query.toLowerCase().trim()) &&
      (showSamples || !filter || ('versions' in item && latest(item).result.decision === filter)),
  )
  function compare(a: Case | Sample, b: Case | Sample) {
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
  function tab(label: string, active: boolean, count: number) {
    return (
      <button
        aria-pressed={active}
        onClick={() => {
          setShowSamples(label === 'Samples')
          setQuery('')
          setFilter('')
        }}
      >
        {label}
        <span>{count}</span>
      </button>
    )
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
        <nav className="tabs">
          {tab('Applications', !showSamples, cases.length)}
          {tab('Samples', showSamples, samples.length)}
        </nav>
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
              <option value="">All recommendations</option>
              {['Approve', 'Refer', 'Reject'].map((d) => (
                <option key={d}>{d}</option>
              ))}
            </select>
          )}
        </div>
      </div>
      <div className="ledger">
        <table>
          <thead>
            <tr>
              {heading('Applicant', 'name')}
              {heading('Requested', 'amount')}
              {heading('Tenor', 'tenor')}
              {heading('Applied', 'date')}
              <th>{showSamples ? 'Documents' : 'Draft'}</th>
              <th aria-label="Open application"></th>
            </tr>
          </thead>
          <tbody>
            {filtered
              .sort((a, b) => compare(a, b) * direction)
              .map((item) => {
                const isCase = 'versions' in item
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
                      <small title={item.id}>{isCase ? '#' + item.id.slice(0, 8) : item.id}</small>
                    </td>
                    <td className="amount">{money(item.terms.principal)}</td>
                    <td className="tenor">{item.terms.months} mo</td>
                    <td className="date">{prettyDate(item.terms.application_date)}</td>
                    <td className="outcome">
                      {isCase ? (
                        <Decision value={latest(item).result.decision} />
                      ) : (
                        <span className="inline muted">
                          <FileText size={15} />
                          {item.files.length} PDFs
                        </span>
                      )}
                    </td>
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
