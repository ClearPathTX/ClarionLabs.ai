import React from 'react'
import { CheckCircle } from 'lucide-react'

interface FacilityCheckboxGridProps {
  title: string
  facilities: {
    key: string
    label: string
    checked: boolean
  }[]
  onToggle: (key: string, checked: boolean) => Promise<void>
  disabled?: boolean
}

export const FacilityCheckboxGrid: React.FC<FacilityCheckboxGridProps> = ({
  title,
  facilities,
  onToggle,
  disabled = false
}) => {
  const handleToggle = async (key: string, currentChecked: boolean) => {
    if (disabled) return
    await onToggle(key, !currentChecked)
  }

  return (
    <div className="space-y-4">
      <h4 className="text-xs text-gray-400 uppercase tracking-wider font-semibold flex items-center gap-2">
        <CheckCircle className="w-4 h-4" />
        {title}
      </h4>
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        {facilities.map((facility) => (
          <button
            key={facility.key}
            onClick={() => handleToggle(facility.key, facility.checked)}
            disabled={disabled}
            className={`
              flex items-center gap-3 p-3 rounded-xl border-2 transition-all text-left
              ${facility.checked
                ? 'bg-gradient-to-r from-cyan-500/20 to-blue-500/10 border-cyan-500/50 shadow-lg shadow-cyan-500/10'
                : 'bg-navy-800/40 border-navy-600/30 hover:border-navy-500/50 hover:bg-navy-700/40'
              }
              ${disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'}
            `}
          >
            <div className={`
              w-5 h-5 rounded-md flex items-center justify-center transition-all
              ${facility.checked
                ? 'bg-gradient-to-r from-cyan-500 to-blue-500 shadow-lg shadow-cyan-500/30'
                : 'bg-navy-700 border border-navy-500'
              }
            `}>
              {facility.checked && <CheckCircle className="w-3.5 h-3.5 text-white" />}
            </div>
            <span className={`text-sm font-medium ${facility.checked ? 'text-cyan-300' : 'text-gray-400'}`}>
              {facility.label}
            </span>
          </button>
        ))}
      </div>
    </div>
  )
}
