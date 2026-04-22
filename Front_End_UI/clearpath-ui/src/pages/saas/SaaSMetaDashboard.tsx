/**
 * SaaS Meta Ads Dashboard
 *
 * Wraps the shared MetaDashboard UI with the SaaS-specific connection /
 * account-selection flow. Once the tenant is connected and an account is
 * picked, the dashboard renders the same V2 component the internal
 * /meta-dashboard route uses.
 */
import { useEffect, useState } from 'react'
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

// Minimal sticky header for fallback states
const FallbackHeader = () => {
  const navigate = useNavigate()
  return (
    <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm sticky top-0 z-10">
      <div className="max-w-4xl mx-auto px-6 py-4 flex items-center justify-between">
        <button
          onClick={() => navigate('/saas/dashboard')}
          className="p-2 rounded-lg hover:bg-navy-700 transition-colors"
        >
          <ArrowLeft className="w-5 h-5 text-gray-400" />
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

  // Loading state
  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900">
        <FallbackHeader />
        <div className="flex items-center justify-center" style={{ minHeight: 'calc(100vh - 73px)' }}>
          <div className="text-center">
            <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
            <p className="text-gray-400">Checking connection...</p>
          </div>
        </div>
      </div>
    )
  }

  // Error state
  if (error) {
    return (
      <div className="min-h-screen bg-navy-900">
        <FallbackHeader />
        <div className="flex items-center justify-center p-6" style={{ minHeight: 'calc(100vh - 73px)' }}>
          <Card className="max-w-md w-full p-8 text-center">
            <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-red-500/20 mb-4">
              <AlertCircle className="w-8 h-8 text-red-400" />
            </div>
            <h2 className="text-xl font-bold text-white mb-2">Error</h2>
            <p className="text-gray-400 mb-6">{error}</p>
            <Button
              variant="secondary"
              onClick={() => navigate('/saas/settings?tab=connections')}
            >
              Go to Connections
            </Button>
          </Card>
        </div>
      </div>
    )
  }

  // Not connected state
  if (!connected) {
    return (
      <div className="min-h-screen bg-navy-900">
        <FallbackHeader />
        <div className="flex items-center justify-center p-6" style={{ minHeight: 'calc(100vh - 73px)' }}>
          <Card className="max-w-md w-full p-8 text-center">
            <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-indigo-500/20 mb-4">
              <Facebook className="w-8 h-8 text-indigo-400" />
            </div>
            <h2 className="text-xl font-bold text-white mb-2">Connect Meta Ads</h2>
            <p className="text-gray-400 mb-6">
              Connect your Meta (Facebook/Instagram) Ads account to view your campaign performance.
            </p>
            <Button
              variant="glow"
              onClick={() => navigate('/saas/settings?tab=connections')}
              className="flex items-center gap-2 mx-auto"
            >
              <Link2 className="w-4 h-4" />
              Go to Connections
            </Button>
          </Card>
        </div>
      </div>
    )
  }

  // Account not selected state
  if (!accountSelected) {
    return (
      <div className="min-h-screen bg-navy-900">
        <FallbackHeader />
        <div className="flex items-center justify-center p-6" style={{ minHeight: 'calc(100vh - 73px)' }}>
          <Card className="max-w-md w-full p-8 text-center">
            <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-yellow-500/20 mb-4">
              <AlertCircle className="w-8 h-8 text-yellow-400" />
            </div>
            <h2 className="text-xl font-bold text-white mb-2">Select an Ad Account</h2>
            <p className="text-gray-400 mb-6">
              Your Meta account is connected, but you haven't selected which ad account to view.
            </p>
            <Button
              variant="glow"
              onClick={() => navigate('/saas/meta-accounts')}
              className="flex items-center gap-2 mx-auto"
            >
              Select Account
            </Button>
          </Card>
        </div>
      </div>
    )
  }

  // Connected and account selected — render the shared dashboard. It uses
  // the internal DB-backed /meta/* endpoints rather than live Meta queries;
  // data lags by up to 24h (Meta Ads Pipeline sync cadence) but the UX is
  // uniform across internal and SaaS tenants.
  return <MetaDashboard />
}
