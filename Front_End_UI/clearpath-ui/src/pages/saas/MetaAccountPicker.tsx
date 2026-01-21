import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { saasApi } from '../../services/saasApi'
import type { MetaAdAccount } from '../../services/saasApi'
import {
  CheckCircle2,
  Building2,
  Loader2,
  AlertCircle,
  ArrowRight,
  Facebook
} from 'lucide-react'

export const MetaAccountPicker = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [accounts, setAccounts] = useState<MetaAdAccount[]>([])
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const isNewConnection = searchParams.get('connected') === 'true'
  const accountCount = searchParams.get('count')

  useEffect(() => {
    loadAccounts()
  }, [])

  const loadAccounts = async () => {
    try {
      setError(null)
      const data = await saasApi.getMetaAdAccounts()
      setAccounts(data.accounts)
      setSelectedAccountId(data.selected_account_id)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load accounts'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  const handleSelectAccount = async () => {
    if (!selectedAccountId) return

    setSaving(true)
    setError(null)

    try {
      await saasApi.selectMetaAdAccount(selectedAccountId)
      // Navigate to dashboard or connections page
      navigate('/saas/connections?success=meta_account_selected')
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to select account'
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

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm">
        <div className="max-w-2xl mx-auto px-6 py-8 text-center">
          <div className="inline-flex items-center justify-center p-3 rounded-2xl bg-indigo-500/20 mb-4">
            <Facebook className="w-8 h-8 text-indigo-400" />
          </div>
          <h1 className="text-2xl font-bold text-white mb-2">
            {isNewConnection ? 'Meta Ads Connected!' : 'Select Ad Account'}
          </h1>
          <p className="text-gray-400">
            {isNewConnection
              ? `Found ${accountCount || accounts.length} ad account${accounts.length !== 1 ? 's' : ''}. Select which one to use.`
              : 'Choose which Meta ad account you want to analyze.'}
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
              onClick={() => navigate('/saas/connections')}
            >
              Back to Connections
            </Button>
          </Card>
        ) : (
          <>
            {/* Account List */}
            <div className="space-y-3 mb-8">
              {accounts.map(account => (
                <Card
                  key={account.id}
                  className={`p-4 cursor-pointer transition-all ${
                    selectedAccountId === account.id
                      ? 'ring-2 ring-cyan-500 bg-cyan-500/10'
                      : 'hover:bg-navy-700/50'
                  }`}
                  onClick={() => setSelectedAccountId(account.id)}
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-4">
                      <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
                        selectedAccountId === account.id
                          ? 'bg-cyan-500/20'
                          : 'bg-navy-700'
                      }`}>
                        {selectedAccountId === account.id ? (
                          <CheckCircle2 className="w-5 h-5 text-cyan-400" />
                        ) : (
                          <Building2 className="w-5 h-5 text-gray-400" />
                        )}
                      </div>
                      <div>
                        <h3 className="font-medium text-white">{account.name}</h3>
                        <div className="flex items-center gap-2 text-sm text-gray-400">
                          {account.business_name && (
                            <span>{account.business_name}</span>
                          )}
                          {account.currency && (
                            <>
                              {account.business_name && <span>•</span>}
                              <span>{account.currency}</span>
                            </>
                          )}
                          <span className="text-gray-500">
                            ID: {account.id.replace('act_', '')}
                          </span>
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <Badge variant={account.status === 'active' ? 'success' : 'secondary'}>
                        {account.status}
                      </Badge>
                    </div>
                  </div>
                </Card>
              ))}
            </div>

            {/* Action Buttons */}
            <div className="flex gap-3">
              <Button
                variant="tertiary"
                className="flex-1"
                onClick={() => navigate('/saas/connections')}
              >
                Skip for now
              </Button>
              <Button
                variant="glow"
                className="flex-1 flex items-center justify-center gap-2"
                onClick={handleSelectAccount}
                disabled={!selectedAccountId || saving}
                isLoading={saving}
              >
                {!saving && (
                  <>
                    Continue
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
