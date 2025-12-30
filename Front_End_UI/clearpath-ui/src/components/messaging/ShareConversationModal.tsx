/**
 * Modal for sharing AI conversations with team members
 */

import { useState, useEffect } from 'react'
import { X, Share2, Search, Check, Users, AlertCircle, Loader2 } from 'lucide-react'
import { Button } from '../ui/Button'
import { messagingApi } from '../../services/messagingApi'
import type { User } from '../../services/messagingApi'

interface ShareConversationModalProps {
  isOpen: boolean
  onClose: () => void
  conversationId: number
  conversationTitle: string
}

export function ShareConversationModal({
  isOpen,
  onClose,
  conversationId,
  conversationTitle,
}: ShareConversationModalProps) {
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<User[]>([])
  const [selectedUsers, setSelectedUsers] = useState<User[]>([])
  const [isSearching, setIsSearching] = useState(false)
  const [isSharing, setIsSharing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)

  // Load all users when modal opens
  useEffect(() => {
    if (isOpen) {
      const loadAllUsers = async () => {
        setIsSearching(true)
        try {
          // Search with "@" to get all users (works as a wildcard)
          const results = await messagingApi.searchUsers('@', 50)
          setSearchResults(results)
        } catch (err) {
          console.error('Failed to load users:', err)
        } finally {
          setIsSearching(false)
        }
      }
      loadAllUsers()
    }
  }, [isOpen])

  // Search users when query changes
  useEffect(() => {
    const searchUsers = async () => {
      if (searchQuery.length < 1) {
        // If no search query, reload all users
        try {
          const results = await messagingApi.searchUsers('@', 50)
          const filtered = results.filter(
            (user) => !selectedUsers.some((selected) => selected.id === user.id)
          )
          setSearchResults(filtered)
        } catch (err) {
          console.error('Failed to load users:', err)
        }
        return
      }

      setIsSearching(true)
      try {
        const results = await messagingApi.searchUsers(searchQuery)
        // Filter out already selected users
        const filtered = results.filter(
          (user) => !selectedUsers.some((selected) => selected.id === user.id)
        )
        setSearchResults(filtered)
      } catch (err) {
        console.error('Failed to search users:', err)
      } finally {
        setIsSearching(false)
      }
    }

    const debounce = setTimeout(searchUsers, 300)
    return () => clearTimeout(debounce)
  }, [searchQuery, selectedUsers])

  const handleSelectUser = (user: User) => {
    setSelectedUsers((prev) => [...prev, user])
    setSearchQuery('')
    setSearchResults([])
  }

  const handleRemoveUser = (userId: number) => {
    setSelectedUsers((prev) => prev.filter((u) => u.id !== userId))
  }

  const handleShare = async () => {
    if (selectedUsers.length === 0) return

    setIsSharing(true)
    setError(null)

    try {
      // Share with all selected users in one call
      await messagingApi.shareConversation({
        conversation_id: conversationId,
        user_ids: selectedUsers.map((u) => u.id),
        permission_level: 'read',
      })
      setSuccess(true)

      // Close after brief success message
      setTimeout(() => {
        onClose()
        setSelectedUsers([])
        setSuccess(false)
      }, 1500)
    } catch (err: any) {
      console.error('Failed to share conversation:', err)
      setError(err.response?.data?.detail || 'Failed to share conversation')
    } finally {
      setIsSharing(false)
    }
  }

  const handleClose = () => {
    setSearchQuery('')
    setSearchResults([])
    setSelectedUsers([])
    setError(null)
    setSuccess(false)
    onClose()
  }

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={handleClose}
      />

      {/* Modal */}
      <div className="relative bg-navy-900 border border-cyan-500/30 rounded-2xl shadow-2xl shadow-cyan-500/20 w-full max-w-md mx-4 overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-navy-700/50">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-gradient-to-br from-cyan-500/20 to-blue-500/20 rounded-lg">
              <Share2 className="w-5 h-5 text-cyan-400" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-white">Share Conversation</h2>
              <p className="text-xs text-gray-400 truncate max-w-[250px]">
                {conversationTitle}
              </p>
            </div>
          </div>
          <button
            onClick={handleClose}
            className="p-2 hover:bg-navy-800 rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-gray-400" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 space-y-4">
          {/* Success Message */}
          {success && (
            <div className="flex items-center gap-3 p-4 bg-green-500/10 border border-green-500/30 rounded-xl">
              <Check className="w-5 h-5 text-green-400" />
              <span className="text-sm text-green-300">
                Conversation shared successfully!
              </span>
            </div>
          )}

          {/* Error Message */}
          {error && (
            <div className="flex items-center gap-3 p-4 bg-red-500/10 border border-red-500/30 rounded-xl">
              <AlertCircle className="w-5 h-5 text-red-400" />
              <span className="text-sm text-red-300">{error}</span>
            </div>
          )}

          {!success && (
            <>
              {/* Search Input */}
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search team members..."
                  className="w-full pl-10 pr-4 py-3 bg-navy-800/50 border border-navy-600/50 rounded-xl text-white placeholder:text-gray-500 focus:outline-none focus:border-cyan-500/50 focus:ring-2 focus:ring-cyan-500/20 transition-all"
                />
                {isSearching && (
                  <Loader2 className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4 text-cyan-400 animate-spin" />
                )}
              </div>

              {/* Search Results */}
              {searchResults.length > 0 && (
                <div className="bg-navy-800/50 border border-navy-600/50 rounded-xl overflow-hidden max-h-40 overflow-y-auto">
                  {searchResults.map((user) => (
                    <button
                      key={user.id}
                      onClick={() => handleSelectUser(user)}
                      className="w-full flex items-center gap-3 px-4 py-3 hover:bg-navy-700/50 transition-colors text-left"
                    >
                      <div className="w-8 h-8 bg-gradient-to-br from-cyan-500 to-blue-600 rounded-full flex items-center justify-center">
                        <span className="text-xs font-semibold text-white">
                          {user.full_name?.charAt(0).toUpperCase() || user.email.charAt(0).toUpperCase()}
                        </span>
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium text-white truncate">
                          {user.full_name || user.email}
                        </p>
                        {user.full_name && (
                          <p className="text-xs text-gray-400 truncate">{user.email}</p>
                        )}
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {/* Selected Users */}
              {selectedUsers.length > 0 && (
                <div className="space-y-2">
                  <div className="flex items-center gap-2 text-xs text-gray-400">
                    <Users className="w-4 h-4" />
                    <span>Share with {selectedUsers.length} member{selectedUsers.length > 1 ? 's' : ''}</span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {selectedUsers.map((user) => (
                      <div
                        key={user.id}
                        className="flex items-center gap-2 px-3 py-1.5 bg-cyan-500/10 border border-cyan-500/30 rounded-full"
                      >
                        <span className="text-sm text-cyan-300">
                          {user.full_name || user.email}
                        </span>
                        <button
                          onClick={() => handleRemoveUser(user.id)}
                          className="p-0.5 hover:bg-cyan-500/20 rounded-full transition-colors"
                        >
                          <X className="w-3 h-3 text-cyan-400" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Empty State */}
              {searchQuery.length < 2 && selectedUsers.length === 0 && (
                <div className="text-center py-6 text-gray-500 text-sm">
                  <Users className="w-8 h-8 mx-auto mb-2 opacity-50" />
                  <p>Start typing to search for team members</p>
                </div>
              )}
            </>
          )}
        </div>

        {/* Footer */}
        {!success && (
          <div className="flex items-center justify-end gap-3 px-6 py-4 border-t border-navy-700/50 bg-navy-900/50">
            <Button variant="secondary" onClick={handleClose} disabled={isSharing}>
              Cancel
            </Button>
            <Button
              variant="primary"
              onClick={handleShare}
              disabled={selectedUsers.length === 0 || isSharing}
              className="min-w-[100px]"
            >
              {isSharing ? (
                <>
                  <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                  Sharing...
                </>
              ) : (
                <>
                  <Share2 className="w-4 h-4 mr-2" />
                  Share
                </>
              )}
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}

export default ShareConversationModal
