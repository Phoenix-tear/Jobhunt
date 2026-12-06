import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react'

type ToastKind = 'error' | 'info' | 'success' | 'warning'
export interface ToastAction {
  label: string
  onClick: () => void
}

interface ToastItem {
  id: number
  kind: ToastKind
  message: string
  action?: ToastAction
}

interface ToastApi {
  notify: (message: string, kind?: ToastKind, action?: ToastAction) => void
}

const ToastContext = createContext<ToastApi>({ notify: () => undefined })

export function useToast(): ToastApi {
  return useContext(ToastContext)
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => setItems((current) => current.filter((item) => item.id !== id)), [])
  const notify = useCallback(
    (message: string, kind: ToastKind = 'info', action?: ToastAction) => {
      const id = nextId.current++
      setItems((current) => [...current.slice(-3), { id, kind, message, action }])
      window.setTimeout(() => dismiss(id), 7000)
    },
    [dismiss],
  )
  const api = useMemo(() => ({ notify }), [notify])

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-4 z-50 flex flex-col items-center gap-2 px-4" aria-live="polite">
        {items.map((item) => {
          const styles = {
            error: 'border-danger/40 bg-danger-soft text-on-danger-soft',
            warning: 'border-warning/40 bg-warning-soft text-on-warning-soft',
            success: 'border-success/40 bg-success-soft text-on-success-soft',
            info: 'border-border bg-surface text-text',
          }

          return (
            <div
              key={item.id}
              role={item.kind === 'error' ? 'alert' : 'status'}
              className={`pointer-events-auto flex max-w-xl items-start gap-3 rounded-lg border px-4 py-3 text-sm shadow-lg ${styles[item.kind]}`}
            >
              <span className="break-words font-medium">{item.message}</span>
              {item.action ? (
                <button
                  type="button"
                  className="ml-auto shrink-0 rounded border border-current px-2 py-0.5 text-xs font-semibold hover:opacity-80 transition-opacity focus-visible:ring-2 focus-visible:ring-focus-ring cursor-pointer"
                  onClick={() => {
                    item.action?.onClick()
                    dismiss(item.id)
                  }}
                >
                  {item.action.label}
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => dismiss(item.id)}
                className="shrink-0 text-xs font-medium underline opacity-80 hover:opacity-100 cursor-pointer focus-visible:ring-2 focus-visible:ring-focus-ring"
                aria-label="Dismiss message"
              >
                Dismiss
              </button>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}
