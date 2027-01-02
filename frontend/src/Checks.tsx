import { FileSearch, PencilLine, ScanLine, CircleCheck, ShieldAlert } from 'lucide-react'
import { money, plural, prettyDate, readable } from './api'
import type { Discrepancy, OpenItem } from './review'

const sign = (n: number) => (n > 0 ? '+' : n < 0 ? '−' : '') + money(Math.abs(n))

export function DiscrepancyCard({ d, view }: { d: Discrepancy; view?: () => void }) {
  const label = d.kind === 'running' ? 'Running balance' : d.kind === 'opening' ? 'Opening balance' : 'Closing balance'
  return (
    <div className="discrepancy">
      <small>
        {label} · {prettyDate(d.date)}
      </small>
      <dl>
        <div>
          <dt>Printed</dt>
          <dd>{money(d.printed)}</dd>
        </div>
        <div>
          <dt>Recomputed</dt>
          <dd>{money(d.expected)}</dd>
        </div>
        <div>
          <dt>Difference</dt>
          <dd className="delta">{sign(d.delta)}</dd>
        </div>
      </dl>
      {view && (
        <button className="link" onClick={view}>
          <FileSearch size={15} />
          View statement line
        </button>
      )}
    </div>
  )
}

// "1 open item · 3 unreadable pages · 3 documents missing", matching the queue.
export function checklistCount(items: OpenItem[]) {
  const missing = items.reduce((n, i) => n + (i.kind === 'missing' ? (i.count ?? 1) : 0), 0)
  const unreadable = items.reduce((n, i) => n + (i.tag === 'Unreadable' ? (i.count ?? 1) : 0), 0)
  const rows = items.filter((i) => i.kind !== 'missing' && i.tag !== 'Unreadable').length
  return [
    rows ? plural(rows, 'open item') : '',
    unreadable ? plural(unreadable, 'unreadable page') : '',
    missing ? plural(missing, 'document') + ' missing' : '',
  ]
    .filter(Boolean)
    .join(' · ')
}

type Props = {
  items: OpenItem[]
  focus: (title: string, ids: string[]) => void
  correct: (id: string) => void
  compact?: boolean
  // The system draft. Green is reserved for Approve with nothing open.
  draft: 'Approve' | 'Refer' | 'Reject'
}
export function Checklist({ items, focus, correct, compact = false, draft }: Props) {
  if (!items.length)
    return draft === 'Approve' ? (
      <section className="checklist done" aria-label="Before you decide">
        <CircleCheck size={16} />
        <span>No open items. The officer still makes the final decision.</span>
      </section>
    ) : (
      <section className="checklist neutral" aria-label="Before you decide">
        <span>
          No documents or checks to resolve. The draft is <strong>{draft}</strong> because of the policy result
          below.
        </span>
      </section>
    )
  return (
    <section className="checklist" aria-labelledby="checklist-title">
      <div className="spread">
        <h3 id="checklist-title">Before you decide</h3>
        <small>{checklistCount(items)}</small>
      </div>
      <ol>
        {items.map((item) => (
          <li
            key={item.key}
            className={item.kind === 'missing' ? 'missing' : item.inconsistency ? 'inconsistency' : undefined}
          >
            <span className="kind">
              {item.inconsistency && <ShieldAlert size={13} aria-hidden="true" />}
              {item.tag}
            </span>
            <div>
              <p title={item.title}>
                {item.kind === 'missing' ? <strong>{item.text}</strong> : readable(item.text)}
              </p>
              {item.detail && <p className="tiny">{item.detail}</p>}
              {!compact && item.discrepancy && (
                <DiscrepancyCard d={item.discrepancy} />
              )}
              {!!item.sources.length && (
                <div className="inline item-actions">
                  {item.kind === 'scan' ? (
                    <button className="link" onClick={() => focus('Check scanned amount', item.sources)}>
                      <ScanLine size={15} />
                      Compare with scan
                    </button>
                  ) : (
                    <button className="link" onClick={() => focus(readable(item.text), item.sources)}>
                      <FileSearch size={15} />
                      View evidence
                    </button>
                  )}
                  {item.kind === 'classification' && (
                    <button className="link" onClick={() => correct(item.sources[0])}>
                      <PencilLine size={15} />
                      Correct label
                    </button>
                  )}
                </div>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  )
}
