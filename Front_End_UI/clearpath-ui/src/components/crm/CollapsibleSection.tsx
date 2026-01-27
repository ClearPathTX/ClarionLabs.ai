import React, { useState } from 'react'
import { ChevronDown } from 'lucide-react'

interface CollapsibleSectionProps {
  title: string
  defaultOpen?: boolean
  children: React.ReactNode
  icon?: React.ReactNode
  accentColor?: 'cyan' | 'purple' | 'green' | 'blue' | 'orange'
}

const accentColors = {
  cyan: {
    gradient: 'from-cyan-500/20 via-blue-500/10 to-purple-500/5',
    border: 'border-cyan-500/30',
    glow: 'shadow-cyan-500/10',
    icon: 'text-cyan-400',
    title: 'text-cyan-400',
  },
  purple: {
    gradient: 'from-purple-500/20 via-pink-500/10 to-blue-500/5',
    border: 'border-purple-500/30',
    glow: 'shadow-purple-500/10',
    icon: 'text-purple-400',
    title: 'text-purple-400',
  },
  green: {
    gradient: 'from-green-500/20 via-emerald-500/10 to-cyan-500/5',
    border: 'border-green-500/30',
    glow: 'shadow-green-500/10',
    icon: 'text-green-400',
    title: 'text-green-400',
  },
  blue: {
    gradient: 'from-blue-500/20 via-indigo-500/10 to-purple-500/5',
    border: 'border-blue-500/30',
    glow: 'shadow-blue-500/10',
    icon: 'text-blue-400',
    title: 'text-blue-400',
  },
  orange: {
    gradient: 'from-orange-500/20 via-amber-500/10 to-yellow-500/5',
    border: 'border-orange-500/30',
    glow: 'shadow-orange-500/10',
    icon: 'text-orange-400',
    title: 'text-orange-400',
  },
}

export const CollapsibleSection: React.FC<CollapsibleSectionProps> = ({
  title,
  defaultOpen = true,
  children,
  icon,
  accentColor = 'cyan'
}) => {
  const [isOpen, setIsOpen] = useState(defaultOpen)
  const colors = accentColors[accentColor]

  return (
    <div className={`rounded-2xl border-2 ${colors.border} bg-gradient-to-br ${colors.gradient} shadow-lg ${colors.glow} overflow-hidden transition-all duration-300`}>
      {/* Header */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between px-6 py-4 hover:bg-white/5 transition-colors"
      >
        <div className="flex items-center gap-3">
          {icon && (
            <div className={`w-8 h-8 rounded-lg bg-navy-800/80 flex items-center justify-center ${colors.icon}`}>
              {icon}
            </div>
          )}
          <span className={`font-bold text-lg ${colors.title}`}>{title}</span>
        </div>
        <ChevronDown
          className={`w-5 h-5 text-gray-400 transition-transform duration-200 ${isOpen ? 'rotate-0' : '-rotate-90'}`}
        />
      </button>

      {/* Content */}
      {isOpen && (
        <div className="px-6 pb-6 pt-2">
          {children}
        </div>
      )}
    </div>
  )
}
