/**
 * BuilderCanvas - Main preview canvas with drag-and-drop support
 *
 * Renders sections with device preview modes and handles:
 * - Drag-and-drop from toolbox (adding new sections)
 * - Drag-and-drop between sections (reordering)
 * - Section selection
 */
import { useState } from 'react'
import {
  Layers,
  GripVertical,
  Trash2,
  Copy,
  ChevronUp,
  ChevronDown,
} from 'lucide-react'
import { SectionPreview, getDefaultContent } from './SectionPreview'
import type { Section, SectionType, WebsitePage, DaisyUITheme } from '../../types/websiteBuilder'

type PreviewDevice = 'desktop' | 'tablet' | 'mobile'

interface BuilderCanvasProps {
  page: WebsitePage | null
  selectedSectionId: string | null
  previewDevice: PreviewDevice
  daisyTheme?: DaisyUITheme
  onSelectSection: (sectionId: string | null) => void
  onAddSection: (section: Section, position?: number) => void
  onDeleteSection: (sectionId: string) => void
  onDuplicateSection: (sectionId: string) => void
  onMoveSection: (sectionId: string, direction: 'up' | 'down') => void
  onReorderSections: (sectionIds: string[]) => void
}

export const BuilderCanvas = ({
  page,
  selectedSectionId,
  previewDevice,
  daisyTheme = 'light',
  onSelectSection,
  onAddSection,
  onDeleteSection,
  onDuplicateSection,
  onMoveSection,
  onReorderSections,
}: BuilderCanvasProps) => {
  const [dragOverIndex, setDragOverIndex] = useState<number | null>(null)
  const [isDraggingSection, setIsDraggingSection] = useState<string | null>(null)

  const deviceWidths = {
    desktop: 'w-full max-w-6xl',
    tablet: 'w-[768px]',
    mobile: 'w-[375px]',
  }

  // Generate a unique ID for new sections
  const generateSectionId = () => {
    return `section-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`
  }

  // Handle drop from toolbox (new section)
  const handleDrop = (e: React.DragEvent, position: number) => {
    e.preventDefault()
    setDragOverIndex(null)

    // Check if it's a new section from toolbox
    const sectionType = e.dataTransfer.getData('sectionType') as SectionType
    if (sectionType) {
      const newSection: Section = {
        id: generateSectionId(),
        type: sectionType,
        content: getDefaultContent(sectionType),
        settings: {},
      }
      onAddSection(newSection, position)
      return
    }

    // Check if it's an existing section being reordered
    const draggedSectionId = e.dataTransfer.getData('sectionId')
    if (draggedSectionId && page) {
      const sections = page.sections
      const currentIndex = sections.findIndex(s => s.id === draggedSectionId)
      if (currentIndex === -1 || currentIndex === position) return

      const newOrder = sections.map(s => s.id)
      newOrder.splice(currentIndex, 1)
      newOrder.splice(position > currentIndex ? position - 1 : position, 0, draggedSectionId)
      onReorderSections(newOrder)
    }

    setIsDraggingSection(null)
  }

  const handleDragOver = (e: React.DragEvent, index: number) => {
    e.preventDefault()
    e.dataTransfer.dropEffect = 'copy'
    setDragOverIndex(index)
  }

  const handleDragLeave = () => {
    setDragOverIndex(null)
  }

  const handleSectionDragStart = (e: React.DragEvent, sectionId: string) => {
    e.dataTransfer.setData('sectionId', sectionId)
    e.dataTransfer.effectAllowed = 'move'
    setIsDraggingSection(sectionId)
  }

  const handleSectionDragEnd = () => {
    setIsDraggingSection(null)
    setDragOverIndex(null)
  }

  // Empty state
  if (!page) {
    return (
      <div className="flex-1 flex items-center justify-center text-gray-400">
        Select a page to start editing
      </div>
    )
  }

  return (
    <div className="flex-1 overflow-auto p-6 flex justify-center bg-[#1a1a1a]">
      <div
        data-theme={daisyTheme}
        className={`bg-base-100 rounded-lg shadow-xl transition-all duration-300 h-fit ${deviceWidths[previewDevice]}`}
        style={{ minHeight: '500px' }}
      >
        {page.sections.length === 0 ? (
          // Empty page drop zone
          <div
            onDragOver={(e) => handleDragOver(e, 0)}
            onDragLeave={handleDragLeave}
            onDrop={(e) => handleDrop(e, 0)}
            className={`
              h-full min-h-[400px] flex flex-col items-center justify-center p-12
              border-2 border-dashed transition-colors
              ${dragOverIndex === 0 ? 'border-lime-500 bg-lime-50' : 'border-gray-200'}
            `}
          >
            <Layers className="w-12 h-12 text-gray-300 mb-3" />
            <p className="text-gray-500 mb-1">Start building your page</p>
            <p className="text-gray-400 text-sm text-center">
              Drag sections from the left panel
            </p>
          </div>
        ) : (
          // Sections list with drop zones
          <div className="relative">
            {page.sections.map((section, index) => (
              <div key={section.id}>
                {/* Drop zone before this section */}
                <div
                  onDragOver={(e) => handleDragOver(e, index)}
                  onDragLeave={handleDragLeave}
                  onDrop={(e) => handleDrop(e, index)}
                  className={`
                    h-1 transition-all
                    ${dragOverIndex === index ? 'h-12 bg-lime-100 border-2 border-dashed border-lime-500 mx-2' : ''}
                  `}
                />

                {/* Section with controls */}
                <div
                  className={`
                    relative group
                    ${isDraggingSection === section.id ? 'opacity-50' : ''}
                  `}
                >
                  {/* Section controls - positioned on left edge */}
                  <div className={`
                    absolute left-0 top-0 bottom-0 w-8 flex flex-col items-center justify-center gap-0.5
                    opacity-0 group-hover:opacity-100 transition-opacity z-20
                    bg-gradient-to-r from-gray-900/90 to-transparent
                  `}>
                    {/* Drag handle */}
                    <div
                      draggable
                      onDragStart={(e) => handleSectionDragStart(e, section.id)}
                      onDragEnd={handleSectionDragEnd}
                      className="p-1 text-white/70 hover:text-white cursor-grab active:cursor-grabbing"
                      title="Drag to reorder"
                    >
                      <GripVertical className="w-3.5 h-3.5" />
                    </div>

                    {/* Move up */}
                    {index > 0 && (
                      <button
                        onClick={() => onMoveSection(section.id, 'up')}
                        className="p-1 text-white/70 hover:text-white"
                        title="Move up"
                      >
                        <ChevronUp className="w-3.5 h-3.5" />
                      </button>
                    )}

                    {/* Move down */}
                    {index < page.sections.length - 1 && (
                      <button
                        onClick={() => onMoveSection(section.id, 'down')}
                        className="p-1 text-white/70 hover:text-white"
                        title="Move down"
                      >
                        <ChevronDown className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>

                  {/* Top-right controls */}
                  <div className={`
                    absolute right-2 top-2 flex gap-0.5
                    opacity-0 group-hover:opacity-100 transition-opacity z-20
                  `}>
                    {/* Duplicate */}
                    <button
                      onClick={() => onDuplicateSection(section.id)}
                      className="p-1.5 bg-gray-900/80 text-white rounded hover:bg-gray-800"
                      title="Duplicate section"
                    >
                      <Copy className="w-3 h-3" />
                    </button>

                    {/* Delete */}
                    <button
                      onClick={() => {
                        if (confirm('Delete this section?')) {
                          onDeleteSection(section.id)
                        }
                      }}
                      className="p-1.5 bg-red-600/90 text-white rounded hover:bg-red-500"
                      title="Delete section"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>

                  {/* Section preview */}
                  <SectionPreview
                    section={section}
                    isSelected={selectedSectionId === section.id}
                    onClick={() => onSelectSection(section.id)}
                  />
                </div>
              </div>
            ))}

            {/* Drop zone after last section */}
            <div
              onDragOver={(e) => handleDragOver(e, page.sections.length)}
              onDragLeave={handleDragLeave}
              onDrop={(e) => handleDrop(e, page.sections.length)}
              className={`
                h-4 transition-all
                ${dragOverIndex === page.sections.length ? 'h-12 bg-lime-100 border-2 border-dashed border-lime-500 mx-2' : ''}
              `}
            />
          </div>
        )}
      </div>
    </div>
  )
}

export default BuilderCanvas
