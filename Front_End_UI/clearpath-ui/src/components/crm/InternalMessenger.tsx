/**
 * InternalMessenger — lead-scoped team chat, embedded in the Opportunity detail page.
 *
 * Features:
 * - Auto-creates ChatRoom per lead, auto-adds followers + assigned users
 * - Polls every 8s for new messages
 * - Desktop/browser notifications + sound on new messages from others
 * - @mention autocomplete (reuses MentionAutocomplete component)
 * - Add Member button to invite teammates
 * - Exposes unread count via onUnreadChange callback for tab badge
 */

import { useEffect, useRef, useState, useCallback } from 'react'
import { Send, Users, MessageSquare, Loader2, UserPlus, X, Bell, BellOff } from 'lucide-react'
import MentionAutocomplete from './MentionAutocomplete'
import { crmApi } from '../../services/crmApi'
import { authApi } from '../../services/authApi'
import type { MessengerMessage, LeadChatRoomResponse, TeamMember } from '../../services/crmApi'

interface InternalMessengerProps {
  leadId: number
  leadName?: string
  /** Called whenever unread count changes — parent can render a badge on the tab */
  onUnreadChange?: (count: number) => void
}

const POLL_INTERVAL = 8_000

// Request browser notification permission on first interaction
let notifPermissionRequested = false
function requestNotifPermission() {
  if (notifPermissionRequested || typeof Notification === 'undefined') return
  notifPermissionRequested = true
  if (Notification.permission === 'default') {
    Notification.requestPermission()
  }
}

function showDesktopNotif(title: string, body: string) {
  if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return
  try {
    const n = new Notification(title, { body, icon: '/favicon.ico', tag: 'crm-messenger' })
    setTimeout(() => n.close(), 6000)
  } catch { /* ignore — e.g. mobile */ }
}

// Notification sound — tiny inline beep
let notifAudio: HTMLAudioElement | null = null
function playNotifSound() {
  try {
    if (!notifAudio) {
      // Minimal valid WAV — a short blip
      notifAudio = new Audio('/notification.mp3')
      notifAudio.volume = 0.3
    }
    notifAudio.currentTime = 0
    notifAudio.play().catch(() => {})
  } catch { /* ignore */ }
}

export const InternalMessenger = ({ leadId, leadName, onUnreadChange }: InternalMessengerProps) => {
  const [room, setRoom] = useState<LeadChatRoomResponse | null>(null)
  const [messages, setMessages] = useState<MessengerMessage[]>([])
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [showAddMember, setShowAddMember] = useState(false)
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const [addingMemberId, setAddingMemberId] = useState<number | null>(null)
  const [roomMembers, setRoomMembers] = useState<number[]>([])
  const [notificationsEnabled, setNotificationsEnabled] = useState(true)
  const bottomRef = useRef<HTMLDivElement>(null)
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const lastMsgIdRef = useRef<number>(0)

  // Resolve current user ID from authApi (not localStorage directly)
  const currentUser = authApi.getUser()
  const currentUserId = currentUser ? Number(currentUser.id) : 0

  // ── Init room + messages ──
  const init = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [r, team] = await Promise.all([
        crmApi.getOrCreateLeadChatRoom(leadId),
        crmApi.getTeamMembers().catch(() => [] as TeamMember[]),
      ])
      setRoom(r)
      setTeamMembers(team)
      const msgs = await crmApi.getLeadMessages(leadId, { limit: 100 })
      setMessages(msgs)
      if (msgs.length > 0) lastMsgIdRef.current = msgs[msgs.length - 1].id
      requestNotifPermission()
    } catch (e: any) {
      setError(e?.message || 'Failed to load messenger')
    } finally {
      setLoading(false)
    }
  }, [leadId])

  useEffect(() => { init() }, [init])

  // Auto-scroll
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length])

  // ── Poll for new messages + desktop notif + sound + unread count ──
  useEffect(() => {
    if (!room) return
    pollRef.current = setInterval(async () => {
      try {
        const msgs = await crmApi.getLeadMessages(leadId, { limit: 100 })
        const prevLastId = lastMsgIdRef.current

        if (msgs.length > 0) {
          const latestId = msgs[msgs.length - 1].id

          // Desktop notification + sound for new messages from others
          if (latestId > prevLastId) {
            const newFromOthers = msgs.filter(m => m.id > prevLastId && m.sender_id !== currentUserId)
            if (newFromOthers.length > 0 && notificationsEnabled) {
              const latest = newFromOthers[newFromOthers.length - 1]
              showDesktopNotif(
                `${latest.sender_name || 'Team'} — ${leadName || 'Prospect'}`,
                latest.content.slice(0, 120),
              )
              playNotifSound()
            }
          }

          // Compute unread BEFORE updating lastMsgIdRef
          if (onUnreadChange) {
            const unread = msgs.filter(m => m.sender_id !== currentUserId && m.id > prevLastId).length
            onUnreadChange(unread)
          }

          lastMsgIdRef.current = latestId
        }
        setMessages(msgs)
      } catch { /* silent */ }
    }, POLL_INTERVAL)
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
  }, [room, leadId, currentUserId, notificationsEnabled, leadName, onUnreadChange])

  // ── Send message ──
  const handleSend = async () => {
    const text = draft.trim()
    if (!text || sending) return
    setSending(true)
    try {
      const msg = await crmApi.sendLeadMessage(leadId, text)
      setMessages(prev => [...prev, msg])
      lastMsgIdRef.current = msg.id
      setDraft('')
    } catch (e: any) {
      setError(e?.message || 'Failed to send')
    } finally {
      setSending(false)
    }
  }

  // ── Add member — CRM-scoped endpoint with lead-level auth ──
  const handleAddMember = async (userId: number) => {
    if (!room) return
    setAddingMemberId(userId)
    try {
      await crmApi.addLeadMessengerMembers(leadId, [userId])
      setRoomMembers(prev => [...prev, userId])
      // Refresh room to get updated member count
      const r = await crmApi.getOrCreateLeadChatRoom(leadId)
      setRoom(r)
    } catch (e: any) {
      setError(e?.message || 'Failed to add member')
    } finally {
      setAddingMemberId(null)
    }
  }

  // Render @mentions in message content
  const renderContent = (content: string) => {
    const parts = content.split(/(@[A-Za-z0-9][A-Za-z0-9_.]*)/g)
    return parts.map((part, i) =>
      part.startsWith('@') ? (
        <span key={i} className="inline-flex items-center px-1 py-0.5 rounded bg-(--accent-soft) text-(--accent) text-[11px] font-medium border border-(--accent-line)">
          {part}
        </span>
      ) : (
        <span key={i}>{part}</span>
      ),
    )
  }

  const fmt = (iso: string) => {
    const d = new Date(iso)
    const now = new Date()
    const isToday = d.toDateString() === now.toDateString()
    if (isToday) return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    return d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  }

  const Avatar = ({ name, small }: { name: string; small?: boolean }) => {
    const initials = name.split(' ').map(w => w[0]).filter(Boolean).slice(0, 2).join('').toUpperCase()
    let hash = 0
    for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash)
    const hue = Math.abs(hash) % 360
    const size = small ? 'w-7 h-7 text-[10px]' : 'w-8 h-8 text-[11px]'
    return (
      <div className={`${size} rounded-full flex items-center justify-center font-bold text-(--ink) shrink-0`}
        style={{ backgroundColor: `hsl(${hue}, 50%, 40%)` }} title={name}>
        {initials || '?'}
      </div>
    )
  }

  // ── Loading ──
  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="w-5 h-5 text-(--accent) animate-spin" />
        <span className="ml-2 text-sm text-(--ink-soft)">Loading messenger...</span>
      </div>
    )
  }

  if (error && !room) {
    return (
      <div className="flex flex-col items-center justify-center py-20 gap-3">
        <p className="text-sm text-(--accent-2)">{error}</p>
        <button onClick={init} className="px-4 py-1.5 rounded-lg bg-(--accent-soft) border border-(--accent-line) text-(--accent) text-sm hover:bg-(--accent-soft)">Retry</button>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-[600px] rounded-xl border border-(--hairline-2) bg-(--surface) overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 border-b border-(--hairline) bg-(--surface-2) flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2">
          <MessageSquare className="w-4 h-4 text-(--accent-2)" />
          <span className="text-sm font-semibold text-(--ink)">Internal Messenger</span>
          {leadName && <span className="text-xs text-(--ink-mute)">— {leadName}</span>}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setNotificationsEnabled(!notificationsEnabled)}
            className={`p-1.5 rounded-lg transition-colors ${notificationsEnabled ? 'text-(--accent) hover:bg-(--accent-soft)' : 'text-(--ink-mute) hover:bg-(--surface-3)'}`}
            title={notificationsEnabled ? 'Notifications on' : 'Notifications muted'}
          >
            {notificationsEnabled ? <Bell className="w-3.5 h-3.5" /> : <BellOff className="w-3.5 h-3.5" />}
          </button>
          <button
            onClick={() => setShowAddMember(!showAddMember)}
            className="p-1.5 rounded-lg text-(--ink-soft) hover:text-(--accent) hover:bg-(--accent-soft) transition-colors"
            title="Add team member"
          >
            <UserPlus className="w-3.5 h-3.5" />
          </button>
          <div className="flex items-center gap-1 text-xs text-(--ink-mute)">
            <Users className="w-3.5 h-3.5" />
            <span>{room?.member_count || 0}</span>
          </div>
        </div>
      </div>

      {/* Add member panel */}
      {showAddMember && (
        <div className="px-4 py-3 border-b border-(--hairline) bg-(--surface-2)">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold text-(--ink)">Add Team Member</span>
            <button onClick={() => setShowAddMember(false)} className="text-(--ink-mute) hover:text-(--ink)"><X className="w-3.5 h-3.5" /></button>
          </div>
          <div className="space-y-1 max-h-40 overflow-y-auto">
            {teamMembers.filter(m => m.user_id !== currentUserId && !roomMembers.includes(m.user_id)).map(m => {
              const name = [m.first_name, m.last_name].filter(Boolean).join(' ') || m.email
              return (
                <div key={m.user_id} className="flex items-center justify-between px-2 py-1.5 rounded-lg hover:bg-(--surface-3)">
                  <div className="flex items-center gap-2">
                    <Avatar name={name} small />
                    <div>
                      <p className="text-xs text-(--ink) font-medium">{name}</p>
                      <p className="text-[10px] text-(--ink-mute)">{m.email}</p>
                    </div>
                  </div>
                  <button
                    onClick={() => handleAddMember(m.user_id)}
                    disabled={addingMemberId === m.user_id}
                    className="px-2.5 py-1 rounded-md bg-(--accent-soft) border border-(--accent-line) text-(--accent) text-[10px] font-medium hover:bg-(--accent-soft) disabled:opacity-40"
                  >
                    {addingMemberId === m.user_id ? '...' : 'Add'}
                  </button>
                </div>
              )
            })}
            {teamMembers.filter(m => m.user_id !== currentUserId && !roomMembers.includes(m.user_id)).length === 0 && (
              <p className="text-xs text-(--ink-mute) text-center py-2">All team members are in this room</p>
            )}
          </div>
        </div>
      )}

      {/* Messages area */}
      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3 min-h-0">
        {messages.length === 0 && (
          <div className="flex flex-col items-center justify-center py-16 gap-2">
            <MessageSquare className="w-8 h-8 text-(--ink-mute)" />
            <p className="text-sm text-(--ink-mute)">No messages yet</p>
            <p className="text-xs text-(--ink-mute)">Start the conversation about this prospect</p>
          </div>
        )}
        {messages.map((msg, i) => {
          const isMe = msg.sender_id === currentUserId
          const prevMsg = messages[i - 1]
          const sameSender = prevMsg && prevMsg.sender_id === msg.sender_id
          const senderName = msg.sender_name || 'Unknown'

          return (
            <div key={msg.id} className={`flex gap-2.5 ${isMe ? 'flex-row-reverse' : ''}`}>
              {!sameSender ? (
                <Avatar name={senderName} small />
              ) : (
                <div className="w-7 shrink-0" />
              )}
              <div className={`max-w-[80%] md:max-w-[70%] ${isMe ? 'items-end' : 'items-start'}`}>
                {!sameSender && (
                  <div className={`flex items-center gap-2 mb-0.5 ${isMe ? 'flex-row-reverse' : ''}`}>
                    <span className="text-[11px] font-semibold text-(--ink-soft)">{senderName}</span>
                    <span className="text-[10px] text-(--ink-mute)">{fmt(msg.created_at)}</span>
                  </div>
                )}
                <div className={`px-3 py-2 rounded-xl text-sm leading-relaxed whitespace-pre-wrap break-words ${
                  isMe
                    ? 'bg-(--accent)/20 text-(--accent) border border-(--accent-line) rounded-tr-sm'
                    : 'bg-(--surface-2) text-(--ink) border border-(--hairline) rounded-tl-sm'
                }`}>
                  {renderContent(msg.content)}
                </div>
                {sameSender && (
                  <span className={`text-[9px] text-(--ink-mute) mt-0.5 block ${isMe ? 'text-right' : ''}`}>{fmt(msg.created_at)}</span>
                )}
              </div>
            </div>
          )
        })}
        <div ref={bottomRef} />
      </div>

      {/* Error banner */}
      {error && (
        <div className="px-4 py-1.5 bg-(--accent-2-soft) border-t border-(--accent-2-line) text-(--accent-2) text-xs">
          {error}
        </div>
      )}

      {/* Composer with @mention support */}
      <div className="px-4 py-3 border-t border-(--hairline) bg-(--surface-2) shrink-0">
        <div className="flex items-end gap-2">
          <div className="flex-1">
            <MentionAutocomplete
              value={draft}
              onChange={setDraft}
              onSubmit={handleSend}
              placeholder="Type a message... use @ to mention (Enter to send)"
              rows={1}
              className="w-full px-3 py-2 rounded-xl bg-(--surface) border border-(--hairline-2) text-(--ink) text-sm placeholder-gray-500 resize-none focus:outline-none focus:border-(--accent-line) focus:ring-1 focus:ring-(--accent-soft) max-h-32 overflow-y-auto"
            />
          </div>
          <button
            onClick={handleSend}
            disabled={!draft.trim() || sending}
            className="p-2.5 rounded-xl bg-(--accent) text-(--ink) hover:bg-(--accent) transition-colors disabled:opacity-30 disabled:cursor-not-allowed shrink-0"
          >
            {sending ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
          </button>
        </div>
      </div>
    </div>
  )
}
