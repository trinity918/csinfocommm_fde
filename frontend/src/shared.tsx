import { useEffect, useRef, type KeyboardEvent, type ReactNode } from 'react'
import { AlertCircle, Check, CircleHelp, LoaderCircle, X } from 'lucide-react'
import type { Assessment } from './api'

export function Alert({ children }: { children: ReactNode }) {
  return (
    <div role="alert" className="alert">
      <AlertCircle size={17} />
      <div>{children}</div>
    </div>
  )
}
export function Loading({ children }: { children: ReactNode }) {
  return (
    <div role="status" className="loading">
      <LoaderCircle size={18} className="spin" />
      {children}
    </div>
  )
}
export function Decision({ value }: { value: Assessment['decision'] }) {
  const Icon = value === 'Approve' ? Check : value === 'Refer' ? CircleHelp : X
  return (
    <span className={'decision ' + value}>
      <Icon size={14} />
      {value}
    </span>
  )
}
// WAI-ARIA tabs with automatic activation: arrow keys, Home and End move and select.
export function Tabs<T extends string>({
  id,
  label,
  tabs,
  value,
  change,
  badge,
}: {
  id: string
  label: string
  tabs: readonly T[]
  value: T
  change: (tab: T) => void
  badge?: (tab: T) => ReactNode
}) {
  function key(event: KeyboardEvent<HTMLDivElement>) {
    const index = tabs.indexOf(value)
    const next =
      event.key === 'ArrowRight'
        ? (index + 1) % tabs.length
        : event.key === 'ArrowLeft'
          ? (index - 1 + tabs.length) % tabs.length
          : event.key === 'Home'
            ? 0
            : event.key === 'End'
              ? tabs.length - 1
              : -1
    if (next < 0) return
    event.preventDefault()
    change(tabs[next])
    document.getElementById(id + '-tab-' + next)?.focus()
  }
  return (
    <div className="tabs" role="tablist" aria-label={label} onKeyDown={key}>
      {tabs.map((t, i) => (
        <button
          key={t}
          type="button"
          role="tab"
          id={id + '-tab-' + i}
          aria-selected={t === value}
          aria-controls={id + '-panel'}
          tabIndex={t === value ? 0 : -1}
          onClick={() => change(t)}
        >
          {t}
          {badge?.(t)}
        </button>
      ))}
    </div>
  )
}
export const panelProps = (id: string, tabs: readonly string[], value: string) => ({
  role: 'tabpanel',
  id: id + '-panel',
  'aria-labelledby': id + '-tab-' + tabs.indexOf(value),
  tabIndex: 0,
})
export function Modal({
  children,
  title,
  close,
  busy = false,
}: {
  children: ReactNode
  title: string
  close: () => void
  busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby="modal-title"
      onCancel={(event) => {
        event.preventDefault()
        if (!busy) close()
      }}
    >
      <header className="spread">
        <h2 id="modal-title">{title}</h2>
        <button type="button" className="icon" aria-label="Close" onClick={close} disabled={busy}>
          <X />
        </button>
      </header>
      {children}
    </dialog>
  )
}
