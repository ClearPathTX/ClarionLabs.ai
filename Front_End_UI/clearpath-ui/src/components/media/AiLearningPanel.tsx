import { Brain, Building2, ChevronDown, Loader2, TrendingUp, Sparkles, BarChart3 } from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import type { VisualPatternRecommendation, MetaAccount } from './types'

export interface AiLearningPanelProps {
  selectedAccount: string | null
  accounts: MetaAccount[]
  aiRecommendations: VisualPatternRecommendation | null
  isLoadingRecommendations: boolean
  showAiInsights: boolean
  onAccountChange: (accountId: string) => void
  onToggleInsights: () => void
}

export const AiLearningPanel = ({
  selectedAccount,
  accounts,
  aiRecommendations,
  isLoadingRecommendations,
  showAiInsights,
  onAccountChange,
  onToggleInsights,
}: AiLearningPanelProps) => {
  return (
    <div className="bg-gradient-to-br from-emerald-900/30 via-teal-900/20 to-cyan-900/30 border border-emerald-500/30 backdrop-blur-md shadow-xl shadow-emerald-500/5 rounded-2xl">
      <div className="px-6 py-4 border-b border-emerald-500/20 bg-gradient-to-r from-emerald-500/10 to-teal-500/10">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center shadow-lg shadow-emerald-500/30">
              <Brain className="w-5 h-5 text-white" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-white flex items-center gap-2">
                AI Learning
                {isLoadingRecommendations && <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />}
              </h2>
              <p className="text-xs text-emerald-400/70">Learning from your top-performing ads</p>
            </div>
          </div>
          <button
            onClick={onToggleInsights}
            className="text-gray-400 hover:text-white transition-colors"
          >
            <ChevronDown className={`w-5 h-5 transition-transform ${showAiInsights ? '' : '-rotate-90'}`} />
          </button>
        </div>
      </div>

      {showAiInsights && (
        <div className="p-6 space-y-4">
          {/* Account Selector */}
          <div>
            <label className="block text-sm font-semibold text-gray-200 mb-2 flex items-center gap-2">
              <Building2 className="w-4 h-4 text-emerald-400" />
              Learn From Account
            </label>
            <Select
              value={selectedAccount || '__all__'}
              onValueChange={(val) => onAccountChange(val === '__all__' ? '' : val)}
            >
              <SelectTrigger className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white focus:outline-none focus:border-emerald-500/50 focus:ring-2 focus:ring-emerald-500/20 cursor-pointer">
                <SelectValue placeholder="All Accounts (Global Patterns)" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">All Accounts (Global Patterns)</SelectItem>
                {accounts.map((account) => (
                  <SelectItem key={account.account_id} value={account.account_id}>
                    {account.account_name || account.account_id}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* AI Recommendations Display */}
          {isLoadingRecommendations && !aiRecommendations && (
            <div className="flex items-center gap-3 p-4 bg-navy-800/40 rounded-xl border border-navy-700/40">
              <Loader2 className="w-5 h-5 animate-spin text-emerald-400 flex-shrink-0" />
              <div>
                <p className="text-sm text-gray-300">Analyzing your top performing ads...</p>
                <p className="text-xs text-gray-500 mt-0.5">This takes a few seconds</p>
              </div>
            </div>
          )}

          {!isLoadingRecommendations && !aiRecommendations && (
            <div className="flex items-center gap-3 p-4 bg-navy-800/40 rounded-xl border border-navy-700/40">
              <BarChart3 className="w-5 h-5 text-gray-500 flex-shrink-0" />
              <div>
                <p className="text-sm text-gray-400">No patterns found yet</p>
                <p className="text-xs text-gray-500 mt-0.5">Generate a few ads or select an account with existing ad data to unlock AI insights.</p>
              </div>
            </div>
          )}

          {aiRecommendations && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm text-emerald-300">
                <TrendingUp className="w-4 h-4" />
                <span className="font-medium">What Works Best:</span>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="p-3 bg-navy-800/50 rounded-lg border border-navy-700/50">
                  <p className="text-xs text-gray-400 mb-1">Recommended Style</p>
                  <p className="text-sm font-semibold text-white capitalize">{aiRecommendations.style_preset || 'corporate'}</p>
                </div>
                <div className="p-3 bg-navy-800/50 rounded-lg border border-navy-700/50">
                  <p className="text-xs text-gray-400 mb-1">Recommended Mood</p>
                  <p className="text-sm font-semibold text-white capitalize">{aiRecommendations.mood_tone || 'hopeful'}</p>
                </div>
              </div>

              {aiRecommendations.visual_guidelines && aiRecommendations.visual_guidelines.length > 0 && (
                <div className="space-y-2">
                  {aiRecommendations.visual_guidelines.slice(0, 3).map((guideline, idx) => (
                    <div key={idx} className="flex items-start gap-2 text-xs">
                      <span className={`flex-shrink-0 px-1.5 py-0.5 rounded text-white font-medium ${
                        guideline.importance === 'high' ? 'bg-emerald-500' : 'bg-teal-600/70'
                      }`}>
                        {guideline.importance === 'high' ? 'Key' : 'Tip'}
                      </span>
                      <span className="text-gray-300">{guideline.description}</span>
                    </div>
                  ))}
                  {aiRecommendations.visual_guidelines.length > 3 && (
                    <p className="text-xs text-emerald-400/60">+{aiRecommendations.visual_guidelines.length - 3} more guidelines applied</p>
                  )}
                </div>
              )}

              <p className="text-xs text-emerald-400/60 flex items-center gap-1">
                <Sparkles className="w-3 h-3" />
                These patterns are automatically applied to your prompts
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
