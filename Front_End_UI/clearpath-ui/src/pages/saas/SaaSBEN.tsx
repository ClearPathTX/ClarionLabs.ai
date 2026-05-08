import { lazy, Suspense } from 'react'

const BEN = lazy(() => import('../BEN').then(m => ({ default: m.BEN })))

/**
 * SaaS-wrapped B.E.N. — passes saas=true so the component swaps its
 * ClarionMark home button for a back-to-dashboard arrow + SaaSProfileButton.
 */
export const SaaSBEN = () => (
  <Suspense
    fallback={
      <div className="min-h-screen bg-(--canvas) flex items-center justify-center">
        <div className="w-10 h-10 border-4 border-(--accent) border-t-transparent rounded-full animate-spin" />
      </div>
    }
  >
    <BEN saas />
  </Suspense>
)
