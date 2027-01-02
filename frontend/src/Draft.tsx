import { Fragment, type ReactNode } from 'react'
import { Printer } from 'lucide-react'
import DecisionPanel, { revisedApproval, tenureNote, title } from './DecisionPanel'
import { describeTerms } from './Sanction'
import './decision.css'
import { missingSummaries } from './review'
import { type Case, type LoanTerms, type Officer, type Span, type Terms, type Version, fieldName, money, prettyDate, prettyTime, readable, valueOf } from './api'

const line = (span: Span) => span.id.split(':').at(-1)?.replace(/^l/, '') ?? '?'

// Compact but complete source references, grouped by file and page:
// "statement.pdf p1 lines 2, 3, 4; p2 lines 7".
function sourceRefs(item: Case, spans: Map<string, Span>, ids: string[]) {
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

export const LEGACY_TERMS = 'not recorded (decision predates approved terms)'
// The stored re-assessment at the approved terms, as plain lines.
function approvedLines(d: Officer, requested: Terms) {
  const lines = [
    'Approved terms: ' +
      describeTerms({ principal: d.approved_principal!, months: d.approved_months!, annual_rate: d.approved_rate! }) +
      ' (requested ' +
      describeTerms(requested) +
      ')',
    'EMI ' +
      (d.approved_emi != null ? money(d.approved_emi) : 'unknown') +
      ' · FOIR ' +
      (d.approved_foir_display ?? (d.approved_foir != null ? d.approved_foir.toFixed(2) + '%' : 'unknown')),
    'Policy draft at these terms: ' + (d.approved_decision ? title(d.approved_decision) : 'not recorded'),
  ]
  const rules = d.approved_rules
  if (rules) {
    const failing = rules.filter((r) => r.status !== 'pass')
    lines.push(
      ...(failing.length
        ? failing.map(
            (r) =>
              r.id + ' ' + r.title + ': ' + (r.status === 'fail' ? 'fails' : "can't assess yet") + ' · ' +
              readable(r.observed) + ' (limit ' + r.threshold + ') · ' + r.effect + ' rule',
          )
        : ['All ' + rules.length + ' checks pass at the approved terms.']),
    )
  } else if (d.deviation_rules?.length) {
    lines.push('Failing Reject rules at these terms: ' + d.deviation_rules.join(', '))
  }
  return lines
}

const OFFICER_LINE = /^A credit officer must review the evidence and make the final decision\.$/

// The recorded decision as plain lines, shared by the text export and print.
export function signoffRows(d: Officer, requested?: Terms): [string, string][] {
  const rows: [string, string][] = [['Officer', d.officer]]
  let decision = title(d.final_decision)
  if (d.override)
    decision +=
      ' (overrides the policy draft ' +
      title(d.approved_decision ?? d.draft_decision) +
      (d.approved_decision ? ' at the approved terms)' : ')')
  else if (revisedApproval(d)) decision += ' (at revised terms; requested terms drafted ' + title(d.draft_decision) + ')'
  rows.push(['Decision', decision])
  if (d.approved_principal != null && d.approved_months != null && d.approved_rate != null)
    rows.push([
      'Approved terms',
      describeTerms({ principal: d.approved_principal, months: d.approved_months, annual_rate: d.approved_rate }) +
        (d.approved_emi != null ? ' · EMI ' + money(d.approved_emi) : '') +
        (d.approved_foir != null
          ? ' · FOIR ' + (d.approved_foir_display ?? d.approved_foir.toFixed(2) + '%')
          : '') +
        (d.approved_decision ? ' · policy draft at these terms ' + title(d.approved_decision) : ''),
    ])
  else if (d.final_decision === 'approve') rows.push(['Approved terms', LEGACY_TERMS])
  if (requested && d.principal_above_request && d.approved_principal != null)
    rows.push([
      'Above requested amount',
      money(d.approved_principal) + ' approved against ' + money(requested.principal) + ' requested (confirmed by the officer)',
    ])
  if (requested && tenureNote(d, requested)) rows.push(['Tenure', tenureNote(d, requested)])
  if (d.final_decision === 'approve' && d.deviation != null) {
    const rules = d.deviation_rules ?? []
    rows.push([
      'Policy deviation',
      d.deviation
        ? 'yes, ' +
          rules.join(', ') +
          (rules.length === 1 ? ' fails' : ' fail') +
          ' at the approved terms (acknowledged; not independently approved)'
        : 'none',
    ])
  }
  rows.push(['Rationale', d.rationale])
  if (d.integrity_override_reason) rows.push(['Reason for approving with open items', d.integrity_override_reason])
  rows.push(['Recorded', prettyTime(d.recorded_at) + ' · version ' + d.revision])
  return rows
}

export default function Draft({
  item,
  version,
  spans,
  children,
  saved,
  preset,
}: {
  item: Case
  version: Version
  spans: Map<string, Span>
  children?: ReactNode
  saved: (c: Case) => void
  preset?: { terms: LoanTerms; key: number }
}) {
  const { result } = version
  const decided = item.decisions?.find((d) => d.revision === version.number)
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
  // A decision at other terms than requested: everything computed from the
  // request is labelled as such, and the approved-terms result is shown too.
  const revised =
    !!decided &&
    decided.approved_principal != null &&
    (decided.approved_principal !== item.terms.principal ||
      decided.approved_months !== item.terms.months ||
      (decided.approved_rate ?? item.terms.annual_rate) !== item.terms.annual_rate)
  const atRequested = revised ? ' at the requested terms' : ''
  // Once decided, the engine's "an officer must decide" line no longer applies.
  const note = readable(result.note)
    .split('\n')
    .filter((l) => !(decided && OFFICER_LINE.test(l)))
    .map((l) =>
      revised
        ? l
            .replace(/^Draft recommendation — /, 'Draft recommendation at the requested terms — ')
            .replace(/^All (\d+) checks passed/, 'At the requested terms, all $1 checks passed')
        : l,
    )
    .join('\n')
  const approvedRows = revised ? approvedLines(decided!, item.terms) : []
  const missing = missingSummaries(result)
  const data = [
    decided
      ? 'CreditLens · Decision note · officer decision recorded'
      : 'CreditLens · DRAFT decision note · not a credit decision until an officer decides',
    item.name + ' · Case ' + item.id + ' · Version ' + version.number + ' (' + prettyTime(version.created_at) + ')',
    terms,
    'Policy ' + result.policy_version + ' · Labels by ' + version.provider + ' ' + version.model + ' · Generated ' + generated,
    '',
    (decided ? 'SYSTEM DRAFT (FOR REFERENCE)' : 'SYSTEM DRAFT') + atRequested.toUpperCase(),
    note,
    '',
    ...(revised ? ['AT THE APPROVED TERMS', ...approvedRows, ''] : []),
    'FIGURES' + atRequested.toUpperCase(),
    ...facts.map(([k, f]) => fieldName(k) + ': ' + valueOf(f) + ' · ' + readable(f.formula) + (f.sources.length ? ' · Sources: ' + refs(f.sources) : '')),
    '',
    'POLICY CHECKS' + atRequested.toUpperCase(),
    ...result.rules.map(
      (r) =>
        [r.id, r.title, r.status, readable(r.observed), 'Required ' + r.threshold].join(' · ') +
        (r.sources.length ? ' · Sources: ' + refs(r.sources) : ''),
    ),
    '',
    'OPEN ITEMS',
    ...missing.map((m) => '- ' + m.text + ' ' + m.action),
    ...result.issues.map((i) => '- ' + readable(i)),
    ...(missing.length || result.issues.length ? [] : ['None']),
    '',
    'OFFICER SIGN-OFF',
    ...(decided
      ? [...signoffRows(decided, item.terms).map(([k, v]) => k + ': ' + v), 'Signature: on the printed note']
      : [
          'Officer name: ______________________',
          'Decision: [ ] Approve  [ ] Refer  [ ] Reject',
          'Rationale: _________________________',
          'Signature and date: ________________',
        ]),
  ].join('\n')
  return (
    <section className={'draft' + (decided ? ' decided' : '')}>
      <div className="print-only print-head">
        <strong>CreditLens · {decided ? 'Decision note' : 'Draft decision note'}</strong>
        <span>
          {decided
            ? 'Officer decision: ' +
              title(decided.final_decision) +
              ' · ' +
              decided.officer +
              ' · ' +
              prettyTime(decided.recorded_at) +
              ' · version ' +
              decided.revision +
              (decided.deviation ? ' · POLICY DEVIATION' : '')
            : 'Not a credit decision until an officer decides'}
        </span>
      </div>
      <h2>{decided ? 'Decision note' : 'Draft decision note'}</h2>
      <p className="system-label">
        {decided ? 'System draft (for reference)' : 'System draft'} · generated by CreditLens from the documents and
        policy
      </p>
      <small>
        {item.name} · #{item.id.slice(0, 8)} · Version {version.number} · Policy {result.policy_version}
      </small>
      <dl className="print-only print-meta">
        <div>
          <dt>Case</dt>
          <dd>{item.id}</dd>
        </div>
        <div>
          <dt>Requested</dt>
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
      {revised && <h3 className="note-heading">System draft at the requested terms</h3>}
      <p className="system-note">{note}</p>
      {revised && (
        <section className="approved-block" aria-labelledby="approved-title">
          <h3 id="approved-title">At the approved terms</h3>
          <ul>
            {approvedRows.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      )}
      {result.issues.length + missing.length > 0 && (
        <ul>
          {missing.map((m) => (
            <li key={m.kind}>
              <strong>{m.text}</strong> {m.action}
            </li>
          ))}
          {result.issues.map((issue, i) => (
            <li key={i}>{readable(issue)}</li>
          ))}
        </ul>
      )}
      <DecisionPanel key={preset?.key} item={item} saved={saved} preset={preset?.terms} />
      <section className="print-only">
        <h3>Figures and sources{atRequested}</h3>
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
                  {readable(fact.formula)}
                  {fact.working && <small>{readable(fact.working)}</small>}
                  {!!fact.sources.length && <small> Sources: {refs(fact.sources)}</small>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="print-only">
        <h3>Policy checks{atRequested}</h3>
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
        <p className="print-legend">
          Sources name the file, page and line. Line numbers count printed text lines from the top of each page.
        </p>
      </section>
      <section className="print-only signoff">
        <h3>Officer sign-off</h3>
        {decided ? (
          <div className="sign-grid">
            {signoffRows(decided, item.terms).map(([k, v]) => (
              <Fragment key={k}>
                <span>{k}</span>
                <span className={k === 'Policy deviation' && decided.deviation ? 'deviation-print' : undefined}>
                  {v}
                </span>
              </Fragment>
            ))}
            <span>Signature</span>
            <span className="blank" />
          </div>
        ) : (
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
        )}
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
