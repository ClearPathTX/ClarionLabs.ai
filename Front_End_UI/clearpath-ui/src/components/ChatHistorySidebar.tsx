import { useState, useEffect } from 'react'
import {
  MessageSquare,
  Plus,
  Search,
  Pin,
  Trash2,
  Archive,
  MoreVertical,
  Edit2
} from 'lucide-react'
import { Button } from './ui/Button'
import { Input } from './ui/Input'
import { conversationApi, type Conversation } from '../services/conversationApi'

interface ChatHistorySidebarProps {
  currentConversationId: number | null
  onConversationSelect: (conversationId: number) => void
  onNewChat: () => void
  onConversationDeleted?: (conversationId: number) => void
  isVisible: boolean
}

export const ChatHistorySidebar = ({
  currentConversationId,
  onConversationSelect,
  onNewChat,
  onConversationDeleted,
  isVisible
}: ChatHistorySidebarProps) => {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [openMenuId, setOpenMenuId] = useState<number | null>(null)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editTitle, setEditTitle] = useState('')
  const [deleteConfirmId, setDeleteConfirmId] = useState<number | null>(null)

  // Load conversations on mount and when search changes
  useEffect(() => {
    loadConversations()
  }, [searchQuery])

  const loadConversations = async () => {
    setIsLoading(true)
    setError(null)

    try {
      console.log('Loading conversations...')
      const data = await conversationApi.getConversations({
        search: searchQuery || undefined,
        include_archived: false,
        limit: 50
      })
      const convList = Array.isArray(data) ? data : []
      console.log(`Loaded ${convList.length} conversations:`, convList)
      setConversations(convList)
    } catch (err) {
      console.error('Error loading conversations:', err)
      console.error('Error details:', err instanceof Error ? err.message : String(err))
      setError('Failed to load conversations')
    } finally {
      setIsLoading(false)
    }
  }

  const handleTogglePin = async (conv: Conversation, e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      await conversationApi.togglePin(conv.id, !conv.is_pinned)
      await loadConversations()
      setOpenMenuId(null)
    } catch (err) {
      console.error('Error toggling pin:', err)
    }
  }

  const handleArchive = async (convId: number, e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      await conversationApi.toggleArchive(convId, true)
      await loadConversations()
      setOpenMenuId(null)
      if (currentConversationId === convId) {
        onNewChat()
      }
    } catch (err) {
      console.error('Error archiving conversation:', err)
    }
  }

  const handleStartEdit = (conv: Conversation, e: React.MouseEvent) => {
    e.stopPropagation()
    setEditingId(conv.id)
    setEditTitle(conv.title)
    setOpenMenuId(null)
  }

  const handleSaveEdit = async (convId: number) => {
    if (!editTitle.trim()) return

    try {
      await conversationApi.renameConversation(convId, editTitle)
      await loadConversations()
      setEditingId(null)
    } catch (err) {
      console.error('Error renaming conversation:', err)
    }
  }

  const handleCancelEdit = () => {
    setEditingId(null)
    setEditTitle('')
  }

  const handleDeleteClick = (convId: number, e: React.MouseEvent) => {
    e.stopPropagation()
    setDeleteConfirmId(convId)
    setOpenMenuId(null)
  }

  const handleConfirmDelete = async (convId: number, e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      await conversationApi.deleteConversation(convId)
      await loadConversations()
      setDeleteConfirmId(null)

      if (currentConversationId === convId) {
        onNewChat()
      }

      onConversationDeleted?.(convId)
    } catch (err) {
      console.error('Error deleting conversation:', err)
    }
  }

  const handleCancelDelete = (e: React.MouseEvent) => {
    e.stopPropagation()
    setDeleteConfirmId(null)
  }

  const formatDate = (dateString: string) => {
    const date = new Date(dateString)
    const now = new Date()
    const diffMs = now.getTime() - date.getTime()
    const diffMins = Math.floor(diffMs / 60000)
    const diffHours = Math.floor(diffMs / 3600000)
    const diffDays = Math.floor(diffMs / 86400000)

    if (diffMins < 1) return 'Just now'
    if (diffMins < 60) return `${diffMins}m ago`
    if (diffHours < 24) return `${diffHours}h ago`
    if (diffDays < 7) return `${diffDays}d ago`

    return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
  }

  if (!isVisible) return null

  return (
    <aside className="w-80 bg-surface border-r border-navy-500/30 flex flex-col h-full transition-all duration-300 ease-in-out">
      {/* Header */}
      <div className="p-4 border-b border-navy-500/30">
        <Button
          variant="glow"
          size="sm"
          onClick={onNewChat}
          className="w-full mb-3"
        >
          <Plus className="w-4 h-4 mr-2" />
          New Chat
        </Button>

        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <Input
            placeholder="Search conversations..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="pl-10"
          />
        </div>
      </div>

      {/* Conversation List */}
      <div className="flex-1 overflow-y-auto">
        {isLoading && conversations.length === 0 ? (
          <div className="p-4 text-center text-gray-400 text-sm">
            Loading conversations...
          </div>
        ) : error ? (
          <div className="p-4 text-center text-red-400 text-sm">
            {error}
          </div>
        ) : conversations.length === 0 ? (
          <div className="p-4 text-center text-gray-500 text-sm">
            <MessageSquare className="w-8 h-8 mx-auto mb-2 opacity-50" />
            {searchQuery ? 'No conversations found' : 'No conversations yet'}
          </div>
        ) : (
          <div className="p-2">
            {conversations.map((conv) => (
              <div
                key={conv.id}
                onClick={() => {
                  if (!editingId && !deleteConfirmId) {
                    onConversationSelect(conv.id)
                  }
                }}
                className={`
                  group relative p-3 rounded-brand mb-1 cursor-pointer transition-all
                  ${currentConversationId === conv.id
                    ? 'bg-gradient-to-r from-primary-500/20 to-cyan-500/20 border border-primary-500/30'
                    : 'hover:bg-navy-700/30'
                  }
                  ${deleteConfirmId === conv.id ? 'bg-red-500/10 border border-red-500/30' : ''}
                `}
              >
                {deleteConfirmId === conv.id ? (
                  // Delete Confirmation
                  <div className="space-y-2">
                    <p className="text-sm text-red-400 font-medium">Delete this conversation?</p>
                    <div className="flex gap-2">
                      <Button
                        variant="tertiary"
                        size="sm"
                        onClick={(e) => handleConfirmDelete(conv.id, e)}
                        className="flex-1 !bg-red-500/20 !text-red-400 hover:!bg-red-500/30"
                      >
                        Delete
                      </Button>
                      <Button
                        variant="tertiary"
                        size="sm"
                        onClick={handleCancelDelete}
                        className="flex-1"
                      >
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : editingId === conv.id ? (
                  // Edit Mode
                  <div className="space-y-2">
                    <Input
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') handleSaveEdit(conv.id)
                        if (e.key === 'Escape') handleCancelEdit()
                      }}
                      autoFocus
                      className="text-sm"
                    />
                    <div className="flex gap-2">
                      <Button
                        variant="tertiary"
                        size="sm"
                        onClick={() => handleSaveEdit(conv.id)}
                        className="flex-1"
                      >
                        Save
                      </Button>
                      <Button
                        variant="tertiary"
                        size="sm"
                        onClick={handleCancelEdit}
                        className="flex-1"
                      >
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : (
                  // Normal Display
                  <>
                    <div className="flex items-start justify-between gap-2 mb-1">
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2">
                          {conv.is_pinned && (
                            <Pin className="w-3 h-3 text-cyan-400 flex-shrink-0" />
                          )}
                          <h4 className="text-sm font-medium text-white truncate">
                            {conv.title}
                          </h4>
                        </div>
                      </div>

                      <div className="relative flex-shrink-0">
                        <button
                          onClick={(e) => {
                            e.stopPropagation()
                            setOpenMenuId(openMenuId === conv.id ? null : conv.id)
                          }}
                          className="p-1 rounded hover:bg-navy-600/30 opacity-0 group-hover:opacity-100 transition-all duration-200"
                        >
                          <MoreVertical className="w-3.5 h-3.5 text-gray-400 hover:text-gray-300" />
                        </button>

                        {openMenuId === conv.id && (
                          <>
                            <div
                              className="fixed inset-0 z-10"
                              onClick={() => setOpenMenuId(null)}
                            />
                            <div className="absolute right-0 top-6 min-w-[140px] bg-navy-800/95 backdrop-blur-sm border border-navy-600/40 rounded-md shadow-2xl z-20 py-1">
                              <button
                                onClick={(e) => handleTogglePin(conv, e)}
                                className="w-full px-3 py-1.5 text-left text-xs text-gray-300 hover:bg-navy-700/50 transition-colors flex items-center gap-2"
                              >
                                <Pin className="w-3.5 h-3.5 text-cyan-400" />
                                <span>{conv.is_pinned ? 'Unpin' : 'Pin'}</span>
                              </button>
                              <button
                                onClick={(e) => handleStartEdit(conv, e)}
                                className="w-full px-3 py-1.5 text-left text-xs text-gray-300 hover:bg-navy-700/50 transition-colors flex items-center gap-2"
                              >
                                <Edit2 className="w-3.5 h-3.5 text-blue-400" />
                                <span>Rename</span>
                              </button>
                              <button
                                onClick={(e) => handleArchive(conv.id, e)}
                                className="w-full px-3 py-1.5 text-left text-xs text-gray-300 hover:bg-navy-700/50 transition-colors flex items-center gap-2"
                              >
                                <Archive className="w-3.5 h-3.5 text-purple-400" />
                                <span>Archive</span>
                              </button>
                              <div className="my-1 h-px bg-navy-600/30" />
                              <button
                                onClick={(e) => handleDeleteClick(conv.id, e)}
                                className="w-full px-3 py-1.5 text-left text-xs text-red-400 hover:bg-red-500/10 transition-colors flex items-center gap-2"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                                <span>Delete</span>
                              </button>
                            </div>
                          </>
                        )}
                      </div>
                    </div>

                    <div className="flex items-center justify-between text-xs text-gray-500">
                      <span>{conv.message_count} messages</span>
                      <span>{formatDate(conv.updated_at)}</span>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  )
}
