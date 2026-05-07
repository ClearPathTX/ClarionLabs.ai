import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import {
  ProductTour,
  TOUR_CONFIGS,
  markTourCompleted as markTourCompletedLocal,
} from '../components/saas/ProductTour'
import { saasApi } from '../services/saasApi'
import { useNavigate } from 'react-router-dom'

/* ============================================================
 * TourContext — global SaaS product tour controller
 * ------------------------------------------------------------
 * Mounted once above <Routes> so the ProductTour overlay
 * survives cross-route navigation between steps. Any SaaS
 * page (or the profile dropdown) can call useTour().start()
 * to launch a multi-step, multi-page guided tour.
 * ============================================================ */

interface TourContextValue {
  isActive: boolean
  currentTourId: string | null
  start: (tourId: string) => void
  stop: () => void
}

const TourContext = createContext<TourContextValue | null>(null)

export const useTour = (): TourContextValue => {
  const ctx = useContext(TourContext)
  if (!ctx) {
    // Safe no-op fallback — pages outside the provider (e.g. legacy non-SaaS
    // routes) shouldn't crash if they happen to import the hook.
    return {
      isActive: false,
      currentTourId: null,
      start: () => {},
      stop: () => {},
    }
  }
  return ctx
}

export const TourProvider = ({ children }: { children: React.ReactNode }) => {
  const navigate = useNavigate()
  const [currentTourId, setCurrentTourId] = useState<string | null>(null)

  const start = useCallback((tourId: string) => {
    if (!TOUR_CONFIGS[tourId]) {
      console.warn(`[TourContext] Unknown tourId: ${tourId}`)
      return
    }
    setCurrentTourId(tourId)
  }, [])

  const stop = useCallback(() => setCurrentTourId(null), [])

  const handleTourCompleted = useCallback((tourId: string) => {
    markTourCompletedLocal(tourId)
    saasApi.markTourCompleted(tourId).catch(() => {})
  }, [])

  const value = useMemo<TourContextValue>(
    () => ({
      isActive: currentTourId !== null,
      currentTourId,
      start,
      stop,
    }),
    [currentTourId, start, stop]
  )

  const tourConfig = currentTourId ? TOUR_CONFIGS[currentTourId] : null
  const steps = tourConfig?.getSteps(navigate) ?? []

  return (
    <TourContext.Provider value={value}>
      {children}
      {currentTourId && steps.length > 0 && (
        <ProductTour
          key={currentTourId}
          steps={steps}
          tourId={currentTourId}
          onComplete={stop}
          onDismiss={stop}
          onTourCompleted={handleTourCompleted}
        />
      )}
    </TourContext.Provider>
  )
}

export default TourProvider
