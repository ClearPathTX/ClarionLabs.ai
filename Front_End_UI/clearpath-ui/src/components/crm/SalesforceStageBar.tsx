import { useState } from 'react'
import { Check } from 'lucide-react'

export interface StageDefinition {
  key: string
  label: string
}

interface SalesforceStageBarProps {
  stages: StageDefinition[]
  currentStage: string
  onStageChange?: (newStage: string) => Promise<void>
  isLoading?: boolean
}

// Default stages matching Salesforce
export const SALESFORCE_STAGES: StageDefinition[] = [
  { key: 'open', label: 'Open' },
  { key: 'pending_vob', label: 'Pending VOB' },
  { key: 'viable_vob_unresponsive', label: 'Viable VOB Unresponsive' },
  { key: 'viable_vob_responsive', label: 'Viable VOB Responsive' },
  { key: 'pitched', label: 'Pitched' },
  { key: 'pending_admit', label: 'Pending Admit' },
  { key: 'admitted', label: 'Admitted' },
]

export function SalesforceStageBar({
  stages = SALESFORCE_STAGES,
  currentStage,
  onStageChange,
  isLoading = false,
}: SalesforceStageBarProps) {
  const [isUpdating, setIsUpdating] = useState(false)

  // Find current stage index
  const currentIndex = stages.findIndex(s => s.key === currentStage)
  const effectiveIndex = currentIndex === -1 ? 0 : currentIndex

  // Handle clicking on a stage
  const handleStageClick = async (stageKey: string, _index: number) => {
    if (!onStageChange || isLoading || isUpdating) return
    if (stageKey === currentStage) return

    setIsUpdating(true)
    try {
      await onStageChange(stageKey)
    } finally {
      setIsUpdating(false)
    }
  }

  // Handle "Mark Stage Status as Complete" button
  const handleMarkComplete = async () => {
    if (!onStageChange || isLoading || isUpdating) return
    if (effectiveIndex >= stages.length - 1) return // Already at last stage

    const nextStage = stages[effectiveIndex + 1]
    setIsUpdating(true)
    try {
      await onStageChange(nextStage.key)
    } finally {
      setIsUpdating(false)
    }
  }

  const isLastStage = effectiveIndex >= stages.length - 1

  return (
    <div className="w-full">
      {/* Stage Progress Bar */}
      <div className="flex items-stretch w-full bg-slate-800 rounded-lg overflow-hidden border border-slate-600/50">
        {stages.map((stage, index) => {
          const isCompleted = index < effectiveIndex
          const isCurrent = index === effectiveIndex
          const isFuture = index > effectiveIndex

          return (
            <button
              key={stage.key}
              onClick={() => handleStageClick(stage.key, index)}
              disabled={isLoading || isUpdating || !onStageChange}
              className={`
                relative flex-1 py-3 px-2 text-center transition-all duration-200
                ${onStageChange ? 'cursor-pointer' : 'cursor-default'}
                ${isCompleted ? 'bg-cyan-600 hover:bg-cyan-500' : ''}
                ${isCurrent ? 'bg-green-500 hover:bg-green-400' : ''}
                ${isFuture ? 'bg-slate-700 hover:bg-slate-600' : ''}
                ${index > 0 ? 'border-l border-slate-600/50' : ''}
                disabled:opacity-50 disabled:cursor-not-allowed
              `}
            >
              {/* Stage Label */}
              <span
                className={`
                  text-xs font-semibold whitespace-nowrap overflow-hidden text-ellipsis block
                  ${isCompleted || isCurrent ? 'text-white' : 'text-slate-300'}
                `}
              >
                {stage.label}
              </span>

              {/* Chevron arrow for visual flow (except last) */}
              {index < stages.length - 1 && (
                <div
                  className={`
                    absolute right-0 top-1/2 -translate-y-1/2 translate-x-1/2 z-10
                    w-0 h-0 border-y-[20px] border-y-transparent border-l-[12px]
                    ${isCompleted ? 'border-l-cyan-600' : ''}
                    ${isCurrent ? 'border-l-green-500' : ''}
                    ${isFuture ? 'border-l-slate-700' : ''}
                  `}
                />
              )}
            </button>
          )
        })}
      </div>

      {/* Mark Stage Complete Button */}
      {onStageChange && (
        <div className="flex justify-end mt-3">
          <button
            onClick={handleMarkComplete}
            disabled={isLoading || isUpdating || isLastStage}
            className={`
              flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium
              transition-all duration-200
              ${isLastStage
                ? 'bg-green-500/20 text-green-400 border border-green-500/30 cursor-default'
                : 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/30 hover:bg-cyan-500/30 hover:border-cyan-500/50'
              }
              disabled:opacity-50 disabled:cursor-not-allowed
            `}
          >
            <Check className="w-4 h-4" />
            {isLastStage ? 'Stage Complete' : 'Mark Stage Status as Complete'}
          </button>
        </div>
      )}
    </div>
  )
}

export default SalesforceStageBar
