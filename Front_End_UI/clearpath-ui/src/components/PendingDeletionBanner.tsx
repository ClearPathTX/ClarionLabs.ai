import { useState } from 'react'
import { AlertTriangle, X, Loader2 } from 'lucide-react'
import { apiFetch } from '../services/apiFetch'
import { API_URL } from '../config'

type AuthMode = 'internal' | 'saas'

interface PendingDeletionBannerProps {
  authMode: AuthMode
  scheduledFor: string | null | undefined
  onCancelled?: () => void
}

const tokenKeyFor = (mode: AuthMode) => (mode === 'saas' ? 'saas_token' : 'auth_token')

const daysUntil = (iso: string): number => {
  const target = new Date(iso).getTime()
  const ms = target - Date.now()
  return Math.max(0, Math.ceil(ms / (1000 * 60 * 60 * 24)))
}

export const PendingDeletionBanner = ({ authMode, scheduledFor, onCancelled }: PendingDeletionBannerProps) => {
  const [isCancelling, setIsCancelling] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [dismissed, setDismissed] = useState(false)

  if (!scheduledFor || dismissed) return null

  const days = daysUntil(scheduledFor)

  const handleCancel = async () => {
    setIsCancelling(true)
    setError(null)
    try {
      const token = localStorage.getItem(tokenKeyFor(authMode))
      if (!token) throw new Error('Not authenticated')
      const res = await apiFetch(`${API_URL}/auth/cancel-deletion`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!res.ok) {
        const body = await res.json().catch(() => ({ detail: 'Failed to cancel deletion' }))
        throw new Error(typeof body.detail === 'string' ? body.detail : 'Failed to cancel deletion')
      }
      setDismissed(true)
      onCancelled?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to cancel deletion')
    } finally {
      setIsCancelling(false)
    }
  }

  return (
    <div className="bg-red-500/10 border-b border-red-500/30 text-sm">
      <div className="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <AlertTriangle className="w-5 h-5 text-red-400 flex-shrink-0" />
          <p className="text-red-200 truncate">
            <span className="font-semibold">Account deletion scheduled.</span>{' '}
            {days === 0
              ? 'Your account is scheduled to be deleted today.'
              : `Your account will be deleted in ${days} day${days === 1 ? '' : 's'}.`}{' '}
            {error && <span className="text-red-300">— {error}</span>}
          </p>
        </div>
        <div className="flex items-center gap-2 flex-shrink-0">
          <button
            onClick={handleCancel}
            disabled={isCancelling}
            className="px-3 py-1.5 rounded-lg bg-red-500/20 hover:bg-red-500/30 text-red-100 text-sm font-medium inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            {isCancelling ? (
              <>
                <Loader2 className="w-3.5 h-3.5 animate-spin" /> Cancelling…
              </>
            ) : (
              'Cancel deletion'
            )}
          </button>
          <button
            onClick={() => setDismissed(true)}
            className="p-1.5 rounded-lg hover:bg-red-500/20 text-red-300"
            aria-label="Dismiss"
            title="Dismiss for this session"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  )
}
