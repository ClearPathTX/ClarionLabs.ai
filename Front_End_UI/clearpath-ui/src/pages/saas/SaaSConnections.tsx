import { useEffect, useState, useRef } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ConfirmationModal } from '../../components/ui/ConfirmationModal'
import { saasApi } from '../../services/saasApi'
import type { ConnectionStatus, ServiceConnectionDetail, DiscoveryPlatformStatus, DiscoveredGoogleAdsAccount, DiscoveredGA4Property } from '../../services/saasApi'
import {
  CheckCircle2,
  Trash2,
  RefreshCw,
  BarChart3,
  AlertCircle,
  Loader2,
  ChevronDown,
  ChevronRight,
  Settings,
  Users,
  HelpCircle,
  Plus,
  X,
} from 'lucide-react'
import { AccountPicker } from '../../components/saas/AccountPicker'
import { CTMCredentialsModal } from '../../components/saas/CTMCredentialsModal'
import { MetaConnectModal } from '../../components/saas/MetaConnectModal'
import { FONT } from '../../lib/clarion-tokens'

// Service metadata
const SERVICE_META: Record<string, {
  name: string
  icon: React.ReactNode
  color: string
  bgColor: string
  borderColor: string
  description: string
  connectionType: 'oauth' | 'api_key' | 'token' | 'custom'
  oauthService?: 'google-ads' | 'ga4' | 'meta-ads' | 'salesforce'
}> = {
  google_ads: {
    name: 'Google Ads',
    icon: <img src="/brand/google-ads.svg" alt="" width={22} height={22} />,
    color: 'text-(--accent)',
    bgColor: 'bg-(--accent-soft)',
    borderColor: 'border-(--accent-line)',
    description: 'MCC & individual accounts',
    connectionType: 'oauth',
    oauthService: 'google-ads',
  },
  ga4: {
    name: 'Google Analytics 4',
    icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <rect x="14" y="3" width="6" height="18" rx="2" />
        <rect x="9" y="10" width="6" height="11" rx="2" />
        <rect x="4" y="15" width="6" height="6" rx="2" />
      </svg>
    ),
    color: 'text-(--warn)',
    bgColor: 'bg-(--warn-soft)',
    borderColor: 'border-(--warn-line)',
    description: 'Web analytics & properties',
    connectionType: 'oauth',
    oauthService: 'ga4',
  },
  meta_ads: {
    name: 'Meta Ads',
    icon: <img src="/brand/meta.svg" alt="" width={22} height={22} />,
    color: 'text-(--accent-2)',
    bgColor: 'bg-(--accent-2-soft)',
    borderColor: 'border-(--accent-2-line)',
    description: 'Facebook & Instagram Ads',
    connectionType: 'oauth',
    oauthService: 'meta-ads',
  },
  ctm: {
    name: 'CTM Analytics Sync',
    icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M5 4h4l2 5-3 2a11 11 0 0 0 5 5l2-3 5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z" />
      </svg>
    ),
    color: 'text-(--ok)',
    bgColor: 'bg-(--ok-soft)',
    borderColor: 'border-(--ok-line)',
    description: 'Historical call data for dashboards & reporting',
    connectionType: 'api_key',
  },
  ctm_webhook: {
    name: 'CTM → CRM Lead Capture',
    icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z" />
      </svg>
    ),
    color: 'text-(--accent)',
    bgColor: 'bg-(--accent-soft)',
    borderColor: 'border-(--accent-line)',
    description: 'Real-time calls & forms into your CRM as leads',
    connectionType: 'custom',
  },
  salesforce: {
    name: 'Salesforce',
    icon: (
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none"
        stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        <path d="M5 14a4 4 0 0 1 4-4 5 5 0 0 1 9 0 4 4 0 1 1 .5 8H6a3 3 0 0 1-1-5.8" />
      </svg>
    ),
    color: 'text-(--accent)',
    bgColor: 'bg-(--accent-soft)',
    borderColor: 'border-(--accent-line)',
    description: 'CRM, leads & opportunities',
    connectionType: 'oauth',
    oauthService: 'salesforce',
  },
}

/* Service grouping for the connections page — splits the service tiles into
 * mono-eyebrow sections so the page reads as "what type of data" first,
 * "which provider" second. Same vocabulary as the auth design system. */
const SERVICE_GROUPS: { eyebrow: string; services: string[] }[] = [
  { eyebrow: 'AD PLATFORMS',         services: ['google_ads', 'meta_ads'] },
  { eyebrow: 'WEB ANALYTICS',        services: ['ga4'] },
  { eyebrow: 'CALL TRACKING',        services: ['ctm', 'ctm_webhook'] },
  { eyebrow: 'CRM & ATTRIBUTION',    services: ['salesforce'] },
]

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
  // showMetaInstructions + metaConnectionMethod moved into MetaConnectModal as internal state
  // showCTMInstructions moved to CTMCredentialsModal (modal owns its own state)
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

    // Any settings-initiated connect should not honor a leftover registration
    // return URL — clearing here covers the case where a user abandoned
    // /saas/register after kicking off Meta OAuth, then later returned to
    // Settings to connect a different service.
    try { localStorage.removeItem('meta_oauth_return') } catch { /* noop */ }

    if (meta.connectionType === 'api_key') {
      setCtmReconnectId(connectionId || null)
      setShowCTMModal(true)
      return
    }

    // Meta Ads: show the modal with OAuth + System User options
    if (service === 'meta_ads') {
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

    // Clear any stale meta_oauth_return left over from a previous registration
    // flow. Settings-initiated OAuth should always fall back to
    // /saas/settings?tab=connections, never bounce back to /saas/register.
    try { localStorage.removeItem('meta_oauth_return') } catch { /* noop */ }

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

      {/* Services — grouped by category with mono eyebrow dividers.
          The data-tour anchors are preserved by tracking a global service
          index across all groups (the very first service tile gets
          `connections-health` if it has connections). */}
      <div className="space-y-6" data-tour="connections-services">
        {(() => {
          let globalIdx = 0
          return SERVICE_GROUPS.map((group) => (
            <section key={group.eyebrow}>
              <div
                className="mb-3 flex items-center gap-3"
                style={{
                  fontFamily: FONT.mono,
                  fontSize: 10, fontWeight: 700, letterSpacing: '0.20em',
                  textTransform: 'uppercase', color: 'var(--ink-mute)',
                }}
              >
                <span>{group.eyebrow}</span>
                <span className="flex-1 h-px bg-(--hairline)" />
              </div>
              <div className="space-y-4">
                {group.services.map((serviceKey) => {
                  const serviceIdx = globalIdx++
                  const meta = SERVICE_META[serviceKey]
                  const connections = getConnectionsByService(serviceKey)
                  const hasConnections = connections.length > 0

                  {/* Custom connection type (CTM → CRM) — self-contained card linking to dedicated page */}
                  if (meta.connectionType === 'custom') {
                    return (
                      <div
                        key={serviceKey}
                        className="rounded-2xl border border-(--hairline) bg-(--surface) shadow-(--shadow-card) overflow-hidden transition-all hover:border-(--hairline-2)"
                      >
                        <div className="flex items-center gap-4 px-5 py-5">
                          <div className={`relative flex items-center justify-center w-12 h-12 rounded-xl ${meta.bgColor} ${meta.color} ring-1 ring-(--hairline)`}>
                            {meta.icon}
                          </div>
                          <div className="flex-1 min-w-0">
                            <h3 className="font-semibold text-(--ink) text-[16px] tracking-tight">{meta.name}</h3>
                            <p className="text-[13px] text-(--ink-soft) mt-1 leading-snug">{meta.description}</p>
                          </div>
                          <a
                            href="/saas/ctm-integration"
                            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-(--accent) hover:opacity-90 text-(--accent-ink) shadow-sm transition-all"
                            style={{
                              fontFamily: FONT.sans, fontSize: 12.5, fontWeight: 600,
                              letterSpacing: '-0.005em',
                            }}
                          >
                            Set Up
                            <span aria-hidden className="inline-block">→</span>
                          </a>
                        </div>
                      </div>
                    )
                  }

                  return (
                    <div
                      key={serviceKey}
                      className="rounded-2xl border border-(--hairline) bg-(--surface) shadow-(--shadow-card) overflow-hidden transition-all hover:border-(--hairline-2)"
                      {...(serviceIdx === 0 && hasConnections ? { 'data-tour': 'connections-health' } : {})}
                    >

              {/* Service Header — larger icon tile, mono category eyebrow,
                  inline status pill with pulse dot */}
              <div className="flex items-center gap-4 px-5 py-5 border-b border-(--hairline)/50">
                <div className={`relative flex items-center justify-center w-12 h-12 rounded-xl ${meta.bgColor} ${meta.color} ring-1 ring-(--hairline)`}>
                  {meta.icon}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-3 flex-wrap">
                    <h3 className="font-semibold text-(--ink) text-[16px] tracking-tight">{meta.name}</h3>
                    {hasConnections ? (
                      <span
                        className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-(--ok-soft) border border-(--ok-line)"
                        style={{
                          fontFamily: FONT.mono, fontSize: 9.5, fontWeight: 700,
                          letterSpacing: '0.16em', textTransform: 'uppercase', color: 'var(--ok)',
                        }}
                      >
                        <span className="relative flex items-center justify-center">
                          <span className="absolute inline-flex h-2 w-2 rounded-full bg-(--ok) opacity-50 animate-ping" />
                          <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-(--ok)" />
                        </span>
                        Active
                      </span>
                    ) : (
                      <span
                        className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-(--surface-3) border border-(--hairline)"
                        style={{
                          fontFamily: FONT.mono, fontSize: 9.5, fontWeight: 700,
                          letterSpacing: '0.16em', textTransform: 'uppercase', color: 'var(--ink-mute)',
                        }}
                      >
                        Idle
                      </span>
                    )}
                  </div>
                  <p className="text-[13px] text-(--ink-soft) mt-1 leading-snug">{meta.description}</p>
                </div>
                {!hasConnections && (
                  <button
                    onClick={() => handleConnect(serviceKey)}
                    disabled={connectingService === serviceKey}
                    {...(serviceIdx === 0 ? { 'data-tour': 'connections-connect-btn' } : {})}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-(--accent) hover:opacity-90 text-(--accent-ink) shadow-sm transition-all disabled:opacity-50 disabled:cursor-not-allowed"
                    style={{
                      fontFamily: FONT.sans, fontSize: 12.5, fontWeight: 600,
                      letterSpacing: '-0.005em',
                    }}
                  >
                    {connectingService === serviceKey ? (
                      <>
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        Connecting…
                      </>
                    ) : (
                      <>
                        Connect
                        <span aria-hidden className="inline-block transition-transform group-hover:translate-x-0.5">→</span>
                      </>
                    )}
                  </button>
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

              {/* Connected accounts — each row is now a denser surface-2 card with
                  prominent ID badge, mono timestamp, and refined action icons */}
              {hasConnections && (
                <div className="bg-(--surface-2)/50">
                  {connections.map((conn, idx) => {
                    const isExpanded = expandedConnections.has(conn.id)
                    const hasAccounts = conn.discovered_accounts && conn.discovered_accounts.length > 0
                    const connLabel = conn.label || conn.account_name || conn.account_id || 'Connected'

                    return (
                      <div key={conn.id}>
                        {idx > 0 && <div className="mx-5 border-t border-(--hairline)" />}
                        <div className="px-5 py-4 hover:bg-(--surface-3)/30 transition-colors">
                          <div className="flex items-center justify-between gap-3">
                            <div className="min-w-0 flex-1">
                              {/* Connection name + health */}
                              <div className="flex items-center gap-2.5 mb-2">
                                <div className={`relative flex items-center justify-center flex-shrink-0`}>
                                  <span className={`absolute inline-flex h-2.5 w-2.5 rounded-full opacity-40 animate-ping ${
                                    conn.healthy ? 'bg-(--ok)' : conn.connected ? 'bg-(--warn)' : 'bg-(--crit)'
                                  }`} />
                                  <span className={`relative inline-flex w-2 h-2 rounded-full ${
                                    conn.healthy ? 'bg-(--ok)' : conn.connected ? 'bg-(--warn)' : 'bg-(--crit)'
                                  }`} />
                                </div>
                                <span className="text-[14px] font-semibold text-(--ink) truncate tracking-tight">
                                  {connLabel}
                                </span>
                              </div>

                              {/* Account ID + metadata row */}
                              <div className="flex items-center gap-2 ml-[18px] flex-wrap">
                                {conn.account_id && (
                                  <span
                                    className="px-2 py-0.5 rounded bg-(--surface-3) border border-(--hairline) text-(--ink-soft)"
                                    style={{
                                      fontFamily: FONT.mono, fontSize: 10.5, fontWeight: 600,
                                      letterSpacing: '0.04em',
                                    }}
                                  >
                                    {conn.account_id}
                                  </span>
                                )}
                                {conn.connected_at && (
                                  <span
                                    className="text-(--ink-mute)"
                                    style={{
                                      fontFamily: FONT.mono, fontSize: 10, fontWeight: 600,
                                      letterSpacing: '0.08em', textTransform: 'uppercase',
                                    }}
                                  >
                                    {timeAgo(conn.connected_at)}
                                  </span>
                                )}
                                {hasAccounts && (
                                  <button
                                    onClick={() => toggleExpanded(conn.id)}
                                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-(--accent-soft) hover:bg-(--accent-soft) border border-(--accent-line) text-(--accent) transition-all"
                                    style={{
                                      fontFamily: FONT.mono, fontSize: 9.5, fontWeight: 700,
                                      letterSpacing: '0.10em', textTransform: 'uppercase',
                                    }}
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
                                  <span
                                    className="px-2 py-0.5 rounded bg-(--crit-soft) border border-(--crit-line) text-(--crit) truncate max-w-[200px]"
                                    style={{
                                      fontFamily: FONT.mono, fontSize: 10, fontWeight: 600,
                                      letterSpacing: '0.04em',
                                    }}
                                  >
                                    {conn.error_message}
                                  </span>
                                )}
                              </div>
                            </div>

                            {/* Actions — compact button group with hover tints */}
                            {(
                              <div className="flex items-center gap-1 shrink-0">
                                <button
                                  onClick={() => handleConnect(serviceKey, conn.id)}
                                  disabled={connectingService === serviceKey}
                                  className="w-8 h-8 inline-flex items-center justify-center rounded-lg border border-(--hairline) bg-(--surface) text-(--ink-mute) hover:text-(--accent) hover:border-(--accent-line) hover:bg-(--accent-soft) transition-all disabled:opacity-40"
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
                                  className="w-8 h-8 inline-flex items-center justify-center rounded-lg border border-(--hairline) bg-(--surface) text-(--ink-mute) hover:text-(--crit) hover:border-(--crit-line) hover:bg-(--crit-soft) transition-all disabled:opacity-40"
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

                  {/* Meta Ads: Manage Pages + View Leads chip row */}
                  {serviceKey === 'meta_ads' && (
                    <div className="border-t border-(--hairline) px-5 py-3 flex items-center gap-2 bg-(--surface)">
                      <button
                        onClick={() => navigate('/saas/meta-pages')}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-(--accent-2-soft) hover:bg-(--accent-2-soft) border border-(--accent-2-line) text-(--accent-2) transition-all"
                        style={{
                          fontFamily: FONT.mono, fontSize: 10, fontWeight: 700,
                          letterSpacing: '0.10em', textTransform: 'uppercase',
                        }}
                      >
                        <Settings className="w-3 h-3" />
                        Manage Pages
                      </button>
                      <button
                        onClick={() => navigate('/saas/meta?tab=leads')}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-(--accent-soft) hover:bg-(--accent-soft) border border-(--accent-line) text-(--accent) transition-all"
                        style={{
                          fontFamily: FONT.mono, fontSize: 10, fontWeight: 700,
                          letterSpacing: '0.10em', textTransform: 'uppercase',
                        }}
                      >
                        <Users className="w-3 h-3" />
                        View Leads
                      </button>
                    </div>
                  )}

                  {/* Add another connection — dashed-border button, more inviting */}
                  {(
                    <div className="border-t border-(--hairline) px-5 py-3 bg-(--surface)">
                      <button
                        onClick={() => handleConnect(serviceKey)}
                        disabled={connectingService === serviceKey}
                        className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg border border-dashed border-(--hairline-2) hover:border-(--accent-line) hover:bg-(--accent-soft) text-(--ink-mute) hover:text-(--accent) transition-all disabled:opacity-40 disabled:cursor-not-allowed"
                        style={{
                          fontFamily: FONT.mono, fontSize: 10.5, fontWeight: 700,
                          letterSpacing: '0.14em', textTransform: 'uppercase',
                        }}
                      >
                        {connectingService === serviceKey ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Plus className="w-3.5 h-3.5" />
                        )}
                        Add another connection
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )
        })}
              </div>
            </section>
          ))
        })()}
      </div>

      {/* Help */}
      <div className="mt-8 px-5 py-4 rounded-xl bg-(--surface-2) border border-(--hairline)">
        <p className="text-xs text-(--ink-mute) leading-relaxed">
          Connect multiple accounts per service. Meta Ads, Salesforce, and Google Ads use OAuth
          with auto-refreshing tokens. Meta Ads also supports System User tokens for advanced setups.
          Each connection can be reconnected or removed independently.
        </p>
      </div>


      {/* CTM Credentials Modal — shared with registration step 2 */}
      <CTMCredentialsModal
        open={showCTMModal}
        apiKey={ctmApiKey}
        apiSecret={ctmApiSecret}
        accountId={ctmAccountId}
        submitting={ctmConnecting}
        reconnect={!!ctmReconnectId}
        onApiKeyChange={setCtmApiKey}
        onApiSecretChange={setCtmApiSecret}
        onAccountIdChange={setCtmAccountId}
        onCancel={() => {
          setShowCTMModal(false)
          setCtmApiKey('')
          setCtmApiSecret('')
          setCtmAccountId('')
          setCtmReconnectId(null)
        }}
        onSubmit={handleCTMConnect}
      />


      {/* Meta Ads Connection Modal — shared with registration step 2 */}
      <MetaConnectModal
        open={showMetaModal}
        reconnect={!!metaReconnectId}
        token={metaToken}
        onTokenChange={setMetaToken}
        connecting={metaConnecting}
        error={error}
        onCancel={() => {
          setShowMetaModal(false)
          setMetaToken('')
          setMetaReconnectId(null)
          setError(null)
        }}
        onOAuthClick={handleMetaOAuth}
        onTokenSubmit={handleMetaTokenConnect}
      />

      {/* Google Ads Account Picker Modal — uses shared <AccountPicker> */}
      <AccountPicker<DiscoveredGoogleAdsAccount>
        open={showAccountPicker}
        title="Choose Google Ads accounts"
        subtitle="Pick which customers to sync. You can change this any time."
        brandIcon={<img src="/brand/google-ads.svg" alt="" width={20} height={20} />}
        // MCC manager accounts are headers, not selectable rows.
        accounts={discoveredGoogleAdsAccounts.filter(a => !a.is_manager_account)}
        selectedIds={new Set(Array.from(selectedAccountIds, String))}
        idOf={(a) => String(a.customer_id)}
        onToggle={(id) => toggleAccountSelection(Number(id))}
        groupBy={(a) => {
          // mcc_child:<mccId> → group under that MCC; otherwise standalone.
          if (a.access_level && a.access_level.startsWith('mcc_child:')) {
            const mccId = a.access_level.slice('mcc_child:'.length)
            const mcc = discoveredGoogleAdsAccounts.find(
              x => x.is_manager_account && String(x.customer_id) === mccId
            )
            const name = mcc?.customer_name || `Manager ${mccId}`
            return { key: `mcc-${mccId}`, label: `MCC · ${name}` }
          }
          return { key: 'standalone', label: 'Standalone accounts' }
        }}
        renderRow={(a) => (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
            <span style={{
              fontSize: 14, fontWeight: 600, color: 'var(--ink)',
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
            }}>
              {a.customer_name || `Account ${a.customer_id}`}
            </span>
            <span style={{ fontFamily: FONT.mono, fontSize: 11, color: 'var(--ink-mute)' }}>
              {String(a.customer_id).replace(/(\d{3})(\d{3})(\d{4})/, '$1-$2-$3')}
            </span>
          </div>
        )}
        confirmLabel={
          activatingAccounts
            ? 'Activating…'
            : `Activate ${selectedAccountIds.size} Account${selectedAccountIds.size !== 1 ? 's' : ''}`
        }
        confirmBusy={activatingAccounts}
        emptyMessage="No accounts discovered"
        onCancel={() => {
          setShowAccountPicker(false)
          setDiscoveredGoogleAdsAccounts([])
          setSelectedAccountIds(new Set())
        }}
        onConfirm={handleActivateAccounts}
      />

      {/* GA4 Property Picker Modal — uses shared <AccountPicker> */}
      <AccountPicker<DiscoveredGA4Property>
        open={showGA4Picker}
        title="Choose GA4 properties"
        subtitle="Pick which properties to sync. You can change this any time."
        brandIcon={<BarChart3 size={20} color="var(--accent)" />}
        accounts={discoveredGA4Properties}
        selectedIds={selectedGA4PropertyIds}
        idOf={(p) => p.property_id}
        onToggle={(id) => toggleGA4PropertySelection(id)}
        groupBy={(p) => {
          const key = p.account_id || 'unknown'
          const label = p.account_name || `Account ${key}`
          return { key, label }
        }}
        renderRow={(p) => (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
            <span style={{
              fontSize: 14, fontWeight: 600, color: 'var(--ink)',
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
            }}>
              {p.property_name || `Property ${p.property_id}`}
            </span>
            <span style={{ fontFamily: FONT.mono, fontSize: 11, color: 'var(--ink-mute)' }}>
              {p.property_id}
            </span>
          </div>
        )}
        confirmLabel={
          activatingGA4Properties
            ? 'Activating…'
            : `Activate ${selectedGA4PropertyIds.size} Propert${selectedGA4PropertyIds.size !== 1 ? 'ies' : 'y'}`
        }
        confirmBusy={activatingGA4Properties}
        emptyMessage="No properties discovered"
        onCancel={() => {
          setShowGA4Picker(false)
          setDiscoveredGA4Properties([])
          setSelectedGA4PropertyIds(new Set())
        }}
        onConfirm={handleActivateGA4Properties}
      />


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
    <div className="border-t border-(--hairline) px-5 py-3 bg-(--surface)">
      {isComplete ? (
        <div className="flex items-center justify-between">
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-(--ok-soft) border border-(--ok-line)">
            <CheckCircle2 className="w-3 h-3 text-(--ok)" />
            <span
              className="text-(--ok)"
              style={{
                fontFamily: FONT.mono, fontSize: 9.5, fontWeight: 700,
                letterSpacing: '0.12em', textTransform: 'uppercase',
              }}
            >
              Field mapping configured
            </span>
          </div>
          <button
            onClick={() => navigate('/saas/settings?tab=mappings')}
            className="inline-flex items-center px-3 py-1 rounded-full bg-(--accent-soft) hover:bg-(--accent-soft) border border-(--accent-line) text-(--accent) transition-all"
            style={{
              fontFamily: FONT.mono, fontSize: 10, fontWeight: 700,
              letterSpacing: '0.10em', textTransform: 'uppercase',
            }}
          >
            Reconfigure
          </button>
        </div>
      ) : (
        <div className="flex items-start gap-3 p-3 rounded-lg bg-(--warn-soft) border border-(--warn-line)">
          <AlertCircle className="w-4 h-4 text-(--warn) shrink-0 mt-0.5" />
          <div className="flex-1 min-w-0">
            <p className="text-xs font-semibold text-(--warn)" style={{ letterSpacing: '-0.005em' }}>Field mapping required</p>
            <p className="text-[11px] text-(--warn)/70 mt-0.5">
              Map your Salesforce fields to enable accurate call matching and lead tracking.
            </p>
          </div>
          <button
            onClick={() => navigate('/saas/settings?tab=mappings')}
            className="shrink-0 inline-flex items-center px-3 py-1.5 rounded-lg bg-(--warn) text-white hover:opacity-90 transition-opacity"
            style={{
              fontFamily: FONT.mono, fontSize: 10, fontWeight: 700,
              letterSpacing: '0.10em', textTransform: 'uppercase',
            }}
          >
            Configure
          </button>
        </div>
      )}
    </div>
  )
}

