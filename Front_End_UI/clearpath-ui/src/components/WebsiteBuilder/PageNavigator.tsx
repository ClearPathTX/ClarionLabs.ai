/**
 * PageNavigator - Page list sidebar with CRUD operations
 *
 * Displays website pages, allows selection, reordering, and adding new pages.
 */
import { useState } from 'react'
import {
  FileText,
  Plus,
  GripVertical,
  Trash2,
  Edit3,
  Check,
  X,
  Home,
  Info,
  Phone as PhoneIcon,
  Briefcase,
  Image as ImageIcon,
  HelpCircle,
} from 'lucide-react'
import type { WebsitePage } from '../../types/websiteBuilder'

interface PageNavigatorProps {
  pages: WebsitePage[]
  selectedPageId: number | null
  onSelectPage: (pageId: number) => void
  onAddPage: () => void
  onDeletePage: (pageId: number) => void
  onRenamePage: (pageId: number, newName: string) => void
  onReorderPages: (pageIds: number[]) => void
}

// Map common page names to icons
const pageIcons: Record<string, React.ElementType> = {
  home: Home,
  about: Info,
  contact: PhoneIcon,
  services: Briefcase,
  portfolio: ImageIcon,
  gallery: ImageIcon,
  faq: HelpCircle,
}

const getPageIcon = (pageName: string): React.ElementType => {
  const normalizedName = pageName.toLowerCase()
  for (const [key, Icon] of Object.entries(pageIcons)) {
    if (normalizedName.includes(key)) {
      return Icon
    }
  }
  return FileText
}

export const PageNavigator = ({
  pages,
  selectedPageId,
  onSelectPage,
  onAddPage,
  onDeletePage,
  onRenamePage,
  onReorderPages,
}: PageNavigatorProps) => {
  const [editingPageId, setEditingPageId] = useState<number | null>(null)
  const [editingName, setEditingName] = useState('')
  const [draggedPageId, setDraggedPageId] = useState<number | null>(null)

  const handleStartEdit = (page: WebsitePage, e: React.MouseEvent) => {
    e.stopPropagation()
    setEditingPageId(page.id)
    setEditingName(page.name)
  }

  const handleSaveEdit = (pageId: number) => {
    if (editingName.trim()) {
      onRenamePage(pageId, editingName.trim())
    }
    setEditingPageId(null)
    setEditingName('')
  }

  const handleCancelEdit = () => {
    setEditingPageId(null)
    setEditingName('')
  }

  const handleKeyDown = (e: React.KeyboardEvent, pageId: number) => {
    if (e.key === 'Enter') {
      handleSaveEdit(pageId)
    } else if (e.key === 'Escape') {
      handleCancelEdit()
    }
  }

  const handleDragStart = (e: React.DragEvent, pageId: number) => {
    e.dataTransfer.setData('pageId', pageId.toString())
    e.dataTransfer.effectAllowed = 'move'
    setDraggedPageId(pageId)
  }

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault()
    e.dataTransfer.dropEffect = 'move'
  }

  const handleDrop = (e: React.DragEvent, targetPageId: number) => {
    e.preventDefault()
    const draggedId = parseInt(e.dataTransfer.getData('pageId'))
    if (draggedId === targetPageId) return

    // Reorder pages
    const pageIds = pages.map(p => p.id)
    const draggedIndex = pageIds.indexOf(draggedId)
    const targetIndex = pageIds.indexOf(targetPageId)

    pageIds.splice(draggedIndex, 1)
    pageIds.splice(targetIndex, 0, draggedId)

    onReorderPages(pageIds)
    setDraggedPageId(null)
  }

  const handleDragEnd = () => {
    setDraggedPageId(null)
  }

  return (
    <div className="space-y-1">
      {pages.map((page) => {
        const Icon = getPageIcon(page.name)
        const isSelected = selectedPageId === page.id
        const isEditing = editingPageId === page.id
        const isDragging = draggedPageId === page.id

        return (
          <div
            key={page.id}
            draggable={!isEditing}
            onDragStart={(e) => handleDragStart(e, page.id)}
            onDragOver={handleDragOver}
            onDrop={(e) => handleDrop(e, page.id)}
            onDragEnd={handleDragEnd}
            onClick={() => !isEditing && onSelectPage(page.id)}
            className={`
              group flex items-center gap-2 px-2 py-2 rounded-lg text-sm transition-all
              ${isSelected ? 'bg-lime-500/20 text-lime-400' : 'hover:bg-gray-800 text-gray-300'}
              ${isDragging ? 'opacity-50' : ''}
              ${isEditing ? '' : 'cursor-pointer'}
            `}
          >
            <div
              className="cursor-grab opacity-0 group-hover:opacity-100 transition-opacity"
              onMouseDown={(e) => e.stopPropagation()}
            >
              <GripVertical className="w-4 h-4 text-gray-500" />
            </div>

            <Icon className="w-4 h-4 flex-shrink-0" />

            {isEditing ? (
              <input
                type="text"
                value={editingName}
                onChange={(e) => setEditingName(e.target.value)}
                onKeyDown={(e) => handleKeyDown(e, page.id)}
                onClick={(e) => e.stopPropagation()}
                autoFocus
                className="flex-1 bg-gray-800 border border-gray-600 rounded px-2 py-0.5 text-sm focus:border-lime-500 focus:outline-none"
              />
            ) : (
              <span className="flex-1 truncate">{page.name}</span>
            )}

            {!isEditing && (
              <span className="text-xs text-gray-500 opacity-0 group-hover:opacity-100 transition-opacity">
                {page.path}
              </span>
            )}

            <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
              {isEditing ? (
                <>
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      handleSaveEdit(page.id)
                    }}
                    className="p-1 hover:bg-gray-700 rounded"
                    title="Save"
                  >
                    <Check className="w-3.5 h-3.5 text-green-400" />
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      handleCancelEdit()
                    }}
                    className="p-1 hover:bg-gray-700 rounded"
                    title="Cancel"
                  >
                    <X className="w-3.5 h-3.5 text-gray-400" />
                  </button>
                </>
              ) : (
                <>
                  <button
                    onClick={(e) => handleStartEdit(page, e)}
                    className="p-1 hover:bg-gray-700 rounded"
                    title="Rename"
                  >
                    <Edit3 className="w-3.5 h-3.5 text-gray-400" />
                  </button>
                  {pages.length > 1 && (
                    <button
                      onClick={(e) => {
                        e.stopPropagation()
                        if (confirm(`Delete "${page.name}" page?`)) {
                          onDeletePage(page.id)
                        }
                      }}
                      className="p-1 hover:bg-red-500/20 rounded"
                      title="Delete"
                    >
                      <Trash2 className="w-3.5 h-3.5 text-red-400" />
                    </button>
                  )}
                </>
              )}
            </div>
          </div>
        )
      })}

      <button
        onClick={onAddPage}
        className="w-full flex items-center gap-2 px-2 py-2 text-sm text-gray-500 hover:text-gray-300 hover:bg-gray-800 rounded-lg transition-colors"
      >
        <div className="w-4" /> {/* Spacer for alignment */}
        <Plus className="w-4 h-4" />
        <span>Add Page</span>
      </button>
    </div>
  )
}

export default PageNavigator
