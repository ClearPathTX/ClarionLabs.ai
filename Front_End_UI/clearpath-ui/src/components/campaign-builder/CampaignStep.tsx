import { Target, Loader2, Rocket, CheckCircle2, List, Plus } from 'lucide-react'
import type { CreatedObject, ExistingCampaign } from '../../services/metaCampaignBuilderApi'

interface CampaignStepProps {
  publishLoading: boolean
  campaignName: string
  campaignObjective: string
  createdCampaign: CreatedObject | null
  campaignMode: 'create' | 'existing'
  existingCampaigns: ExistingCampaign[]
  isLoadingCampaigns: boolean
  selectedExistingCampaignId: string
  onCampaignNameChange: (v: string) => void
  onObjectiveChange: (v: string) => void
  onCreateCampaign: () => void
  onCampaignModeChange: (mode: 'create' | 'existing') => void
  onLoadExistingCampaigns: () => void
  onSelectExistingCampaign: (id: string) => void
  onUseExistingCampaign: () => void
}

export function CampaignStep({
  publishLoading,
  campaignName,
  campaignObjective,
  createdCampaign,
  campaignMode,
  existingCampaigns,
  isLoadingCampaigns,
  selectedExistingCampaignId,
  onCampaignNameChange,
  onObjectiveChange,
  onCreateCampaign,
  onCampaignModeChange,
  onLoadExistingCampaigns,
  onSelectExistingCampaign,
  onUseExistingCampaign,
}: CampaignStepProps) {

  const selectedCampaign = existingCampaigns.find(c => c.id === selectedExistingCampaignId)

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2"><Target className="w-5 h-5 text-rose-400" /> Campaign</h2>
        <p className="text-sm text-gray-400 mt-1">Create a new campaign or add to an existing one.</p>
      </div>

      {/* Mode toggle */}
      {!createdCampaign && (
        <div className="flex gap-2">
          <button
            onClick={() => onCampaignModeChange('create')}
            className={`flex-1 py-2.5 rounded-xl text-sm font-medium flex items-center justify-center gap-2 transition-all border ${
              campaignMode === 'create'
                ? 'bg-rose-500/20 border-rose-500/50 text-rose-300'
                : 'bg-navy-700/30 border-navy-600/50 text-gray-400 hover:text-gray-300'
            }`}
          >
            <Plus className="w-4 h-4" /> Create New
          </button>
          <button
            onClick={() => { onCampaignModeChange('existing'); onLoadExistingCampaigns() }}
            className={`flex-1 py-2.5 rounded-xl text-sm font-medium flex items-center justify-center gap-2 transition-all border ${
              campaignMode === 'existing'
                ? 'bg-blue-500/20 border-blue-500/50 text-blue-300'
                : 'bg-navy-700/30 border-navy-600/50 text-gray-400 hover:text-gray-300'
            }`}
          >
            <List className="w-4 h-4" /> Use Existing
          </button>
        </div>
      )}

      {/* Create new campaign */}
      {campaignMode === 'create' && !createdCampaign && (
        <>
          <div>
            <label className="text-sm font-medium text-gray-300 mb-2 block">Campaign Name</label>
            <input value={campaignName} onChange={(e) => onCampaignNameChange(e.target.value)} placeholder="e.g., DMW_Leads_Launch_2026-04"
              className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
          </div>

          <div>
            <label className="text-sm font-medium text-gray-300 mb-2 block">Objective</label>
            <select value={campaignObjective} onChange={(e) => onObjectiveChange(e.target.value)}
              className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white">
              <option value="OUTCOME_LEADS">Lead Generation</option>
              <option value="OUTCOME_TRAFFIC">Traffic</option>
              <option value="OUTCOME_AWARENESS">Awareness</option>
              <option value="OUTCOME_ENGAGEMENT">Engagement</option>
              <option value="OUTCOME_SALES">Sales</option>
            </select>
          </div>

          <button
            onClick={onCreateCampaign}
            disabled={publishLoading || !campaignName.trim()}
            className="w-full py-3 bg-gradient-to-r from-rose-500 to-pink-600 text-white rounded-xl font-semibold hover:shadow-lg hover:shadow-rose-500/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50"
          >
            {publishLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Rocket className="w-4 h-4" />}
            Create Campaign (Paused)
          </button>
        </>
      )}

      {/* Use existing campaign */}
      {campaignMode === 'existing' && !createdCampaign && (
        <div className="space-y-4">
          {isLoadingCampaigns ? (
            <div className="flex items-center justify-center py-8 text-gray-400">
              <Loader2 className="w-5 h-5 animate-spin mr-2" /> Loading campaigns...
            </div>
          ) : existingCampaigns.length === 0 ? (
            <div className="text-center py-8">
              <p className="text-gray-400 text-sm">No active or paused campaigns found.</p>
              <button onClick={onLoadExistingCampaigns} className="mt-2 text-rose-400 text-sm hover:text-rose-300">Refresh</button>
            </div>
          ) : (
            <>
              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {existingCampaigns.map((c) => {
                  const budget = c.daily_budget ? `$${(parseInt(c.daily_budget) / 100).toFixed(0)}/day` : c.lifetime_budget ? `$${(parseInt(c.lifetime_budget) / 100).toFixed(0)} lifetime` : ''
                  return (
                    <button
                      key={c.id}
                      onClick={() => onSelectExistingCampaign(c.id)}
                      className={`w-full text-left p-3 rounded-xl border transition-all ${
                        selectedExistingCampaignId === c.id
                          ? 'bg-blue-500/15 border-blue-500/50'
                          : 'bg-navy-700/30 border-navy-600/50 hover:border-navy-500'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <p className="text-sm font-medium text-white truncate">{c.name}</p>
                        <span className={`text-xs px-2 py-0.5 rounded-full ${c.status === 'ACTIVE' ? 'bg-emerald-500/20 text-emerald-400' : 'bg-amber-500/20 text-amber-400'}`}>
                          {c.status}
                        </span>
                      </div>
                      <div className="flex items-center gap-3 mt-1">
                        <span className="text-xs text-gray-500">{c.objective?.replace('OUTCOME_', '')}</span>
                        {budget && <span className="text-xs text-gray-500">{budget}</span>}
                        <span className="text-xs text-gray-600 font-mono">{c.id}</span>
                      </div>
                    </button>
                  )
                })}
              </div>

              {selectedCampaign && (
                <button
                  onClick={onUseExistingCampaign}
                  disabled={publishLoading}
                  className="w-full py-3 bg-gradient-to-r from-blue-500 to-blue-600 text-white rounded-xl font-semibold hover:shadow-lg hover:shadow-blue-500/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50"
                >
                  <CheckCircle2 className="w-4 h-4" /> Use "{selectedCampaign.name}"
                </button>
              )}
            </>
          )}
        </div>
      )}

      {/* Success state */}
      {createdCampaign && (
        <div className="bg-emerald-900/20 border border-emerald-500/30 rounded-xl p-4">
          <p className="text-sm font-semibold text-emerald-400 flex items-center gap-2"><CheckCircle2 className="w-4 h-4" /> Campaign {campaignMode === 'existing' ? 'Selected' : 'Created'}</p>
          <p className="text-xs text-gray-300 mt-1">{createdCampaign.name}</p>
          <p className="text-xs text-gray-400 mt-0.5">ID: {createdCampaign.id}</p>
        </div>
      )}
    </div>
  )
}
