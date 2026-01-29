import { useMemo } from 'react'
import { ChevronRight } from 'lucide-react'

export interface PipelineStage {
  key: string
  label: string
  count: number
  color: string
  bgColor: string
  borderColor: string
}

interface LeadPipelineBarProps {
  stages: PipelineStage[]
  selectedStage?: string | null
  onStageClick?: (stageKey: string | null) => void
}

const DEFAULT_STAGES: Omit<PipelineStage, 'count'>[] = [
  { key: 'open', label: 'Open', color: 'text-blue-400', bgColor: 'bg-blue-500/20', borderColor: 'border-blue-500/30' },
  { key: 'pending_vob', label: 'Pending VOB', color: 'text-amber-400', bgColor: 'bg-amber-500/20', borderColor: 'border-amber-500/30' },
  { key: 'viable_vob', label: 'Viable VOB', color: 'text-purple-400', bgColor: 'bg-purple-500/20', borderColor: 'border-purple-500/30' },
  { key: 'pitched', label: 'Pitched', color: 'text-cyan-400', bgColor: 'bg-cyan-500/20', borderColor: 'border-cyan-500/30' },
  { key: 'pending_admit', label: 'Pending Admit', color: 'text-orange-400', bgColor: 'bg-orange-500/20', borderColor: 'border-orange-500/30' },
  { key: 'admitted', label: 'Admitted', color: 'text-green-400', bgColor: 'bg-green-500/20', borderColor: 'border-green-500/30' },
]

export function LeadPipelineBar({ stages, selectedStage, onStageClick }: LeadPipelineBarProps) {
  const totalLeads = useMemo(() => stages.reduce((sum, s) => sum + s.count, 0), [stages])

  return (
    <div className="rounded-2xl border-2 border-navy-500/40 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 p-4 mb-6 shadow-lg">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-sm font-semibold text-white">Lead Pipeline</h3>
        <span className="text-xs text-gray-400">{totalLeads} total leads</span>
      </div>

      <div className="flex items-center gap-1">
        {stages.map((stage, index) => {
          const isSelected = selectedStage === stage.key
          const isLast = index === stages.length - 1

          return (
            <div key={stage.key} className="flex items-center flex-1 min-w-0">
              <button
                onClick={() => onStageClick?.(isSelected ? null : stage.key)}
                className={`
                  flex-1 min-w-0 p-3 rounded-xl border-2 transition-all cursor-pointer
                  ${stage.bgColor} ${stage.borderColor}
                  ${isSelected
                    ? 'ring-2 ring-white/30 scale-105 shadow-lg'
                    : 'hover:scale-102 hover:shadow-md'
                  }
                `}
              >
                <div className="text-center">
                  <div className={`text-2xl font-bold ${stage.color}`}>
                    {stage.count}
                  </div>
                  <div className="text-xs text-gray-300 truncate mt-1">
                    {stage.label}
                  </div>
                </div>
              </button>

              {!isLast && (
                <ChevronRight className="w-4 h-4 text-gray-600 mx-1 flex-shrink-0" />
              )}
            </div>
          )
        })}
      </div>

      {selectedStage && (
        <div className="mt-3 flex items-center justify-center">
          <button
            onClick={() => onStageClick?.(null)}
            className="px-3 py-1 text-xs bg-navy-700/50 text-gray-300 rounded-lg border border-navy-500/40 hover:bg-navy-600/50 transition-colors"
          >
            Clear filter
          </button>
        </div>
      )}
    </div>
  )
}

export { DEFAULT_STAGES }
export default LeadPipelineBar
