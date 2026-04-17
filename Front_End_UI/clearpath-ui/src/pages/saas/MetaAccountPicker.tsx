import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { saasApi } from '../../services/saasApi'
import type { MetaAdAccount, MetaBusiness } from '../../services/saasApi'
import {
  CheckCircle2,
  Building2,
  Loader2,
  AlertCircle,
  ArrowRight,
  Facebook,
  CheckSquare,
  Square
} from 'lucide-react'

export const MetaAccountPicker = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [accounts, setAccounts] = useState<MetaAdAccount[]>([])
  const [businesses, setBusinesses] = useState<MetaBusiness[]>([])
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const isNewConnection = searchParams.get('connected') === 'true'
  const accountCount = searchParams.get('count')
  const connectionId = searchParams.get('connection_id') || undefined

  useEffect(() => {
    loadAccounts()
  }, [])

  const loadAccounts = async () => {
    try {
      setError(null)
      const data = await saasApi.getMetaAdAccounts(connectionId)
      setAccounts(data.accounts)
      setBusinesses(data.businesses || [])
      // Pre-select active accounts if any were previously selected
      const preSelected = data.accounts
        .filter(a => a.is_selected)
        .map(a => a.id)
      if (preSelected.length > 0) {
        setSelectedIds(new Set(preSelected))
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load accounts'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  const toggleAccount = (id: string) => {
    setSelectedIds(prev => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  const activeAccounts = accounts.filter(a => a.status === 'active')

  const toggleAll = () => {
    if (selectedIds.size === activeAccounts.length) {
      setSelectedIds(new Set())
    } else {
      setSelectedIds(new Set(activeAccounts.map(a => a.id)))
    }
  }

  const handleSelectAccounts = async () => {
    if (selectedIds.size === 0) return

    setSaving(true)
    setError(null)

    try {
      await saasApi.selectMetaAdAccounts(Array.from(selectedIds), connectionId)
      // Chain into page selection for lead retrieval
      const params = new URLSearchParams()
      if (connectionId) params.set('connection_id', connectionId)
      navigate(`/saas/meta-pages${params.toString() ? '?' + params.toString() : ''}`)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to select accounts'
      setError(message)
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading your ad accounts...</p>
        </div>
      </div>
    )
  }

  const allSelected = activeAccounts.length > 0 && selectedIds.size === activeAccounts.length

  // Group accounts by Business Manager
  const getAccountsForBusiness = (bmId: string) =>
    accounts.filter(a => a.business_id === bmId)
  const standaloneAccounts = accounts.filter(a => !a.business_id)
  const hasGrouping = businesses.length > 0

  const renderAccountCard = (account: MetaAdAccount) => {
    const isSelected = selectedIds.has(account.id)
    const isActive = account.status === 'active'
    return (
      <Card
        key={account.id}
        className={`p-4 transition-all ${
          isActive ? 'cursor-pointer' : 'opacity-50 cursor-not-allowed'
        } ${
          isSelected
            ? 'ring-2 ring-cyan-500 bg-cyan-500/10'
            : isActive ? 'hover:bg-navy-700/50' : ''
        }`}
        onClick={() => isActive && toggleAccount(account.id)}
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
              isSelected
                ? 'bg-cyan-500/20'
                : 'bg-navy-700'
            }`}>
              {isSelected ? (
                <CheckCircle2 className="w-5 h-5 text-cyan-400" />
              ) : (
                <Building2 className="w-5 h-5 text-gray-400" />
              )}
            </div>
            <div>
              <h3 className="font-medium text-white">{account.name}</h3>
              <div className="flex items-center gap-2 text-sm text-gray-400">
                {account.currency && (
                  <span>{account.currency}</span>
                )}
                <span className="text-gray-500">
                  ID: {account.id.replace('act_', '')}
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <Badge variant={account.status === 'active' ? 'success' : 'default'}>
              {account.status}
            </Badge>
          </div>
        </div>
      </Card>
    )
  }

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm">
        <div className="max-w-2xl mx-auto px-6 py-8 text-center">
          <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-indigo-500/20 mb-4">
            <Facebook className="w-8 h-8 text-indigo-400" />
          </div>
          <h1 className="text-2xl font-bold text-white mb-2">
            {isNewConnection ? 'Meta Ads Connected!' : 'Select Ad Accounts'}
          </h1>
          <p className="text-gray-400">
            {isNewConnection
              ? `Found ${accountCount || accounts.length} ad account${accounts.length !== 1 ? 's' : ''}. Select which ones to sync.`
              : 'Choose which Meta ad accounts you want to sync.'}
          </p>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-2xl mx-auto px-6 py-8">
        {/* Error Alert */}
        {error && (
          <div className="mb-6 p-4 bg-red-500/10 border border-red-500/30 rounded-lg flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
            <div>
              <p className="text-red-400 font-medium">Error</p>
              <p className="text-red-300/80 text-sm">{error}</p>
            </div>
          </div>
        )}

        {accounts.length === 0 ? (
          <Card className="p-8 text-center">
            <AlertCircle className="w-12 h-12 text-yellow-400 mx-auto mb-4" />
            <h3 className="text-lg font-semibold text-white mb-2">No Ad Accounts Found</h3>
            <p className="text-gray-400 mb-6">
              We couldn't find any active ad accounts connected to your Meta account.
              Make sure you have access to at least one ad account.
            </p>
            <Button
              variant="secondary"
              onClick={() => navigate('/saas/settings?tab=connections')}
            >
              Back to Connections
            </Button>
          </Card>
        ) : (
          <>
            {/* Select All */}
            {activeAccounts.length > 1 && (
              <div className="mb-4 flex items-center justify-between">
                <button
                  onClick={toggleAll}
                  className="flex items-center gap-2 px-3 py-1.5 rounded-lg text-sm font-medium text-gray-300 hover:text-white hover:bg-navy-700/50 transition-colors"
                >
                  {allSelected ? (
                    <CheckSquare className="w-4 h-4 text-cyan-400" />
                  ) : (
                    <Square className="w-4 h-4 text-gray-500" />
                  )}
                  {allSelected ? 'Deselect All' : 'Select All'}
                </button>
                <span className="text-sm text-gray-500">
                  {selectedIds.size} of {activeAccounts.length} selected
                </span>
              </div>
            )}

            {/* Account List — grouped by Business Manager */}
            <div className="space-y-6 mb-8">
              {hasGrouping ? (
                <>
                  {/* Business Manager groups */}
                  {businesses.map(biz => {
                    const bmAccounts = getAccountsForBusiness(biz.id)
                    if (bmAccounts.length === 0) return null
                    return (
                      <div key={biz.id}>
                        {/* BM header */}
                        <div className="flex items-center gap-2.5 mb-3 px-1">
                          <span className="px-2.5 py-1 rounded text-[11px] font-semibold bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                            Business Manager
                          </span>
                          <span className="text-sm font-medium text-gray-200">
                            {biz.name}
                          </span>
                          <span className="text-xs text-gray-600 ml-auto">
                            {bmAccounts.length} account{bmAccounts.length !== 1 ? 's' : ''}
                          </span>
                        </div>
                        <div className="space-y-3 ml-3 pl-3 border-l-2 border-indigo-500/20">
                          {bmAccounts.map(renderAccountCard)}
                        </div>
                      </div>
                    )
                  })}

                  {/* Standalone accounts */}
                  {standaloneAccounts.length > 0 && (
                    <div>
                      <div className="flex items-center gap-2.5 mb-3 px-1">
                        <span className="px-2.5 py-1 rounded text-[11px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                          Standalone
                        </span>
                        <span className="text-sm font-medium text-gray-200">
                          Direct access accounts
                        </span>
                        <span className="text-xs text-gray-600 ml-auto">
                          {standaloneAccounts.length} account{standaloneAccounts.length !== 1 ? 's' : ''}
                        </span>
                      </div>
                      <div className="space-y-3 ml-3 pl-3 border-l-2 border-emerald-500/20">
                        {standaloneAccounts.map(renderAccountCard)}
                      </div>
                    </div>
                  )}
                </>
              ) : (
                /* No BMs found — flat list (backwards compat) */
                <div className="space-y-3">
                  {accounts.map(renderAccountCard)}
                </div>
              )}
            </div>

            {/* Action Buttons */}
            <div className="flex gap-3">
              <Button
                variant="tertiary"
                className="flex-1"
                onClick={() => {
                  const params = new URLSearchParams()
                  if (connectionId) params.set('connection_id', connectionId)
                  navigate(`/saas/meta-pages${params.toString() ? '?' + params.toString() : ''}`)
                }}
              >
                Skip to Page Selection
              </Button>
              <Button
                variant="glow"
                className="flex-1 flex items-center justify-center gap-2"
                onClick={handleSelectAccounts}
                disabled={selectedIds.size === 0 || saving}
                isLoading={saving}
              >
                {!saving && (
                  <>
                    Connect {selectedIds.size} Account{selectedIds.size !== 1 ? 's' : ''}
                    <ArrowRight className="w-4 h-4" />
                  </>
                )}
              </Button>
            </div>

            {/* Help Text */}
            <p className="text-center text-sm text-gray-500 mt-6">
              You can change this selection later in your connection settings.
            </p>
          </>
        )}
      </div>
    </div>
  )
}
