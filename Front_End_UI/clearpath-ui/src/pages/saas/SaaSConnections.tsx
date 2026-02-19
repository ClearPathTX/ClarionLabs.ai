import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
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
  ChevronUp,
  Settings,
  Users,
  Key,
  Shield,
  Clock,
  Copy,
  HelpCircle,
  Plus,
  Link2,
} from 'lucide-react'

// Service metadata
const SERVICE_META: Record<string, {
  name: string
  icon: React.ReactNode
  description: string
  connectionType: 'oauth' | 'api_key' | 'token'
  oauthService?: 'google-ads' | 'meta-ads' | 'salesforce'
}> = {
  google_ads: {
    name: 'Google Ads',
    icon: <BarChart3 className="w-6 h-6 text-blue-400" />,
    description: 'Connect your Google Ads accounts (MCC supported)',
    connectionType: 'oauth',
    oauthService: 'google-ads',
  },
  meta_ads: {
    name: 'Meta Ads',
    icon: <LineChart className="w-6 h-6 text-indigo-400" />,
    description: 'Connect Facebook & Instagram advertising accounts',
    connectionType: 'token',
    oauthService: 'meta-ads',
  },
  ctm: {
    name: 'Call Tracking Metrics',
    icon: <Phone className="w-6 h-6 text-green-400" />,
    description: 'Import call tracking and attribution data',
    connectionType: 'api_key',
  },
  salesforce: {
    name: 'Salesforce',
    icon: <Cloud className="w-6 h-6 text-cyan-400" />,
    description: 'Sync CRM data, leads, and opportunities',
    connectionType: 'oauth',
    oauthService: 'salesforce',
  },
}

const SERVICE_ORDER = ['google_ads', 'meta_ads', 'ctm', 'salesforce']

export const SaaSConnections = () => {
  const navigate = useNavigate()
  const [status, setStatus] = useState<ConnectionStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [connectingService, setConnectingService] = useState<string | null>(null)
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  // CTM credentials modal state
  const [showCTMModal, setShowCTMModal] = useState(false)
  const [ctmApiKey, setCtmApiKey] = useState('')
  const [ctmApiSecret, setCtmApiSecret] = useState('')
  const [ctmConnecting, setCtmConnecting] = useState(false)
  const [ctmReconnectId, setCtmReconnectId] = useState<string | null>(null)

  // Meta Ads token modal state
  const [showMetaModal, setShowMetaModal] = useState(false)
  const [metaToken, setMetaToken] = useState('')
  const [metaAccountId, setMetaAccountId] = useState('')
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

  // Group connections by service
  const getConnectionsByService = (service: string): ServiceConnectionDetail[] => {
    if (!status?.connections) return []
    return status.connections.filter(c => c.service === service)
  }

  // Connect new (no connection_id) or reconnect existing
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

    // OAuth flow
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
        connection_id: ctmReconnectId || undefined,
      })
      setShowCTMModal(false)
      setCtmApiKey('')
      setCtmApiSecret('')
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
    if (!metaToken || !metaAccountId) return

    setMetaConnecting(true)
    setError(null)

    try {
      await saasApi.connectMetaWithToken({
        access_token: metaToken,
        account_id: metaAccountId.startsWith('act_') ? metaAccountId : `act_${metaAccountId}`,
        connection_id: metaReconnectId || undefined,
      })
      setShowMetaModal(false)
      setMetaToken('')
      setMetaAccountId('')
      setMetaReconnectId(null)
      await loadStatus()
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
          <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading connections...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-4xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <button
                onClick={() => navigate('/saas/dashboard')}
                className="p-2 rounded-lg hover:bg-navy-700 transition-colors"
              >
                <ArrowLeft className="w-5 h-5 text-gray-400" />
              </button>
              <div>
                <h1 className="text-2xl font-bold text-white">Connect Your Services</h1>
                <p className="text-sm text-gray-400">Link your marketing platforms to enable data sync</p>
              </div>
            </div>
            <Button
              variant="tertiary"
              size="sm"
              onClick={loadStatus}
              className="flex items-center gap-2"
            >
              <RefreshCw className="w-4 h-4" />
              Refresh
            </Button>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-4xl mx-auto px-6 py-8">
        {/* Error Alert */}
        {error && (
          <div className="mb-6 p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
            <div>
              <p className="text-red-400 font-medium">Connection Error</p>
              <p className="text-red-300/80 text-sm">{error}</p>
            </div>
          </div>
        )}

        {/* Service Sections */}
        <div className="space-y-6">
          {SERVICE_ORDER.map(serviceKey => {
            const meta = SERVICE_META[serviceKey]
            const connections = getConnectionsByService(serviceKey)
            const hasConnections = connections.length > 0

            return (
              <Card key={serviceKey} className="p-0 overflow-hidden">
                {/* Service Header */}
                <div className="flex items-center justify-between p-5 border-b border-navy-700/50">
                  <div className="flex items-center gap-3">
                    <div className="p-2.5 rounded-xl bg-navy-700/50">
                      {meta.icon}
                    </div>
                    <div>
                      <h3 className="font-semibold text-white text-lg">{meta.name}</h3>
                      <p className="text-sm text-gray-400">{meta.description}</p>
                    </div>
                  </div>
                  {hasConnections && (
                    <Badge variant="success">
                      {connections.length} connection{connections.length !== 1 ? 's' : ''}
                    </Badge>
                  )}
                </div>

                {/* Connection Rows */}
                {hasConnections && (
                  <div className="divide-y divide-navy-700/30">
                    {connections.map(conn => (
                      <div
                        key={conn.id}
                        className="flex items-center justify-between px-5 py-3.5 hover:bg-navy-800/30 transition-colors"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <Link2 className="w-4 h-4 text-gray-500 flex-shrink-0" />
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="text-white font-medium truncate">
                                {conn.label || conn.account_name || conn.account_id || 'Connection'}
                              </span>
                              {conn.healthy ? (
                                <CheckCircle2 className="w-4 h-4 text-green-400 flex-shrink-0" />
                              ) : conn.connected ? (
                                <AlertCircle className="w-4 h-4 text-yellow-400 flex-shrink-0" />
                              ) : (
                                <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0" />
                              )}
                            </div>
                            <div className="flex items-center gap-3 text-xs text-gray-500">
                              {conn.discovered_accounts_count > 0 && (
                                <span>{conn.discovered_accounts_count} account{conn.discovered_accounts_count !== 1 ? 's' : ''}</span>
                              )}
                              {conn.connected_at && (
                                <span>Connected {new Date(conn.connected_at).toLocaleDateString()}</span>
                              )}
                              {conn.error_message && (
                                <span className="text-red-400">{conn.error_message}</span>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-1.5 flex-shrink-0 ml-4">
                          <Button
                            variant="tertiary"
                            size="sm"
                            onClick={() => handleConnect(serviceKey, conn.id)}
                            disabled={connectingService === serviceKey}
                            className="text-gray-400 hover:text-white hover:bg-navy-700 text-xs px-2.5 py-1.5"
                          >
                            {connectingService === serviceKey ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <RefreshCw className="w-3.5 h-3.5" />
                            )}
                            <span className="ml-1">Reconnect</span>
                          </Button>
                          <Button
                            variant="tertiary"
                            size="sm"
                            onClick={() => handleDisconnect(serviceKey, conn.id, conn.label || conn.account_name)}
                            disabled={disconnectingId === conn.id}
                            className="text-red-400 hover:text-red-300 hover:bg-red-500/10 px-2 py-1.5"
                          >
                            {disconnectingId === conn.id ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <Trash2 className="w-3.5 h-3.5" />
                            )}
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Add Connection Button */}
                <div className="px-5 py-3 bg-navy-800/20">
                  <button
                    onClick={() => handleConnect(serviceKey)}
                    disabled={connectingService === serviceKey}
                    className="flex items-center gap-2 text-sm text-cyan-400 hover:text-cyan-300 transition-colors disabled:opacity-50"
                  >
                    {connectingService === serviceKey && !status?.connections?.some(c => c.service === serviceKey) ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Plus className="w-4 h-4" />
                    )}
                    {hasConnections ? `Add Another ${meta.name} Connection` : `Connect ${meta.name}`}
                  </button>
                </div>
              </Card>
            )
          })}
        </div>

        {/* Help Text */}
        <div className="mt-8 p-4 bg-navy-800/50 rounded-lg border border-navy-700">
          <h4 className="text-sm font-medium text-white mb-2">Need help connecting?</h4>
          <p className="text-sm text-gray-400">
            You can connect multiple accounts per service. Meta Ads uses System User tokens that never expire.
            Salesforce and Google Ads use OAuth with refresh tokens that stay valid permanently.
            Each connection can be reconnected or removed independently.
          </p>
        </div>
      </div>

      {/* CTM Credentials Modal */}
      {showCTMModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
          <Card className="w-full max-w-md mx-4 p-6">
            <div className="flex items-center gap-3 mb-4">
              <div className="p-2 rounded-lg bg-green-500/20">
                <Phone className="w-6 h-6 text-green-400" />
              </div>
              <div>
                <h3 className="text-lg font-semibold text-white">
                  {ctmReconnectId ? 'Reconnect' : 'Connect'} Call Tracking Metrics
                </h3>
                <p className="text-sm text-gray-400">Enter your API credentials</p>
              </div>
            </div>

            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-300 mb-1">API Key</label>
                <input
                  type="text"
                  value={ctmApiKey}
                  onChange={e => setCtmApiKey(e.target.value)}
                  placeholder="Enter your CTM API key"
                  className="w-full px-3 py-2 bg-navy-700 border border-navy-600 rounded-lg text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-300 mb-1">API Secret</label>
                <input
                  type="password"
                  value={ctmApiSecret}
                  onChange={e => setCtmApiSecret(e.target.value)}
                  placeholder="Enter your CTM API secret"
                  className="w-full px-3 py-2 bg-navy-700 border border-navy-600 rounded-lg text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                />
              </div>
            </div>

            <div className="flex gap-3 mt-6">
              <Button
                variant="tertiary"
                className="flex-1"
                onClick={() => {
                  setShowCTMModal(false)
                  setCtmApiKey('')
                  setCtmApiSecret('')
                  setCtmReconnectId(null)
                }}
              >
                Cancel
              </Button>
              <Button
                variant="glow"
                className="flex-1"
                onClick={handleCTMConnect}
                disabled={!ctmApiKey || !ctmApiSecret || ctmConnecting}
                isLoading={ctmConnecting}
              >
                Connect
              </Button>
            </div>
          </Card>
        </div>
      )}

      {/* Meta Ads Token Modal */}
      {showMetaModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <Card className="w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6">
            {/* Header */}
            <div className="flex items-center gap-3 mb-6">
              <div className="p-3 rounded-xl bg-indigo-500/20">
                <LineChart className="w-8 h-8 text-indigo-400" />
              </div>
              <div>
                <h3 className="text-xl font-semibold text-white">
                  {metaReconnectId ? 'Reconnect' : 'Connect'} Meta Ads
                </h3>
                <p className="text-sm text-gray-400">Use a System User token for permanent access</p>
              </div>
            </div>

            {/* Collapsible Instructions */}
            <div className="mb-6 rounded-xl border border-navy-600 overflow-hidden">
              <button
                onClick={() => setShowMetaInstructions(!showMetaInstructions)}
                className="w-full flex items-center justify-between p-4 bg-navy-800/70 hover:bg-navy-800 transition-colors"
              >
                <div className="flex items-center gap-3">
                  <HelpCircle className="w-5 h-5 text-cyan-400" />
                  <span className="font-medium text-white">How to get your System User token</span>
                </div>
                {showMetaInstructions ? (
                  <ChevronUp className="w-5 h-5 text-gray-400" />
                ) : (
                  <ChevronDown className="w-5 h-5 text-gray-400" />
                )}
              </button>

              {showMetaInstructions && (
                <div className="p-4 bg-navy-800/30 space-y-4">
                  {/* Quick Link */}
                  <a
                    href="https://business.facebook.com/settings"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2 px-4 py-3 bg-indigo-500/20 hover:bg-indigo-500/30 rounded-lg border border-indigo-500/30 transition-colors group"
                  >
                    <ExternalLink className="w-5 h-5 text-indigo-400" />
                    <span className="text-indigo-300 font-medium">Open Meta Business Settings</span>
                    <span className="text-xs text-gray-500 ml-auto">Opens in new tab</span>
                  </a>

                  {/* Step-by-step guide */}
                  <div className="space-y-3">
                    {[
                      { step: 1, icon: <Settings className="w-4 h-4 text-gray-400" />, title: 'Open Business Settings', desc: <>In Meta Business Manager, click the <span className="text-cyan-400 font-medium">gear icon</span> or go to <span className="text-white">Settings</span> &rarr; <span className="text-white">Business Settings</span></> },
                      { step: 2, icon: <Users className="w-4 h-4 text-gray-400" />, title: 'Navigate to System Users', desc: <>In the left sidebar, find <span className="text-white">Users</span> section and click <span className="text-cyan-400 font-medium">System Users</span></> },
                      { step: 3, icon: <Key className="w-4 h-4 text-gray-400" />, title: 'Create or select a System User', desc: <>Click <span className="text-cyan-400 font-medium">Add</span> to create a new System User, or select an existing one. Name it something like "ClarionLabs Integration"</> },
                      { step: 4, icon: <Shield className="w-4 h-4 text-gray-400" />, title: 'Assign Ad Account Access', desc: <>Click <span className="text-cyan-400 font-medium">Add Assets</span>, select your <span className="text-white">Ad Account</span>, and give <span className="text-white">View Performance</span> access</> },
                      { step: 5, icon: <Key className="w-4 h-4 text-gray-400" />, title: 'Generate Access Token', desc: <>Click <span className="text-cyan-400 font-medium">Generate New Token</span>. Select your app, grant <span className="text-white">ads_read</span> permission</> },
                    ].map(({ step, icon, title, desc }) => (
                      <div key={step} className="flex gap-3">
                        <div className="flex-shrink-0 w-8 h-8 rounded-full bg-cyan-500/20 flex items-center justify-center">
                          <span className="text-sm font-bold text-cyan-400">{step}</span>
                        </div>
                        <div className="flex-1 pt-1">
                          <div className="flex items-center gap-2">{icon}<p className="text-white font-medium">{title}</p></div>
                          <p className="text-sm text-gray-400 mt-1">{desc}</p>
                        </div>
                      </div>
                    ))}

                    {/* Step 6 - Important */}
                    <div className="flex gap-3">
                      <div className="flex-shrink-0 w-8 h-8 rounded-full bg-green-500/20 flex items-center justify-center">
                        <span className="text-sm font-bold text-green-400">6</span>
                      </div>
                      <div className="flex-1 pt-1">
                        <div className="flex items-center gap-2">
                          <Clock className="w-4 h-4 text-green-400" />
                          <p className="text-green-400 font-medium">Set Token to Never Expire</p>
                        </div>
                        <p className="text-sm text-gray-400 mt-1">
                          <span className="text-yellow-400 font-medium">Important:</span> In the token expiration dropdown, select <span className="text-green-400 font-bold">"Never"</span> so your connection stays permanent
                        </p>
                      </div>
                    </div>

                    {/* Step 7 */}
                    <div className="flex gap-3">
                      <div className="flex-shrink-0 w-8 h-8 rounded-full bg-cyan-500/20 flex items-center justify-center">
                        <span className="text-sm font-bold text-cyan-400">7</span>
                      </div>
                      <div className="flex-1 pt-1">
                        <div className="flex items-center gap-2">
                          <Copy className="w-4 h-4 text-gray-400" />
                          <p className="text-white font-medium">Copy token & paste below</p>
                        </div>
                        <p className="text-sm text-gray-400 mt-1">
                          Click <span className="text-cyan-400 font-medium">Generate Token</span>, copy the long string, and paste it in the field below
                        </p>
                      </div>
                    </div>
                  </div>

                  {/* Tip Box */}
                  <div className="mt-4 p-3 bg-yellow-500/10 rounded-lg border border-yellow-500/30">
                    <p className="text-sm text-yellow-400">
                      <span className="font-medium">Tip:</span> Your Ad Account ID is in the Ads Manager URL: <code className="bg-navy-700 px-1 rounded text-xs">facebook.com/adsmanager/manage/campaigns?act=<span className="text-cyan-400">123456789</span></code>
                    </p>
                  </div>
                </div>
              )}
            </div>

            {/* Form Fields */}
            <div className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-300 mb-2">System User Token</label>
                <textarea
                  value={metaToken}
                  onChange={e => setMetaToken(e.target.value)}
                  placeholder="Paste your System User access token here..."
                  rows={3}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-lg text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500 text-sm font-mono"
                />
                {metaToken && (
                  <p className="text-xs text-green-400 mt-1 flex items-center gap-1">
                    <CheckCircle2 className="w-3 h-3" />
                    Token entered ({metaToken.length} characters)
                  </p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-300 mb-2">Ad Account ID</label>
                <input
                  type="text"
                  value={metaAccountId}
                  onChange={e => setMetaAccountId(e.target.value)}
                  placeholder="123456789 or act_123456789"
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-lg text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                />
                <p className="text-xs text-gray-500 mt-1">The numeric ID from your Ads Manager URL (we'll add act_ prefix automatically)</p>
              </div>
            </div>

            {/* Error Message */}
            {error && (
              <div className="mt-4 p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-start gap-3">
                <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
                <p className="text-sm text-red-400">{error}</p>
              </div>
            )}

            {/* Action Buttons */}
            <div className="flex gap-3 mt-6">
              <Button
                variant="tertiary"
                className="flex-1"
                onClick={() => {
                  setShowMetaModal(false)
                  setMetaToken('')
                  setMetaAccountId('')
                  setMetaReconnectId(null)
                  setError(null)
                  setShowMetaInstructions(true)
                }}
              >
                Cancel
              </Button>
              <Button
                variant="glow"
                className="flex-1"
                onClick={handleMetaConnect}
                disabled={!metaToken || !metaAccountId || metaConnecting}
                isLoading={metaConnecting}
              >
                {metaConnecting ? 'Verifying...' : metaReconnectId ? 'Reconnect Meta Ads' : 'Connect Meta Ads'}
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
