/**
 * Team Messaging Page
 * - Direct Messages (1:1)
 * - Shared AI Conversations
 * - Group Chat Rooms
 */

import { useState, useEffect, useRef, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  MessageSquare,
  Users,
  Share2,
  Send,
  Plus,
  Search,
  Settings,
  UserPlus,
  ChevronLeft,
  Check,
  CheckCheck,
  X,
} from 'lucide-react'
import { ProfileButton } from '../components/ProfileButton'
import { messagingApi } from '../services/messagingApi'
import type {
  DMConversation,
  DirectMessage,
  ConversationShare,
  ChatRoom,
  ChatRoomDetail,
  ChatRoomMessage,
  UserBrief,
} from '../services/messagingApi'
import { useUnreadCounts } from '../hooks/useUnreadCounts'

// Tab types
type TabType = 'dms' | 'rooms' | 'shared'

// Format relative time
function formatRelativeTime(dateString: string): string {
  const date = new Date(dateString)
  const now = new Date()
  const diffMs = now.getTime() - date.getTime()
  const diffMins = Math.floor(diffMs / 60000)
  const diffHours = Math.floor(diffMs / 3600000)
  const diffDays = Math.floor(diffMs / 86400000)

  if (diffMins < 1) return 'just now'
  if (diffMins < 60) return `${diffMins}m ago`
  if (diffHours < 24) return `${diffHours}h ago`
  if (diffDays < 7) return `${diffDays}d ago`
  return date.toLocaleDateString()
}

// Format message time
function formatMessageTime(dateString: string): string {
  const date = new Date(dateString)
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

export default function Messages() {
  const navigate = useNavigate()

  // State
  const [activeTab, setActiveTab] = useState<TabType>('dms')
  const [searchQuery, setSearchQuery] = useState('')

  // DM state
  const [dmConversations, setDMConversations] = useState<DMConversation[]>([])
  const [selectedDMUser, setSelectedDMUser] = useState<UserBrief | null>(null)
  const [dmMessages, setDMMessages] = useState<DirectMessage[]>([])
  const [dmInput, setDmInput] = useState('')

  // Room state
  const [rooms, setRooms] = useState<ChatRoom[]>([])
  const [selectedRoom, setSelectedRoom] = useState<ChatRoomDetail | null>(null)
  const [roomMessages, setRoomMessages] = useState<ChatRoomMessage[]>([])
  const [roomInput, setRoomInput] = useState('')

  // Shared state
  const [sharedConversations, setSharedConversations] = useState<ConversationShare[]>([])

  // UI state
  const [isLoading, setIsLoading] = useState(true)
  const [isSending, setIsSending] = useState(false)
  const [showNewDMModal, setShowNewDMModal] = useState(false)
  const [showNewRoomModal, setShowNewRoomModal] = useState(false)
  const [userSearchQuery, setUserSearchQuery] = useState('')
  const [searchedUsers, setSearchedUsers] = useState<UserBrief[]>([])
  const [newRoomName, setNewRoomName] = useState('')
  const [newRoomDescription, setNewRoomDescription] = useState('')
  const [selectedNewRoomMembers, setSelectedNewRoomMembers] = useState<UserBrief[]>([])

  // Refs
  const messagesEndRef = useRef<HTMLDivElement>(null)

  // Unread counts hook
  const { counts, refetch: refetchCounts } = useUnreadCounts()

  // Scroll to bottom of messages
  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }

  // Load initial data based on active tab
  useEffect(() => {
    const loadData = async () => {
      setIsLoading(true)
      try {
        if (activeTab === 'dms') {
          const convos = await messagingApi.getDMConversations()
          setDMConversations(convos)
        } else if (activeTab === 'rooms') {
          const roomList = await messagingApi.getRooms()
          setRooms(roomList)
        } else if (activeTab === 'shared') {
          const shared = await messagingApi.getSharedWithMe()
          setSharedConversations(shared)
        }
      } catch (error) {
        console.error('Error loading data:', error)
      } finally {
        setIsLoading(false)
      }
    }
    loadData()
  }, [activeTab])

  // Load DM messages when user is selected
  useEffect(() => {
    if (!selectedDMUser) {
      setDMMessages([])
      return
    }

    const loadMessages = async () => {
      try {
        const messages = await messagingApi.getDMThread(selectedDMUser.id)
        setDMMessages(messages)
        // Mark as read
        await messagingApi.markAllDMsRead(selectedDMUser.id)
        refetchCounts()
        scrollToBottom()
      } catch (error) {
        console.error('Error loading DM messages:', error)
      }
    }
    loadMessages()
  }, [selectedDMUser, refetchCounts])

  // Load room messages when room is selected
  useEffect(() => {
    if (!selectedRoom) {
      setRoomMessages([])
      return
    }

    const loadMessages = async () => {
      try {
        const messages = await messagingApi.getRoomMessages(selectedRoom.id)
        setRoomMessages(messages)
        // Mark room as read
        await messagingApi.markRoomRead(selectedRoom.id)
        refetchCounts()
        scrollToBottom()
      } catch (error) {
        console.error('Error loading room messages:', error)
      }
    }
    loadMessages()
  }, [selectedRoom, refetchCounts])

  // Scroll when messages change
  useEffect(() => {
    scrollToBottom()
  }, [dmMessages, roomMessages])

  // Load all users when modal opens
  const loadAllUsers = useCallback(async () => {
    try {
      // Search with "@" to get all users (works as a wildcard for emails)
      const users = await messagingApi.searchUsers('@', 50)
      setSearchedUsers(users)
    } catch (error) {
      console.error('Error loading users:', error)
    }
  }, [])

  // Load users when New DM or New Room modal opens
  useEffect(() => {
    if (showNewDMModal || showNewRoomModal) {
      loadAllUsers()
    }
  }, [showNewDMModal, showNewRoomModal, loadAllUsers])

  // Search users for new DM or room
  const handleUserSearch = useCallback(async (query: string) => {
    if (query.length < 1) {
      // If empty, load all users
      loadAllUsers()
      return
    }
    try {
      const users = await messagingApi.searchUsers(query)
      setSearchedUsers(users)
    } catch (error) {
      console.error('Error searching users:', error)
    }
  }, [loadAllUsers])

  // Debounce user search
  useEffect(() => {
    const timer = setTimeout(() => {
      handleUserSearch(userSearchQuery)
    }, 300)
    return () => clearTimeout(timer)
  }, [userSearchQuery, handleUserSearch])

  // Send DM
  const handleSendDM = async () => {
    if (!selectedDMUser || !dmInput.trim() || isSending) return

    setIsSending(true)
    try {
      const message = await messagingApi.sendDM(selectedDMUser.id, dmInput.trim())
      setDMMessages(prev => [...prev, message])
      setDmInput('')
      // Refresh conversations to update last message
      const convos = await messagingApi.getDMConversations()
      setDMConversations(convos)
    } catch (error) {
      console.error('Error sending DM:', error)
    } finally {
      setIsSending(false)
    }
  }

  // Send room message
  const handleSendRoomMessage = async () => {
    if (!selectedRoom || !roomInput.trim() || isSending) return

    setIsSending(true)
    try {
      const message = await messagingApi.sendRoomMessage(selectedRoom.id, roomInput.trim())
      setRoomMessages(prev => [...prev, message])
      setRoomInput('')
      // Refresh rooms to update last activity
      const roomList = await messagingApi.getRooms()
      setRooms(roomList)
    } catch (error) {
      console.error('Error sending room message:', error)
    } finally {
      setIsSending(false)
    }
  }

  // Start new DM
  const handleStartNewDM = (user: UserBrief) => {
    setSelectedDMUser(user)
    setShowNewDMModal(false)
    setUserSearchQuery('')
    setSearchedUsers([])
  }

  // Create new room
  const handleCreateRoom = async () => {
    if (!newRoomName.trim()) return

    try {
      const room = await messagingApi.createRoom({
        name: newRoomName.trim(),
        description: newRoomDescription.trim() || undefined,
        member_ids: selectedNewRoomMembers.map(u => u.id),
      })
      setRooms(prev => [room, ...prev])
      setSelectedRoom(room)
      setShowNewRoomModal(false)
      setNewRoomName('')
      setNewRoomDescription('')
      setSelectedNewRoomMembers([])
      setUserSearchQuery('')
    } catch (error) {
      console.error('Error creating room:', error)
    }
  }

  // Filter conversations by search
  const filteredDMConversations = dmConversations.filter(conv => {
    const name = conv.other_user.full_name || conv.other_user.email
    return name.toLowerCase().includes(searchQuery.toLowerCase())
  })

  const filteredRooms = rooms.filter(room =>
    room.name.toLowerCase().includes(searchQuery.toLowerCase())
  )

  const filteredShared = sharedConversations.filter(share =>
    share.conversation_title.toLowerCase().includes(searchQuery.toLowerCase())
  )

  return (
    <div className="h-screen flex flex-col bg-navy-900">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 flex-shrink-0 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>
        <div className="max-w-full flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div
              className="relative group cursor-pointer"
              onClick={() => navigate('/home')}
            >
              <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
              <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
            </div>
            <div className="flex items-center gap-2">
              <MessageSquare className="w-5 h-5 text-violet-400" />
              <div className="flex flex-col">
                <h1 className="text-xl font-bold bg-gradient-to-r from-white via-violet-100 to-purple-100 bg-clip-text text-transparent">
                  Team Messages
                </h1>
                <p className="text-xs text-violet-400/70 font-medium">Chat & Share Conversations</p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <ProfileButton />
          </div>
        </div>
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      <div className="flex flex-1 overflow-hidden">
      {/* Sidebar */}
      <div className="w-80 border-r border-white/10 flex flex-col">
        {/* Tab Buttons */}
        <div className="flex border-b border-white/10">
          <button
            onClick={() => { setActiveTab('dms'); setSelectedDMUser(null); setSelectedRoom(null) }}
            className={`flex-1 py-3 px-4 flex items-center justify-center gap-2 text-sm font-medium transition-colors ${
              activeTab === 'dms'
                ? 'text-cyan-400 border-b-2 border-cyan-400 bg-cyan-400/5'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            <MessageSquare className="h-4 w-4" />
            DMs
            {counts.direct_messages > 0 && (
              <span className="bg-cyan-500 text-white text-xs px-1.5 py-0.5 rounded-full">
                {counts.direct_messages}
              </span>
            )}
          </button>
          <button
            onClick={() => { setActiveTab('rooms'); setSelectedDMUser(null); setSelectedRoom(null) }}
            className={`flex-1 py-3 px-4 flex items-center justify-center gap-2 text-sm font-medium transition-colors ${
              activeTab === 'rooms'
                ? 'text-cyan-400 border-b-2 border-cyan-400 bg-cyan-400/5'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            <Users className="h-4 w-4" />
            Rooms
            {counts.room_messages > 0 && (
              <span className="bg-cyan-500 text-white text-xs px-1.5 py-0.5 rounded-full">
                {counts.room_messages}
              </span>
            )}
          </button>
          <button
            onClick={() => { setActiveTab('shared'); setSelectedDMUser(null); setSelectedRoom(null) }}
            className={`flex-1 py-3 px-4 flex items-center justify-center gap-2 text-sm font-medium transition-colors ${
              activeTab === 'shared'
                ? 'text-cyan-400 border-b-2 border-cyan-400 bg-cyan-400/5'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            <Share2 className="h-4 w-4" />
            Shared
            {counts.shared_conversations > 0 && (
              <span className="bg-cyan-500 text-white text-xs px-1.5 py-0.5 rounded-full">
                {counts.shared_conversations}
              </span>
            )}
          </button>
        </div>

        {/* Search & New Button */}
        <div className="p-3 space-y-2">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-500" />
            <input
              type="text"
              placeholder="Search..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full bg-navy-800 border border-white/10 rounded-lg pl-10 pr-4 py-2 text-sm text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
            />
          </div>
          {activeTab === 'dms' && (
            <button
              onClick={() => setShowNewDMModal(true)}
              className="w-full flex items-center justify-center gap-2 bg-cyan-600 hover:bg-cyan-500 text-white py-2 rounded-lg text-sm font-medium transition-colors"
            >
              <Plus className="h-4 w-4" />
              New Message
            </button>
          )}
          {activeTab === 'rooms' && (
            <button
              onClick={() => setShowNewRoomModal(true)}
              className="w-full flex items-center justify-center gap-2 bg-cyan-600 hover:bg-cyan-500 text-white py-2 rounded-lg text-sm font-medium transition-colors"
            >
              <Plus className="h-4 w-4" />
              New Room
            </button>
          )}
        </div>

        {/* Conversation List */}
        <div className="flex-1 overflow-y-auto">
          {isLoading ? (
            <div className="flex items-center justify-center py-8">
              <div className="animate-spin rounded-full h-6 w-6 border-b-2 border-cyan-400" />
            </div>
          ) : (
            <>
              {/* DM Conversations */}
              {activeTab === 'dms' && (
                filteredDMConversations.length === 0 ? (
                  <div className="text-center py-8 text-gray-500">
                    <MessageSquare className="h-8 w-8 mx-auto mb-2 opacity-50" />
                    <p>No conversations yet</p>
                    <p className="text-sm">Start a new message!</p>
                  </div>
                ) : (
                  filteredDMConversations.map((conv) => (
                    <button
                      key={conv.other_user.id}
                      onClick={() => setSelectedDMUser(conv.other_user)}
                      className={`w-full p-3 flex items-start gap-3 hover:bg-white/5 transition-colors border-b border-white/5 ${
                        selectedDMUser?.id === conv.other_user.id ? 'bg-cyan-500/10' : ''
                      }`}
                    >
                      <div className="h-10 w-10 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white font-medium">
                        {(conv.other_user.full_name || conv.other_user.email)[0].toUpperCase()}
                      </div>
                      <div className="flex-1 min-w-0 text-left">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-white truncate">
                            {conv.other_user.full_name || conv.other_user.email}
                          </span>
                          {conv.last_message && (
                            <span className="text-xs text-gray-500">
                              {formatRelativeTime(conv.last_message.created_at)}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <p className="text-sm text-gray-400 truncate flex-1">
                            {conv.last_message?.content || 'No messages yet'}
                          </p>
                          {conv.unread_count > 0 && (
                            <span className="bg-cyan-500 text-white text-xs px-1.5 py-0.5 rounded-full min-w-[20px] text-center">
                              {conv.unread_count}
                            </span>
                          )}
                        </div>
                      </div>
                    </button>
                  ))
                )
              )}

              {/* Rooms */}
              {activeTab === 'rooms' && (
                filteredRooms.length === 0 ? (
                  <div className="text-center py-8 text-gray-500">
                    <Users className="h-8 w-8 mx-auto mb-2 opacity-50" />
                    <p>No rooms yet</p>
                    <p className="text-sm">Create a new room!</p>
                  </div>
                ) : (
                  filteredRooms.map((room) => (
                    <button
                      key={room.id}
                      onClick={async () => {
                        const detail = await messagingApi.getRoom(room.id)
                        setSelectedRoom(detail)
                      }}
                      className={`w-full p-3 flex items-start gap-3 hover:bg-white/5 transition-colors border-b border-white/5 ${
                        selectedRoom?.id === room.id ? 'bg-cyan-500/10' : ''
                      }`}
                    >
                      <div className="h-10 w-10 rounded-lg bg-gradient-to-br from-purple-500 to-pink-600 flex items-center justify-center text-white font-medium">
                        <Users className="h-5 w-5" />
                      </div>
                      <div className="flex-1 min-w-0 text-left">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-white truncate">{room.name}</span>
                          <span className="text-xs text-gray-500">
                            {formatRelativeTime(room.updated_at)}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          <p className="text-sm text-gray-400 truncate flex-1">
                            {room.member_count} members
                          </p>
                          {room.unread_count > 0 && (
                            <span className="bg-cyan-500 text-white text-xs px-1.5 py-0.5 rounded-full min-w-[20px] text-center">
                              {room.unread_count}
                            </span>
                          )}
                        </div>
                      </div>
                    </button>
                  ))
                )
              )}

              {/* Shared Conversations */}
              {activeTab === 'shared' && (
                filteredShared.length === 0 ? (
                  <div className="text-center py-8 text-gray-500">
                    <Share2 className="h-8 w-8 mx-auto mb-2 opacity-50" />
                    <p>No shared conversations</p>
                    <p className="text-sm">Conversations shared with you will appear here</p>
                  </div>
                ) : (
                  filteredShared.map((share) => (
                    <button
                      key={share.id}
                      onClick={() => {
                        // Navigate to the shared conversation
                        window.location.href = `/analyst?conversation=${share.conversation_id}`
                      }}
                      className="w-full p-3 flex items-start gap-3 hover:bg-white/5 transition-colors border-b border-white/5"
                    >
                      <div className="h-10 w-10 rounded-lg bg-gradient-to-br from-green-500 to-emerald-600 flex items-center justify-center text-white font-medium">
                        <Share2 className="h-5 w-5" />
                      </div>
                      <div className="flex-1 min-w-0 text-left">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-white truncate">
                            {share.conversation_title}
                          </span>
                          <span className="text-xs text-gray-500">
                            {formatRelativeTime(share.created_at)}
                          </span>
                        </div>
                        <p className="text-sm text-gray-400 truncate">
                          Shared by {share.shared_by_name || 'Unknown'}
                        </p>
                        {!share.read_at && (
                          <span className="inline-block mt-1 bg-cyan-500/20 text-cyan-400 text-xs px-2 py-0.5 rounded">
                            New
                          </span>
                        )}
                      </div>
                    </button>
                  ))
                )
              )}
            </>
          )}
        </div>
      </div>

      {/* Main Chat Area */}
      <div className="flex-1 flex flex-col">
        {/* No conversation selected */}
        {!selectedDMUser && !selectedRoom && (
          <div className="flex-1 flex items-center justify-center text-gray-500">
            <div className="text-center">
              <MessageSquare className="h-16 w-16 mx-auto mb-4 opacity-30" />
              <h3 className="text-lg font-medium text-gray-400">Select a conversation</h3>
              <p className="text-sm">Choose a conversation from the sidebar or start a new one</p>
            </div>
          </div>
        )}

        {/* DM Chat */}
        {selectedDMUser && (
          <>
            {/* Header */}
            <div className="h-16 border-b border-white/10 flex items-center justify-between px-4">
              <div className="flex items-center gap-3">
                <button
                  onClick={() => setSelectedDMUser(null)}
                  className="lg:hidden p-2 hover:bg-white/10 rounded-lg"
                >
                  <ChevronLeft className="h-5 w-5 text-gray-400" />
                </button>
                <div className="h-10 w-10 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white font-medium">
                  {(selectedDMUser.full_name || selectedDMUser.email)[0].toUpperCase()}
                </div>
                <div>
                  <h2 className="font-medium text-white">
                    {selectedDMUser.full_name || selectedDMUser.email}
                  </h2>
                  <p className="text-xs text-gray-500">{selectedDMUser.email}</p>
                </div>
              </div>
            </div>

            {/* Messages */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {dmMessages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.is_mine ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[70%] rounded-2xl px-4 py-2 ${
                      msg.is_mine
                        ? 'bg-cyan-600 text-white'
                        : 'bg-navy-800 text-white border border-white/10'
                    }`}
                  >
                    <p className="whitespace-pre-wrap break-words">{msg.content}</p>
                    <div className={`flex items-center gap-1 mt-1 text-xs ${
                      msg.is_mine ? 'text-cyan-200' : 'text-gray-500'
                    }`}>
                      <span>{formatMessageTime(msg.created_at)}</span>
                      {msg.is_mine && (
                        msg.read_at ? (
                          <CheckCheck className="h-3 w-3" />
                        ) : (
                          <Check className="h-3 w-3" />
                        )
                      )}
                    </div>
                  </div>
                </div>
              ))}
              <div ref={messagesEndRef} />
            </div>

            {/* Input */}
            <div className="p-4 border-t border-white/10">
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  placeholder="Type a message..."
                  value={dmInput}
                  onChange={(e) => setDmInput(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && handleSendDM()}
                  className="flex-1 bg-navy-800 border border-white/10 rounded-xl px-4 py-3 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                />
                <button
                  onClick={handleSendDM}
                  disabled={!dmInput.trim() || isSending}
                  className="p-3 bg-cyan-600 hover:bg-cyan-500 disabled:bg-gray-700 disabled:cursor-not-allowed text-white rounded-xl transition-colors"
                >
                  <Send className="h-5 w-5" />
                </button>
              </div>
            </div>
          </>
        )}

        {/* Room Chat */}
        {selectedRoom && (
          <>
            {/* Header */}
            <div className="h-16 border-b border-white/10 flex items-center justify-between px-4">
              <div className="flex items-center gap-3">
                <button
                  onClick={() => setSelectedRoom(null)}
                  className="lg:hidden p-2 hover:bg-white/10 rounded-lg"
                >
                  <ChevronLeft className="h-5 w-5 text-gray-400" />
                </button>
                <div className="h-10 w-10 rounded-lg bg-gradient-to-br from-purple-500 to-pink-600 flex items-center justify-center text-white font-medium">
                  <Users className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="font-medium text-white">{selectedRoom.name}</h2>
                  <p className="text-xs text-gray-500">{selectedRoom.member_count} members</p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button className="p-2 hover:bg-white/10 rounded-lg text-gray-400 hover:text-white">
                  <UserPlus className="h-5 w-5" />
                </button>
                <button className="p-2 hover:bg-white/10 rounded-lg text-gray-400 hover:text-white">
                  <Settings className="h-5 w-5" />
                </button>
              </div>
            </div>

            {/* Messages */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {roomMessages.map((msg, index) => {
                const showAvatar = index === 0 || roomMessages[index - 1].sender_id !== msg.sender_id
                return (
                  <div key={msg.id} className="flex items-start gap-3">
                    {showAvatar ? (
                      <div className="h-8 w-8 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white text-sm font-medium flex-shrink-0">
                        {(msg.sender_name || '?')[0].toUpperCase()}
                      </div>
                    ) : (
                      <div className="w-8 flex-shrink-0" />
                    )}
                    <div className="flex-1 min-w-0">
                      {showAvatar && (
                        <div className="flex items-baseline gap-2 mb-1">
                          <span className="font-medium text-white text-sm">
                            {msg.sender_name || 'Unknown User'}
                          </span>
                          <span className="text-xs text-gray-500">
                            {formatMessageTime(msg.created_at)}
                          </span>
                        </div>
                      )}
                      <p className="text-gray-300 whitespace-pre-wrap break-words">{msg.content}</p>
                    </div>
                  </div>
                )
              })}
              <div ref={messagesEndRef} />
            </div>

            {/* Input */}
            <div className="p-4 border-t border-white/10">
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  placeholder={`Message #${selectedRoom.name}`}
                  value={roomInput}
                  onChange={(e) => setRoomInput(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && handleSendRoomMessage()}
                  className="flex-1 bg-navy-800 border border-white/10 rounded-xl px-4 py-3 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                />
                <button
                  onClick={handleSendRoomMessage}
                  disabled={!roomInput.trim() || isSending}
                  className="p-3 bg-cyan-600 hover:bg-cyan-500 disabled:bg-gray-700 disabled:cursor-not-allowed text-white rounded-xl transition-colors"
                >
                  <Send className="h-5 w-5" />
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* New DM Modal */}
      {showNewDMModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-navy-800 rounded-xl w-full max-w-md p-6 border border-white/10">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-medium text-white">New Message</h3>
              <button
                onClick={() => {
                  setShowNewDMModal(false)
                  setUserSearchQuery('')
                  setSearchedUsers([])
                }}
                className="p-1 hover:bg-white/10 rounded-lg"
              >
                <X className="h-5 w-5 text-gray-400" />
              </button>
            </div>
            <div className="relative mb-4">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-500" />
              <input
                type="text"
                placeholder="Search by name or email..."
                value={userSearchQuery}
                onChange={(e) => setUserSearchQuery(e.target.value)}
                className="w-full bg-navy-900 border border-white/10 rounded-lg pl-10 pr-4 py-2 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                autoFocus
              />
            </div>
            <div className="max-h-64 overflow-y-auto space-y-1">
              {searchedUsers.length === 0 && userSearchQuery.length >= 1 && (
                <p className="text-center text-gray-500 py-4">No users found</p>
              )}
              {searchedUsers.map((user) => (
                <button
                  key={user.id}
                  onClick={() => handleStartNewDM(user)}
                  className="w-full p-3 flex items-center gap-3 hover:bg-white/5 rounded-lg transition-colors"
                >
                  <div className="h-10 w-10 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white font-medium">
                    {(user.full_name || user.email)[0].toUpperCase()}
                  </div>
                  <div className="text-left">
                    <p className="font-medium text-white">{user.full_name || user.email}</p>
                    <p className="text-sm text-gray-500">{user.email}</p>
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* New Room Modal */}
      {showNewRoomModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-navy-800 rounded-xl w-full max-w-md p-6 border border-white/10">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-medium text-white">Create Room</h3>
              <button
                onClick={() => {
                  setShowNewRoomModal(false)
                  setNewRoomName('')
                  setNewRoomDescription('')
                  setSelectedNewRoomMembers([])
                  setUserSearchQuery('')
                  setSearchedUsers([])
                }}
                className="p-1 hover:bg-white/10 rounded-lg"
              >
                <X className="h-5 w-5 text-gray-400" />
              </button>
            </div>
            <div className="space-y-4">
              <div>
                <label className="block text-sm text-gray-400 mb-1">Room Name</label>
                <input
                  type="text"
                  placeholder="e.g., Marketing Team"
                  value={newRoomName}
                  onChange={(e) => setNewRoomName(e.target.value)}
                  className="w-full bg-navy-900 border border-white/10 rounded-lg px-4 py-2 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                />
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Description (optional)</label>
                <input
                  type="text"
                  placeholder="What's this room about?"
                  value={newRoomDescription}
                  onChange={(e) => setNewRoomDescription(e.target.value)}
                  className="w-full bg-navy-900 border border-white/10 rounded-lg px-4 py-2 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                />
              </div>
              <div>
                <label className="block text-sm text-gray-400 mb-1">Add Members</label>
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-500" />
                  <input
                    type="text"
                    placeholder="Search users..."
                    value={userSearchQuery}
                    onChange={(e) => setUserSearchQuery(e.target.value)}
                    className="w-full bg-navy-900 border border-white/10 rounded-lg pl-10 pr-4 py-2 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  />
                </div>
                {/* Selected members */}
                {selectedNewRoomMembers.length > 0 && (
                  <div className="flex flex-wrap gap-2 mt-2">
                    {selectedNewRoomMembers.map((user) => (
                      <span
                        key={user.id}
                        className="inline-flex items-center gap-1 bg-cyan-500/20 text-cyan-400 px-2 py-1 rounded-lg text-sm"
                      >
                        {user.full_name || user.email}
                        <button
                          onClick={() => setSelectedNewRoomMembers(prev => prev.filter(u => u.id !== user.id))}
                          className="hover:text-white"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}
                {/* Search results */}
                {searchedUsers.length > 0 && (
                  <div className="mt-2 max-h-32 overflow-y-auto space-y-1 bg-navy-900 rounded-lg border border-white/10">
                    {searchedUsers
                      .filter(u => !selectedNewRoomMembers.some(m => m.id === u.id))
                      .map((user) => (
                        <button
                          key={user.id}
                          onClick={() => {
                            setSelectedNewRoomMembers(prev => [...prev, user])
                            setUserSearchQuery('')
                            setSearchedUsers([])
                          }}
                          className="w-full p-2 flex items-center gap-2 hover:bg-white/5 text-left"
                        >
                          <div className="h-6 w-6 rounded-full bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center text-white text-xs">
                            {(user.full_name || user.email)[0].toUpperCase()}
                          </div>
                          <span className="text-sm text-white">{user.full_name || user.email}</span>
                        </button>
                      ))}
                  </div>
                )}
              </div>
              <button
                onClick={handleCreateRoom}
                disabled={!newRoomName.trim()}
                className="w-full bg-cyan-600 hover:bg-cyan-500 disabled:bg-gray-700 disabled:cursor-not-allowed text-white py-2 rounded-lg font-medium transition-colors"
              >
                Create Room
              </button>
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  )
}
