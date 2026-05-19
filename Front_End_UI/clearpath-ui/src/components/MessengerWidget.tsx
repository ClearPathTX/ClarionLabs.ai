import { useState, useRef, useEffect, useCallback, useMemo } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import {
  MessagesSquare,
  X,
  ChevronLeft,
  Send,
  ArrowUpRight,
  Users,
  MessageSquare,
  Plus,
  Search,
} from 'lucide-react'
import { messagingApi } from '../services/messagingApi'
import type {
  DMConversation,
  DirectMessage,
  ChatRoom,
  ChatRoomMessage,
  UserBrief,
} from '../services/messagingApi'
import { useUnreadCounts } from '../hooks/useUnreadCounts'
import { useLauncherIdle } from '../hooks/useLauncherIdle'
import { useMessengerWidget } from '../contexts/MessengerWidgetContext'

const POLL_INTERVAL_MS = 15000

/** Identity color for the Messages module — matches the McLauncherCard
 *  tile in Mission Control (see launcherMap.ts → 'messages'). */
const IDENTITY = '#8B5CF6' // violet-500

function formatRelativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime()
  const mins = Math.floor(diff / 60000)
  if (mins < 1) return 'now'
  if (mins < 60) return `${mins}m`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours}h`
  const days = Math.floor(hours / 24)
  if (days < 7) return `${days}d`
  return new Date(iso).toLocaleDateString()
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

export function MessengerWidget() {
  const navigate = useNavigate()
  const location = useLocation()
  const {
    isOpen,
    setIsOpen,
    activeTab,
    setActiveTab,
    selectedUserId,
    setSelectedUserId,
    selectedRoomId,
    setSelectedRoomId,
    isComposing,
    setIsComposing,
  } = useMessengerWidget()

  const { counts, refetch: refetchUnread } = useUnreadCounts()
  const isIdle = useLauncherIdle()
  const [isFabHovered, setIsFabHovered] = useState(false)
  // FAB hides when the popover is open (X button in header takes over).
  // Otherwise dim + nudge right when idle, unless the user is actively
  // hovering it. Unread badge stays visible so notifications aren't lost.
  const fabIdle = !isOpen && isIdle && !isFabHovered

  const [dmConversations, setDMConversations] = useState<DMConversation[]>([])
  const [dmMessages, setDMMessages] = useState<DirectMessage[]>([])
  const [rooms, setRooms] = useState<ChatRoom[]>([])
  const [roomMessages, setRoomMessages] = useState<ChatRoomMessage[]>([])
  const [input, setInput] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isSending, setIsSending] = useState(false)

  // Compose-new-DM state
  const [userQuery, setUserQuery] = useState('')
  const [userResults, setUserResults] = useState<UserBrief[]>([])
  const [isSearching, setIsSearching] = useState(false)

  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const searchInputRef = useRef<HTMLInputElement>(null)

  const fullMessagesPath = location.pathname.startsWith('/saas/') ? '/saas/messages' : '/messages'

  const selectedConversation = useMemo(
    () => dmConversations.find(c => c.other_user.id === selectedUserId) ?? null,
    [dmConversations, selectedUserId],
  )
  const selectedRoom = useMemo(
    () => rooms.find(r => r.id === selectedRoomId) ?? null,
    [rooms, selectedRoomId],
  )
  const inThreadView = selectedUserId !== null || selectedRoomId !== null

  const loadLists = useCallback(async () => {
    if (activeTab === 'dms') {
      try {
        const convos = await messagingApi.getDMConversations()
        setDMConversations(convos)
      } catch (err) {
        console.error('Failed to load DM conversations:', err)
      }
    } else {
      try {
        const list = await messagingApi.getRooms()
        setRooms(list)
      } catch (err) {
        console.error('Failed to load rooms:', err)
      }
    }
  }, [activeTab])

  const loadThread = useCallback(async () => {
    if (selectedUserId !== null) {
      try {
        const msgs = await messagingApi.getDMThread(selectedUserId, { limit: 50 })
        setDMMessages(msgs)
        await messagingApi.markAllDMsRead(selectedUserId).catch(() => {})
        refetchUnread()
      } catch (err) {
        console.error('Failed to load DM thread:', err)
      }
    } else if (selectedRoomId !== null) {
      try {
        const msgs = await messagingApi.getRoomMessages(selectedRoomId, { limit: 50 })
        setRoomMessages(msgs)
        await messagingApi.markRoomRead(selectedRoomId).catch(() => {})
        refetchUnread()
      } catch (err) {
        console.error('Failed to load room messages:', err)
      }
    }
  }, [selectedUserId, selectedRoomId, refetchUnread])

  useEffect(() => {
    if (!isOpen) return
    setIsLoading(true)
    loadLists().finally(() => setIsLoading(false))
  }, [isOpen, activeTab, loadLists])

  useEffect(() => {
    if (!isOpen || !inThreadView) return
    loadThread()
  }, [isOpen, inThreadView, loadThread])

  useEffect(() => {
    if (!isOpen) return
    const id = setInterval(() => {
      if (inThreadView) loadThread()
      else loadLists()
    }, POLL_INTERVAL_MS)
    return () => clearInterval(id)
  }, [isOpen, inThreadView, loadThread, loadLists])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [dmMessages, roomMessages])

  useEffect(() => {
    if (isOpen && inThreadView) {
      setTimeout(() => inputRef.current?.focus(), 150)
    }
  }, [isOpen, inThreadView])

  useEffect(() => {
    if (isOpen && isComposing) {
      setTimeout(() => searchInputRef.current?.focus(), 150)
    }
  }, [isOpen, isComposing])

  // Debounced user search while composing
  useEffect(() => {
    if (!isComposing) return
    const q = userQuery.trim()
    if (q.length === 0) {
      setUserResults([])
      return
    }
    setIsSearching(true)
    const handle = setTimeout(async () => {
      try {
        const results = await messagingApi.searchUsers(q, 10)
        setUserResults(results)
      } catch (err) {
        console.error('User search failed:', err)
        setUserResults([])
      } finally {
        setIsSearching(false)
      }
    }, 200)
    return () => clearTimeout(handle)
  }, [isComposing, userQuery])

  useEffect(() => {
    if (!isOpen) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (inThreadView) {
          setSelectedUserId(null)
          setSelectedRoomId(null)
        } else if (isComposing) {
          setIsComposing(false)
          setUserQuery('')
          setUserResults([])
        } else {
          setIsOpen(false)
        }
      }
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [
    isOpen,
    inThreadView,
    isComposing,
    setIsOpen,
    setSelectedUserId,
    setSelectedRoomId,
    setIsComposing,
  ])

  const startDMWith = (user: UserBrief) => {
    setIsComposing(false)
    setUserQuery('')
    setUserResults([])
    setActiveTab('dms')
    setSelectedUserId(user.id)
    // If the user isn't yet in dmConversations, pre-seed it so the header
    // can resolve the thread title without waiting for the next list refresh.
    setDMConversations(prev =>
      prev.some(c => c.other_user.id === user.id)
        ? prev
        : [
            {
              other_user: user,
              last_message: null,
              unread_count: 0,
            },
            ...prev,
          ],
    )
  }

  const handleSend = async () => {
    const content = input.trim()
    if (!content || isSending) return
    setIsSending(true)
    try {
      if (selectedUserId !== null) {
        const msg = await messagingApi.sendDM(selectedUserId, content)
        setDMMessages(prev => [...prev, msg])
      } else if (selectedRoomId !== null) {
        const msg = await messagingApi.sendRoomMessage(selectedRoomId, content)
        setRoomMessages(prev => [...prev, msg])
      }
      setInput('')
    } catch (err) {
      console.error('Failed to send message:', err)
    } finally {
      setIsSending(false)
    }
  }

  const openFull = () => {
    setIsOpen(false)
    navigate(fullMessagesPath)
  }

  const backToList = () => {
    setSelectedUserId(null)
    setSelectedRoomId(null)
  }

  const threadTitle = selectedConversation
    ? selectedConversation.other_user.full_name || selectedConversation.other_user.email
    : selectedRoom?.name ?? ''

  return (
    <>
      {/* FAB launcher — violet identity, MessagesSquare glyph, matches
          McLauncherCard treatment (18% tint background, identity border,
          identity-colored icon). Stacks above HelpWidget (44px @ bottom:16). */}
      <button
        type="button"
        onClick={() => setIsOpen(prev => !prev)}
        onMouseEnter={() => setIsFabHovered(true)}
        onMouseLeave={() => setIsFabHovered(false)}
        onFocus={() => setIsFabHovered(true)}
        onBlur={() => setIsFabHovered(false)}
        aria-label={isOpen ? 'Close Messages' : 'Open Messages'}
        className="fixed z-[60] flex items-center justify-center rounded-2xl focus:outline-none focus:ring-2"
        style={{
          bottom: 88,
          right: 20,
          width: 56,
          height: 56,
          background: `${IDENTITY}1f`,
          border: `1px solid ${IDENTITY}40`,
          color: IDENTITY,
          backdropFilter: 'blur(8px)',
          boxShadow: '0 10px 24px rgba(0,0,0,0.35)',
          opacity: fabIdle ? 0.32 : 1,
          transform: fabIdle ? 'translateX(14px) scale(1)' : isFabHovered ? 'scale(1.05)' : 'scale(1)',
          transition: 'opacity 200ms ease, transform 200ms ease',
        }}
      >
        {isOpen ? <X className="w-6 h-6" /> : <MessagesSquare className="w-6 h-6" />}
        {!isOpen && counts.total > 0 && (
          <span
            className="absolute flex items-center justify-center rounded-full text-[11px] font-semibold"
            style={{
              top: -4,
              right: -4,
              minWidth: 20,
              height: 20,
              padding: '0 6px',
              background: '#ff4789',
              color: '#ffffff',
              boxShadow: '0 0 0 2px var(--canvas, #0c1a30)',
            }}
          >
            {counts.total > 99 ? '99+' : counts.total}
          </span>
        )}
      </button>

      {/* Popover panel — dark canvas, Mission Control DNA */}
      {isOpen && (
        <div
          role="dialog"
          aria-label="Internal Messages"
          className="fixed z-[60] flex flex-col rounded-2xl overflow-hidden"
          style={{
            bottom: 156,
            right: 20,
            width: 380,
            height: 560,
            maxHeight: 'calc(100vh - 180px)',
            background: 'var(--canvas, #0c1a30)',
            border: '1px solid rgba(255,255,255,0.08)',
            boxShadow: '0 24px 60px rgba(0,0,0,0.55)',
            color: 'var(--ink, #ffffff)',
            fontFamily: "'Inter', system-ui, -apple-system, sans-serif",
            ['--identity' as string]: IDENTITY,
          }}
        >
          {/* Header — glyph + name pattern from McLauncherCard */}
          <div
            className="flex items-center justify-between px-4 py-3"
            style={{
              borderBottom: '1px solid rgba(255,255,255,0.06)',
              background: 'var(--surface, #1a2c46)',
            }}
          >
            <div className="flex items-center gap-2.5 min-w-0">
              {inThreadView ? (
                <>
                  <button
                    onClick={backToList}
                    aria-label="Back"
                    className="p-1 rounded transition-colors"
                    style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                    onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.06)')}
                    onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <div className="flex flex-col min-w-0">
                    <span className="text-sm font-semibold truncate" style={{ maxWidth: 220 }}>
                      {threadTitle}
                    </span>
                    <span
                      className="text-[10px] uppercase tracking-wider"
                      style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                    >
                      {selectedRoomId !== null ? 'Room' : 'Direct Message'}
                    </span>
                  </div>
                </>
              ) : isComposing ? (
                <>
                  <button
                    onClick={() => {
                      setIsComposing(false)
                      setUserQuery('')
                      setUserResults([])
                    }}
                    aria-label="Back"
                    className="p-1 rounded transition-colors"
                    style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                    onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.06)')}
                    onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <div className="flex flex-col">
                    <span className="text-sm font-semibold">New message</span>
                    <span
                      className="text-[11px]"
                      style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                    >
                      Find a teammate to DM
                    </span>
                  </div>
                </>
              ) : (
                <>
                  {/* Glyph treatment — identical to McLauncherCard glyph box */}
                  <div
                    className="flex items-center justify-center rounded-lg flex-shrink-0"
                    style={{
                      width: 32,
                      height: 32,
                      background: `${IDENTITY}1f`,
                      border: `1px solid ${IDENTITY}40`,
                      color: IDENTITY,
                    }}
                  >
                    <MessagesSquare className="w-4 h-4" />
                  </div>
                  <div className="flex flex-col">
                    <span className="text-sm font-semibold">Messages</span>
                    <span
                      className="text-[11px]"
                      style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                    >
                      Team chat and direct messages
                    </span>
                  </div>
                </>
              )}
            </div>
            <div className="flex items-center gap-1 flex-shrink-0">
              {!inThreadView && !isComposing && activeTab === 'dms' && (
                <button
                  onClick={() => setIsComposing(true)}
                  title="Start a new message"
                  aria-label="Start a new message"
                  className="p-1.5 rounded transition-colors"
                  style={{ color: IDENTITY }}
                  onMouseEnter={e => (e.currentTarget.style.background = `${IDENTITY}1f`)}
                  onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                >
                  <Plus className="w-4 h-4" />
                </button>
              )}
              <button
                onClick={openFull}
                title="Open full Messages page"
                aria-label="Open full Messages"
                className="p-1.5 rounded transition-colors"
                style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.06)')}
                onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
              >
                <ArrowUpRight className="w-3.5 h-3.5" />
              </button>
              <button
                onClick={() => setIsOpen(false)}
                aria-label="Close"
                className="p-1.5 rounded transition-colors"
                style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.06)')}
                onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Tabs — hidden in thread view and while composing */}
          {!inThreadView && !isComposing && (
            <div
              className="flex"
              style={{
                borderBottom: '1px solid rgba(255,255,255,0.06)',
                background: 'var(--surface, #1a2c46)',
              }}
            >
              {(['dms', 'rooms'] as const).map(tab => {
                const isActive = activeTab === tab
                const Icon = tab === 'dms' ? MessageSquare : Users
                const label = tab === 'dms' ? 'Direct' : 'Rooms'
                const badge = tab === 'dms' ? counts.direct_messages : counts.room_messages
                return (
                  <button
                    key={tab}
                    onClick={() => setActiveTab(tab)}
                    className="flex-1 flex items-center justify-center gap-1.5 py-2.5 text-xs font-medium transition-colors"
                    style={{
                      color: isActive ? IDENTITY : 'var(--ink-mute, rgba(240,246,255,0.38))',
                      borderBottom: isActive ? `2px solid ${IDENTITY}` : '2px solid transparent',
                    }}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    {label}
                    {badge > 0 && (
                      <span
                        className="ml-1 px-1.5 rounded-full text-[10px] font-semibold"
                        style={{ background: '#ff4789', color: '#ffffff' }}
                      >
                        {badge}
                      </span>
                    )}
                  </button>
                )
              })}
            </div>
          )}

          {/* Body */}
          <div
            className="flex-1 overflow-y-auto"
            style={{ background: 'var(--canvas, #0c1a30)' }}
          >
            {/* Compose view — inline user search */}
            {!inThreadView && isComposing && (
              <div>
                <div
                  className="p-3"
                  style={{ borderBottom: '1px solid rgba(255,255,255,0.06)' }}
                >
                  <div
                    className="flex items-center gap-2 px-3 py-2 rounded-lg"
                    style={{
                      background: 'var(--surface, #1a2c46)',
                      border: '1px solid rgba(255,255,255,0.08)',
                    }}
                  >
                    <Search
                      className="w-3.5 h-3.5 flex-shrink-0"
                      style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                    />
                    <input
                      ref={searchInputRef}
                      type="text"
                      value={userQuery}
                      onChange={e => setUserQuery(e.target.value)}
                      placeholder="Search teammates by name or email…"
                      className="flex-1 bg-transparent focus:outline-none text-sm"
                      style={{ color: 'var(--ink, #ffffff)' }}
                    />
                  </div>
                </div>
                {userQuery.trim().length === 0 && (
                  <div
                    className="p-6 text-center text-xs"
                    style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                  >
                    Start typing to find teammates in your organization.
                  </div>
                )}
                {userQuery.trim().length > 0 && isSearching && userResults.length === 0 && (
                  <div
                    className="p-6 text-center text-xs"
                    style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                  >
                    Searching…
                  </div>
                )}
                {userQuery.trim().length > 0 && !isSearching && userResults.length === 0 && (
                  <div
                    className="p-6 text-center text-xs"
                    style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                  >
                    No teammates match "{userQuery}".
                  </div>
                )}
                {userResults.map(u => (
                  <button
                    key={u.id}
                    onClick={() => startDMWith(u)}
                    className="w-full text-left px-4 py-3 transition-colors flex items-center gap-3"
                    style={{ borderBottom: '1px solid rgba(255,255,255,0.04)' }}
                    onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.04)')}
                    onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                  >
                    <div
                      className="flex-shrink-0 flex items-center justify-center text-xs font-semibold rounded-lg"
                      style={{
                        width: 36,
                        height: 36,
                        background: `${IDENTITY}1f`,
                        border: `1px solid ${IDENTITY}40`,
                        color: IDENTITY,
                      }}
                    >
                      {(u.full_name || u.email).slice(0, 2).toUpperCase()}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="text-sm font-semibold truncate">
                        {u.full_name || u.email}
                      </div>
                      {u.full_name && (
                        <div
                          className="text-xs truncate"
                          style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                        >
                          {u.email}
                        </div>
                      )}
                    </div>
                  </button>
                ))}
              </div>
            )}

            {/* List view: DMs */}
            {!inThreadView && !isComposing && activeTab === 'dms' && (
              <div>
                {isLoading && dmConversations.length === 0 && (
                  <div
                    className="p-6 text-center text-sm"
                    style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                  >
                    Loading…
                  </div>
                )}
                {!isLoading && dmConversations.length === 0 && (
                  <div
                    className="p-6 text-center text-sm"
                    style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                  >
                    No conversations yet.
                    <div className="mt-2">
                      <button
                        onClick={() => setIsComposing(true)}
                        className="text-xs underline"
                        style={{ color: IDENTITY }}
                      >
                        Start a new message →
                      </button>
                    </div>
                  </div>
                )}
                {dmConversations.map(convo => (
                  <button
                    key={convo.other_user.id}
                    onClick={() => setSelectedUserId(convo.other_user.id)}
                    className="w-full text-left px-4 py-3 transition-colors flex items-start gap-3"
                    style={{ borderBottom: '1px solid rgba(255,255,255,0.04)' }}
                    onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.04)')}
                    onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                  >
                    <div
                      className="flex-shrink-0 flex items-center justify-center text-xs font-semibold rounded-lg"
                      style={{
                        width: 36,
                        height: 36,
                        background: `${IDENTITY}1f`,
                        border: `1px solid ${IDENTITY}40`,
                        color: IDENTITY,
                      }}
                    >
                      {(convo.other_user.full_name || convo.other_user.email)
                        .slice(0, 2)
                        .toUpperCase()}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold truncate">
                          {convo.other_user.full_name || convo.other_user.email}
                        </span>
                        {convo.last_message && (
                          <span
                            className="text-[11px] flex-shrink-0"
                            style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                          >
                            {formatRelativeTime(convo.last_message.created_at)}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center justify-between gap-2 mt-0.5">
                        <span
                          className="text-xs truncate"
                          style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                        >
                          {convo.last_message?.content ?? 'No messages yet'}
                        </span>
                        {convo.unread_count > 0 && (
                          <span
                            className="flex-shrink-0 px-1.5 rounded-full text-[10px] font-semibold"
                            style={{ background: IDENTITY, color: '#ffffff' }}
                          >
                            {convo.unread_count}
                          </span>
                        )}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            )}

            {/* List view: Rooms */}
            {!inThreadView && !isComposing && activeTab === 'rooms' && (
              <div>
                {isLoading && rooms.length === 0 && (
                  <div
                    className="p-6 text-center text-sm"
                    style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                  >
                    Loading…
                  </div>
                )}
                {!isLoading && rooms.length === 0 && (
                  <div
                    className="p-6 text-center text-sm"
                    style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                  >
                    No rooms yet.
                    <div className="mt-2">
                      <button
                        onClick={openFull}
                        className="text-xs underline"
                        style={{ color: IDENTITY }}
                      >
                        Create one in the full Messages page →
                      </button>
                    </div>
                  </div>
                )}
                {rooms.map(room => (
                  <button
                    key={room.id}
                    onClick={() => setSelectedRoomId(room.id)}
                    className="w-full text-left px-4 py-3 transition-colors flex items-start gap-3"
                    style={{ borderBottom: '1px solid rgba(255,255,255,0.04)' }}
                    onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.04)')}
                    onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
                  >
                    <div
                      className="flex-shrink-0 flex items-center justify-center rounded-lg"
                      style={{
                        width: 36,
                        height: 36,
                        background: `${IDENTITY}1f`,
                        border: `1px solid ${IDENTITY}40`,
                        color: IDENTITY,
                      }}
                    >
                      <Users className="w-4 h-4" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold truncate">{room.name}</span>
                        <span
                          className="text-[11px] flex-shrink-0"
                          style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                        >
                          {room.member_count} {room.member_count === 1 ? 'member' : 'members'}
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2 mt-0.5">
                        <span
                          className="text-xs truncate"
                          style={{ color: 'var(--ink-soft, rgba(240,246,255,0.68))' }}
                        >
                          {room.description ?? 'Group chat'}
                        </span>
                        {room.unread_count > 0 && (
                          <span
                            className="flex-shrink-0 px-1.5 rounded-full text-[10px] font-semibold"
                            style={{ background: IDENTITY, color: '#ffffff' }}
                          >
                            {room.unread_count}
                          </span>
                        )}
                      </div>
                    </div>
                  </button>
                ))}
              </div>
            )}

            {/* Thread view */}
            {inThreadView && (
              <div className="p-3 space-y-2">
                {selectedUserId !== null && dmMessages.length === 0 && (
                  <div
                    className="text-center text-xs py-6"
                    style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                  >
                    No messages yet. Say hi.
                  </div>
                )}
                {selectedUserId !== null &&
                  dmMessages.map(m => (
                    <div
                      key={m.id}
                      className={`flex ${m.is_mine ? 'justify-end' : 'justify-start'}`}
                    >
                      <div
                        className="max-w-[80%] px-3 py-2 rounded-2xl text-sm"
                        style={
                          m.is_mine
                            ? {
                                background: IDENTITY,
                                color: '#ffffff',
                                borderBottomRightRadius: 4,
                              }
                            : {
                                background: 'var(--surface, #1a2c46)',
                                color: 'var(--ink, #ffffff)',
                                border: '1px solid rgba(255,255,255,0.06)',
                                borderBottomLeftRadius: 4,
                              }
                        }
                      >
                        <div className="whitespace-pre-wrap break-words">{m.content}</div>
                        <div
                          className="text-[10px] mt-1"
                          style={{
                            color: m.is_mine
                              ? 'rgba(255,255,255,0.7)'
                              : 'var(--ink-mute, rgba(240,246,255,0.38))',
                          }}
                        >
                          {formatTime(m.created_at)}
                        </div>
                      </div>
                    </div>
                  ))}

                {selectedRoomId !== null && roomMessages.length === 0 && (
                  <div
                    className="text-center text-xs py-6"
                    style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                  >
                    No messages in this room yet.
                  </div>
                )}
                {selectedRoomId !== null &&
                  roomMessages.map(m => (
                    <div key={m.id} className="flex justify-start">
                      <div
                        className="max-w-[80%] px-3 py-2 rounded-2xl text-sm"
                        style={{
                          background: 'var(--surface, #1a2c46)',
                          color: 'var(--ink, #ffffff)',
                          border: '1px solid rgba(255,255,255,0.06)',
                          borderBottomLeftRadius: 4,
                        }}
                      >
                        {m.sender_name && (
                          <div
                            className="text-[11px] font-semibold mb-0.5"
                            style={{ color: IDENTITY }}
                          >
                            {m.sender_name}
                          </div>
                        )}
                        <div className="whitespace-pre-wrap break-words">{m.content}</div>
                        <div
                          className="text-[10px] mt-1"
                          style={{ color: 'var(--ink-mute, rgba(240,246,255,0.38))' }}
                        >
                          {formatTime(m.created_at)}
                        </div>
                      </div>
                    </div>
                  ))}
                <div ref={messagesEndRef} />
              </div>
            )}
          </div>

          {/* Composer — thread view only */}
          {inThreadView && (
            <div
              className="flex items-center gap-2 p-2"
              style={{
                borderTop: '1px solid rgba(255,255,255,0.06)',
                background: 'var(--surface, #1a2c46)',
              }}
            >
              <input
                ref={inputRef}
                type="text"
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    handleSend()
                  }
                }}
                placeholder="Type a message…"
                disabled={isSending}
                className="flex-1 px-3 py-2 text-sm rounded-lg focus:outline-none"
                style={{
                  background: 'var(--canvas, #0c1a30)',
                  border: '1px solid rgba(255,255,255,0.08)',
                  color: 'var(--ink, #ffffff)',
                }}
              />
              <button
                onClick={handleSend}
                disabled={!input.trim() || isSending}
                aria-label="Send"
                className="p-2 rounded-lg transition-opacity disabled:opacity-40 disabled:cursor-not-allowed"
                style={{ background: IDENTITY, color: '#ffffff' }}
              >
                <Send className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>
      )}
    </>
  )
}
