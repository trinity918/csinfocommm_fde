import { useEffect, useRef, type ReactNode } from 'react'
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
