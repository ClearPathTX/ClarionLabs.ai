import React, { useState } from 'react'
import { ChevronDown } from 'lucide-react'

interface CollapsibleSectionProps {
  title: string
  defaultOpen?: boolean
  children: React.ReactNode
  icon?: React.ReactNode
  accentColor?: 'cyan' | 'purple' | 'green' | 'blue' | 'orange' | 'teal'
}

const accentColors = {
  cyan: {
    gradient: '',
    border: 'border-(--hairline)',
    glow: '',
    icon: 'text-(--accent)',
    title: 'text-(--accent)',
    bar: 'bg-(--accent)',
  },
  purple: {
    gradient: '',
    border: 'border-(--hairline)',
    glow: '',
    icon: 'text-(--accent-2)',
    title: 'text-(--accent-2)',
    bar: 'bg-(--accent-2)',
  },
  green: {
    gradient: '',
    border: 'border-(--hairline)',
    glow: '',
    icon: 'text-(--ok)',
    title: 'text-(--ok)',
    bar: 'bg-(--ok)',
  },
  blue: {
    gradient: '',
    border: 'border-(--hairline)',
    glow: '',
    icon: 'text-(--accent)',
    title: 'text-(--accent)',
    bar: 'bg-(--accent)',
  },
  orange: {
    gradient: '',
    border: 'border-(--hairline)',
    glow: '',
    icon: 'text-(--warn)',
    title: 'text-(--warn)',
    bar: 'bg-(--warn-soft)0',
  },
  // Teal: distinguishes the auto-parsed VOB Policy Details section from
  // adjacent sections (cyan/orange/green are already in use for Stedi /
  // Patient & Insurance / Biller Review on the same drawer).
  teal: {
    gradient: '',
    border: 'border-(--hairline)',
    glow: '',
    icon: 'text-teal-400',
    title: 'text-teal-400',
    bar: 'bg-teal-400',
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
    <div className={`relative rounded-lg border ${colors.border} bg-(--surface-2) transition-all duration-300 ${isOpen ? '' : 'overflow-hidden'}`}>
      {/* Left accent bar */}
      <div className={`absolute left-0 top-0 bottom-0 w-1 ${colors.bar}`} />

      {/* Header */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full flex items-center justify-between pl-5 pr-4 py-3 hover:bg-(--surface)/5 transition-colors"
      >
        <div className="flex items-center gap-2.5">
          {icon && (
            <div className={`w-7 h-7 rounded-md bg-(--surface-3) flex items-center justify-center ${colors.icon}`}>
              {icon}
            </div>
          )}
          <span className={`font-semibold text-sm ${colors.title}`}>{title}</span>
        </div>
        <ChevronDown
          className={`w-4 h-4 text-(--ink-soft) transition-transform duration-200 ${isOpen ? 'rotate-0' : '-rotate-90'}`}
        />
      </button>

      {/* Content */}
      {isOpen && (
        <div className="pl-5 pr-4 pb-5 pt-1 break-words min-w-0">
          {children}
        </div>
      )}
    </div>
  )
}
