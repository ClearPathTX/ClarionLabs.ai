/**
 * SaaS Google Ads Dashboard wrapper.
 *
 * Renders the new GoogleAdsDashboard behind a connection check. The dashboard
 * itself reuses the same tenant-scoped /google-ads-dashboard endpoints — SaaS
 * auth is handled by the existing JWT bearer token, so no DI is needed.
 */
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { GoogleAdsDashboard } from '../GoogleAdsDashboard'
import { saasApi } from '../../services/saasApi'
import { Card } from '../../components/ui/Card'
import { Button } from '../../components/ui/Button'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'
import { Loader2, AlertCircle, Link2, ArrowLeft } from 'lucide-react'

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

export const SaaSGoogleAdsDashboard = () => {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(true)
  const [connected, setConnected] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    saasApi
      .getConnectionStatus()
      .then(s => setConnected(s.google_ads?.connected ?? false))
      .catch(err => setError(err instanceof Error ? err.message : String(err)))
      .finally(() => setLoading(false))
  }, [])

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
            <Button variant="secondary" onClick={() => navigate('/saas/settings?tab=connections')}>
              Go to Connections
            </Button>
          </Card>
        </div>
      </div>
    )
  }

  if (!connected) {
    return (
      <div className="min-h-screen bg-navy-900">
        <FallbackHeader />
        <div className="flex items-center justify-center p-6" style={{ minHeight: 'calc(100vh - 73px)' }}>
          <Card className="max-w-md w-full p-8 text-center">
            <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-emerald-500/20 mb-4">
              <Link2 className="w-8 h-8 text-emerald-400" />
            </div>
            <h2 className="text-xl font-bold text-white mb-2">Connect Google Ads</h2>
            <p className="text-gray-400 mb-6">
              Connect your Google Ads account to view campaign performance, keyword and search-term insights,
              and conversion tracking.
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

  return <GoogleAdsDashboard />
}
