/**
 * SaaS Meta Ads Dashboard
 *
 * Wraps the shared MetaDashboard UI with the SaaS-specific connection /
 * account-selection flow. Once the tenant is connected and an account is
 * picked, the dashboard renders the same V2 component the internal
 * /meta-dashboard route uses.
 */
import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { MetaDashboard } from '../MetaDashboard'
import { saasApi } from '../../services/saasApi'
import { Card } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import {
  Loader2,
  AlertCircle,
  Facebook,
  Link2,
  ArrowLeft,
} from 'lucide-react'

// Minimal sticky header for fallback states. Uses Clarion tokens so it
// theme-flips with the rest of the app (light surface in light mode, dark
// in dark) — previously hardcoded to bg-navy-700 which always rendered
// dark even when the user picked light.
const FallbackHeader = () => {
  const navigate = useNavigate()
  return (
    <div
      className="sticky top-0 z-10 backdrop-blur-sm"
      style={{
        background: 'var(--surface)',
        borderBottom: '1px solid var(--hairline)',
      }}
    >
      <div className="max-w-4xl mx-auto px-6 py-4 flex items-center justify-between">
        <button
          onClick={() => navigate('/saas/dashboard')}
          className="p-2 rounded-lg transition-colors"
          style={{ color: 'var(--ink-soft)' }}
          onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--surface-2)')}
          onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
        >
          <ArrowLeft className="w-5 h-5" />
        </button>
        <SaaSProfileButton />
      </div>
    </div>
  )
}

export const SaaSMetaDashboard = () => {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(true)
  const [connected, setConnected] = useState(false)
  const [accountSelected, setAccountSelected] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    checkConnection()
  }, [])

  const checkConnection = async () => {
    try {
      const status = await saasApi.getMetaConnectionStatus()
      setConnected(status.connected)
      setAccountSelected(status.account_selected)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to check connection'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  // Shared shell wrapper for all fallback states. Uses Clarion canvas so
  // the background paints the user's chosen theme instead of hardcoded navy.
  const fallbackShell = (children: ReactNode) => (
    <div className="min-h-screen" style={{ background: 'var(--canvas)', color: 'var(--ink)' }}>
      <FallbackHeader />
      <div
        className="flex items-center justify-center p-6"
        style={{ minHeight: 'calc(100vh - 73px)' }}
      >
        {children}
      </div>
    </div>
  )

  // Loading state
  if (loading) {
    return fallbackShell(
      <div className="text-center">
        <Loader2
          className="w-12 h-12 animate-spin mx-auto mb-4"
          style={{ color: 'var(--accent)' }}
        />
        <p style={{ color: 'var(--ink-soft)' }}>Checking connection...</p>
      </div>,
    )
  }

  // Error state
  if (error) {
    return fallbackShell(
      <Card className="max-w-md w-full p-8 text-center">
        <div
          className="inline-flex items-center justify-center p-3 rounded-2xl mb-4"
          style={{ background: 'var(--crit-soft)' }}
        >
          <AlertCircle className="w-8 h-8" style={{ color: 'var(--crit)' }} />
        </div>
        <h2 className="text-xl font-bold mb-2" style={{ color: 'var(--ink)' }}>
          Error
        </h2>
        <p className="mb-6" style={{ color: 'var(--ink-soft)' }}>
          {error}
        </p>
        <Button
          variant="secondary"
          onClick={() => navigate('/saas/settings?tab=connections')}
        >
          Go to Connections
        </Button>
      </Card>,
    )
  }

  // Not connected state
  if (!connected) {
    return fallbackShell(
      <Card className="max-w-md w-full p-8 text-center">
        <div
          className="inline-flex items-center justify-center p-3 rounded-2xl mb-4"
          style={{ background: 'var(--accent-soft)' }}
        >
          <Facebook className="w-8 h-8" style={{ color: 'var(--accent)' }} />
        </div>
        <h2 className="text-xl font-bold mb-2" style={{ color: 'var(--ink)' }}>
          Connect Meta Ads
        </h2>
        <p className="mb-6" style={{ color: 'var(--ink-soft)' }}>
          Connect your Meta (Facebook/Instagram) Ads account to view your campaign performance.
        </p>
        <Button
          variant="clarion"
          onClick={() => navigate('/saas/settings?tab=connections')}
          className="flex items-center gap-2 mx-auto"
        >
          <Link2 className="w-4 h-4" />
          Go to Connections
        </Button>
      </Card>,
    )
  }

  // Account not selected state
  if (!accountSelected) {
    return fallbackShell(
      <Card className="max-w-md w-full p-8 text-center">
        <div
          className="inline-flex items-center justify-center p-3 rounded-2xl mb-4"
          style={{ background: 'var(--warn-soft)' }}
        >
          <AlertCircle className="w-8 h-8" style={{ color: 'var(--warn)' }} />
        </div>
        <h2 className="text-xl font-bold mb-2" style={{ color: 'var(--ink)' }}>
          Select an Ad Account
        </h2>
        <p className="mb-6" style={{ color: 'var(--ink-soft)' }}>
          Your Meta account is connected, but you haven't selected which ad account to view.
        </p>
        <Button
          variant="clarion"
          onClick={() => navigate('/saas/meta-accounts')}
          className="flex items-center gap-2 mx-auto"
        >
          Select Account
        </Button>
      </Card>,
    )
  }

  // Connected and account selected — render the shared dashboard. It uses
  // the internal DB-backed /meta/* endpoints rather than live Meta queries;
  // data lags by up to 24h (Meta Ads Pipeline sync cadence) but the UX is
  // uniform across internal and SaaS tenants.
  return <MetaDashboard />
}
