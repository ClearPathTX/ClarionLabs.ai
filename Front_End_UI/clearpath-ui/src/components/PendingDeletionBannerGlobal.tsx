import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { PendingDeletionBanner } from './PendingDeletionBanner'
import { authApi } from '../services/authApi'
import { saasApi } from '../services/saasApi'

type AuthMode = 'internal' | 'saas'

interface DeletionState {
  authMode: AuthMode
  scheduledFor: string | null
}

export const PendingDeletionBannerGlobal = () => {
  const location = useLocation()
  const [state, setState] = useState<DeletionState | null>(null)

  // Re-check on every route change so the banner appears immediately after a
  // user requests deletion from the settings page (and disappears after cancel).
  useEffect(() => {
    let cancelled = false
    const isSaaS = localStorage.getItem('is_saas_user') === 'true'

    const load = async () => {
      try {
        if (isSaaS) {
          if (!localStorage.getItem('saas_token')) return
          const profile = await saasApi.getProfile()
          if (cancelled) return
          if (profile.deletion_status === 'pending' && profile.deletion_scheduled_for) {
            setState({ authMode: 'saas', scheduledFor: profile.deletion_scheduled_for })
          } else {
            setState(null)
          }
        } else {
          if (!authApi.isAuthenticated()) return
          const user = await authApi.getCurrentUser()
          if (cancelled) return
          if (user.deletion_status === 'pending' && user.deletion_scheduled_for) {
            setState({ authMode: 'internal', scheduledFor: user.deletion_scheduled_for })
          } else {
            setState(null)
          }
        }
      } catch {
        // Silent — banner only shows when we have confirmed pending state.
      }
    }

    void load()
    return () => {
      cancelled = true
    }
  }, [location.pathname])

  if (!state) return null

  return (
    <PendingDeletionBanner
      authMode={state.authMode}
      scheduledFor={state.scheduledFor}
      onCancelled={() => setState(null)}
    />
  )
}
