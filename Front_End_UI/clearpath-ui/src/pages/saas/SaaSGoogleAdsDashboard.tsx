/**
 * SaaS Google Ads Dashboard wrapper.
 *
 * Renders the new GoogleAdsDashboard behind a connection check. The dashboard
 * itself reuses the same tenant-scoped /google-ads-dashboard endpoints — SaaS
 * auth is handled by the existing JWT bearer token, so no DI is needed.
 */
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Loader2, AlertCircle, Link2 } from 'lucide-react'
import '../../styles/clarion-tokens.css'
import '../../styles/google-ads-v2.css'
import { GoogleAdsDashboard } from '../GoogleAdsDashboard'
import { saasApi } from '../../services/saasApi'
import { GlobalNav } from '../../components/navigation/GlobalNav'

const Wrapper = ({ children }: { children: React.ReactNode }) => (
  <div className="gads-v2">
    <GlobalNav module={{ title: 'Google Ads', path: '/saas/analytics' }} />
    <div
      className="gads-page"
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        minHeight: 'calc(100vh - 64px)',
      }}
    >
      {children}
    </div>
  </div>
)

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
      <Wrapper>
        <div style={{ textAlign: 'center', color: 'var(--ink-soft)' }}>
          <Loader2
            size={32}
            style={{
              color: 'var(--accent)',
              margin: '0 auto 12px',
              animation: 'spin 1s linear infinite',
            }}
          />
          <p>Checking connection…</p>
        </div>
      </Wrapper>
    )
  }

  if (error) {
    return (
      <Wrapper>
        <div className="gads-panel" style={{ maxWidth: 440, textAlign: 'center' }}>
          <div
            style={{
              width: 56,
              height: 56,
              borderRadius: 16,
              background: 'var(--crit-soft)',
              color: 'var(--crit)',
              display: 'grid',
              placeItems: 'center',
              margin: '0 auto 14px',
            }}
          >
            <AlertCircle size={26} />
          </div>
          <h2 style={{ margin: '0 0 8px', fontSize: 20, color: 'var(--ink)' }}>Error</h2>
          <p style={{ color: 'var(--ink-soft)', marginBottom: 20 }}>{error}</p>
          <button
            type="button"
            className="gads-btn gads-btn-ghost"
            onClick={() => navigate('/saas/settings?tab=connections')}
          >
            Go to Connections
          </button>
        </div>
      </Wrapper>
    )
  }

  if (!connected) {
    return (
      <Wrapper>
        <div className="gads-panel" style={{ maxWidth: 480, textAlign: 'center' }}>
          <div
            style={{
              width: 56,
              height: 56,
              borderRadius: 16,
              background: 'var(--accent-soft)',
              color: 'var(--accent)',
              display: 'grid',
              placeItems: 'center',
              margin: '0 auto 14px',
            }}
          >
            <Link2 size={26} />
          </div>
          <h2 style={{ margin: '0 0 8px', fontSize: 20, color: 'var(--ink)' }}>
            Connect Google Ads
          </h2>
          <p style={{ color: 'var(--ink-soft)', marginBottom: 20, lineHeight: 1.5 }}>
            Connect your Google Ads account to view campaign performance, keyword and
            search-term insights, and conversion tracking.
          </p>
          <button
            type="button"
            className="gads-btn gads-btn-primary"
            onClick={() => navigate('/saas/settings?tab=connections')}
          >
            <Link2 size={14} />
            Go to Connections
          </button>
        </div>
      </Wrapper>
    )
  }

  return <GoogleAdsDashboard />
}
