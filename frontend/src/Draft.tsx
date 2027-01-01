import type { ReactNode } from 'react'
import { Printer } from 'lucide-react'
import { type Case, type Span, type Version, money, prettyDate, readable } from './api'

export default function Draft({
  item,
  version,
  children,
}: {
  item: Case
  version: Version
  spans: Map<string, Span>
  children?: ReactNode
}) {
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
      <div className="screen-only">{children}</div>
      <p>{result.note}</p>
      {result.issues.length > 0 && (
        <ul>
          {result.issues.map((issue, i) => (
            <li key={i}>{readable(issue)}</li>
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
