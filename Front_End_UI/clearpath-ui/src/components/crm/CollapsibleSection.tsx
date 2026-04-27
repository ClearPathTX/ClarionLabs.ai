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
    gradient: '',
    border: 'border-navy-700/40',
    glow: '',
    icon: 'text-cyan-400',
    title: 'text-cyan-400',
    bar: 'bg-cyan-500',
  },
  purple: {
    gradient: '',
    border: 'border-navy-700/40',
    glow: '',
    icon: 'text-purple-400',
    title: 'text-purple-400',
    bar: 'bg-purple-500',
  },
  green: {
    gradient: '',
    border: 'border-navy-700/40',
    glow: '',
    icon: 'text-green-400',
    title: 'text-green-400',
    bar: 'bg-green-500',
  },
  blue: {
    gradient: '',
    border: 'border-navy-700/40',
    glow: '',
    icon: 'text-blue-400',
    title: 'text-blue-400',
    bar: 'bg-blue-500',
  },
  orange: {
    gradient: '',
    border: 'border-navy-700/40',
    glow: '',
    icon: 'text-orange-400',
    title: 'text-orange-400',
    bar: 'bg-orange-500',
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
    <div className={`relative rounded-lg border ${colors.border} bg-navy-800/40 overflow-hidden transition-all duration-300`}>
      {/* Left accent bar */}
      <div className={`absolute left-0 top-0 bottom-0 w-1 ${colors.bar}`} />

      {/* Header */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between pl-5 pr-4 py-3 hover:bg-white/5 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          {icon && (
            <div className={`w-7 h-7 rounded-md bg-navy-700/50 flex items-center justify-center ${colors.icon}`}>
              {icon}
            </div>
          )}
          <span className={`font-semibold text-sm ${colors.title}`}>{title}</span>
        </div>
        <ChevronDown
          className={`w-4 h-4 text-gray-400 transition-transform duration-200 ${isOpen ? 'rotate-0' : '-rotate-90'}`}
        />
      </button>

      {/* Content */}
      {isOpen && (
        <div className="pl-5 pr-4 pb-5 pt-1">
          {children}
        </div>
      )}
    </div>
  )
}
