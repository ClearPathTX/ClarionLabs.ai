import { useEffect, useState, useCallback, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { ConfirmationModal } from '../../components/ui/ConfirmationModal'
import { saasApi } from '../../services/saasApi'
import type { ConnectionStatus, ServiceConnectionDetail, DiscoveryPlatformStatus, DiscoveredGoogleAdsAccount, DiscoveredGA4Property } from '../../services/saasApi'
import { ProductTour, getConnectionsTourSteps } from '../../components/saas/ProductTour'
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
  X,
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
  oauthService?: 'google-ads' | 'ga4' | 'meta-ads' | 'salesforce'
}> = {
  google_ads: {
    name: 'Google Ads',
    icon: <BarChart3 className="w-5 h-5" />,
    color: 'text-(--accent)',
    bgColor: 'bg-(--accent-soft)',
    borderColor: 'border-(--accent-line)',
    description: 'MCC & individual accounts',
    connectionType: 'oauth',
    oauthService: 'google-ads',
  },
  ga4: {
    name: 'Google Analytics 4',
    icon: <TrendingUp className="w-5 h-5" />,
    color: 'text-(--warn)',
    bgColor: 'bg-(--warn-soft)',
    borderColor: 'border-(--warn-line)',
    description: 'Web analytics & properties',
    connectionType: 'oauth',
    oauthService: 'ga4',
  },
  meta_ads: {
    name: 'Meta Ads',
    icon: <LineChart className="w-5 h-5" />,
    color: 'text-(--accent-2)',
    bgColor: 'bg-(--accent-2-soft)',
    borderColor: 'border-(--accent-2-line)',
    description: 'Facebook & Instagram Ads',
    connectionType: 'oauth',
    oauthService: 'meta-ads',
  },
  ctm: {
    name: 'Call Tracking Metrics',
    icon: <Phone className="w-5 h-5" />,
    color: 'text-(--ok)',
    bgColor: 'bg-(--ok-soft)',
    borderColor: 'border-(--ok-line)',
    description: 'Call tracking & attribution',
    connectionType: 'api_key',
  },
  salesforce: {
    name: 'Salesforce',
    icon: <Cloud className="w-5 h-5" />,
    color: 'text-(--accent)',
    bgColor: 'bg-(--accent-soft)',
    borderColor: 'border-(--accent-line)',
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

/**
 * Embeddable connections panel — no page wrapper / header.
 * Used inline in the Admin Console "Connections" tab.
 */
export const ConnectionsPanel = () => {
  const navigate = useNavigate()
  const [status, setStatus] = useState<ConnectionStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [connectingService, setConnectingService] = useState<string | null>(null)
  const [disconnectingId, setDisconnectingId] = useState<string | null>(null)
  const [deactivatingAccountId, setDeactivatingAccountId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [expandedConnections, setExpandedConnections] = useState<Set<string>>(new Set())
  const [confirmModal, setConfirmModal] = useState<{
    title: string
    message: string
    confirmText: string
    isDestructive: boolean
    onConfirm: () => Promise<void>
  } | null>(null)
  const [confirmLoading, setConfirmLoading] = useState(false)

  // CTM credentials modal state
  const [showCTMModal, setShowCTMModal] = useState(false)
  const [ctmApiKey, setCtmApiKey] = useState('')
  const [ctmApiSecret, setCtmApiSecret] = useState('')
  const [ctmAccountId, setCtmAccountId] = useState('')
  const [ctmConnecting, setCtmConnecting] = useState(false)
  const [ctmReconnectId, setCtmReconnectId] = useState<string | null>(null)

  // Meta Ads modal state
  const [showMetaModal, setShowMetaModal] = useState(false)
  const [metaToken, setMetaToken] = useState('')
  const [metaConnecting, setMetaConnecting] = useState(false)
  const [metaReconnectId, setMetaReconnectId] = useState<string | null>(null)
  const [showMetaInstructions, setShowMetaInstructions] = useState(false)
  const [metaConnectionMethod, setMetaConnectionMethod] = useState<'oauth' | 'token'>('oauth')
  const [showCTMInstructions, setShowCTMInstructions] = useState(false)
  const [showSalesforceInstructions, setShowSalesforceInstructions] = useState<string | null>(null)

  // Discovery polling state
  const [searchParams, setSearchParams] = useSearchParams()
  const [discoveryStatus, setDiscoveryStatus] = useState<Record<string, DiscoveryPlatformStatus>>({})
  const discoveryPollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Google Ads account picker state
  const [showAccountPicker, setShowAccountPicker] = useState(false)
  const [discoveredGoogleAdsAccounts, setDiscoveredGoogleAdsAccounts] = useState<DiscoveredGoogleAdsAccount[]>([])
  const [selectedAccountIds, setSelectedAccountIds] = useState<Set<number>>(new Set())
  const [activatingAccounts, setActivatingAccounts] = useState(false)
  const [discoveryConnectionId, setDiscoveryConnectionId] = useState<string | undefined>(undefined)

  // GA4 property picker state
  const [showGA4Picker, setShowGA4Picker] = useState(false)
  const [discoveredGA4Properties, setDiscoveredGA4Properties] = useState<DiscoveredGA4Property[]>([])
  const [selectedGA4PropertyIds, setSelectedGA4PropertyIds] = useState<Set<string>>(new Set())
  const [activatingGA4Properties, setActivatingGA4Properties] = useState(false)
  const [ga4DiscoveryConnectionId, setGA4DiscoveryConnectionId] = useState<string | undefined>(undefined)

  useEffect(() => {
    loadStatus()

    // Check if we just returned from an OAuth callback
    const justConnected: string[] = []
    if (searchParams.get('google_ads') === 'connected') justConnected.push('google_ads')
    if (searchParams.get('ga4') === 'connected') justConnected.push('ga4')

    if (justConnected.length > 0) {
      // Clean up URL params
      const newParams = new URLSearchParams(searchParams)
      newParams.delete('google_ads')
      newParams.delete('ga4')
      setSearchParams(newParams, { replace: true })

      // Start polling discovery status
      startDiscoveryPolling(justConnected)
    }

    return () => {
      if (discoveryPollRef.current) clearInterval(discoveryPollRef.current)
    }
  }, [])

  const startDiscoveryPolling = (platforms: string[]) => {
    // Set initial "discovering" state immediately for responsiveness
    const initial: Record<string, DiscoveryPlatformStatus> = {}
    for (const p of platforms) {
      initial[p] = { status: 'discovering', platform: p }
    }
    setDiscoveryStatus(initial)

    const poll = async () => {
      try {
        const resp = await saasApi.getDiscoveryStatus()
        const discovery = resp.discovery
        setDiscoveryStatus(discovery)

        // Check if all tracked platforms are done (including pending_selection)
        const allDone = platforms.every(
          p => discovery[p]?.status === 'completed' || discovery[p]?.status === 'failed' || discovery[p]?.status === 'idle' || discovery[p]?.status === 'pending_selection'
        )

        if (allDone) {
          if (discoveryPollRef.current) clearInterval(discoveryPollRef.current)
          discoveryPollRef.current = null

          const googleAdsPending = discovery['google_ads']?.status === 'pending_selection'
          const ga4Pending = discovery['ga4']?.status === 'pending_selection'

          // Open pickers for any platform that needs selection
          if (googleAdsPending) {
            setDiscoveryConnectionId(discovery['google_ads']?.connection_id)
            openAccountPicker(discovery['google_ads']?.connection_id)
          }
          if (ga4Pending) {
            setGA4DiscoveryConnectionId(discovery['ga4']?.connection_id)
            openGA4Picker(discovery['ga4']?.connection_id)
          }

          if (!googleAdsPending && !ga4Pending) {
            // Refresh connections to show newly discovered accounts
            loadStatus()
            // Clear discovery banners after a few seconds
            setTimeout(() => setDiscoveryStatus({}), 5000)
          }
        }
      } catch {
        // Silently ignore polling errors
      }
    }

    // Poll immediately, then every 3 seconds
    poll()
    discoveryPollRef.current = setInterval(poll, 3000)
  }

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

    // Meta Ads: show the modal with OAuth + System User options
    if (service === 'meta_ads') {
      setMetaReconnectId(connectionId || null)
      setMetaConnectionMethod('oauth')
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

  const handleDisconnect = (service: string, connectionId: string, label?: string) => {
    const meta = SERVICE_META[service]
    const displayName = label || meta?.name || service
    setConfirmModal({
      title: 'Disconnect connection',
      message: `Are you sure you want to disconnect "${displayName}"?`,
      confirmText: 'Disconnect',
      isDestructive: true,
      onConfirm: async () => {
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
      },
    })
  }

  const handleDeactivateAccount = (service: string, accountId: string, accountName?: string) => {
    const displayName = accountName || accountId
    setConfirmModal({
      title: 'Disconnect account',
      message: `Disconnect "${displayName}"? Syncing will stop for this account.`,
      confirmText: 'Disconnect',
      isDestructive: true,
      onConfirm: async () => {
        setDeactivatingAccountId(accountId)
        setError(null)
        try {
          await saasApi.deactivateAccount(service, accountId)
          await loadStatus()
        } catch (err) {
          const message = err instanceof Error ? err.message : 'Failed to deactivate account'
          setError(message)
        } finally {
          setDeactivatingAccountId(null)
        }
      },
    })
  }

  const runConfirm = async () => {
    if (!confirmModal) return
    setConfirmLoading(true)
    try {
      await confirmModal.onConfirm()
    } finally {
      setConfirmLoading(false)
      setConfirmModal(null)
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

  const handleMetaOAuth = async () => {
    setMetaConnecting(true)
    setError(null)

    try {
      const authUrl = await saasApi.getOAuthUrl(
        'meta-ads',
        undefined,
        metaReconnectId || undefined,
      )
      window.location.href = authUrl
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to start Meta OAuth'
      setError(message)
      setMetaConnecting(false)
    }
  }

  const handleMetaTokenConnect = async () => {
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
      navigate(`/saas/meta-accounts?connected=true&count=${result.accounts.length}&connection_id=${result.connection_id}`)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to connect Meta Ads'
      setError(message)
    } finally {
      setMetaConnecting(false)
    }
  }

  const openAccountPicker = async (connId?: string) => {
    try {
      const accounts = await saasApi.getDiscoveredGoogleAdsAccounts(connId || discoveryConnectionId)
      setDiscoveredGoogleAdsAccounts(accounts)
      // Pre-select accounts that are already active (reconnect scenario)
      const preSelected = new Set(
        accounts.filter(a => a.is_active).map(a => a.customer_id)
      )
      setSelectedAccountIds(preSelected)
      setShowAccountPicker(true)
    } catch (err) {
      console.error('Failed to load discovered accounts:', err)
      setError('Failed to load discovered accounts')
    }
  }

  const toggleAccountSelection = (customerId: number) => {
    setSelectedAccountIds(prev => {
      const next = new Set(prev)
      if (next.has(customerId)) next.delete(customerId)
      else next.add(customerId)
      return next
    })
  }

  const handleActivateAccounts = async () => {
    if (selectedAccountIds.size === 0) return

    setActivatingAccounts(true)
    setError(null)

    try {
      await saasApi.activateGoogleAdsAccounts(Array.from(selectedAccountIds), discoveryConnectionId)
      setShowAccountPicker(false)
      setDiscoveredGoogleAdsAccounts([])
      setSelectedAccountIds(new Set())
      // Clear the pending_selection banner and refresh
      setDiscoveryStatus(prev => {
        const next = { ...prev }
        delete next['google_ads']
        return next
      })
      await loadStatus()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to activate accounts'
      setError(message)
    } finally {
      setActivatingAccounts(false)
    }
  }

  const openGA4Picker = async (connId?: string) => {
    try {
      const properties = await saasApi.getDiscoveredGA4Properties(connId || ga4DiscoveryConnectionId)
      setDiscoveredGA4Properties(properties)
      // Pre-select properties that are already active (reconnect scenario)
      const preSelected = new Set(
        properties.filter(p => p.is_active).map(p => p.property_id)
      )
      setSelectedGA4PropertyIds(preSelected)
      setShowGA4Picker(true)
    } catch (err) {
      console.error('Failed to load discovered GA4 properties:', err)
      setError('Failed to load discovered GA4 properties')
    }
  }

  const toggleGA4PropertySelection = (propertyId: string) => {
    setSelectedGA4PropertyIds(prev => {
      const next = new Set(prev)
      if (next.has(propertyId)) next.delete(propertyId)
      else next.add(propertyId)
      return next
    })
  }

  const handleActivateGA4Properties = async () => {
    if (selectedGA4PropertyIds.size === 0) return

    setActivatingGA4Properties(true)
    setError(null)

    try {
      await saasApi.activateGA4Properties(Array.from(selectedGA4PropertyIds), ga4DiscoveryConnectionId)
      setShowGA4Picker(false)
      setDiscoveredGA4Properties([])
      setSelectedGA4PropertyIds(new Set())
      setDiscoveryStatus(prev => {
        const next = { ...prev }
        delete next['ga4']
        return next
      })
      await loadStatus()
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to activate properties'
      setError(message)
    } finally {
      setActivatingGA4Properties(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <div className="w-10 h-10 border-4 border-(--accent) border-t-transparent rounded-full animate-spin" />
      </div>
    )
  }

  return (
    <>
      {/* Error */}
      {error && (
        <div className="mb-6 flex items-start gap-3 p-4 rounded-xl bg-(--crit-soft) border border-(--crit-line)">
          <AlertCircle className="w-4 h-4 text-(--crit) flex-shrink-0 mt-0.5" />
          <div>
            <p className="text-sm text-(--crit) font-medium">Connection Error</p>
            <p className="text-xs text-(--crit)/70 mt-0.5">{error}</p>
          </div>
        </div>
      )}

      {/* Services */}
      <div className="space-y-4" data-tour="connections-services">
        {SERVICE_ORDER.map((serviceKey, serviceIdx) => {
          const meta = SERVICE_META[serviceKey]
          const connections = getConnectionsByService(serviceKey)
          const hasConnections = connections.length > 0

          return (
            <div key={serviceKey} className="rounded-xl border border-(--hairline) bg-(--surface) shadow-(--shadow-card) overflow-hidden" {...(serviceIdx === 0 && hasConnections ? { 'data-tour': 'connections-health' } : {})}>

              {/* Service Row */}
              <div className="flex items-center gap-4 px-5 py-4">
                <div className={`p-2.5 rounded-xl ${meta.bgColor} ${meta.color}`}>
                  {meta.icon}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <h3 className="font-medium text-(--ink) text-[15px]">{meta.name}</h3>
                    {hasConnections && (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-(--ok-soft) text-(--ok) border border-(--ok-line)">
                        <Circle className="w-1.5 h-1.5 fill-green-400" />
                        Active
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-(--ink-mute) mt-0.5">{meta.description}</p>
                </div>
                {!hasConnections && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => handleConnect(serviceKey)}
                    disabled={connectingService === serviceKey}
                    className="text-xs"
                    {...(serviceIdx === 0 ? { 'data-tour': 'connections-connect-btn' } : {})}
                  >
                    {connectingService === serviceKey ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin mr-1.5" />
                    ) : (
                      <Plus className="w-3.5 h-3.5 mr-1.5" />
                    )}
                    Connect
                  </Button>
                )}
              </div>

              {/* Discovery status banner */}
              {discoveryStatus[serviceKey] && discoveryStatus[serviceKey].status !== 'idle' && (
                <div className="border-t border-(--hairline)">
                  <div className={`mx-5 my-3 flex items-center gap-3 px-4 py-3 rounded-xl border ${
                    discoveryStatus[serviceKey].status === 'discovering'
                      ? 'bg-(--accent-soft) border-(--accent-line)'
                      : discoveryStatus[serviceKey].status === 'completed'
                        ? 'bg-(--ok-soft) border-(--ok-line)'
                        : discoveryStatus[serviceKey].status === 'pending_selection'
                          ? 'bg-(--accent-soft) border-(--accent-line)'
                          : 'bg-(--crit-soft) border-(--crit-line)'
                  }`}>
                    {discoveryStatus[serviceKey].status === 'discovering' && (
                      <>
                        <Loader2 className="w-4 h-4 text-(--accent) animate-spin flex-shrink-0" />
                        <div>
                          <p className="text-sm text-(--accent) font-medium">Discovering accounts...</p>
                          <p className="text-xs text-(--accent)/60 mt-0.5">Scanning for available accounts to sync</p>
                        </div>
                      </>
                    )}
                    {discoveryStatus[serviceKey].status === 'pending_selection' && (
                      <>
                        <BarChart3 className="w-4 h-4 text-(--accent) flex-shrink-0" />
                        <div className="flex-1">
                          <p className="text-sm text-(--accent) font-medium">
                            {discoveryStatus[serviceKey].accounts_found || 0} {serviceKey === 'ga4' ? 'propert' : 'account'}{discoveryStatus[serviceKey].accounts_found !== 1 ? (serviceKey === 'ga4' ? 'ies' : 's') : (serviceKey === 'ga4' ? 'y' : '')} found — select which to sync
                          </p>
                          <p className="text-xs text-(--accent)/60 mt-0.5">Choose the {serviceKey === 'ga4' ? 'properties' : 'accounts'} you want to connect</p>
                        </div>
                        <button
                          onClick={() => serviceKey === 'ga4' ? openGA4Picker(discoveryStatus[serviceKey].connection_id) : openAccountPicker(discoveryStatus[serviceKey].connection_id)}
                          className="px-3 py-1.5 text-xs font-medium text-(--accent) bg-(--accent-soft) hover:bg-(--accent-soft) border border-(--accent-line) rounded-lg transition-colors"
                        >
                          {serviceKey === 'ga4' ? 'Select Properties' : 'Select Accounts'}
                        </button>
                      </>
                    )}
                    {discoveryStatus[serviceKey].status === 'completed' && (
                      <>
                        <CheckCircle2 className="w-4 h-4 text-(--ok) flex-shrink-0" />
                        <div>
                          <p className="text-sm text-(--ok) font-medium">
                            Discovery complete — {discoveryStatus[serviceKey].accounts_found || 0} account{discoveryStatus[serviceKey].accounts_found !== 1 ? 's' : ''} found
                          </p>
                        </div>
                      </>
                    )}
                    {discoveryStatus[serviceKey].status === 'failed' && (
                      <>
                        <AlertCircle className="w-4 h-4 text-(--crit) flex-shrink-0" />
                        <div>
                          <p className="text-sm text-(--crit) font-medium">Account discovery failed</p>
                          {discoveryStatus[serviceKey].error && (
                            <p className="text-xs text-(--crit)/70 mt-0.5">{discoveryStatus[serviceKey].error}</p>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                </div>
              )}

              {/* Salesforce setup instructions (shown when not connected) */}
              {serviceKey === 'salesforce' && !hasConnections && (
                <div className="border-t border-(--hairline)">
                  <div className="mx-5 my-3 rounded-xl border border-(--hairline) overflow-hidden">
                    <button
                      onClick={() => setShowSalesforceInstructions(showSalesforceInstructions === 'salesforce' ? null : 'salesforce')}
                      className="w-full flex items-center justify-between p-3 bg-(--surface-2) hover:bg-(--surface-3) transition-colors"
                    >
                      <div className="flex items-center gap-2.5">
                        <HelpCircle className="w-4 h-4 text-(--accent)" />
                        <span className="text-sm font-medium text-(--ink-soft)">What you'll need before connecting</span>
                      </div>
                      <ChevronDown className={`w-4 h-4 text-(--ink-mute) transition-transform ${showSalesforceInstructions === 'salesforce' ? 'rotate-180' : ''}`} />
                    </button>

                    {showSalesforceInstructions === 'salesforce' && (
                      <div className="p-4 bg-(--surface) space-y-4">
                        <div className="space-y-1.5">
                          <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Before You Click Connect</p>
                          <div className="space-y-2.5">
                            {[
                              { step: 1, title: 'You need a Salesforce admin account', desc: <>OAuth connection requires <span className="text-(--ink)">System Administrator</span> or a profile with <span className="text-(--ink)">API Enabled</span> and <span className="text-(--ink)">Manage Connected Apps</span> permissions.</> },
                              { step: 2, title: 'Check your Salesforce edition', desc: <>API access is available on <span className="text-(--ink)">Enterprise</span>, <span className="text-(--ink)">Unlimited</span>, <span className="text-(--ink)">Developer</span>, and <span className="text-(--ink)">Performance</span> editions. Professional edition requires an API add-on.</> },
                              { step: 3, title: 'Know your environment', desc: <>We'll connect to your <span className="text-(--ink)">production</span> Salesforce org. If you use a sandbox, contact support for custom setup.</> },
                            ].map(({ step, title, desc }) => (
                              <div key={step} className="flex gap-2.5">
                                <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                                  <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                                </div>
                                <div className="flex-1 pt-0.5">
                                  <p className="text-xs text-(--ink) font-medium">{title}</p>
                                  <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>

                        <div className="space-y-1.5">
                          <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">How It Works</p>
                          <div className="space-y-2.5">
                            {[
                              { step: 4, title: 'Click Connect above', desc: <>You'll be redirected to Salesforce's login page to authorize ClarionLabs.</> },
                              { step: 5, title: 'Log in & approve access', desc: <>Sign in with your Salesforce admin credentials and click <span className="text-(--accent)">Allow</span> to grant read access to your leads, contacts, and opportunities.</> },
                              { step: 6, title: 'Automatic sync begins', desc: <>Once authorized, we'll automatically sync your Salesforce data. Tokens refresh automatically &mdash; no manual maintenance needed.</> },
                            ].map(({ step, title, desc }) => (
                              <div key={step} className="flex gap-2.5">
                                <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                                  <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                                </div>
                                <div className="flex-1 pt-0.5">
                                  <p className="text-xs text-(--ink) font-medium">{title}</p>
                                  <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>

                        <div className="p-2.5 bg-(--accent-soft) rounded-lg border border-(--accent-line)">
                          <p className="text-[11px] text-(--accent)/80">
                            <span className="font-medium">Note:</span> We only request read access to your Salesforce data. ClarionLabs will never create, modify, or delete records in your Salesforce org.
                          </p>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Salesforce field mapping banner (connected but not mapped) */}
              {serviceKey === 'salesforce' && hasConnections && (
                <SalesforceMappingBanner />
              )}

              {/* Connected accounts */}
              {hasConnections && (
                <div className="border-t border-(--hairline)">
                  {connections.map((conn, idx) => {
                    const isExpanded = expandedConnections.has(conn.id)
                    const hasAccounts = conn.discovered_accounts && conn.discovered_accounts.length > 0
                    const connLabel = conn.label || conn.account_name || conn.account_id || 'Connected'

                    return (
                      <div key={conn.id}>
                        {idx > 0 && <div className="mx-5 border-t border-(--hairline)" />}
                        <div className="px-5 py-3.5">
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0 flex-1">
                              {/* Connection name + health */}
                              <div className="flex items-center gap-2 mb-1">
                                <div className={`w-2 h-2 rounded-full flex-shrink-0 ${
                                  conn.healthy ? 'bg-(--ok)' : conn.connected ? 'bg-(--warn)' : 'bg-(--crit)'
                                }`} />
                                <span className="text-sm font-medium text-(--ink) truncate">
                                  {connLabel}
                                </span>
                              </div>

                              {/* Account ID + metadata row */}
                              <div className="flex items-center gap-2 ml-4 flex-wrap">
                                {conn.account_id && (
                                  <span className="text-[11px] font-mono text-(--ink-soft) bg-(--ink)/8 px-1.5 py-0.5 rounded border border-(--hairline)">
                                    {conn.account_id}
                                  </span>
                                )}
                                {conn.connected_at && (
                                  <span className="text-[11px] text-(--ink-mute)">
                                    {timeAgo(conn.connected_at)}
                                  </span>
                                )}
                                {hasAccounts && (
                                  <button
                                    onClick={() => toggleExpanded(conn.id)}
                                    className="inline-flex items-center gap-0.5 text-[11px] text-(--accent) hover:text-(--accent) transition-colors"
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
                                  <span className="text-[11px] text-(--crit) truncate max-w-[200px]">
                                    {conn.error_message}
                                  </span>
                                )}
                              </div>
                            </div>

                            {/* Actions */}
                            {(
                              <div className="flex items-center gap-1 flex-shrink-0">
                                <button
                                  onClick={() => handleConnect(serviceKey, conn.id)}
                                  disabled={connectingService === serviceKey}
                                  className="p-1.5 rounded-lg text-(--ink-mute) hover:text-(--ink-soft) hover:bg-(--surface-3) transition-colors disabled:opacity-40"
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
                                  className="p-1.5 rounded-lg text-(--ink-mute) hover:text-(--crit) hover:bg-(--crit-soft) transition-colors disabled:opacity-40"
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

                          {/* Expanded accounts list with MCC grouping */}
                          {isExpanded && hasAccounts && (() => {
                            const accounts = conn.discovered_accounts
                            const formatId = (id: string) => {
                              if (id.length === 10) return `${id.slice(0,3)}-${id.slice(3,6)}-${id.slice(6)}`
                              return id
                            }

                            // Group accounts by parent (MCC) for Google Ads
                            const isGoogleAds = conn.service === 'google_ads'
                            const mccGroups: Record<string, { name: string; accounts: typeof accounts }> = {}
                            const standaloneAccounts: typeof accounts = []

                            if (isGoogleAds) {
                              for (const acct of accounts) {
                                if (acct.parent_id && acct.parent_name) {
                                  if (!mccGroups[acct.parent_id]) {
                                    mccGroups[acct.parent_id] = { name: acct.parent_name, accounts: [] }
                                  }
                                  mccGroups[acct.parent_id].accounts.push(acct)
                                } else {
                                  standaloneAccounts.push(acct)
                                }
                              }
                            } else {
                              standaloneAccounts.push(...accounts)
                            }

                            const renderAccount = (acct: typeof accounts[0], indented = false) => (
                              <div key={acct.id} className={`flex items-center gap-2 py-1.5 text-xs group ${indented ? 'ml-4' : ''}`}>
                                <div className="w-1.5 h-1.5 rounded-full bg-(--ok)/60 flex-shrink-0" />
                                <span className="text-(--ink-soft) truncate">{acct.name || `Account ${acct.id}`}</span>
                                <span className="text-(--ink-mute) font-mono text-[10px] ml-auto flex-shrink-0">{formatId(acct.id)}</span>
                                <button
                                  onClick={() => handleDeactivateAccount(conn.service, acct.id, acct.name)}
                                  disabled={deactivatingAccountId === acct.id}
                                  className="p-0.5 rounded text-(--ink-mute) hover:text-(--crit) hover:bg-(--crit-soft) transition-colors opacity-0 group-hover:opacity-100 disabled:opacity-40 flex-shrink-0"
                                  title="Disconnect account"
                                >
                                  {deactivatingAccountId === acct.id ? (
                                    <Loader2 className="w-3 h-3 animate-spin" />
                                  ) : (
                                    <X className="w-3 h-3" />
                                  )}
                                </button>
                              </div>
                            )

                            return (
                              <div className="mt-3 ml-4 pl-3 border-l-2 border-(--hairline) space-y-0.5">
                                {/* MCC groups */}
                                {Object.entries(mccGroups).map(([mccId, group]) => (
                                  <div key={mccId}>
                                    <div className="flex items-center gap-2 py-1.5 text-xs">
                                      <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-(--accent-2-soft) text-(--accent-2)">MCC</span>
                                      <span className="text-(--ink-mute) font-medium">{group.name}</span>
                                      <span className="text-(--ink-mute) font-mono text-[10px]">{formatId(mccId)}</span>
                                    </div>
                                    {group.accounts.map(acct => renderAccount(acct, true))}
                                  </div>
                                ))}
                                {/* Standalone accounts */}
                                {standaloneAccounts.map(acct => renderAccount(acct, false))}
                              </div>
                            )
                          })()}
                        </div>
                      </div>
                    )
                  })}

                  {/* Meta Ads: Manage Pages + View Leads links */}
                  {serviceKey === 'meta_ads' && (
                    <div className="border-t border-(--hairline) px-5 py-2.5 flex items-center gap-4">
                      <button
                        onClick={() => navigate('/saas/meta-pages')}
                        className="flex items-center gap-1.5 text-xs text-(--accent-2) hover:text-(--accent-2) transition-colors"
                      >
                        <Settings className="w-3 h-3" />
                        Manage Pages
                      </button>
                      <button
                        onClick={() => navigate('/saas/meta?tab=leads')}
                        className="flex items-center gap-1.5 text-xs text-(--accent) hover:text-(--accent) transition-colors"
                      >
                        <Users className="w-3 h-3" />
                        View Leads
                      </button>
                    </div>
                  )}

                  {/* Add another connection */}
                  {(
                    <div className="border-t border-(--hairline) px-5 py-2.5">
                      <button
                        onClick={() => handleConnect(serviceKey)}
                        disabled={connectingService === serviceKey}
                        className="flex items-center gap-1.5 text-xs text-(--ink-mute) hover:text-(--accent) transition-colors disabled:opacity-40"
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
      <div className="mt-8 px-5 py-4 rounded-xl bg-(--surface-2) border border-(--hairline)">
        <p className="text-xs text-(--ink-mute) leading-relaxed">
          Connect multiple accounts per service. Meta Ads, Salesforce, and Google Ads use OAuth
          with auto-refreshing tokens. Meta Ads also supports System User tokens for advanced setups.
          Each connection can be reconnected or removed independently.
        </p>
      </div>

      {/* CTM Credentials Modal */}
      {showCTMModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
          <div className="w-full max-w-md mx-4 p-6 rounded-2xl bg-(--surface-2) border border-(--hairline) shadow-2xl">
            <div className="flex items-center gap-3 mb-5">
              <div className="p-2.5 rounded-xl bg-(--ok-soft)">
                <Phone className="w-5 h-5 text-(--ok)" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-(--ink)">
                  {ctmReconnectId ? 'Reconnect' : 'Connect'} CTM
                </h3>
                <p className="text-xs text-(--ink-mute)">Enter your API credentials</p>
              </div>
            </div>

            {/* Collapsible Instructions */}
            <div className="mb-5 rounded-xl border border-(--hairline) overflow-hidden">
              <button
                onClick={() => setShowCTMInstructions(!showCTMInstructions)}
                className="w-full flex items-center justify-between p-3.5 bg-(--surface-2) hover:bg-(--surface-3) transition-colors"
              >
                <div className="flex items-center gap-2.5">
                  <HelpCircle className="w-4 h-4 text-(--ok)" />
                  <span className="text-sm font-medium text-(--ink-soft)">How to get your API credentials</span>
                </div>
                <ChevronDown className={`w-4 h-4 text-(--ink-mute) transition-transform ${showCTMInstructions ? 'rotate-180' : ''}`} />
              </button>

              {showCTMInstructions && (
                <div className="p-4 bg-(--surface) space-y-4">
                  <a
                    href="https://app.calltrackingmetrics.com/accounts/edit#api"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2 px-4 py-2.5 bg-(--ok-soft) hover:bg-(--ok-soft) rounded-lg border border-(--ok-line) transition-colors text-sm"
                  >
                    <ExternalLink className="w-4 h-4 text-(--ok)" />
                    <span className="text-(--ok) font-medium">Open CTM API Settings</span>
                  </a>

                  <div className="space-y-1.5">
                    <p className="text-[10px] uppercase tracking-wider text-(--ok)/70 font-semibold">Step 1 &mdash; Access API Settings</p>
                    <div className="space-y-2.5">
                      {[
                        { step: 1, title: 'Log in to CallTrackingMetrics', desc: <>Go to <span className="text-(--ink)">app.calltrackingmetrics.com</span> and sign in with your admin account</> },
                        { step: 2, title: 'Open Account Settings', desc: <>Click your account name (top-right) &rarr; <span className="text-(--ink)">Settings</span> &rarr; <span className="text-(--ok)">API Integration</span></> },
                      ].map(({ step, title, desc }) => (
                        <div key={step} className="flex gap-2.5">
                          <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                            <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                          </div>
                          <div className="flex-1 pt-0.5">
                            <p className="text-xs text-(--ink) font-medium">{title}</p>
                            <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <p className="text-[10px] uppercase tracking-wider text-(--ok)/70 font-semibold">Step 2 &mdash; Get Your Credentials</p>
                    <div className="space-y-2.5">
                      {[
                        { step: 3, title: 'Find or generate API key & secret', desc: <>Your <span className="text-(--ink)">Access Key</span> and <span className="text-(--ink)">Secret Key</span> are shown on the API Integration page. If you don't see them, click <span className="text-(--ok)">Generate New API Key</span>.</> },
                        { step: 4, title: 'Copy your Account ID (optional)', desc: <>Your Account ID is shown at the top of the settings page. We'll auto-detect it if you leave it blank.</> },
                        { step: 5, title: 'Paste credentials below', desc: <>Copy the <span className="text-(--ink)">Access Key</span> into the API Key field and the <span className="text-(--ink)">Secret Key</span> into the API Secret field below.</> },
                      ].map(({ step, title, desc }) => (
                        <div key={step} className="flex gap-2.5">
                          <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                            <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                          </div>
                          <div className="flex-1 pt-0.5">
                            <p className="text-xs text-(--ink) font-medium">{title}</p>
                            <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="p-2.5 bg-(--warn-soft) rounded-lg border border-(--warn-line)">
                    <p className="text-[11px] text-(--warn)/80">
                      <span className="font-medium">Important:</span> You need an admin-level CTM account to access API settings. If you don't see the API tab, contact your CTM account administrator.
                    </p>
                  </div>
                </div>
              )}
            </div>

            <div className="space-y-3">
              <div>
                <label className="block text-xs font-medium text-(--ink-mute) mb-1.5">API Key</label>
                <input
                  type="text"
                  value={ctmApiKey}
                  onChange={e => setCtmApiKey(e.target.value)}
                  placeholder="Your CTM API key"
                  className="w-full px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-sm text-(--ink) placeholder:text-(--ink-mute) focus:border-(--accent) focus:ring-1 focus:ring-(--accent-line) transition-colors"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-(--ink-mute) mb-1.5">API Secret</label>
                <input
                  type="password"
                  value={ctmApiSecret}
                  onChange={e => setCtmApiSecret(e.target.value)}
                  placeholder="Your CTM API secret"
                  className="w-full px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-sm text-(--ink) placeholder:text-(--ink-mute) focus:border-(--accent) focus:ring-1 focus:ring-(--accent-line) transition-colors"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-(--ink-mute) mb-1.5">
                  Account ID <span className="text-(--ink-mute)">(optional — auto-detected if blank)</span>
                </label>
                <input
                  type="text"
                  value={ctmAccountId}
                  onChange={e => setCtmAccountId(e.target.value)}
                  placeholder="e.g. 12345"
                  className="w-full px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-sm text-(--ink) placeholder:text-(--ink-mute) focus:border-(--accent) focus:ring-1 focus:ring-(--accent-line) transition-colors"
                />
              </div>
            </div>

            <div className="flex gap-2.5 mt-5">
              <button
                className="flex-1 px-4 py-2.5 text-sm text-(--ink-mute) hover:text-(--ink) rounded-lg hover:bg-(--surface-3) transition-colors"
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

      {/* Meta Ads Connection Modal */}
      {showMetaModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 rounded-2xl bg-(--surface-2) border border-(--hairline) shadow-2xl">
            {/* Header */}
            <div className="flex items-center gap-3 mb-6">
              <div className="p-2.5 rounded-xl bg-(--accent-2-soft)">
                <LineChart className="w-6 h-6 text-(--accent-2)" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-(--ink)">
                  {metaReconnectId ? 'Reconnect' : 'Connect'} Meta Ads
                </h3>
                <p className="text-xs text-(--ink-mute)">Choose how to connect your Meta ad accounts</p>
              </div>
            </div>

            {/* Option Selector */}
            <div className="space-y-3 mb-5">
              {/* Option A: OAuth (Recommended) */}
              <button
                onClick={() => { setMetaConnectionMethod('oauth'); setShowMetaInstructions(false) }}
                className={`w-full text-left p-4 rounded-xl border-2 transition-all ${
                  metaConnectionMethod === 'oauth'
                    ? 'border-(--accent-2-line) bg-(--accent-2-soft)'
                    : 'border-(--hairline) bg-(--surface) hover:border-(--hairline-2)'
                }`}
              >
                <div className="flex items-start gap-3">
                  <div className={`mt-0.5 w-4 h-4 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                    metaConnectionMethod === 'oauth' ? 'border-(--accent-2)' : 'border-(--hairline-2)'
                  }`}>
                    {metaConnectionMethod === 'oauth' && (
                      <div className="w-2 h-2 rounded-full bg-(--accent-2)" />
                    )}
                  </div>
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-(--ink)">Sign in with Meta</span>
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-(--accent-2-soft) text-(--accent-2) border border-(--accent-2-line)">Recommended</span>
                    </div>
                    <p className="text-xs text-(--ink-mute) mt-1">
                      Authorize with your Meta account in one click. We'll automatically detect your ad accounts and keep the connection active. No manual setup required.
                    </p>
                    <div className="flex items-center gap-3 mt-2">
                      <span className="inline-flex items-center gap-1 text-[10px] text-(--ok)/80">
                        <CheckCircle2 className="w-3 h-3" /> Instant setup
                      </span>
                      <span className="inline-flex items-center gap-1 text-[10px] text-(--ok)/80">
                        <CheckCircle2 className="w-3 h-3" /> Auto-refreshing
                      </span>
                      <span className="inline-flex items-center gap-1 text-[10px] text-(--ok)/80">
                        <CheckCircle2 className="w-3 h-3" /> Self-service
                      </span>
                    </div>
                  </div>
                </div>
              </button>

              {/* Option B: System User Token (Advanced) */}
              <button
                onClick={() => setMetaConnectionMethod('token')}
                className={`w-full text-left p-4 rounded-xl border-2 transition-all ${
                  metaConnectionMethod === 'token'
                    ? 'border-(--accent-2-line) bg-(--accent-2-soft)'
                    : 'border-(--hairline) bg-(--surface) hover:border-(--hairline-2)'
                }`}
              >
                <div className="flex items-start gap-3">
                  <div className={`mt-0.5 w-4 h-4 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                    metaConnectionMethod === 'token' ? 'border-(--accent-2)' : 'border-(--hairline-2)'
                  }`}>
                    {metaConnectionMethod === 'token' && (
                      <div className="w-2 h-2 rounded-full bg-(--accent-2)" />
                    )}
                  </div>
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-(--ink)">System User Token</span>
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-(--surface-3) text-(--ink-mute) border border-(--hairline)">Advanced</span>
                    </div>
                    <p className="text-xs text-(--ink-mute) mt-1">
                      For organizations that need server-to-server access independent of any individual user account. Requires creating a Meta App, a System User in Business Manager, assigning ad accounts, and generating a permanent token manually.
                    </p>
                    <div className="flex items-center gap-3 mt-2">
                      <span className="inline-flex items-center gap-1 text-[10px] text-(--ink-mute)">
                        <Shield className="w-3 h-3" /> Non-expiring token
                      </span>
                      <span className="inline-flex items-center gap-1 text-[10px] text-(--ink-mute)">
                        <Users className="w-3 h-3" /> Not tied to a user
                      </span>
                    </div>
                  </div>
                </div>
              </button>
            </div>

            {/* OAuth Flow Content */}
            {metaConnectionMethod === 'oauth' && (
              <div className="space-y-4">
                <div className="p-3.5 bg-(--surface) rounded-xl border border-(--hairline)">
                  <p className="text-xs text-(--ink-mute) leading-relaxed">
                    You'll be redirected to Meta to sign in and grant ClarionLabs access to your ad accounts.
                    After authorizing, you'll select which accounts to sync. Your connection stays active automatically &mdash;
                    no token management needed.
                  </p>
                </div>

                {error && (
                  <div className="flex items-start gap-2 p-3 rounded-lg bg-(--crit-soft) border border-(--crit-line)">
                    <AlertCircle className="w-4 h-4 text-(--crit) flex-shrink-0" />
                    <p className="text-xs text-(--crit)">{error}</p>
                  </div>
                )}

                <div className="flex gap-2.5">
                  <button
                    className="flex-1 px-4 py-2.5 text-sm text-(--ink-mute) hover:text-(--ink) rounded-lg hover:bg-(--surface-3) transition-colors"
                    onClick={() => {
                      setShowMetaModal(false)
                      setMetaReconnectId(null)
                      setError(null)
                    }}
                  >
                    Cancel
                  </button>
                  <Button
                    variant="glow"
                    size="sm"
                    className="flex-1"
                    onClick={handleMetaOAuth}
                    disabled={metaConnecting}
                    isLoading={metaConnecting}
                  >
                    {metaConnecting ? 'Redirecting...' : 'Sign in with Meta'}
                  </Button>
                </div>
              </div>
            )}

            {/* System User Token Content */}
            {metaConnectionMethod === 'token' && (
              <div className="space-y-4">
                {/* Support recommendation */}
                <div className="p-3.5 bg-(--accent-2-soft) rounded-xl border border-(--accent-2-line)">
                  <div className="flex items-start gap-2.5">
                    <HelpCircle className="w-4 h-4 text-(--accent-2) flex-shrink-0 mt-0.5" />
                    <div>
                      <p className="text-xs text-(--accent-2) font-medium">Need help with this setup?</p>
                      <p className="text-xs text-(--ink-mute) mt-1 leading-relaxed">
                        The System User setup involves multiple steps in Meta Business Manager. We highly recommend reaching out to{' '}
                        <a href="mailto:support@clearpathtx.com" className="text-(--accent-2) hover:text-(--accent-2) underline underline-offset-2">
                          support@clearpathtx.com
                        </a>{' '}
                        to schedule an onboarding meeting where we'll walk you through each step.
                      </p>
                    </div>
                  </div>
                </div>

                {/* Why use System User */}
                <div className="p-3.5 bg-(--surface) rounded-xl border border-(--hairline)">
                  <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold mb-2">Why choose a System User?</p>
                  <ul className="space-y-1.5">
                    <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                      <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                      Token is not tied to any individual's Meta account &mdash; no disruption if someone leaves the organization
                    </li>
                    <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                      <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                      Non-expiring token eliminates any need for periodic re-authorization
                    </li>
                    <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                      <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                      Granular control over exactly which ad accounts and permissions are assigned
                    </li>
                    <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                      <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                      Preferred for organizations with strict security policies around service accounts
                    </li>
                  </ul>
                </div>

                {/* Collapsible Instructions */}
                <div className="rounded-xl border border-(--hairline) overflow-hidden">
                  <button
                    onClick={() => setShowMetaInstructions(!showMetaInstructions)}
                    className="w-full flex items-center justify-between p-3.5 bg-(--surface-2) hover:bg-(--surface-3) transition-colors"
                  >
                    <div className="flex items-center gap-2.5">
                      <HelpCircle className="w-4 h-4 text-(--accent)" />
                      <span className="text-sm font-medium text-(--ink-soft)">Step-by-step setup guide</span>
                    </div>
                    <ChevronDown className={`w-4 h-4 text-(--ink-mute) transition-transform ${showMetaInstructions ? 'rotate-180' : ''}`} />
                  </button>

                  {showMetaInstructions && (
                    <div className="p-4 bg-(--surface) space-y-4">
                      {/* Prerequisite: Create a Meta App */}
                      <div className="space-y-1.5">
                        <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Prerequisite &mdash; Create a Meta App</p>
                        <div className="space-y-2.5">
                          {[
                            { step: 1, icon: <ExternalLink className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Create a Meta App', desc: <>Go to <a href="https://developers.facebook.com/apps/" target="_blank" rel="noopener noreferrer" className="text-(--accent) hover:text-(--accent) underline underline-offset-2">developers.facebook.com/apps</a>, click <span className="text-(--accent)">Create App</span>, and select all <span className="text-(--ink)">Marketing API</span> use cases during setup.</> },
                            { step: 2, icon: <Settings className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Complete all required actions', desc: <>After the app is created, go to the app <span className="text-(--ink)">Homepage</span>. Complete all required actions listed there before proceeding.</> },
                            { step: 3, icon: <ExternalLink className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Add a Privacy Policy URL', desc: <>Go to <span className="text-(--ink)">Settings &rarr; Basic</span>. Add your website's privacy policy URL in the <span className="text-(--ink)">Privacy Policy URL</span> field. This is required before publishing.</> },
                            { step: 4, icon: <CheckCircle2 className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Publish the app', desc: <>Once all required actions are complete and the privacy policy is set, publish the app to make it <span className="text-(--ok) font-medium">Live</span>.</> },
                          ].map(({ step, icon, title, desc }) => (
                            <div key={step} className="flex gap-2.5">
                              <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                                <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                              </div>
                              <div className="flex-1 pt-0.5">
                                <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                                <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Section 1: Create System User */}
                      <div className="space-y-1.5">
                        <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Step 1 &mdash; Create a System User</p>
                        <a
                          href="https://business.facebook.com/settings/system-users"
                          target="_blank"
                          rel="noopener noreferrer"
                          className="flex items-center gap-2 px-4 py-2.5 bg-(--accent-2-soft) hover:bg-(--accent-2-soft) rounded-lg border border-(--accent-2-line) transition-colors text-sm"
                        >
                          <ExternalLink className="w-4 h-4 text-(--accent-2)" />
                          <span className="text-(--accent-2) font-medium">Open Meta Business Settings &rarr; System Users</span>
                        </a>
                        <div className="space-y-2.5 mt-2">
                          {[
                            { step: 5, icon: <Settings className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Go to Business Settings', desc: <>In Meta Business Suite, click <span className="text-(--ink)">Settings</span> (gear icon) &rarr; <span className="text-(--ink)">Business Settings</span></> },
                            { step: 6, icon: <Users className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Open System Users', desc: <>In the left sidebar under <span className="text-(--ink)">Users</span>, click <span className="text-(--accent)">System Users</span></> },
                            { step: 7, icon: <Key className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Create a new System User', desc: <>Click <span className="text-(--accent)">Add</span>. Name it <span className="text-(--ink)">"ClarionLabs"</span> and set the role to <span className="text-(--ink)">Admin</span>. Click <span className="text-(--accent)">Create System User</span>.</> },
                          ].map(({ step, icon, title, desc }) => (
                            <div key={step} className="flex gap-2.5">
                              <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                                <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                              </div>
                              <div className="flex-1 pt-0.5">
                                <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                                <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Section 2: Assign Ad Accounts */}
                      <div className="space-y-1.5">
                        <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Step 2 &mdash; Assign Ad Accounts & Request Access</p>
                        <div className="space-y-2.5">
                          {[
                            { step: 8, icon: <Shield className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Add Assets to System User', desc: <>Click the <span className="text-(--accent)">Add Assets</span> button on your new System User.</> },
                            { step: 9, icon: <Users className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Select all Ad Accounts', desc: <>Choose <span className="text-(--ink)">Ad Accounts</span> from the asset type list. Select <span className="text-(--ink)">every ad account</span> you want to track, then toggle on <span className="text-(--ink)">Full Control</span> for each.</> },
                            { step: 10, icon: <CheckCircle2 className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Save & request approval', desc: <>Click <span className="text-(--accent)">Save Changes</span>. If your Business Manager requires approval, another admin will need to accept the System User's access request.</> },
                          ].map(({ step, icon, title, desc }) => (
                            <div key={step} className="flex gap-2.5">
                              <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                                <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                              </div>
                              <div className="flex-1 pt-0.5">
                                <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                                <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>

                      {/* Section 3: Generate Token */}
                      <div className="space-y-1.5">
                        <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Step 3 &mdash; Generate a Permanent Token</p>
                        <div className="space-y-2.5">
                          {[
                            { step: 11, icon: <Key className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Generate token', desc: <>Click <span className="text-(--accent)">Generate New Token</span> on the System User page. Select the app you created in the prerequisite step from the dropdown.</> },
                            { step: 12, icon: <Shield className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Select permissions', desc: <>Check these permissions: <span className="text-(--ink)">ads_read</span>, <span className="text-(--ink)">ads_management</span>, <span className="text-(--ink)">business_management</span>, and <span className="text-(--ink)">read_insights</span>.</> },
                          ].map(({ step, icon, title, desc }) => (
                            <div key={step} className="flex gap-2.5">
                              <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                                <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                              </div>
                              <div className="flex-1 pt-0.5">
                                <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                                <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                              </div>
                            </div>
                          ))}

                          <div className="flex gap-2.5">
                            <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--ok-soft) flex items-center justify-center">
                              <span className="text-[10px] font-bold text-(--ok)">13</span>
                            </div>
                            <div className="flex-1 pt-0.5">
                              <div className="flex items-center gap-1.5">
                                <Clock className="w-3.5 h-3.5 text-(--ok)" />
                                <p className="text-xs text-(--ok) font-medium">Set expiration to "Never"</p>
                              </div>
                              <p className="text-xs text-(--ink-mute) mt-0.5">
                                In the token expiration dropdown, select <span className="text-(--ok) font-medium">"Never"</span>. This ensures your connection stays active permanently.
                              </p>
                            </div>
                          </div>

                          <div className="flex gap-2.5">
                            <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                              <span className="text-[10px] font-bold text-(--ink-mute)">14</span>
                            </div>
                            <div className="flex-1 pt-0.5">
                              <div className="flex items-center gap-1.5">
                                <Copy className="w-3.5 h-3.5 text-(--ink-mute)" />
                                <p className="text-xs text-(--ink) font-medium">Copy token & paste below</p>
                              </div>
                              <p className="text-xs text-(--ink-mute) mt-0.5">
                                Click <span className="text-(--accent)">Generate Token</span>, then copy the token immediately &mdash; you won't be able to see it again.
                              </p>
                            </div>
                          </div>
                        </div>
                      </div>

                      <div className="p-2.5 bg-(--warn-soft) rounded-lg border border-(--warn-line)">
                        <p className="text-[11px] text-(--warn)/80">
                          <span className="font-medium">Important:</span> Make sure you assign <span className="text-(--ink)">all</span> the ad accounts you want to track before generating the token. The token only has access to accounts assigned to the System User.
                        </p>
                      </div>
                    </div>
                  )}
                </div>

                {/* Token Input */}
                <div>
                  <label className="block text-xs font-medium text-(--ink-mute) mb-1.5">System User Token</label>
                  <textarea
                    value={metaToken}
                    onChange={e => setMetaToken(e.target.value)}
                    placeholder="Paste your System User access token..."
                    rows={3}
                    className="w-full px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-sm text-(--ink) placeholder:text-(--ink-mute) focus:border-(--accent) focus:ring-1 focus:ring-(--accent-line) font-mono transition-colors"
                  />
                  {metaToken && (
                    <p className="text-[11px] text-(--ok)/80 mt-1 flex items-center gap-1">
                      <CheckCircle2 className="w-3 h-3" />
                      Token entered ({metaToken.length} chars)
                    </p>
                  )}
                </div>

                {error && (
                  <div className="flex items-start gap-2 p-3 rounded-lg bg-(--crit-soft) border border-(--crit-line)">
                    <AlertCircle className="w-4 h-4 text-(--crit) flex-shrink-0" />
                    <p className="text-xs text-(--crit)">{error}</p>
                  </div>
                )}

                <div className="flex gap-2.5">
                  <button
                    className="flex-1 px-4 py-2.5 text-sm text-(--ink-mute) hover:text-(--ink) rounded-lg hover:bg-(--surface-3) transition-colors"
                    onClick={() => {
                      setShowMetaModal(false)
                      setMetaToken('')
                      setMetaReconnectId(null)
                      setError(null)
                      setShowMetaInstructions(false)
                    }}
                  >
                    Cancel
                  </button>
                  <Button
                    variant="glow"
                    size="sm"
                    className="flex-1"
                    onClick={handleMetaTokenConnect}
                    disabled={!metaToken || metaConnecting}
                    isLoading={metaConnecting}
                  >
                    {metaConnecting ? 'Verifying...' : metaReconnectId ? 'Reconnect' : 'Connect Meta Ads'}
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Google Ads Account Picker Modal */}
      {showAccountPicker && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="w-full max-w-lg max-h-[80vh] flex flex-col p-6 rounded-2xl bg-(--surface-2) border border-(--hairline) shadow-2xl">
            {/* Header */}
            <div className="flex items-center gap-3 mb-5">
              <div className="p-2.5 rounded-xl bg-(--accent-soft)">
                <BarChart3 className="w-5 h-5 text-(--accent)" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-(--ink)">Select Google Ads Accounts</h3>
                <p className="text-xs text-(--ink-mute)">Choose which accounts to sync data from</p>
              </div>
            </div>

            {/* Account list — grouped by MCC / Standalone */}
            <div className="flex-1 overflow-y-auto space-y-1.5 mb-5">
              {discoveredGoogleAdsAccounts.length === 0 ? (
                <div className="text-center py-8">
                  <p className="text-sm text-(--ink-mute)">No accounts discovered</p>
                </div>
              ) : (() => {
                // Group accounts: MCC headers + their children, then standalone
                const mccAccounts = discoveredGoogleAdsAccounts.filter(a => a.is_manager_account)
                const standaloneAccounts = discoveredGoogleAdsAccounts.filter(a => !a.is_manager_account && a.access_level === 'standalone')
                const selectableAccounts = discoveredGoogleAdsAccounts.filter(a => !a.is_manager_account)
                const getChildrenForMcc = (mccId: number) =>
                  discoveredGoogleAdsAccounts.filter(a => a.access_level === `mcc_child:${mccId}`)

                const renderAccountRow = (acct: DiscoveredGoogleAdsAccount, indent = false) => {
                  const isSelected = selectedAccountIds.has(acct.customer_id)
                  return (
                    <button
                      key={acct.customer_id}
                      onClick={() => toggleAccountSelection(acct.customer_id)}
                      className={`w-full flex items-center gap-3 p-3 rounded-xl border-2 transition-all text-left ${indent ? 'ml-4' : ''} ${
                        isSelected
                          ? 'border-(--accent-line) bg-(--accent-soft)'
                          : 'border-(--hairline) bg-(--surface) hover:border-(--hairline-2)'
                      }`}
                    >
                      <div className={`w-5 h-5 rounded flex-shrink-0 flex items-center justify-center border-2 transition-colors ${
                        isSelected ? 'bg-(--accent) border-(--accent)' : 'border-(--hairline-2) bg-transparent'
                      }`}>
                        {isSelected && <CheckCircle2 className="w-3.5 h-3.5 text-(--ink)" />}
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-(--ink) truncate">
                          {acct.customer_name || `Account ${acct.customer_id}`}
                        </p>
                        <p className="text-[11px] font-mono text-(--ink-mute) mt-0.5">
                          {String(acct.customer_id).replace(/(\d{3})(\d{3})(\d{4})/, '$1-$2-$3')}
                        </p>
                      </div>
                    </button>
                  )
                }

                return (
                  <>
                    {/* Select all / none */}
                    <div className="flex items-center justify-between mb-3 pb-3 border-b border-(--hairline)">
                      <span className="text-xs text-(--ink-mute)">
                        {selectedAccountIds.size} of {selectableAccounts.length} selected
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setSelectedAccountIds(new Set(selectableAccounts.map(a => a.customer_id)))}
                          className="text-xs text-(--accent) hover:text-(--accent) transition-colors"
                        >
                          Select all
                        </button>
                        <span className="text-(--ink-mute)">|</span>
                        <button
                          onClick={() => setSelectedAccountIds(new Set())}
                          className="text-xs text-(--ink-mute) hover:text-(--ink-mute) transition-colors"
                        >
                          Clear
                        </button>
                      </div>
                    </div>

                    {/* MCC groups */}
                    {mccAccounts.map(mcc => {
                      const children = getChildrenForMcc(mcc.customer_id)
                      return (
                        <div key={mcc.customer_id} className="space-y-1.5">
                          {/* MCC header */}
                          <div className="flex items-center gap-2 px-3 py-2">
                            <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-(--accent-2-soft) text-(--accent-2) border border-(--accent-2-line)">
                              MCC
                            </span>
                            <span className="text-xs font-medium text-(--ink-soft)">
                              {mcc.customer_name || `Manager ${mcc.customer_id}`}
                            </span>
                            <span className="text-[10px] font-mono text-(--ink-mute)">
                              {String(mcc.customer_id).replace(/(\d{3})(\d{3})(\d{4})/, '$1-$2-$3')}
                            </span>
                            <span className="text-[10px] text-(--ink-mute) ml-auto">
                              {children.length} account{children.length !== 1 ? 's' : ''}
                            </span>
                          </div>
                          {/* Child accounts */}
                          {children.map(acct => renderAccountRow(acct, true))}
                          {children.length === 0 && (
                            <p className="text-xs text-(--ink-mute) ml-7 py-1">No child accounts found</p>
                          )}
                        </div>
                      )
                    })}

                    {/* Standalone accounts */}
                    {standaloneAccounts.length > 0 && (
                      <div className="space-y-1.5">
                        {mccAccounts.length > 0 && (
                          <div className="flex items-center gap-2 px-3 py-2 mt-2">
                            <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-(--ok-soft) text-(--ok) border border-(--ok-line)">
                              Standalone
                            </span>
                            <span className="text-xs font-medium text-(--ink-soft)">
                              Direct access accounts
                            </span>
                            <span className="text-[10px] text-(--ink-mute) ml-auto">
                              {standaloneAccounts.length} account{standaloneAccounts.length !== 1 ? 's' : ''}
                            </span>
                          </div>
                        )}
                        {standaloneAccounts.map(acct => renderAccountRow(acct, mccAccounts.length > 0))}
                      </div>
                    )}
                  </>
                )
              })()}
            </div>

            {/* Actions */}
            <div className="flex gap-2.5">
              <button
                className="flex-1 px-4 py-2.5 text-sm text-(--ink-mute) hover:text-(--ink) rounded-lg hover:bg-(--surface-3) transition-colors"
                onClick={() => {
                  setShowAccountPicker(false)
                  setDiscoveredGoogleAdsAccounts([])
                  setSelectedAccountIds(new Set())
                }}
              >
                Cancel
              </button>
              <Button
                variant="glow"
                size="sm"
                className="flex-1"
                onClick={handleActivateAccounts}
                disabled={selectedAccountIds.size === 0 || activatingAccounts}
                isLoading={activatingAccounts}
              >
                {activatingAccounts ? 'Activating...' : `Activate ${selectedAccountIds.size} Account${selectedAccountIds.size !== 1 ? 's' : ''}`}
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* GA4 Property Picker Modal */}
      {showGA4Picker && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="w-full max-w-lg max-h-[80vh] flex flex-col p-6 rounded-2xl bg-(--surface-2) border border-(--hairline) shadow-2xl">
            {/* Header */}
            <div className="flex items-center gap-3 mb-5">
              <div className="p-2.5 rounded-xl bg-(--accent-soft)">
                <BarChart3 className="w-5 h-5 text-(--accent)" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-(--ink)">Select GA4 Properties</h3>
                <p className="text-xs text-(--ink-mute)">Choose which properties to sync data from</p>
              </div>
            </div>

            {/* Property list — grouped by GA4 account */}
            <div className="flex-1 overflow-y-auto space-y-1.5 mb-5">
              {discoveredGA4Properties.length === 0 ? (
                <div className="text-center py-8">
                  <p className="text-sm text-(--ink-mute)">No properties discovered</p>
                </div>
              ) : (() => {
                // Group properties by account_id
                const groupedByAccount = new Map<string, DiscoveredGA4Property[]>()
                for (const prop of discoveredGA4Properties) {
                  const key = prop.account_id || 'unknown'
                  if (!groupedByAccount.has(key)) groupedByAccount.set(key, [])
                  groupedByAccount.get(key)!.push(prop)
                }

                const renderPropertyRow = (prop: DiscoveredGA4Property, indent = false) => {
                  const isSelected = selectedGA4PropertyIds.has(prop.property_id)
                  return (
                    <button
                      key={prop.property_id}
                      onClick={() => toggleGA4PropertySelection(prop.property_id)}
                      className={`w-full flex items-center gap-3 p-3 rounded-xl border-2 transition-all text-left ${indent ? 'ml-4' : ''} ${
                        isSelected
                          ? 'border-(--accent-line) bg-(--accent-soft)'
                          : 'border-(--hairline) bg-(--surface) hover:border-(--hairline-2)'
                      }`}
                    >
                      <div className={`w-5 h-5 rounded flex-shrink-0 flex items-center justify-center border-2 transition-colors ${
                        isSelected ? 'bg-(--accent) border-(--accent)' : 'border-(--hairline-2) bg-transparent'
                      }`}>
                        {isSelected && <CheckCircle2 className="w-3.5 h-3.5 text-(--ink)" />}
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-(--ink) truncate">
                          {prop.property_name || `Property ${prop.property_id}`}
                        </p>
                        <p className="text-[11px] font-mono text-(--ink-mute) mt-0.5">
                          {prop.property_id}
                        </p>
                      </div>
                    </button>
                  )
                }

                return (
                  <>
                    {/* Select all / none */}
                    <div className="flex items-center justify-between mb-3 pb-3 border-b border-(--hairline)">
                      <span className="text-xs text-(--ink-mute)">
                        {selectedGA4PropertyIds.size} of {discoveredGA4Properties.length} selected
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => setSelectedGA4PropertyIds(new Set(discoveredGA4Properties.map(p => p.property_id)))}
                          className="text-xs text-(--accent) hover:text-(--accent) transition-colors"
                        >
                          Select all
                        </button>
                        <span className="text-(--ink-mute)">|</span>
                        <button
                          onClick={() => setSelectedGA4PropertyIds(new Set())}
                          className="text-xs text-(--ink-mute) hover:text-(--ink-mute) transition-colors"
                        >
                          Clear
                        </button>
                      </div>
                    </div>

                    {/* Account groups */}
                    {Array.from(groupedByAccount.entries()).map(([accountId, properties]) => {
                      const accountName = properties[0]?.account_name || `Account ${accountId}`
                      const showGroupHeader = groupedByAccount.size > 1
                      return (
                        <div key={accountId} className="space-y-1.5">
                          {showGroupHeader && (
                            <div className="flex items-center gap-2 px-3 py-2">
                              <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-(--accent-soft) text-(--accent) border border-(--accent-line)">
                                Account
                              </span>
                              <span className="text-xs font-medium text-(--ink-soft)">
                                {accountName}
                              </span>
                              <span className="text-[10px] text-(--ink-mute) ml-auto">
                                {properties.length} propert{properties.length !== 1 ? 'ies' : 'y'}
                              </span>
                            </div>
                          )}
                          {properties.map(prop => renderPropertyRow(prop, showGroupHeader))}
                        </div>
                      )
                    })}
                  </>
                )
              })()}
            </div>

            {/* Actions */}
            <div className="flex gap-2.5">
              <button
                className="flex-1 px-4 py-2.5 text-sm text-(--ink-mute) hover:text-(--ink) rounded-lg hover:bg-(--surface-3) transition-colors"
                onClick={() => {
                  setShowGA4Picker(false)
                  setDiscoveredGA4Properties([])
                  setSelectedGA4PropertyIds(new Set())
                }}
              >
                Cancel
              </button>
              <Button
                variant="glow"
                size="sm"
                className="flex-1"
                onClick={handleActivateGA4Properties}
                disabled={selectedGA4PropertyIds.size === 0 || activatingGA4Properties}
                isLoading={activatingGA4Properties}
              >
                {activatingGA4Properties ? 'Activating...' : `Activate ${selectedGA4PropertyIds.size} Propert${selectedGA4PropertyIds.size !== 1 ? 'ies' : 'y'}`}
              </Button>
            </div>
          </div>
        </div>
      )}

      <ConfirmationModal
        isOpen={confirmModal !== null}
        onClose={() => {
          if (!confirmLoading) setConfirmModal(null)
        }}
        onConfirm={runConfirm}
        title={confirmModal?.title ?? ''}
        message={confirmModal?.message ?? ''}
        confirmText={confirmModal?.confirmText}
        isDestructive={confirmModal?.isDestructive}
        isLoading={confirmLoading}
      />
    </>
  )
}

/**
 * Banner shown on SF connection card when connected but field mapping incomplete.
 */
const SalesforceMappingBanner = () => {
  const navigate = useNavigate()
  const [status, setStatus] = useState<{ completed_at: string | null; missing_required_fields: string[] } | null>(null)

  useEffect(() => {
    saasApi.getSalesforceMappingStatus().then(setStatus).catch(() => {})
  }, [])

  if (!status) return null
  const isComplete = status.completed_at !== null

  return (
    <div className="border-t border-(--hairline) px-5 py-3">
      {isComplete ? (
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs text-(--ink-mute)">
            <CheckCircle2 className="w-3.5 h-3.5 text-(--ok)" />
            <span>Field mapping configured</span>
          </div>
          <button
            onClick={() => navigate('/saas/settings?tab=mappings')}
            className="text-xs text-(--accent) hover:text-(--accent) transition-colors"
          >
            Reconfigure
          </button>
        </div>
      ) : (
        <div className="flex items-start gap-3 p-3 rounded-lg bg-(--warn-soft) border border-(--warn-line)">
          <AlertCircle className="w-4 h-4 text-(--warn) shrink-0 mt-0.5" />
          <div className="flex-1 min-w-0">
            <p className="text-xs font-medium text-(--warn)">Field mapping required</p>
            <p className="text-[11px] text-(--warn)/50 mt-0.5">
              Map your Salesforce fields to enable accurate call matching and lead tracking.
            </p>
          </div>
          <button
            onClick={() => navigate('/saas/settings?tab=mappings')}
            className="shrink-0 px-2.5 py-1 text-xs font-medium bg-(--warn-soft) text-(--warn) rounded-lg border border-(--warn-line) hover:bg-(--warn-soft) transition-colors"
          >
            Configure
          </button>
        </div>
      )}
    </div>
  )
}

/**
 * Full-page connections view (standalone /saas/connections route)
 */
export const SaaSConnections = () => {
  const navigate = useNavigate()
  const [showTour, setShowTour] = useState(false)

  const handleTourCompleted = useCallback((tourId: string) => {
    saasApi.markTourCompleted(tourId).catch(() => {})
  }, [])

  return (
    <div className="min-h-screen bg-(--surface)">
      {/* Product Tour */}
      {showTour && (
        <ProductTour
          steps={getConnectionsTourSteps()}
          tourId="connections"
          onComplete={() => setShowTour(false)}
          onDismiss={() => setShowTour(false)}
          onTourCompleted={handleTourCompleted}
        />
      )}

      <div className="border-b border-(--hairline) bg-(--surface) backdrop-blur-md sticky top-0 z-10">
        <div className="max-w-3xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <button
                onClick={() => navigate('/saas/dashboard')}
                className="p-1.5 rounded-lg hover:bg-(--surface-2) transition-colors"
              >
                <ArrowLeft className="w-5 h-5 text-(--ink-mute)" />
              </button>
              <div>
                <h1 className="text-lg font-semibold text-(--ink)">Connections</h1>
                <p className="text-xs text-(--ink-mute)">Manage your marketing platform connections</p>
              </div>
            </div>
            <SaaSProfileButton onStartTour={() => setShowTour(true)} />
          </div>
        </div>
      </div>

      <div className="max-w-3xl mx-auto px-6 py-8">
        <ConnectionsPanel />
      </div>
    </div>
  )
}
