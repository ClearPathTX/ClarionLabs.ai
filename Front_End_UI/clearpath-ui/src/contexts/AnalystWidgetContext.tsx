import { createContext, useContext, useState, useCallback, useMemo, type ReactNode } from 'react'
import { useLocation } from 'react-router-dom'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export interface WidgetMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: Date
  error?: boolean
  toolCalls?: Array<{ tool: string; status: string }>
}

interface AnalystWidgetContextValue {
  /** Current module key derived from route (or null if not on a tracked page) */
  module: string | null
  /** Page-specific context hints set by individual pages */
  hints: string[]
  setHints: (hints: string[]) => void
  /** Module-specific suggested starter queries */
  suggestedQueries: string[]
  /** Widget open/close state */
  isOpen: boolean
  setIsOpen: (open: boolean) => void
  /** Conversation state persisted across open/close */
  messages: WidgetMessage[]
  setMessages: React.Dispatch<React.SetStateAction<WidgetMessage[]>>
  conversationId: number | null
  setConversationId: (id: number | null) => void
  /** Reset conversation to start fresh */
  resetConversation: () => void
}

// ---------------------------------------------------------------------------
// Route → Module mapping
// ---------------------------------------------------------------------------

const ROUTE_TO_MODULE: Record<string, string> = {
  '/crm': 'crm',
  '/crm/dashboard': 'crm_dashboard',
  '/crm/call-notes-analytics': 'call_notes_analytics',
  '/meta-dashboard': 'meta_dashboard',
  '/google-ads-dashboard': 'google_dashboard',
  '/synth-report': 'synth_report',
  '/ctm-dashboard': 'ctm_dashboard',
  '/auto-dialer': 'auto_dialer',
  '/sms-inbox': 'sms_inbox',
  '/ben': 'ben',
  '/outcomes': 'outcomes',
  // SaaS variants
  '/saas/crm': 'crm',
  '/saas/crm/dashboard': 'crm_dashboard',
  '/saas/analytics': 'google_dashboard',
  '/saas/meta': 'meta_dashboard',
  '/saas/synth-report': 'synth_report',
  '/saas/ctm-dashboard': 'ctm_dashboard',
  '/saas/outcomes': 'outcomes',
}

function resolveModule(pathname: string): string | null {
  // Try exact match first
  if (ROUTE_TO_MODULE[pathname]) return ROUTE_TO_MODULE[pathname]
  // Try prefix match for nested routes (e.g., /ctm-dashboard/agent/John)
  for (const [route, mod] of Object.entries(ROUTE_TO_MODULE)) {
    if (pathname.startsWith(route + '/')) return mod
  }
  return null
}

// ---------------------------------------------------------------------------
// Module → Suggested queries
// ---------------------------------------------------------------------------

const MODULE_SUGGESTED_QUERIES: Record<string, string[]> = {
  crm: [
    'How are my prospects converting this month?',
    "What's our pipeline health?",
    'Show me prospect source breakdown',
  ],
  crm_dashboard: [
    'What are the top call outcomes this week?',
    'How is geographic prospect distribution trending?',
  ],
  meta_dashboard: [
    'How are my Meta campaigns performing?',
    "What's my cost per prospect on Facebook?",
    'Which creatives are driving the most prospects?',
  ],
  google_dashboard: [
    'Which campaigns have the best CPA?',
    'What keywords are wasting money?',
    'Show me week-over-week spend trends',
  ],
  synth_report: [
    'Give me an executive summary of performance',
    'Compare Google vs Meta funnel conversion',
    "What's our cost per admission this month?",
  ],
  ctm_dashboard: [
    'How are call volumes trending?',
    'Which tracking sources drive the most calls?',
    "What's our first-time caller rate?",
  ],
  auto_dialer: [
    'How are call outcomes trending?',
    'Which reps have the best contact rates?',
    "What's our speed-to-call this week?",
  ],
  sms_inbox: [
    'How are Meta leads responding to outreach?',
    "What's our Meta lead quality this month?",
  ],
  ben: [
    "What's our insurance coverage rate?",
    'Which campaigns attract the most insured leads?',
    'Show me VOB pass rates by source',
  ],
  call_notes_analytics: [
    'What are the top admission barriers?',
    'What substances are most mentioned in calls?',
    'Show me call outcome patterns',
  ],
  outcomes: [
    "What's our overall admission rate?",
    'How does the funnel convert by source?',
    'Which stage has the biggest drop-off?',
  ],
}

// ---------------------------------------------------------------------------
// Context + Provider
// ---------------------------------------------------------------------------

const AnalystWidgetContext = createContext<AnalystWidgetContextValue | null>(null)

export function AnalystWidgetProvider({ children }: { children: ReactNode }) {
  const location = useLocation()

  const module = useMemo(() => resolveModule(location.pathname), [location.pathname])
  const suggestedQueries = useMemo(
    () => (module ? MODULE_SUGGESTED_QUERIES[module] ?? [] : []),
    [module],
  )

  const [hints, setHints] = useState<string[]>([])
  const [isOpen, setIsOpen] = useState(false)
  const [messages, setMessages] = useState<WidgetMessage[]>([])
  const [conversationId, setConversationId] = useState<number | null>(null)

  const resetConversation = useCallback(() => {
    setMessages([])
    setConversationId(null)
  }, [])

  const value = useMemo<AnalystWidgetContextValue>(
    () => ({
      module,
      hints,
      setHints,
      suggestedQueries,
      isOpen,
      setIsOpen,
      messages,
      setMessages,
      conversationId,
      setConversationId,
      resetConversation,
    }),
    [module, hints, suggestedQueries, isOpen, messages, conversationId, resetConversation],
  )

  return (
    <AnalystWidgetContext.Provider value={value}>
      {children}
    </AnalystWidgetContext.Provider>
  )
}

export function useAnalystWidget(): AnalystWidgetContextValue {
  const ctx = useContext(AnalystWidgetContext)
  if (!ctx) {
    throw new Error('useAnalystWidget must be used within an AnalystWidgetProvider')
  }
  return ctx
}
