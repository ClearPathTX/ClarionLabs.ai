import { CheckCircle2, Copy, ExternalLink } from 'lucide-react'
import type { CreatedObject, AccountInfo } from '../../services/metaCampaignBuilderApi'

interface SummaryStepProps {
  createdCampaign: CreatedObject | null
  createdAdSets: CreatedObject[]
  createdForms: CreatedObject[]
  createdAds: CreatedObject[]
  builderAccountInfo: AccountInfo | null
  onCopySummary: () => void
}

export function SummaryStep({
  createdCampaign,
  createdAdSets,
  createdForms,
  createdAds,
  builderAccountInfo,
  onCopySummary,
}: SummaryStepProps) {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2"><CheckCircle2 className="w-5 h-5 text-emerald-400" /> Campaign Summary</h2>
        <p className="text-sm text-gray-400 mt-1">All objects created in PAUSED status. Review below.</p>
      </div>

      <div className="bg-navy-800/50 rounded-xl border border-navy-700/50 p-5 space-y-4 font-mono text-sm">
        {createdCampaign && (
          <div>
            <p className="text-gray-400 text-xs uppercase tracking-wider mb-1">Campaign</p>
            <p className="text-white">{createdCampaign.name} <span className="text-gray-500">({createdCampaign.id})</span></p>
          </div>
        )}

        {createdAdSets.length > 0 && (
          <div>
            <p className="text-gray-400 text-xs uppercase tracking-wider mb-1">Ad Sets</p>
            {createdAdSets.map((a, i) => (
              <p key={i} className="text-blue-300 ml-4">{a.name} <span className="text-gray-500">({a.id})</span></p>
            ))}
          </div>
        )}

        {createdForms.length > 0 && (
          <div>
            <p className="text-gray-400 text-xs uppercase tracking-wider mb-1">Instant Forms</p>
            {createdForms.map((f, i) => (
              <p key={i} className="text-purple-300 ml-4">{f.name} <span className="text-gray-500">({f.id})</span></p>
            ))}
          </div>
        )}

        {createdAds.length > 0 && (
          <div>
            <p className="text-gray-400 text-xs uppercase tracking-wider mb-1">Ads (all PAUSED)</p>
            {createdAds.map((ad, i) => (
              <p key={i} className="text-amber-300 ml-4">{ad.name} <span className="text-gray-500">({ad.id})</span></p>
            ))}
          </div>
        )}

        <div className="pt-3 border-t border-navy-700/50 text-xs text-gray-500">
          Next: Upload images and attach via image_hash, then set ads to ACTIVE after final QA.
        </div>
      </div>

      <div className="flex gap-3">
        <button
          onClick={onCopySummary}
          className="flex-1 py-3 bg-navy-700/50 border border-navy-600/50 rounded-xl text-white font-medium hover:bg-navy-700 transition-all flex items-center justify-center gap-2"
        >
          <Copy className="w-4 h-4" /> Copy Summary
        </button>
        {builderAccountInfo && (
          <a
            href={`https://adsmanager.facebook.com/adsmanager/manage/campaigns?act=${builderAccountInfo.ad_account_id.replace('act_', '')}`}
            target="_blank" rel="noopener noreferrer"
            className="flex-1 py-3 bg-blue-600/20 border border-blue-500/30 rounded-xl text-blue-300 font-medium hover:bg-blue-600/30 transition-all flex items-center justify-center gap-2"
          >
            <ExternalLink className="w-4 h-4" /> Open Ads Manager
          </a>
        )}
      </div>
    </div>
  )
}
