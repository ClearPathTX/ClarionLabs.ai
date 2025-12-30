/**
 * SectionToolbox - Draggable section types panel
 *
 * Displays available section types that can be dragged onto the canvas.
 * Uses the section registry for all section definitions.
 */
import * as LucideIcons from 'lucide-react'
import { getSectionsGroupedByCategory } from '../../config/sectionRegistry'
import type { SectionType } from '../../types/websiteBuilder'

interface SectionToolboxProps {
  onDragStart: (type: SectionType) => void
  onAddSection?: (type: SectionType) => void
}

// Dynamic icon lookup from Lucide
const getIcon = (iconName: string): React.ElementType => {
  // Handle special cases for icon names
  const iconMap: Record<string, string> = {
    'ImageIcon': 'Image',
  }
  const resolvedName = iconMap[iconName] || iconName
  return (LucideIcons as any)[resolvedName] || LucideIcons.Layers
}

export const SectionToolbox = ({ onDragStart, onAddSection }: SectionToolboxProps) => {
  // Get sections grouped by category from registry
  const groupedSections = getSectionsGroupedByCategory()

  const handleDragStart = (e: React.DragEvent, type: string) => {
    e.dataTransfer.setData('sectionType', type)
    e.dataTransfer.effectAllowed = 'copy'
    onDragStart(type as SectionType)
  }

  return (
    <div className="space-y-3">
      {groupedSections.map(category => (
        <div key={category.id}>
          <div className="text-[10px] font-semibold text-gray-500 uppercase tracking-wider px-1 mb-1.5">
            {category.name}
          </div>
          <div className="space-y-0.5">
            {category.sections.map(section => {
              const Icon = getIcon(section.icon)
              return (
                <div
                  key={section.type}
                  draggable
                  onDragStart={(e) => handleDragStart(e, section.type)}
                  onClick={() => onAddSection?.(section.type as SectionType)}
                  className="flex items-center gap-2 px-2 py-1.5 text-sm text-gray-400 hover:text-gray-200 hover:bg-gray-800/70 rounded transition-colors cursor-pointer group"
                  title={section.description}
                >
                  <Icon className="w-3.5 h-3.5 text-gray-500 group-hover:text-gray-400 flex-shrink-0" />
                  <span className="text-xs truncate flex-1">{section.name}</span>
                  {section.isPro && (
                    <span className="text-[8px] bg-amber-500/20 text-amber-400 px-1 rounded">PRO</span>
                  )}
                </div>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}

export default SectionToolbox
