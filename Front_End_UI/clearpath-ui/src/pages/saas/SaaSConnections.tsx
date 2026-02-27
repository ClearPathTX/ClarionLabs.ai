import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { saasApi } from '../../services/saasApi'
import type { ConnectionStatus, ServiceConnectionDetail } from '../../services/saasApi'
import {
  CheckCircle2,
  ExternalLink,
  Trash2,
  RefreshCw,
  BarChart3,
  LineChart,
  Cloud,
  Phone,
  ArrowLeft,
  AlertCircle,
  Loader2,
  ChevronDown,
  ChevronRight,
  Settings,
  Users,
  Key,
  Shield,
  Clock,
  Copy,
  HelpCircle,
  Plus,
  Circle,
  TrendingUp,
} from 'lucide-react'
import { SaaSProfileButton } from '../../components/saas/SaaSProfileButton'

// Service metadata
const SERVICE_META: Record<string, {
  name: string
  icon: React.ReactNode
  color: string
  bgColor: string
  borderColor: string
  description: string
  connectionType: 'oauth' | 'api_key' | 'token'
  oauthService?: 'google-ads' | 'meta-ads' | 'salesforce'
  autoConnected?: boolean  // true = auto-created alongside another service (no standalone Connect button)
}> = {
  google_ads: {
    name: 'Google Ads',
    icon: <BarChart3 className="w-5 h-5" />,
    color: 'text-blue-400',
    bgColor: 'bg-blue-500/10',
    borderColor: 'border-blue-500/20',
    description: 'MCC & individual accounts',
    connectionType: 'oauth',
    oauthService: 'google-ads',
  },
  ga4: {
    name: 'Google Analytics 4',
    icon: <TrendingUp className="w-5 h-5" />,
    color: 'text-orange-400',
    bgColor: 'bg-orange-500/10',
    borderColor: 'border-orange-500/20',
    description: 'Web analytics & properties',
    connectionType: 'oauth',
    autoConnected: true,
  },
  meta_ads: {
    name: 'Meta Ads',
    icon: <LineChart className="w-5 h-5" />,
    color: 'text-indigo-400',
    bgColor: 'bg-indigo-500/10',
    borderColor: 'border-indigo-500/20',
    description: 'Facebook & Instagram Ads',
    connectionType: 'token',
    oauthService: 'meta-ads',
  },
  ctm: {
    name: 'Call Tracking Metrics',
    icon: <Phone className="w-5 h-5" />,
    color: 'text-emerald-400',
    bgColor: 'bg-emerald-500/10',
    borderColor: 'border-emerald-500/20',
    description: 'Call tracking & attribution',
    connectionType: 'api_key',
  },
  salesforce: {
    name: 'Salesforce',
    icon: <Cloud className="w-5 h-5" />,
    color: 'text-cyan-400',
    bgColor: 'bg-cyan-500/10',
    borderColor: 'border-cyan-500/20',
    description: 'CRM, leads & opportunities',
    connectionType: 'oauth',
    oauthService: 'salesforce',
  },
}

const SERVICE_ORDER = ['google_ads', 'ga4', 'meta_ads', 'ctm', 'salesforce']

const timeAgo = (dateString: string): string => {
  const now = new Date()
  const date = new Date(dateString)
  const seconds = Math.floor((now.getTime() - date.getTime()) / 1000)

  if (seconds < 60) return 'just now'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 30) return `${days}d ago`
  const months = Math.floor(days / 30)
  return `${months}mo ago`
}

export const SaaSConnections = () => {
  const navigate = useNavigate()
  const [status, setStatus] = useState<ConnectionStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [connectingService, setConnectingService] = useState<string | null>(null)
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [expandedConnections, setExpandedConnections] = useState<Set<string>>(new Set())

  // CTM credentials modal state
  const [showCTMModal, setShowCTMModal] = useState(false)
  const [ctmApiKey, setCtmApiKey] = useState('')
  const [ctmApiSecret, setCtmApiSecret] = useState('')
  const [ctmAccountId, setCtmAccountId] = useState('')
  const [ctmConnecting, setCtmConnecting] = useState(false)
  const [ctmReconnectId, setCtmReconnectId] = useState<string | null>(null)

  // Meta Ads token modal state
  const [showMetaModal, setShowMetaModal] = useState(false)
  const [metaToken, setMetaToken] = useState('')
  const [metaConnecting, setMetaConnecting] = useState(false)
  const [metaReconnectId, setMetaReconnectId] = useState<string | null>(null)
  const [showMetaInstructions, setShowMetaInstructions] = useState(false)

  useEffect(() => {
    loadStatus()
  }, [])

  const loadStatus = async () => {
    try {
      setError(null)
      const data = await saasApi.getConnectionStatus()
      setStatus(data)
    } catch (err) {
      setError('Failed to load connection status')
      console.error('Failed to load connection status:', err)
    } finally {
      setLoading(false)
    }
  }

  const getConnectionsByService = (service: string): ServiceConnectionDetail[] => {
    if (!status?.connections) return []
    return status.connections.filter(c => c.service === service)
  }

  const toggleExpanded = (connId: string) => {
    setExpandedConnections(prev => {
      const next = new Set(prev)
      if (next.has(connId)) next.delete(connId)
      else next.add(connId)
      return next
    })
  }

  const handleConnect = async (service: string, connectionId?: string) => {
    const meta = SERVICE_META[service]
    if (!meta) return

    if (meta.connectionType === 'api_key') {
      setCtmReconnectId(connectionId || null)
      setShowCTMModal(true)
      return
    }

    if (meta.connectionType === 'token') {
      setMetaReconnectId(connectionId || null)
      setShowMetaModal(true)
      return
    }

    setConnectingService(service)
    setError(null)

    try {
      const authUrl = await saasApi.getOAuthUrl(
        meta.oauthService!,
        undefined,
        connectionId,
      )
      window.location.href = authUrl
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to start connection'
      setError(message)
      setConnectingService(null)
    }
  }

  const handleDisconnect = async (service: string, connectionId: string, label?: string) => {
    const meta = SERVICE_META[service]
    const displayName = label || meta?.name || service
    if (!confirm(`Are you sure you want to disconnect "${displayName}"?`)) return

    setDisconnectingId(connectionId)
    setError(null)

    try {
      await saasApi.disconnectService(service, connectionId)
      await loadStatus()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to disconnect'
      setError(message)
    } finally {
      setDisconnectingId(null)
    }
  }

  const handleCTMConnect = async () => {
    if (!ctmApiKey || !ctmApiSecret) return

    setCtmConnecting(true)
    setError(null)

    try {
      await saasApi.connectCTM({
        api_key: ctmApiKey,
        api_secret: ctmApiSecret,
        account_id: ctmAccountId || undefined,
        connection_id: ctmReconnectId || undefined,
      })
      setShowCTMModal(false)
      setCtmApiKey('')
      setCtmApiSecret('')
      setCtmAccountId('')
      setCtmReconnectId(null)
      await loadStatus()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to connect CTM'
      setError(message)
    } finally {
      setCtmConnecting(false)
    }
  }

  const handleMetaConnect = async () => {
    if (!metaToken) return

    setMetaConnecting(true)
    setError(null)

    try {
      const result = await saasApi.connectMetaWithToken({
        access_token: metaToken,
        connection_id: metaReconnectId || undefined,
      })
      setShowMetaModal(false)
      setMetaToken('')
      setMetaReconnectId(null)
      // Redirect to account picker with connection_id so the right connection is used
      navigate(`/saas/meta-accounts?connected=true&count=${result.accounts.length}&connection_id=${result.connection_id}`)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to connect Meta Ads'
      setError(message)
    } finally {
      setMetaConnecting(false)
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-8 h-8 text-cyan-500 animate-spin mx-auto mb-3" />
          <p className="text-gray-500 text-sm">Loading connections...</p>
        </div>
      </div>
    )
  }

  const totalConnections = status?.connections?.length || 0

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700/50 bg-navy-900/80 backdrop-blur-md sticky top-0 z-10">
        <div className="max-w-3xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <button
                onClick={() => navigate('/saas/dashboard')}
                className="p-1.5 rounded-lg hover:bg-navy-800 transition-colors"
              >
                <ArrowLeft className="w-5 h-5 text-gray-500" />
              </button>
              <div>
                <h1 className="text-lg font-semibold text-white">Connections</h1>
                <p className="text-xs text-gray-500">
                  {totalConnections > 0
                    ? `${totalConnections} service${totalConnections !== 1 ? 's' : ''} connected`
                    : 'Connect your marketing platforms'}
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={loadStatus}
                className="p-2 rounded-lg hover:bg-navy-800 transition-colors text-gray-500 hover:text-gray-300"
              >
                <RefreshCw className="w-4 h-4" />
              </button>
              <SaaSProfileButton />
            </div>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-3xl mx-auto px-6 py-8">
        {/* Error */}
        {error && (
          <div className="mb-6 flex items-start gap-3 p-4 rounded-xl bg-red-500/5 border border-red-500/20">
            <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0 mt-0.5" />
            <div>
              <p className="text-sm text-red-400 font-medium">Connection Error</p>
              <p className="text-xs text-red-400/70 mt-0.5">{error}</p>
            </div>
          </div>
        )}

        {/* Services */}
        <div className="space-y-4">
          {SERVICE_ORDER.map(serviceKey => {
            const meta = SERVICE_META[serviceKey]
            const connections = getConnectionsByService(serviceKey)
            const hasConnections = connections.length > 0

            return (
              <div key={serviceKey} className="rounded-xl border border-navy-700/40 bg-navy-800/20 overflow-hidden">
                {/* Service Row */}
                <div className="flex items-center gap-4 px-5 py-4">
                  <div className={`p-2.5 rounded-xl ${meta.bgColor} ${meta.color}`}>
                    {meta.icon}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <h3 className="font-medium text-white text-[15px]">{meta.name}</h3>
                      {hasConnections && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-green-500/10 text-green-400 border border-green-500/20">
                          <Circle className="w-1.5 h-1.5 fill-green-400" />
                          Active
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-gray-500 mt-0.5">{meta.description}</p>
                  </div>
                  {!hasConnections && !meta.autoConnected && (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => handleConnect(serviceKey)}
                      disabled={connectingService === serviceKey}
                      className="text-xs"
                    >
                      {connectingService === serviceKey ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin mr-1.5" />
                      ) : (
                        <Plus className="w-3.5 h-3.5 mr-1.5" />
                      )}
                      Connect
                    </Button>
                  )}
                  {!hasConnections && meta.autoConnected && (
                    <span className="text-[11px] text-gray-600">Auto-connects with Google Ads</span>
                  )}
                </div>

                {/* Connected accounts */}
                {hasConnections && (
                  <div className="border-t border-navy-700/30">
                    {connections.map((conn, idx) => {
                      const isExpanded = expandedConnections.has(conn.id)
                      const hasAccounts = conn.discovered_accounts && conn.discovered_accounts.length > 0
                      const connLabel = conn.label || conn.account_name || conn.account_id || 'Connected'

                      return (
                        <div key={conn.id}>
                          {idx > 0 && <div className="mx-5 border-t border-navy-700/20" />}
                          <div className="px-5 py-3.5">
                            <div className="flex items-start justify-between gap-3">
                              <div className="min-w-0 flex-1">
                                {/* Connection name + health */}
                                <div className="flex items-center gap-2 mb-1">
                                  <div className={`w-2 h-2 rounded-full flex-shrink-0 ${
                                    conn.healthy ? 'bg-green-400' : conn.connected ? 'bg-yellow-400' : 'bg-red-400'
                                  }`} />
                                  <span className="text-sm font-medium text-white truncate">
                                    {connLabel}
                                  </span>
                                </div>

                                {/* Account ID + metadata row */}
                                <div className="flex items-center gap-2 ml-4 flex-wrap">
                                  {conn.account_id && (
                                    <span className="text-[11px] font-mono text-gray-500 bg-navy-700/40 px-1.5 py-0.5 rounded">
                                      {conn.account_id}
                                    </span>
                                  )}
                                  {conn.connected_at && (
                                    <span className="text-[11px] text-gray-600">
                                      {timeAgo(conn.connected_at)}
                                    </span>
                                  )}
                                  {hasAccounts && (
                                    <button
                                      onClick={() => toggleExpanded(conn.id)}
                                      className="inline-flex items-center gap-0.5 text-[11px] text-cyan-500 hover:text-cyan-400 transition-colors"
                                    >
                                      {conn.discovered_accounts_count} account{conn.discovered_accounts_count !== 1 ? 's' : ''}
                                      {isExpanded ? (
                                        <ChevronDown className="w-3 h-3" />
                                      ) : (
                                        <ChevronRight className="w-3 h-3" />
                                      )}
                                    </button>
                                  )}
                                  {conn.error_message && (
                                    <span className="text-[11px] text-red-400 truncate max-w-[200px]">
                                      {conn.error_message}
                                    </span>
                                  )}
                                </div>
                              </div>

                              {/* Actions (hidden for auto-connected services) */}
                              {!meta.autoConnected && (
                                <div className="flex items-center gap-1 flex-shrink-0">
                                  <button
                                    onClick={() => handleConnect(serviceKey, conn.id)}
                                    disabled={connectingService === serviceKey}
                                    className="p-1.5 rounded-lg text-gray-600 hover:text-gray-300 hover:bg-navy-700/50 transition-colors disabled:opacity-40"
                                    title="Reconnect"
                                  >
                                    {connectingService === serviceKey ? (
                                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                    ) : (
                                      <RefreshCw className="w-3.5 h-3.5" />
                                    )}
                                  </button>
                                  <button
                                    onClick={() => handleDisconnect(serviceKey, conn.id, conn.label || conn.account_name)}
                                    disabled={disconnectingId === conn.id}
                                    className="p-1.5 rounded-lg text-gray-600 hover:text-red-400 hover:bg-red-500/10 transition-colors disabled:opacity-40"
                                    title="Disconnect"
                                  >
                                    {disconnectingId === conn.id ? (
                                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                    ) : (
                                      <Trash2 className="w-3.5 h-3.5" />
                                    )}
                                  </button>
                                </div>
                              )}
                            </div>

                            {/* Expanded accounts list */}
                            {isExpanded && hasAccounts && (
                              <div className="mt-3 ml-4 pl-3 border-l-2 border-navy-700/30 space-y-0.5">
                                {conn.discovered_accounts.map(acct => (
                                  <div key={acct.id} className="flex items-center gap-2 py-1 text-xs">
                                    <div className="w-1 h-1 rounded-full bg-green-500/60 flex-shrink-0" />
                                    <span className="text-gray-300">{acct.name || acct.id}</span>
                                    {acct.name && (
                                      <span className="text-gray-600 font-mono text-[10px] ml-auto">{acct.id}</span>
                                    )}
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>
                      )
                    })}

                    {/* Add another connection (not for auto-connected services) */}
                    {!meta.autoConnected && (
                      <div className="border-t border-navy-700/20 px-5 py-2.5">
                        <button
                          onClick={() => handleConnect(serviceKey)}
                          disabled={connectingService === serviceKey}
                          className="flex items-center gap-1.5 text-xs text-gray-500 hover:text-cyan-400 transition-colors disabled:opacity-40"
                        >
                          <Plus className="w-3 h-3" />
                          Add connection
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            )
          })}
        </div>

        {/* Help */}
        <div className="mt-8 px-5 py-4 rounded-xl bg-navy-800/20 border border-navy-700/20">
          <p className="text-xs text-gray-500 leading-relaxed">
            Connect multiple accounts per service. Meta Ads uses System User tokens (permanent).
            Salesforce and Google Ads use OAuth with auto-refreshing tokens. Each connection
            can be reconnected or removed independently.
          </p>
        </div>
      </div>

      {/* CTM Credentials Modal */}
      {showCTMModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
          <div className="w-full max-w-md mx-4 p-6 rounded-2xl bg-navy-800 border border-navy-700/50 shadow-2xl">
            <div className="flex items-center gap-3 mb-5">
              <div className="p-2.5 rounded-xl bg-emerald-500/10">
                <Phone className="w-5 h-5 text-emerald-400" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-white">
                  {ctmReconnectId ? 'Reconnect' : 'Connect'} CTM
                </h3>
                <p className="text-xs text-gray-500">Enter your API credentials</p>
              </div>
            </div>

            <div className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">API Key</label>
                <input
                  type="text"
                  value={ctmApiKey}
                  onChange={e => setCtmApiKey(e.target.value)}
                  placeholder="Your CTM API key"
                  className="w-full px-3 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-600 focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">API Secret</label>
                <input
                  type="password"
                  value={ctmApiSecret}
                  onChange={e => setCtmApiSecret(e.target.value)}
                  placeholder="Your CTM API secret"
                  className="w-full px-3 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-600 focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">
                  Account ID <span className="text-gray-600">(optional — auto-detected if blank)</span>
                </label>
                <input
                  type="text"
                  value={ctmAccountId}
                  onChange={e => setCtmAccountId(e.target.value)}
                  placeholder="e.g. 12345"
                  className="w-full px-3 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-600 focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors"
                />
              </div>
            </div>

            <div className="flex gap-2.5 mt-5">
              <button
                className="flex-1 px-4 py-2.5 text-sm text-gray-400 hover:text-white rounded-lg hover:bg-navy-700/50 transition-colors"
                onClick={() => {
                  setShowCTMModal(false)
                  setCtmApiKey('')
                  setCtmApiSecret('')
                  setCtmAccountId('')
                  setCtmReconnectId(null)
                }}
              >
                Cancel
              </button>
              <Button
                variant="glow"
                size="sm"
                className="flex-1"
                onClick={handleCTMConnect}
                disabled={!ctmApiKey || !ctmApiSecret || ctmConnecting}
                isLoading={ctmConnecting}
              >
                Connect
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Meta Ads Token Modal */}
      {showMetaModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 rounded-2xl bg-navy-800 border border-navy-700/50 shadow-2xl">
            {/* Header */}
            <div className="flex items-center gap-3 mb-6">
              <div className="p-2.5 rounded-xl bg-indigo-500/10">
                <LineChart className="w-6 h-6 text-indigo-400" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-white">
                  {metaReconnectId ? 'Reconnect' : 'Connect'} Meta Ads
                </h3>
                <p className="text-xs text-gray-500">System User token for permanent access</p>
              </div>
            </div>

            {/* Collapsible Instructions */}
            <div className="mb-5 rounded-xl border border-navy-600/40 overflow-hidden">
              <button
                onClick={() => setShowMetaInstructions(!showMetaInstructions)}
                className="w-full flex items-center justify-between p-3.5 bg-navy-800/70 hover:bg-navy-700/50 transition-colors"
              >
                <div className="flex items-center gap-2.5">
                  <HelpCircle className="w-4 h-4 text-cyan-500" />
                  <span className="text-sm font-medium text-gray-300">How to get your token</span>
                </div>
                <ChevronDown className={`w-4 h-4 text-gray-500 transition-transform ${showMetaInstructions ? 'rotate-180' : ''}`} />
              </button>

              {showMetaInstructions && (
                <div className="p-4 bg-navy-900/30 space-y-4">
                  <a
                    href="https://business.facebook.com/settings"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2 px-4 py-2.5 bg-indigo-500/10 hover:bg-indigo-500/15 rounded-lg border border-indigo-500/20 transition-colors text-sm"
                  >
                    <ExternalLink className="w-4 h-4 text-indigo-400" />
                    <span className="text-indigo-300 font-medium">Open Meta Business Settings</span>
                  </a>

                  <div className="space-y-3">
                    {[
                      { step: 1, icon: <Settings className="w-3.5 h-3.5 text-gray-500" />, title: 'Open Business Settings', desc: <>Go to <span className="text-white">Settings</span> &rarr; <span className="text-white">Business Settings</span></> },
                      { step: 2, icon: <Users className="w-3.5 h-3.5 text-gray-500" />, title: 'Navigate to System Users', desc: <>Find <span className="text-white">Users</span> &rarr; <span className="text-cyan-400">System Users</span></> },
                      { step: 3, icon: <Key className="w-3.5 h-3.5 text-gray-500" />, title: 'Create or select System User', desc: <>Click <span className="text-cyan-400">Add</span> or select existing. Name it "ClarionLabs Integration"</> },
                      { step: 4, icon: <Shield className="w-3.5 h-3.5 text-gray-500" />, title: 'Assign Ad Account Access', desc: <>Click <span className="text-cyan-400">Add Assets</span>, select <span className="text-white">Ad Account</span>, give <span className="text-white">View Performance</span> access</> },
                      { step: 5, icon: <Key className="w-3.5 h-3.5 text-gray-500" />, title: 'Generate Access Token', desc: <>Click <span className="text-cyan-400">Generate New Token</span>. Select your app, grant <span className="text-white">ads_read</span></> },
                    ].map(({ step, icon, title, desc }) => (
                      <div key={step} className="flex gap-2.5">
                        <div className="flex-shrink-0 w-6 h-6 rounded-full bg-navy-700/50 flex items-center justify-center">
                          <span className="text-[10px] font-bold text-gray-400">{step}</span>
                        </div>
                        <div className="flex-1 pt-0.5">
                          <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-white font-medium">{title}</p></div>
                          <p className="text-xs text-gray-500 mt-0.5">{desc}</p>
                        </div>
                      </div>
                    ))}

                    <div className="flex gap-2.5">
                      <div className="flex-shrink-0 w-6 h-6 rounded-full bg-green-500/10 flex items-center justify-center">
                        <span className="text-[10px] font-bold text-green-400">6</span>
                      </div>
                      <div className="flex-1 pt-0.5">
                        <div className="flex items-center gap-1.5">
                          <Clock className="w-3.5 h-3.5 text-green-400" />
                          <p className="text-xs text-green-400 font-medium">Set Token to Never Expire</p>
                        </div>
                        <p className="text-xs text-gray-500 mt-0.5">
                          Select <span className="text-green-400 font-medium">"Never"</span> in the expiration dropdown
                        </p>
                      </div>
                    </div>

                    <div className="flex gap-2.5">
                      <div className="flex-shrink-0 w-6 h-6 rounded-full bg-navy-700/50 flex items-center justify-center">
                        <span className="text-[10px] font-bold text-gray-400">7</span>
                      </div>
                      <div className="flex-1 pt-0.5">
                        <div className="flex items-center gap-1.5">
                          <Copy className="w-3.5 h-3.5 text-gray-500" />
                          <p className="text-xs text-white font-medium">Copy token & paste below</p>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="p-2.5 bg-cyan-500/5 rounded-lg border border-cyan-500/20">
                    <p className="text-[11px] text-cyan-400/80">
                      <span className="font-medium">Note:</span> After connecting, you'll choose which ad account to sync from the accounts available to your System User.
                    </p>
                  </div>
                </div>
              )}
            </div>

            {/* Form */}
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">System User Token</label>
                <textarea
                  value={metaToken}
                  onChange={e => setMetaToken(e.target.value)}
                  placeholder="Paste your System User access token..."
                  rows={3}
                  className="w-full px-3 py-2.5 bg-navy-900/50 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-600 focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 font-mono transition-colors"
                />
                {metaToken && (
                  <p className="text-[11px] text-green-400/80 mt-1 flex items-center gap-1">
                    <CheckCircle2 className="w-3 h-3" />
                    Token entered ({metaToken.length} chars)
                  </p>
                )}
              </div>

            </div>

            {error && (
              <div className="mt-4 flex items-start gap-2 p-3 rounded-lg bg-red-500/5 border border-red-500/20">
                <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0" />
                <p className="text-xs text-red-400">{error}</p>
              </div>
            )}

            <div className="flex gap-2.5 mt-5">
              <button
                className="flex-1 px-4 py-2.5 text-sm text-gray-400 hover:text-white rounded-lg hover:bg-navy-700/50 transition-colors"
                onClick={() => {
                  setShowMetaModal(false)
                  setMetaToken('')
                  setMetaReconnectId(null)
                  setError(null)
                  setShowMetaInstructions(true)
                }}
              >
                Cancel
              </button>
              <Button
                variant="glow"
                size="sm"
                className="flex-1"
                onClick={handleMetaConnect}
                disabled={!metaToken || metaConnecting}
                isLoading={metaConnecting}
              >
                {metaConnecting ? 'Verifying...' : metaReconnectId ? 'Reconnect' : 'Connect Meta Ads'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
