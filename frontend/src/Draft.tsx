import type { ReactNode } from 'react'
import { Printer } from 'lucide-react'
import { type Case, type Span, type Version, fieldName, money, prettyDate, prettyTime, readable, valueOf } from './api'

const line = (span: Span) => span.id.split(':').at(-1)?.replace(/^l/, '') ?? '?'

// Compact but complete source references, grouped by file and page:
// "statement.pdf p1 lines 2, 3, 4; p2 lines 7".
export function sourceRefs(item: Case, spans: Map<string, Span>, ids: string[]) {
  const names = new Map(item.documents.map((d) => [d.doc_id, d.filename]))
  const groups = new Map<string, Map<number, string[]>>()
  for (const id of ids) {
    const span = spans.get(id)
    if (!span) continue
    const file = names.get(span.doc_id) ?? span.doc_id
    const pages = groups.get(file) ?? new Map<number, string[]>()
    pages.set(span.page, [...(pages.get(span.page) ?? []), line(span)])
    groups.set(file, pages)
  }
  return [...groups]
    .map(
      ([file, pages]) =>
        file +
        ' ' +
        [...pages]
          .sort(([a], [b]) => a - b)
          .map(([page, all]) => {
            const lines = [...new Set(all)].sort((a, b) => Number(a) - Number(b))
            return 'p' + page + (lines.length === 1 ? ' line ' : ' lines ') + lines.join(', ')
          })
          .join('; '),
    )
    .join(' · ')
}

export default function Draft({
  item,
  version,
  spans,
  children,
}: {
  item: Case
  version: Version
  spans: Map<string, Span>
  children?: ReactNode
}) {
  const { result } = version
  const generated = prettyTime(new Date().toISOString())
  const refs = (ids: string[]) => sourceRefs(item, spans, ids)
  const terms =
    money(item.terms.principal) +
    ' · ' +
    item.terms.months +
    ' months · ' +
    item.terms.annual_rate +
    '% p.a. · Applied ' +
    prettyDate(item.terms.application_date)
  const facts = Object.entries(result.facts)
  const data = [
    'CreditLens · DRAFT decision note · not a credit decision until signed by an officer',
    item.name + ' · Case ' + item.id + ' · Version ' + version.number + ' (' + prettyTime(version.created_at) + ')',
    terms,
    'Policy ' + result.policy_version + ' · Labels by ' + version.provider + ' ' + version.model + ' · Generated ' + generated,
    '',
    result.note,
    '',
    'FIGURES',
    ...facts.map(([k, f]) => fieldName(k) + ': ' + valueOf(f) + ' · ' + f.formula + (f.sources.length ? ' · Sources: ' + refs(f.sources) : '')),
    '',
    'POLICY CHECKS',
    ...result.rules.map(
      (r) =>
        [r.id, r.title, r.status, readable(r.observed), 'Required ' + r.threshold].join(' · ') +
        (r.sources.length ? ' · Sources: ' + refs(r.sources) : ''),
    ),
    '',
    'OPEN ITEMS',
    ...(result.issues.length ? result.issues.map((i) => '- ' + readable(i)) : ['None']),
    '',
    'OFFICER SIGN-OFF',
    'Officer name: ______________________',
    'Decision: [ ] Approve  [ ] Refer  [ ] Reject',
    'Rationale: _________________________',
    'Signature and date: ________________',
  ].join('\n')
  return (
    <section className="draft">
      <div className="print-only print-head">
        <strong>CreditLens · Draft decision note</strong>
        <span>Not a credit decision until an officer signs below</span>
      </div>
      <h2>Draft decision note</h2>
      <small>
        {item.name} · #{item.id.slice(0, 8)} · Version {version.number} · Policy {result.policy_version}
      </small>
      <dl className="print-only print-meta">
        <div>
          <dt>Case</dt>
          <dd>{item.id}</dd>
        </div>
        <div>
          <dt>Terms</dt>
          <dd>{terms}</dd>
        </div>
        <div>
          <dt>Assessment</dt>
          <dd>
            Version {version.number} · {prettyTime(version.created_at)} · Policy {result.policy_version}
          </dd>
        </div>
        <div>
          <dt>Labels by</dt>
          <dd>
            {version.provider} · {version.model}
          </dd>
        </div>
        <div>
          <dt>Printed</dt>
          <dd>{generated}</dd>
        </div>
      </dl>
      <div className="screen-only">{children}</div>
      <p>{result.note}</p>
      {result.issues.length > 0 && (
        <ul>
          {result.issues.map((issue, i) => (
            <li key={i}>{readable(issue)}</li>
          ))}
        </ul>
      )}
      <section className="print-only">
        <h3>Figures and sources</h3>
        <table className="print-table">
          <thead>
            <tr>
              <th>Figure</th>
              <th>Value</th>
              <th>How and where from</th>
            </tr>
          </thead>
          <tbody>
            {facts.map(([key, fact]) => (
              <tr key={key}>
                <td>{fieldName(key)}</td>
                <td>{valueOf(fact)}</td>
                <td>
                  {fact.formula}
                  {!!fact.sources.length && <small> Sources: {refs(fact.sources)}</small>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="print-only">
        <h3>Policy checks</h3>
        <table className="print-table">
          <thead>
            <tr>
              <th>Rule</th>
              <th>Result</th>
              <th>Observed · required · sources</th>
            </tr>
          </thead>
          <tbody>
            {result.rules.map((rule) => (
              <tr key={rule.id}>
                <td>
                  {rule.id} {rule.title}
                </td>
                <td className={'print-status ' + rule.status}>{rule.status}</td>
                <td>
                  {readable(rule.observed)} · required {rule.threshold}
                  {!!rule.sources.length && <small> Sources: {refs(rule.sources)}</small>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="print-only signoff">
        <h3>Officer sign-off</h3>
        <div className="sign-grid">
          <span>Officer name</span>
          <span className="blank" />
          <span>Decision</span>
          <span>☐ Approve&nbsp;&nbsp; ☐ Refer&nbsp;&nbsp; ☐ Reject</span>
          <span>Rationale</span>
          <span className="blank tall" />
          <span>Signature and date</span>
          <span className="blank" />
        </div>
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
