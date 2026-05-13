import React, { createContext, useContext, useState, useCallback, useEffect } from 'react'
import { CheckCircle, XCircle, AlertCircle, Info, X } from 'lucide-react'
import { cn } from '../../lib/utils'

type ToastType = 'success' | 'error' | 'warning' | 'info'

/** Optional action button rendered inline in the toast. Used by the analyst
 *  pin flow ("Pinned to {project} · View") — kept generic so any toast caller
 *  can attach a single primary action. */
export interface ToastAction {
  label: string
  onClick: () => void
}

export interface ToastOptions {
  duration?: number
  action?: ToastAction
}

interface Toast {
  id: string
  message: string
  type: ToastType
  duration?: number
  action?: ToastAction
}

interface ToastContextType {
  toasts: Toast[]
  addToast: (message: string, type?: ToastType, options?: ToastOptions) => void
  removeToast: (id: string) => void
  success: (message: string, options?: ToastOptions) => void
  error: (message: string, options?: ToastOptions) => void
  warning: (message: string, options?: ToastOptions) => void
  info: (message: string, options?: ToastOptions) => void
}

const ToastContext = createContext<ToastContextType | undefined>(undefined)

export const useToast = () => {
  const context = useContext(ToastContext)
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider')
  }
  return context
}

// Per-variant Clarion design tokens. We render via inline `style` rather than
// classes so the tokens resolve at paint against the current mode (.mode-dark
// or .mode-light) — Tailwind status colors don't pick up the user's theme
// switch. All values reference CSS custom properties from
// styles/clarion-tokens.css; never hardcode hex (especially never #ffffff —
// see the Logo Polarity memory rule).
type ToastTokens = {
  background: string
  border: string
  ink: string
  iconColor: string
}

const toastTokens: Record<ToastType, ToastTokens> = {
  success: {
    background: 'var(--ok-soft)',
    border: 'var(--ok-line)',
    ink: 'var(--ink)',
    iconColor: 'var(--ok)',
  },
  error: {
    background: 'var(--crit-soft)',
    border: 'var(--crit-line)',
    ink: 'var(--ink)',
    iconColor: 'var(--crit)',
  },
  warning: {
    background: 'var(--warn-soft)',
    border: 'var(--warn-line)',
    ink: 'var(--ink)',
    iconColor: 'var(--warn)',
  },
  info: {
    background: 'var(--accent-soft)',
    border: 'var(--accent-line)',
    ink: 'var(--ink)',
    iconColor: 'var(--accent)',
  },
}

const toastIcons: Record<ToastType, React.ReactNode> = {
  success: <CheckCircle className="w-5 h-5" />,
  error: <XCircle className="w-5 h-5" />,
  warning: <AlertCircle className="w-5 h-5" />,
  info: <Info className="w-5 h-5" />,
}

interface ToastItemProps {
  toast: Toast
  onRemove: (id: string) => void
}

const ToastItem: React.FC<ToastItemProps> = ({ toast, onRemove }) => {
  useEffect(() => {
    const timer = setTimeout(() => {
      onRemove(toast.id)
    }, toast.duration || 4000)

    return () => clearTimeout(timer)
  }, [toast.id, toast.duration, onRemove])

  const tokens = toastTokens[toast.type]

  return (
    <div
      role="status"
      className={cn(
        'flex items-center gap-3 px-4 py-3 rounded-lg border backdrop-blur-sm',
        'animate-in slide-in-from-right-full duration-300'
      )}
      style={{
        background: tokens.background,
        borderColor: tokens.border,
        color: tokens.ink,
        boxShadow: 'var(--shadow-md)',
      }}
    >
      <span style={{ color: tokens.iconColor, display: 'inline-flex' }}>
        {toastIcons[toast.type]}
      </span>
      <span
        className="flex-1 text-sm font-medium"
        style={{ color: tokens.ink }}
      >
        {toast.message}
      </span>
      {toast.action ? (
        <button
          type="button"
          onClick={() => {
            try {
              toast.action?.onClick()
            } finally {
              onRemove(toast.id)
            }
          }}
          className="text-sm font-semibold rounded-md px-2 py-1 transition-colors"
          style={{
            color: tokens.iconColor,
            background: 'transparent',
            border: `1px solid ${tokens.border}`,
          }}
        >
          {toast.action.label}
        </button>
      ) : null}
      <button
        type="button"
        onClick={() => onRemove(toast.id)}
        className="p-1 rounded transition-colors"
        style={{
          color: 'var(--ink-soft)',
          background: 'transparent',
        }}
        aria-label="Dismiss notification"
      >
        <X className="w-4 h-4" />
      </button>
    </div>
  )
}

interface ToastProviderProps {
  children: React.ReactNode
}

export const ToastProvider: React.FC<ToastProviderProps> = ({ children }) => {
  const [toasts, setToasts] = useState<Toast[]>([])

  const removeToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((toast) => toast.id !== id))
  }, [])

  const addToast = useCallback(
    (message: string, type: ToastType = 'info', options?: ToastOptions) => {
      const id = `${Date.now()}-${Math.random().toString(36).substr(2, 9)}`
      setToasts((prev) => [
        ...prev,
        {
          id,
          message,
          type,
          duration: options?.duration ?? 4000,
          action: options?.action,
        },
      ])
    },
    []
  )

  const success = useCallback(
    (message: string, options?: ToastOptions) => {
      addToast(message, 'success', options)
    },
    [addToast]
  )

  const error = useCallback(
    (message: string, options?: ToastOptions) => {
      addToast(message, 'error', options)
    },
    [addToast]
  )

  const warning = useCallback(
    (message: string, options?: ToastOptions) => {
      addToast(message, 'warning', options)
    },
    [addToast]
  )

  const info = useCallback(
    (message: string, options?: ToastOptions) => {
      addToast(message, 'info', options)
    },
    [addToast]
  )

  return (
    <ToastContext.Provider
      value={{ toasts, addToast, removeToast, success, error, warning, info }}
    >
      {children}
      {/* Toast container - fixed position bottom right */}
      <div className="fixed bottom-4 right-4 z-[200] flex flex-col gap-2 max-w-sm">
        {toasts.map((toast) => (
          <ToastItem key={toast.id} toast={toast} onRemove={removeToast} />
        ))}
      </div>
    </ToastContext.Provider>
  )
}
