import { Shield, Loader2, Building2, CheckCircle2, ChevronRight } from 'lucide-react'
import type { MetaAdAccount, AccountInfo, VerifyResult } from '../../services/metaCampaignBuilderApi'

interface VerifyStepProps {
  publishLoading: boolean
  publishError: string | null
  adAccounts: MetaAdAccount[]
  selectedAdAccountId: string
  builderAccountInfo: AccountInfo | null
  verifyResult: VerifyResult | null
  selectedPageId: string
  onLoadAccounts: () => void
  onAdAccountChange: (accountId: string) => void
  onLoadAccountInfo: () => void
  onVerify: () => void
  onPageChange: (pageId: string) => void
  onNext: () => void
}

export function VerifyStep({
  publishLoading,
  adAccounts,
  selectedAdAccountId,
  builderAccountInfo,
  verifyResult,
  selectedPageId,
  onLoadAccounts,
  onAdAccountChange,
  onLoadAccountInfo,
  onVerify,
  onPageChange,
  onNext,
}: VerifyStepProps) {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2"><Shield className="w-5 h-5 text-rose-400" /> Verify Credentials</h2>
        <p className="text-sm text-gray-400 mt-1">Select an ad account and confirm it's connected.</p>
      </div>

      {/* Step 1: Load available ad accounts */}
      {adAccounts.length === 0 ? (
        <button
          onClick={onLoadAccounts}
          disabled={publishLoading}
          className="w-full py-3 px-4 bg-navy-700/50 border border-navy-600/50 rounded-xl text-white hover:bg-navy-700 transition-all flex items-center justify-center gap-2"
        >
          {publishLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Building2 className="w-4 h-4" />}
          Load Ad Accounts
        </button>
      ) : (
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50 space-y-3">
          <label className="text-xs text-gray-400 mb-1 block">Ad Account:</label>
          <select
            value={selectedAdAccountId}
            onChange={(e) => onAdAccountChange(e.target.value)}
            className="w-full px-3 py-2 bg-navy-700/50 border border-navy-600/50 rounded-lg text-white text-sm"
          >
            {adAccounts.map((a) => (
              <option key={a.ad_account_id} value={a.ad_account_id}>
                {a.account_name || a.ad_account_id}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Step 2: Load account info for selected account */}
      {adAccounts.length > 0 && selectedAdAccountId && (
        <button
          onClick={onLoadAccountInfo}
          disabled={publishLoading}
          className="w-full py-3 px-4 bg-navy-700/50 border border-navy-600/50 rounded-xl text-white hover:bg-navy-700 transition-all flex items-center justify-center gap-2"
        >
          {publishLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Building2 className="w-4 h-4" />}
          Load Account Info
        </button>
      )}

      {builderAccountInfo && (
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50 space-y-3">
          <div className="flex items-center gap-2">
            <span className="text-xs text-gray-400">Selected Account:</span>
            <span className="text-sm text-white font-medium">{builderAccountInfo.account_name || builderAccountInfo.ad_account_id}</span>
          </div>
          {builderAccountInfo.pages.length > 0 && (
            <div>
              <label className="text-xs text-gray-400 mb-1 block">Facebook Page:</label>
              <select
                value={selectedPageId}
                onChange={(e) => onPageChange(e.target.value)}
                className="w-full px-3 py-2 bg-navy-700/50 border border-navy-600/50 rounded-lg text-white text-sm"
              >
                {builderAccountInfo.pages.map((p) => (
                  <option key={p.page_id} value={p.page_id}>{p.page_name}</option>
                ))}
              </select>
            </div>
          )}
        </div>
      )}

      <button
        onClick={onVerify}
        disabled={publishLoading || !builderAccountInfo}
        className="w-full py-3 bg-gradient-to-r from-rose-500 to-pink-600 text-white rounded-xl font-semibold hover:shadow-lg hover:shadow-rose-500/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50"
      >
        {publishLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Shield className="w-4 h-4" />}
        Verify Credentials
      </button>

      {verifyResult && (
        <div className="bg-emerald-900/20 border border-emerald-500/30 rounded-xl p-4 space-y-2">
          <p className="text-sm font-semibold text-emerald-400 flex items-center gap-2"><CheckCircle2 className="w-4 h-4" /> Credentials Verified</p>
          <p className="text-xs text-gray-300">Account: {verifyResult.ad_account.name} ({verifyResult.ad_account.currency})</p>
          {verifyResult.page && <p className="text-xs text-gray-300">Page: {verifyResult.page.name}</p>}
          {verifyResult.ad_account.special_ad_categories && (
            <p className="text-xs text-gray-400">Special Categories: {(verifyResult.ad_account.special_ad_categories as string[]).length === 0 ? 'None' : (verifyResult.ad_account.special_ad_categories as string[]).join(', ')}</p>
          )}
          <button onClick={onNext} className="mt-2 flex items-center gap-1 text-sm text-rose-400 hover:text-rose-300 font-medium">
            Next: Create Campaign <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  )
}
