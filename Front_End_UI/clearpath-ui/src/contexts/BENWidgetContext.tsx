import { createContext, useContext, useState, useCallback, useMemo, type ReactNode } from 'react'
import type { SmartVerifyResponse, EligibilityCheck } from '../types/ben'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type BENView = 'form' | 'results' | 'history'

export interface BENFormData {
  first_name: string
  last_name: string
  date_of_birth: string  // YYYY-MM-DD
  member_id: string
  gender: string
  state: string
  payer_stedi_id: string
  payer_name: string
}

interface BENWidgetContextValue {
  isOpen: boolean
  setIsOpen: (open: boolean) => void
  view: BENView
  setView: (view: BENView) => void
  /** Current form data (persists across open/close) */
  formData: BENFormData
  setFormData: React.Dispatch<React.SetStateAction<BENFormData>>
  /** Latest smart-verify result */
  currentResult: SmartVerifyResponse | null
  setCurrentResult: (result: SmartVerifyResponse | null) => void
  /** Selected check from history */
  selectedCheck: EligibilityCheck | null
  setSelectedCheck: (check: EligibilityCheck | null) => void
  /** Reset form to start a new check */
  resetForm: () => void
}

// ---------------------------------------------------------------------------
// Initial form state
// ---------------------------------------------------------------------------

const INITIAL_FORM: BENFormData = {
  first_name: '',
  last_name: '',
  date_of_birth: '',
  member_id: '',
  gender: '',
  state: '',
  payer_stedi_id: '',
  payer_name: '',
}

// ---------------------------------------------------------------------------
// Context + Provider
// ---------------------------------------------------------------------------

const BENWidgetContext = createContext<BENWidgetContextValue | null>(null)

export function BENWidgetProvider({ children }: { children: ReactNode }) {
  const [isOpen, setIsOpen] = useState(false)
  const [view, setView] = useState<BENView>('form')
  const [formData, setFormData] = useState<BENFormData>(INITIAL_FORM)
  const [currentResult, setCurrentResult] = useState<SmartVerifyResponse | null>(null)
  const [selectedCheck, setSelectedCheck] = useState<EligibilityCheck | null>(null)

  const resetForm = useCallback(() => {
    setFormData(INITIAL_FORM)
    setCurrentResult(null)
    setSelectedCheck(null)
    setView('form')
  }, [])

  const value = useMemo<BENWidgetContextValue>(
    () => ({
      isOpen,
      setIsOpen,
      view,
      setView,
      formData,
      setFormData,
      currentResult,
      setCurrentResult,
      selectedCheck,
      setSelectedCheck,
      resetForm,
    }),
    [isOpen, view, formData, currentResult, selectedCheck, resetForm],
  )

  return (
    <BENWidgetContext.Provider value={value}>
      {children}
    </BENWidgetContext.Provider>
  )
}

export function useBENWidget(): BENWidgetContextValue {
  const ctx = useContext(BENWidgetContext)
  if (!ctx) {
    throw new Error('useBENWidget must be used within a BENWidgetProvider')
  }
  return ctx
}
