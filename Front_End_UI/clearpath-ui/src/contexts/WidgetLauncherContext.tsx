/**
 * WidgetLauncherContext — single source of truth for which utility widget
 * (B-Notes, Messenger, Help) is currently expanded.
 *
 * The previous design had three independent floating FABs all stacked in the
 * bottom-right corner. This context lets a single launcher FAB drive all
 * three — only one widget panel is open at a time, and each widget hides
 * its own collapsed bubble when this context is in play.
 *
 * Widget keys are stable strings (not enums) to keep persistence + analytics
 * simple. `null` means the wheel is closed.
 */
import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

export type LaunchedWidget = 'notes' | 'messenger' | 'help' | null

interface WidgetLauncherContextValue {
  /** Which widget panel is currently expanded, or null. */
  open: LaunchedWidget
  /** Open a specific widget (closes any other that's open). */
  openWidget: (key: Exclude<LaunchedWidget, null>) => void
  /** Close any open widget. */
  closeWidget: () => void
  /** Toggle a widget — opens if closed, closes if already open. */
  toggleWidget: (key: Exclude<LaunchedWidget, null>) => void
  /** True when the wheel itself is fanned out (showing the 3 icons). */
  isWheelOpen: boolean
  setWheelOpen: (next: boolean) => void
}

const WidgetLauncherContext = createContext<WidgetLauncherContextValue | null>(null)

export function WidgetLauncherProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState<LaunchedWidget>(null)
  const [isWheelOpen, setWheelOpen] = useState(false)

  const openWidget = useCallback((key: Exclude<LaunchedWidget, null>) => {
    setOpen(key)
    setWheelOpen(false)
  }, [])

  const closeWidget = useCallback(() => {
    setOpen(null)
  }, [])

  const toggleWidget = useCallback((key: Exclude<LaunchedWidget, null>) => {
    setOpen((prev) => (prev === key ? null : key))
    setWheelOpen(false)
  }, [])

  const value = useMemo<WidgetLauncherContextValue>(
    () => ({ open, openWidget, closeWidget, toggleWidget, isWheelOpen, setWheelOpen }),
    [open, openWidget, closeWidget, toggleWidget, isWheelOpen],
  )

  return (
    <WidgetLauncherContext.Provider value={value}>
      {children}
    </WidgetLauncherContext.Provider>
  )
}

export function useWidgetLauncher(): WidgetLauncherContextValue {
  const ctx = useContext(WidgetLauncherContext)
  if (!ctx) {
    throw new Error('useWidgetLauncher must be used within a WidgetLauncherProvider')
  }
  return ctx
}
