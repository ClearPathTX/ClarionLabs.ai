import { lazy, Suspense } from 'react'

const Messages = lazy(() => import('../Messages'))

/**
 * SaaS-wrapped Messages — passes saas=true so the component swaps
 * GlobalNav for the standard SaaS header with back-to-dashboard arrow.
 */
export const SaaSMessages = () => (
  <Suspense
    fallback={
      <div className="h-screen bg-(--canvas) flex items-center justify-center">
        <div className="w-10 h-10 border-4 border-(--accent) border-t-transparent rounded-full animate-spin" />
      </div>
    }
  >
    <Messages saas />
  </Suspense>
)
