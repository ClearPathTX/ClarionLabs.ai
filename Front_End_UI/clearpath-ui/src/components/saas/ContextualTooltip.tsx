import { useState, useRef, useEffect } from 'react'
import { Info } from 'lucide-react'

interface ContextualTooltipProps {
  text: string
  className?: string
  iconSize?: number
}

/**
 * Lightweight contextual help tooltip — renders a small info icon
 * that shows a popover on hover/click.
 */
export const ContextualTooltip = ({
  text,
  className = '',
  iconSize = 14,
}: ContextualTooltipProps) => {
  const [visible, setVisible] = useState(false)
  const [position, setPosition] = useState<'bottom' | 'top'>('bottom')
  const triggerRef = useRef<HTMLButtonElement>(null)
  const tooltipRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!visible || !triggerRef.current) return
    const rect = triggerRef.current.getBoundingClientRect()
    const spaceBelow = window.innerHeight - rect.bottom
    setPosition(spaceBelow < 120 ? 'top' : 'bottom')
  }, [visible])

  useEffect(() => {
    if (!visible) return
    const handleClickOutside = (e: MouseEvent) => {
      if (
        tooltipRef.current && !tooltipRef.current.contains(e.target as Node) &&
        triggerRef.current && !triggerRef.current.contains(e.target as Node)
      ) {
        setVisible(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [visible])

  return (
    <span className={`relative inline-flex items-center ${className}`}>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => setVisible(!visible)}
        onMouseEnter={() => setVisible(true)}
        onMouseLeave={() => setVisible(false)}
        className="p-0.5 rounded text-gray-500 hover:text-cyan-400 transition-colors focus:outline-none"
        aria-label="More info"
      >
        <Info style={{ width: iconSize, height: iconSize }} />
      </button>

      {visible && (
        <div
          ref={tooltipRef}
          className={`absolute z-50 w-56 px-3 py-2.5 text-xs text-gray-200 leading-relaxed bg-navy-800 border border-navy-600/50 rounded-lg shadow-xl shadow-black/30 ${
            position === 'bottom'
              ? 'top-full mt-1.5 left-1/2 -translate-x-1/2'
              : 'bottom-full mb-1.5 left-1/2 -translate-x-1/2'
          }`}
        >
          {text}
          <div
            className={`absolute left-1/2 -translate-x-1/2 w-2 h-2 bg-navy-800 border-navy-600/50 rotate-45 ${
              position === 'bottom'
                ? '-top-1 border-l border-t'
                : '-bottom-1 border-r border-b'
            }`}
          />
        </div>
      )}
    </span>
  )
}
