import { useState, useEffect, useRef } from 'react'
import {
  MessageSquare,
  Send,
  Phone,
  User,
  CheckCircle,
  AlertCircle,
  RefreshCw,
  Search,
  MessageCircle,
  ArrowLeft,
  Loader2,
  X,
  FileText,
  Eye,
  Copy,
  Check,
  PenSquare,
  ImagePlus,
  ChevronDown,
} from 'lucide-react'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { useToast } from '../components/ui/Toast'
import { API_BASE_URL } from '../config'
import { authApi } from '../services/authApi'

// Copyable Phone Component - displays phone with click-to-copy button
const CopyablePhone = ({
  phone,
  className = '',
  showIcon = true
}: {
  phone: string
  className?: string
  showIcon?: boolean
}) => {
  const [copied, setCopied] = useState(false)

  const formatPhoneDisplay = (phone: string) => {
    const digits = phone.replace(/\D/g, '')
    if (digits.length === 11 && digits.startsWith('1')) {
      return `(${digits.slice(1, 4)}) ${digits.slice(4, 7)}-${digits.slice(7)}`
    }
    if (digits.length === 10) {
      return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`
    }
    return phone
  }

  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation()
    try {
      const digits = phone.replace(/\D/g, '')
      await navigator.clipboard.writeText(digits)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch (err) {
      console.error('Failed to copy:', err)
    }
  }

  return (
    <div className="inline-flex items-center gap-1.5 group">
      <span className={className}>{formatPhoneDisplay(phone)}</span>
      {showIcon && (
        <button
          onClick={handleCopy}
          className={`p-1 rounded-(--r-sm) transition-all ${
            copied
              ? 'bg-(--ok-soft) text-(--ok)'
              : 'opacity-0 group-hover:opacity-100 bg-(--accent-soft) hover:brightness-125 text-(--accent)'
          }`}
          title={copied ? 'Copied!' : 'Copy phone number'}
        >
          {copied ? (
            <Check className="w-3 h-3" />
          ) : (
            <Copy className="w-3 h-3" />
          )}
        </button>
      )}
    </div>
  )
}

// Types matching API response
interface Lead {
  id: number
  full_name: string | null
  phone_number: string
  facility_name: string | null
  dialer_status: string | null
  created_at: string
  created_time: string | null  // Meta Ads submission time (more accurate)
  // Additional fields for Lead Information modal
  state: string | null
  sheet_name: string | null
  platform: string | null
  campaign_name: string | null
  adset_name: string | null
  ad_name: string | null
  form_name: string | null
  form_responses: Record<string, any> | null
  attempts: number
  max_attempts: number
  last_outcome: string | null
  last_call_at: string | null
}

interface LeadConversation {
  lead: Lead
  last_message: Message | null
  last_message_at: string | null
  unread_count: number
  total_messages: number
  conversation_status: string  // "new" | "replied" | "no_reply"
  last_outbound_by: string | null  // Name of rep who sent last outbound message
}

interface Message {
  id: number
  lead_id: number
  direction: 'inbound' | 'outbound'
  content: string
  media_url: string | null
  status: string
  created_at: string
  sendblue_message_id: string | null
  sent_by_user_name: string | null  // Name of rep who sent this message
}

interface MessengerStats {
  messages_sent_today: number
  replies_received_today: number
  active_conversations: number
  pending_replies: number
}

export const SMSInbox = () => {
  const toast = useToast()

  // Core state
  const [conversations, setConversations] = useState<LeadConversation[]>([])
  const [selectedLead, setSelectedLead] = useState<LeadConversation | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [stats, setStats] = useState<MessengerStats | null>(null)
  const [loading, setLoading] = useState(true)
  const [messagesLoading, setMessagesLoading] = useState(false)

  // Filter state
  const [searchTerm, setSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('all')
  const [debouncedSearchTerm, setDebouncedSearchTerm] = useState('')

  // Pagination
  const [skip, setSkip] = useState(0)
  const [totalLeads, setTotalLeads] = useState(0)
  const [hasMore, setHasMore] = useState(true)
  const LEADS_PER_PAGE = 200

  // Message pagination
  const [hasOlderMessages, setHasOlderMessages] = useState(false)
  const MESSAGES_PER_PAGE = 50
  const shouldAutoScroll = useRef(true)

  // Message input
  const [newMessage, setNewMessage] = useState('')
  const [sending, setSending] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  // Image attachment
  const [pendingImage, setPendingImage] = useState<File | null>(null)
  const [pendingImagePreview, setPendingImagePreview] = useState<string | null>(null)
  const [imageUploading, setImageUploading] = useState(false)
  const imageInputRef = useRef<HTMLInputElement>(null)

  // Lead Information Modal
  const [showLeadInfoModal, setShowLeadInfoModal] = useState(false)
  const [leadInfoModalData, setLeadInfoModalData] = useState<Lead | null>(null)

  // Compose New Message Modal
  const [showComposeModal, setShowComposeModal] = useState(false)
  const [composePhone, setComposePhone] = useState('')
  const [composeName, setComposeName] = useState('')
  const [composeMessage, setComposeMessage] = useState('')
  const [composeSending, setComposeSending] = useState(false)
  const [composeError, setComposeError] = useState('')
  const [composeSuccess, setComposeSuccess] = useState(false)
  const [composeExistingLead, setComposeExistingLead] = useState<string | null>(null)

  // Image lightbox
  const [lightboxUrl, setLightboxUrl] = useState<string | null>(null)

  // Ref to track selectedLead for polling interval (avoids stale closure)
  const selectedLeadRef = useRef<LeadConversation | null>(null)
  useEffect(() => { selectedLeadRef.current = selectedLead }, [selectedLead])

  const isPollingRef = useRef(false)
  const loadGenRef = useRef(0)  // Generation counter to discard stale responses

  // Debounce search term for server-side search
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearchTerm(searchTerm)
    }, 400)
    return () => clearTimeout(timer)
  }, [searchTerm])

  // Load conversations and set up polling - recreates interval when search/filter change
  useEffect(() => {
    setSkip(0)
    setHasMore(true)
    isPollingRef.current = false
    loadGenRef.current += 1
    loadConversations()
    loadStats()

    const interval = setInterval(() => {
      isPollingRef.current = true
      loadConversations()
      loadStats()
      if (selectedLeadRef.current) {
        loadMessages(selectedLeadRef.current.lead.id, false, true)
      }
    }, 10000)

    return () => clearInterval(interval)
  }, [debouncedSearchTerm, statusFilter])

  // Scroll to bottom when messages change (skip when loading older messages)
  useEffect(() => {
    if (shouldAutoScroll.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
    shouldAutoScroll.current = true
  }, [messages])

  // Keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      // "/" to focus search (when not in an input/textarea)
      if (e.key === '/' && !['INPUT', 'TEXTAREA'].includes((e.target as HTMLElement).tagName)) {
        e.preventDefault()
        const searchInput = document.querySelector<HTMLInputElement>('input[placeholder*="Search"]')
        searchInput?.focus()
      }
      // Escape to close conversation or modals
      if (e.key === 'Escape') {
        if (lightboxUrl) {
          setLightboxUrl(null)
        } else if (showComposeModal) {
          resetComposeModal()
        } else if (showLeadInfoModal) {
          setShowLeadInfoModal(false)
        } else if (selectedLead) {
          setSelectedLead(null)
        }
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [lightboxUrl, showComposeModal, showLeadInfoModal, selectedLead])

  const getAuthHeaders = () => {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      'Authorization': token ? `Bearer ${token}` : '',
      'X-Requested-With': 'XMLHttpRequest',
    }
  }

  const loadConversations = async (loadMore = false) => {
    const thisGen = loadGenRef.current  // Capture generation at call time
    try {
      const params = new URLSearchParams()
      if (debouncedSearchTerm) params.append('search', debouncedSearchTerm)
      if (statusFilter && statusFilter !== 'all') params.append('filter_type', statusFilter)

      // Pagination params
      const currentSkip = loadMore ? skip : 0
      params.append('skip', currentSkip.toString())
      params.append('limit', LEADS_PER_PAGE.toString())

      // Use stable sort during polling to avoid list reshuffling
      if (isPollingRef.current && !loadMore) {
        params.append('sort_stable', 'true')
      }

      const url = `${API_BASE_URL}/messenger/leads?${params.toString()}`
      const response = await fetch(url, {
        headers: getAuthHeaders(),
      })
      if (response.ok) {
        const data = await response.json()
        const newConversations: LeadConversation[] = data.conversations || []

        // Discard stale response if search/filter changed while request was in-flight
        if (thisGen !== loadGenRef.current) return

        if (loadMore) {
          setConversations(prev => [...prev, ...newConversations])
        } else if (isPollingRef.current) {
          // Merge: update existing items in-place, append new ones
          setConversations(prev => {
            const updated = prev.map(existing => {
              const fresh = newConversations.find(n => n.lead.id === existing.lead.id)
              return fresh || existing
            })
            const existingIds = new Set(prev.map(c => c.lead.id))
            const brandNew = newConversations.filter(n => !existingIds.has(n.lead.id))
            return [...updated, ...brandNew]
          })
        } else {
          setConversations(newConversations)
        }

        setTotalLeads(data.total || 0)
        setSkip(currentSkip + newConversations.length)
        setHasMore(newConversations.length === LEADS_PER_PAGE)
      }
    } catch (err) {
      console.error('Failed to load conversations:', err)
    } finally {
      setLoading(false)
    }
  }

  const loadStats = async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/messenger/stats`, {
        headers: getAuthHeaders(),
      })
      if (response.ok) {
        const data = await response.json()
        setStats(data)
      }
    } catch (err) {
      console.error('Failed to load stats:', err)
    }
  }

  const loadMessages = async (leadId: number, loadOlder = false, silent = false) => {
    if (!silent) setMessagesLoading(true)
    try {
      // Get total message count
      const countResp = await fetch(
        `${API_BASE_URL}/messenger/conversations/${leadId}/messages?skip=0&limit=1`,
        { headers: getAuthHeaders() }
      )
      let total = 0
      if (countResp.ok) {
        const countData = await countResp.json()
        total = countData.total || 0
      }

      let msgSkip: number
      let msgLimit: number
      if (loadOlder) {
        msgSkip = Math.max(0, total - messages.length - MESSAGES_PER_PAGE)
        msgLimit = Math.min(MESSAGES_PER_PAGE, total - messages.length)
        if (msgLimit <= 0) {
          setHasOlderMessages(false)
          setMessagesLoading(false)
          return
        }
      } else {
        msgSkip = Math.max(0, total - MESSAGES_PER_PAGE)
        msgLimit = MESSAGES_PER_PAGE
      }

      const response = await fetch(
        `${API_BASE_URL}/messenger/conversations/${leadId}/messages?skip=${msgSkip}&limit=${msgLimit}`,
        { headers: getAuthHeaders() }
      )
      if (response.ok) {
        const data = await response.json()
        const newMessages: Message[] = data.messages || []

        if (loadOlder) {
          shouldAutoScroll.current = false
          setMessages(prev => [...newMessages, ...prev])
        } else {
          setMessages(newMessages)
        }
        setHasOlderMessages(msgSkip > 0)
      }
    } catch (err) {
      console.error('Failed to load messages:', err)
    } finally {
      setMessagesLoading(false)
    }
  }

  const selectConversation = async (conv: LeadConversation) => {
    setSelectedLead(conv)
    setHasOlderMessages(false)
    loadMessages(conv.lead.id)

    // Mark messages as read
    if (conv.unread_count > 0) {
      try {
        await fetch(
          `${API_BASE_URL}/messenger/conversations/${conv.lead.id}/read`,
          { method: 'POST', headers: getAuthHeaders() }
        )
        setConversations(prev => prev.map(c =>
          c.lead.id === conv.lead.id ? { ...c, unread_count: 0 } : c
        ))
      } catch (err) {
        console.error('Failed to mark messages read:', err)
      }
    }
  }

  const handleImageSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return

    const allowed = ['image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/heic']
    if (!allowed.includes(file.type)) {
      toast.error('Unsupported image type. Use JPG, PNG, GIF, or WebP.')
      return
    }
    if (file.size > 10 * 1024 * 1024) {
      toast.error('Image exceeds 10 MB limit.')
      return
    }

    setPendingImage(file)
    setPendingImagePreview(URL.createObjectURL(file))
  }

  const clearPendingImage = () => {
    if (pendingImagePreview) URL.revokeObjectURL(pendingImagePreview)
    setPendingImage(null)
    setPendingImagePreview(null)
    if (imageInputRef.current) imageInputRef.current.value = ''
  }

  const uploadImage = async (file: File): Promise<string | null> => {
    setImageUploading(true)
    try {
      const formData = new FormData()
      formData.append('file', file)

      const token = authApi.getToken()
      const response = await fetch(`${API_BASE_URL}/messenger/upload-image`, {
        method: 'POST',
        headers: {
          'Authorization': token ? `Bearer ${token}` : '',
          'X-Requested-With': 'XMLHttpRequest',
        },
        body: formData,
      })

      if (!response.ok) {
        const err = await response.json()
        throw new Error(err.detail || 'Upload failed')
      }

      const data = await response.json()
      return data.media_url
    } catch (err) {
      console.error('Image upload failed:', err)
      toast.error(`Image upload failed: ${err instanceof Error ? err.message : 'Unknown error'}`)
      return null
    } finally {
      setImageUploading(false)
    }
  }

  const sendMessage = async () => {
    if (!selectedLead || (!newMessage.trim() && !pendingImage) || sending) return

    setSending(true)
    try {
      let mediaUrl: string | null = null

      // Upload image first if attached
      if (pendingImage) {
        mediaUrl = await uploadImage(pendingImage)
        if (!mediaUrl) {
          setSending(false)
          return
        }
      }

      const body: { content: string; media_url?: string } = {
        content: newMessage.trim(),
      }
      if (mediaUrl) body.media_url = mediaUrl

      // Optimistic: show message immediately
      const optimisticId = Date.now()
      const savedMessage = newMessage.trim()
      const optimisticMsg: Message = {
        id: optimisticId,
        lead_id: selectedLead.lead.id,
        direction: 'outbound' as const,
        content: savedMessage,
        media_url: mediaUrl,
        status: 'sending',
        created_at: new Date().toISOString(),
        sendblue_message_id: null,
        sent_by_user_name: null,
      }
      setMessages(prev => [...prev, optimisticMsg])
      setNewMessage('')
      clearPendingImage()

      const response = await fetch(`${API_BASE_URL}/messenger/conversations/${selectedLead.lead.id}/send`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(body),
      })

      if (response.ok) {
        loadMessages(selectedLead.lead.id)
        loadConversations()
        toast.success('Message sent')
      } else {
        const error = await response.json()
        toast.error(`Failed to send: ${error.detail || 'Unknown error'}`)
        // Rollback optimistic message
        setMessages(prev => prev.filter(m => m.id !== optimisticId))
        setNewMessage(savedMessage)
      }
    } catch (err) {
      console.error('Failed to send message:', err)
      toast.error('Failed to send message')
    } finally {
      setSending(false)
    }
  }

  const formatTime = (dateStr: string) => {
    const date = new Date(dateStr)
    const now = new Date()
    const diffMs = now.getTime() - date.getTime()
    const diffMins = Math.floor(diffMs / 60000)
    const diffHours = Math.floor(diffMs / 3600000)
    const diffDays = Math.floor(diffMs / 86400000)

    if (diffMins < 1) return 'Just now'
    if (diffMins < 60) return `${diffMins}m`
    if (diffHours < 24) return `${diffHours}h`
    if (diffDays < 7) return `${diffDays}d`
    return date.toLocaleDateString()
  }

  const formatMessageTime = (dateStr: string) => {
    const date = new Date(dateStr)
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  }

  const getLeadAge = (lead: Lead) => {
    // Use Meta Ads submission time when available, fall back to DB insertion time
    const created = new Date(lead.created_time || lead.created_at)
    const now = new Date()
    const diffMs = now.getTime() - created.getTime()
    const diffMins = Math.floor(diffMs / 60000)
    const diffHours = Math.floor(diffMs / 3600000)
    const diffDays = Math.floor(diffMs / 86400000)

    if (diffMins < 60) return `${diffMins}m`
    if (diffHours < 24) return `${diffHours}h`
    return `${diffDays}d`
  }

  const getMessageDateLabel = (dateStr: string) => {
    const date = new Date(dateStr)
    const now = new Date()
    const yesterday = new Date(now)
    yesterday.setDate(yesterday.getDate() - 1)

    if (date.toDateString() === now.toDateString()) return 'Today'
    if (date.toDateString() === yesterday.toDateString()) return 'Yesterday'
    return date.toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })
  }

  const getConversationStatus = (conv: LeadConversation): string => {
    return conv.conversation_status || 'new'
  }

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'replied': return { bg: 'bg-(--ok-soft) border border-(--ok-line)', text: 'text-(--ok)', label: 'Lead Replied' }
      case 'new': return { bg: 'bg-(--accent-soft) border border-(--accent-line)', text: 'text-(--accent)', label: 'Not Contacted' }
      case 'no_reply': return { bg: 'bg-(--warn-soft) border border-(--warn-line)', text: 'text-(--warn)', label: 'Awaiting Reply' }
      case 'closed': return { bg: 'bg-(--surface-3)', text: 'text-(--ink-mute)', label: 'Closed' }
      default: return { bg: 'bg-(--surface-3)', text: 'text-(--ink-soft)', label: status }
    }
  }

  const openLeadInfoModal = (lead: Lead, e: React.MouseEvent) => {
    e.stopPropagation()
    setLeadInfoModalData(lead)
    setShowLeadInfoModal(true)
  }

  const resetComposeModal = () => {
    setShowComposeModal(false)
    setComposePhone('')
    setComposeName('')
    setComposeMessage('')
    setComposeError('')
    setComposeSuccess(false)
    setComposeSending(false)
    setComposeExistingLead(null)
  }

  const handleComposeSend = async () => {
    if (!composePhone.trim() || !composeMessage.trim() || composeSending) return

    const digits = composePhone.replace(/\D/g, '')
    if (digits.length < 10) {
      setComposeError('Enter a valid 10-digit phone number')
      return
    }

    setComposeSending(true)
    setComposeError('')
    try {
      const params = new URLSearchParams({
        phone_number: composePhone.trim(),
        content: composeMessage.trim(),
      })
      if (composeName.trim()) params.append('full_name', composeName.trim())

      const response = await fetch(`${API_BASE_URL}/messenger/send-direct?${params.toString()}`, {
        method: 'POST',
        headers: getAuthHeaders(),
      })

      if (response.ok) {
        setComposeSuccess(true)
        loadConversations()
        loadStats()
        setTimeout(() => resetComposeModal(), 1500)
      } else {
        const data = await response.json()
        setComposeError(data.detail || data.error || 'Failed to send message')
      }
    } catch (err) {
      setComposeError('Network error — could not send message')
    } finally {
      setComposeSending(false)
    }
  }

  return (
    <div className="min-h-screen bg-(--canvas)">
      <GlobalNav
        actions={
          <>
            {/* Stats Bar */}
            {stats && (
              <div className="hidden sm:flex items-center gap-6">
                <div className="text-center">
                  <p className="text-2xl font-bold text-(--ok)">{stats.messages_sent_today}</p>
                  <p className="text-xs text-(--ink-mute)">Sent Today</p>
                </div>
                <div className="text-center">
                  <p className="text-2xl font-bold text-(--accent)">{stats.replies_received_today}</p>
                  <p className="text-xs text-(--ink-mute)">Replies</p>
                </div>
                <div className="text-center">
                  <p className="text-2xl font-bold text-(--warn)">{stats.pending_replies}</p>
                  <p className="text-xs text-(--ink-mute)">Pending</p>
                </div>
              </div>
            )}
            <button
              onClick={() => setShowComposeModal(true)}
              className="flex items-center gap-2 px-3 py-2 rounded-(--r-lg) bg-(--accent-soft) hover:brightness-125 border border-(--accent-line) transition-all"
              title="New Message"
            >
              <PenSquare className="w-4 h-4 text-(--accent)" />
              <span className="text-sm font-medium text-(--accent) hidden sm:inline">New Message</span>
            </button>
            <button
              onClick={() => { setSkip(0); setHasMore(true); loadConversations(false); loadStats(); }}
              className="p-2 rounded-(--r-lg) bg-(--surface-2) hover:bg-(--surface-3) border border-(--hairline) hover:border-(--accent-line) transition-all"
              title="Refresh"
            >
              <RefreshCw className="w-5 h-5 text-(--accent)" />
            </button>
          </>
        }
      />

      {/* Main Content */}
      <main className="max-w-[1800px] mx-auto px-3 sm:px-6 py-4 sm:py-6">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-4 md:gap-6 h-[calc(100vh-180px)]">

          {/* Left Panel - Leads Table */}
          <div className={`${selectedLead ? 'hidden md:flex md:col-span-5' : 'col-span-1 md:col-span-12 flex'} bg-(--surface) rounded-(--r-card) border border-(--hairline) flex-col overflow-hidden transition-all duration-300`}>
            {/* Search & Filters */}
            <div className="p-4 border-b border-(--hairline)">
              <div className="relative mb-3">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-(--ink-mute)" />
                <input
                  type="text"
                  placeholder="Search by name, phone, campaign, ad..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="w-full pl-10 pr-4 py-2.5 bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) text-(--ink) placeholder-(--ink-mute) focus:outline-none focus:border-(--accent)"
                />
              </div>
              <div className="flex gap-2 flex-wrap">
                {['all', 'mine', 'replied', 'new', 'no_reply'].map(status => {
                  const tabLabels: Record<string, string> = {
                    all: 'All',
                    mine: 'Mine',
                    replied: 'Lead Replied',
                    new: 'Not Contacted',
                    no_reply: 'Awaiting Reply',
                  }
                  const unreadReplied = status === 'replied'
                    ? conversations.filter(c => c.conversation_status === 'replied' && c.unread_count > 0).length
                    : 0
                  return (
                    <button
                      key={status}
                      onClick={() => setStatusFilter(status)}
                      className={`px-3 py-1.5 rounded-(--r-md) text-xs font-medium transition-all flex items-center gap-1 ${
                        statusFilter === status
                          ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line)'
                          : 'bg-(--surface-2) text-(--ink-soft) border border-transparent hover:border-(--hairline-2)'
                      }`}
                    >
                      {tabLabels[status] || status}
                      {unreadReplied > 0 && (
                        <span className="px-1.5 py-0.5 bg-(--ok) text-(--accent-ink) text-[10px] rounded-(--r-pill) min-w-[16px] text-center">
                          {unreadReplied}
                        </span>
                      )}
                    </button>
                  )
                })}
                <span className="ml-auto px-3 py-1.5 bg-(--accent-soft) text-(--accent) rounded-(--r-md) text-xs font-semibold">
                  {conversations.length} / {totalLeads} leads
                </span>
              </div>
            </div>

            {/* Conversation List */}
            <div className="flex-1 overflow-y-auto min-h-0">
              {loading ? (
                <div className="flex items-center justify-center h-32">
                  <Loader2 className="w-6 h-6 text-(--accent) animate-spin" />
                </div>
              ) : conversations.length === 0 ? (
                <div className="flex flex-col items-center justify-center h-32 text-(--ink-mute)">
                  <MessageCircle className="w-8 h-8 mb-2 opacity-50" />
                  <p className="text-sm">No leads found</p>
                  <p className="text-xs mt-1">Leads will appear when they come in via Zapier</p>
                </div>
              ) : (
                <div className="divide-y divide-(--hairline)">
                  {conversations.map((conv) => {
                    const status = getConversationStatus(conv)
                    const badge = getStatusBadge(status)
                    const isSelected = selectedLead?.lead.id === conv.lead.id
                    const hasUnread = conv.unread_count > 0
                    const initial = conv.lead.full_name?.charAt(0)?.toUpperCase() || '?'
                    const maxPreview = selectedLead ? 55 : 80
                    const preview = conv.last_message?.content
                      ? conv.last_message.content.length > maxPreview
                        ? conv.last_message.content.substring(0, maxPreview) + '...'
                        : conv.last_message.content
                      : null

                    return (
                      <div
                        key={conv.lead.id}
                        onClick={() => selectConversation(conv)}
                        className={`
                          flex items-start gap-3 px-4 py-3 cursor-pointer transition-colors
                          ${hasUnread ? 'border-l-2 border-(--ok) bg-(--surface-2)' : 'border-l-2 border-transparent'}
                          ${isSelected ? 'bg-(--accent-soft)' : 'hover:bg-(--surface-2)'}
                        `}
                      >
                        {/* Avatar */}
                        <div className={`w-10 h-10 rounded-(--r-pill) flex items-center justify-center shrink-0 mt-0.5 border ${
                          hasUnread
                            ? 'bg-(--ok-soft) border-(--ok-line)'
                            : 'bg-(--accent-soft) border-(--accent-line)'
                        }`}>
                          <span className={`text-sm font-bold ${hasUnread ? 'text-(--ok)' : 'text-(--accent)'}`}>
                            {initial}
                          </span>
                        </div>

                        {/* Content */}
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              <span className={`truncate ${hasUnread ? 'text-(--ink) font-semibold' : 'text-(--ink-soft) font-medium'}`}>
                                {conv.lead.full_name || 'Unknown'}
                              </span>
                              {conv.lead.state && (
                                <span className="px-1.5 py-0.5 rounded-(--r-sm) bg-(--accent-soft) text-(--accent) text-[10px] font-medium shrink-0">
                                  {conv.lead.state}
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-2 shrink-0">
                              {conv.last_message_at && (
                                <span className={`text-[11px] ${hasUnread ? 'text-(--ok) font-medium' : 'text-(--ink-mute)'}`} title={new Date(conv.last_message_at).toLocaleString()}>
                                  {formatTime(conv.last_message_at)}
                                </span>
                              )}
                              {hasUnread && (
                                <span className="px-1.5 py-0.5 bg-(--ok) text-(--accent-ink) text-[10px] rounded-(--r-pill) min-w-[18px] text-center font-bold">
                                  {conv.unread_count}
                                </span>
                              )}
                            </div>
                          </div>

                          {/* Facility + Status + Extra info in expanded mode */}
                          <div className="flex items-center gap-2 mt-0.5">
                            {conv.lead.facility_name && (
                              <span className="text-xs text-(--accent-2) truncate">
                                {conv.lead.facility_name}
                              </span>
                            )}
                            <span className={`px-1.5 py-0.5 rounded-(--r-sm) text-[9px] font-medium shrink-0 ${badge.bg} ${badge.text}`}>
                              {badge.label}
                            </span>
                            {!selectedLead && (
                              <>
                                <span className="text-(--ink-mute) text-[9px]">|</span>
                                <span className="text-(--accent) font-mono text-[10px] shrink-0">
                                  {conv.lead.phone_number ? conv.lead.phone_number.replace(/(\d{1})(\d{3})(\d{3})(\d{4})/, '($2) $3-$4') : '—'}
                                </span>
                                <span className="text-(--ink-mute) text-[9px]">|</span>
                                <span className="text-(--ink-soft) text-[10px] shrink-0">
                                  {conv.total_messages || 0} msgs
                                </span>
                                <span className="text-(--ink-mute) text-[9px]">|</span>
                                <span className="text-(--ink) font-mono text-[10px] font-semibold shrink-0">
                                  {getLeadAge(conv.lead)}
                                </span>
                              </>
                            )}
                          </div>

                          {/* Message Preview */}
                          <p className={`text-xs mt-1 truncate ${
                            hasUnread ? 'text-(--ink-soft)' : 'text-(--ink-mute)'
                          }`}>
                            {preview ? (
                              <>
                                {conv.last_message?.direction === 'outbound' && (
                                  <span className="text-(--accent)">
                                    {conv.last_outbound_by
                                      ? conv.last_outbound_by.split(' ')[0] + ': '
                                      : 'You: '}
                                  </span>
                                )}
                                {preview}
                              </>
                            ) : (
                              <span className="italic">No messages yet</span>
                            )}
                          </p>
                        </div>
                      </div>
                    )
                  })}

                  {/* Load More Button */}
                  {hasMore && conversations.length > 0 && (
                    <div className="p-4 flex justify-center">
                      <button
                        onClick={() => loadConversations(true)}
                        className="px-6 py-2 bg-(--accent-soft) hover:brightness-125 text-(--accent) rounded-(--r-md) text-sm font-medium transition-all flex items-center gap-2"
                      >
                        <ChevronDown className="w-4 h-4" />
                        Load more leads ({totalLeads - conversations.length} remaining)
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Right Panel - Conversation View (only shown when lead selected) */}
          {selectedLead && (
            <div className="col-span-1 md:col-span-7 bg-(--surface) rounded-(--r-card) border border-(--hairline) flex flex-col overflow-hidden">
              {/* Conversation Header */}
              <div className="p-4 border-b border-(--hairline) bg-(--surface-2)">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <button
                      onClick={() => setSelectedLead(null)}
                      className="p-2 rounded-(--r-md) bg-(--surface-3) hover:brightness-125 transition-all"
                    >
                      <ArrowLeft className="w-4 h-4 text-(--ink-soft)" />
                    </button>
                    <div className="w-10 h-10 rounded-(--r-pill) bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center">
                      <User className="w-5 h-5 text-(--accent)" />
                    </div>
                    <div>
                      <h3 className="font-semibold text-(--ink)">{selectedLead.lead.full_name || 'Unknown'}</h3>
                      <p className="text-sm text-(--ink-soft)">
                        <CopyablePhone phone={selectedLead.lead.phone_number} className="text-(--ink-soft)" />
                      </p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    {selectedLead.lead.facility_name && (
                      <span className="px-3 py-1 bg-(--surface-3) rounded-(--r-md) text-xs text-(--accent) border border-(--hairline)">
                        {selectedLead.lead.facility_name}
                      </span>
                    )}
                    {/* Status + Last Activity */}
                    <div className="hidden sm:flex items-center gap-2">
                      {(() => {
                        const s = getConversationStatus(selectedLead)
                        const b = getStatusBadge(s)
                        return (
                          <span className={`px-2 py-0.5 rounded-(--r-sm) text-[10px] font-medium ${b.bg} ${b.text}`}>
                            {b.label}
                          </span>
                        )
                      })()}
                      {selectedLead.last_message_at && (
                        <span className="text-[11px] text-(--ink-mute)">
                          Last msg {formatTime(selectedLead.last_message_at)}
                        </span>
                      )}
                    </div>
                    <button
                      onClick={(e) => openLeadInfoModal(selectedLead.lead, e)}
                      className="p-2 rounded-(--r-md) bg-(--accent-soft) hover:brightness-125 border border-(--accent-line) transition-all"
                      title="View Lead Info"
                    >
                      <Eye className="w-4 h-4 text-(--accent)" />
                    </button>
                    <a
                      href={`tel:${selectedLead.lead.phone_number}`}
                      className="p-2 rounded-(--r-md) bg-(--ok-soft) hover:brightness-125 border border-(--ok-line) transition-all"
                      title="Call Lead"
                    >
                      <Phone className="w-4 h-4 text-(--ok)" />
                    </a>
                  </div>
                </div>
              </div>

              {/* Messages */}
              <div className="flex-1 overflow-y-auto p-4 space-y-4">
                {messagesLoading ? (
                  <div className="flex items-center justify-center h-32">
                    <Loader2 className="w-6 h-6 text-(--accent) animate-spin" />
                  </div>
                ) : messages.length === 0 ? (
                  <div className="flex flex-col items-center justify-center h-32 text-(--ink-mute)">
                    <MessageSquare className="w-8 h-8 mb-2 opacity-50" />
                    <p className="text-sm">No messages yet</p>
                    <p className="text-xs mt-1">Send a message to start the conversation</p>
                  </div>
                ) : (
                  <>
                  {hasOlderMessages && !messagesLoading && (
                    <div className="flex justify-center py-2">
                      <button
                        onClick={() => selectedLead && loadMessages(selectedLead.lead.id, true)}
                        className="px-4 py-1.5 bg-(--surface-2) hover:bg-(--surface-3) border border-(--hairline) rounded-(--r-md) text-xs text-(--accent) transition-colors"
                      >
                        Load older messages
                      </button>
                    </div>
                  )}
                  {messages.map((msg, idx) => {
                    const showDateSeparator = idx === 0 ||
                      new Date(msg.created_at).toDateString() !== new Date(messages[idx - 1].created_at).toDateString()

                    return (
                      <div key={msg.id}>
                        {showDateSeparator && (
                          <div className="flex items-center gap-3 my-4">
                            <div className="flex-1 h-px bg-(--hairline)" />
                            <span className="text-[11px] text-(--ink-mute) font-medium px-2">
                              {getMessageDateLabel(msg.created_at)}
                            </span>
                            <div className="flex-1 h-px bg-(--hairline)" />
                          </div>
                        )}
                        <div className={`flex ${msg.direction === 'outbound' ? 'justify-end' : 'justify-start'}`}>
                          <div
                            className={`max-w-[70%] rounded-(--r-card) px-4 py-2.5 ${
                              msg.direction === 'outbound'
                                ? 'bg-(--accent) text-(--accent-ink)'
                                : 'bg-(--surface-2) text-(--ink) border border-(--hairline)'
                            }`}
                          >
                            {msg.direction === 'outbound' && msg.sent_by_user_name && (
                              <p className="text-[10px] text-(--accent-ink)/70 font-medium mb-1">
                                {msg.sent_by_user_name}
                              </p>
                            )}
                            {msg.media_url && (
                              <div className="block mb-2 cursor-pointer" onClick={(e) => { e.stopPropagation(); setLightboxUrl(msg.media_url) }}>
                                <img
                                  src={msg.media_url}
                                  alt="Attachment"
                                  className="max-w-full max-h-48 rounded-(--r-md) object-cover cursor-pointer hover:opacity-90 transition-opacity"
                                  onError={(e) => {
                                    const img = e.target as HTMLImageElement
                                    img.style.display = 'none'
                                    const fallback = img.parentElement?.querySelector('.image-error-fallback')
                                    if (fallback) (fallback as HTMLElement).style.display = 'flex'
                                  }}
                                />
                                <div className="image-error-fallback hidden items-center gap-2 px-3 py-2 rounded-(--r-md) bg-(--crit-soft) border border-(--crit-line) text-(--crit) text-xs">
                                  <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                                  <span>Image failed to load</span>
                                </div>
                              </div>
                            )}
                            {msg.content.trim() && (
                              <p className="text-sm whitespace-pre-wrap">{msg.content}</p>
                            )}
                            <div className={`flex items-center gap-2 mt-1 ${
                              msg.direction === 'outbound' ? 'justify-end' : 'justify-start'
                            }`}>
                              <span className={`text-xs ${
                                msg.direction === 'outbound' ? 'text-(--accent-ink)/70' : 'text-(--ink-mute)'
                              }`} title={new Date(msg.created_at).toLocaleString()}>
                                {formatMessageTime(msg.created_at)}
                              </span>
                              {msg.direction === 'outbound' && (
                                msg.status === 'sending' ? (
                                  <Loader2 className="w-3 h-3 text-(--accent-ink)/50 animate-spin" />
                                ) : (
                                  <CheckCircle className={`w-3 h-3 ${
                                    msg.status === 'delivered' ? 'text-(--accent-ink)' : 'text-(--accent-ink)/50'
                                  }`} />
                                )
                              )}
                            </div>
                          </div>
                        </div>
                      </div>
                    )
                  })}
                  </>
                )}
                <div ref={messagesEndRef} />
              </div>

              {/* Message Input */}
              <div className="p-4 border-t border-(--hairline) bg-(--surface-2)">
                {/* Image Preview */}
                {pendingImagePreview && (
                  <div className="mb-3 relative inline-block">
                    <img
                      src={pendingImagePreview}
                      alt="Attachment preview"
                      className="max-h-32 rounded-(--r-md) border border-(--accent-line)"
                    />
                    <button
                      onClick={clearPendingImage}
                      className="absolute -top-2 -right-2 p-1 bg-(--crit) rounded-(--r-pill) hover:brightness-110 transition-all"
                    >
                      <X className="w-3 h-3 text-(--ink)" />
                    </button>
                    {imageUploading && (
                      <div className="absolute inset-0 bg-black/50 rounded-(--r-md) flex items-center justify-center">
                        <Loader2 className="w-6 h-6 text-(--ink) animate-spin" />
                      </div>
                    )}
                  </div>
                )}
                <div className="flex gap-3">
                  <input
                    ref={imageInputRef}
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp,image/heic"
                    onChange={handleImageSelect}
                    className="hidden"
                  />
                  <button
                    onClick={() => imageInputRef.current?.click()}
                    disabled={sending}
                    className="px-3 py-3 bg-(--surface-3) hover:brightness-125 border border-(--hairline) hover:border-(--accent-line) rounded-(--r-lg) transition-all disabled:opacity-50"
                    title="Attach image"
                  >
                    <ImagePlus className="w-5 h-5 text-(--accent)" />
                  </button>
                  <textarea
                    placeholder="Type a message..."
                    value={newMessage}
                    onChange={(e) => setNewMessage(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey) {
                        e.preventDefault()
                        sendMessage()
                      }
                    }}
                    rows={1}
                    className="flex-1 px-4 py-3 bg-(--surface-3) border border-(--hairline) rounded-(--r-lg) text-(--ink) placeholder-(--ink-mute) focus:outline-none focus:border-(--accent) resize-none overflow-hidden"
                    style={{ maxHeight: '120px', overflowY: newMessage.split('\n').length > 3 ? 'auto' : 'hidden' }}
                    ref={(el) => {
                      if (el) {
                        el.style.height = 'auto'
                        el.style.height = Math.min(el.scrollHeight, 120) + 'px'
                      }
                    }}
                    disabled={sending}
                  />
                  <button
                    onClick={sendMessage}
                    disabled={(!newMessage.trim() && !pendingImage) || sending}
                    className="px-6 py-3 bg-(--accent) hover:brightness-110 text-(--accent-ink) font-medium rounded-(--r-lg) transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
                  >
                    {sending ? (
                      <Loader2 className="w-5 h-5 animate-spin" />
                    ) : (
                      <>
                        <Send className="w-5 h-5" />
                        Send
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </main>

      {/* Lead Information Modal */}
      {showLeadInfoModal && leadInfoModalData && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-(--surface) rounded-(--r-card) border border-(--hairline) shadow-(--shadow-lg) max-w-3xl w-full max-h-[80vh] overflow-hidden flex flex-col">
            {/* Header */}
            <div className="flex items-center justify-between p-6 border-b border-(--hairline)">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-(--accent-soft) border border-(--accent-line) rounded-(--r-md)">
                  <FileText className="w-6 h-6 text-(--accent)" />
                </div>
                <div>
                  <h3 className="text-xl font-semibold text-(--ink)">Lead Information</h3>
                  <p className="text-sm text-(--ink-soft) mt-0.5 flex items-center gap-1">
                    {leadInfoModalData.full_name || 'Unknown Name'} • <CopyablePhone phone={leadInfoModalData.phone_number} className="text-(--ink-soft)" />
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowLeadInfoModal(false)}
                className="p-2 hover:bg-(--surface-3) rounded-(--r-md) transition-colors"
              >
                <X className="w-5 h-5 text-(--ink-soft)" />
              </button>
            </div>

            {/* Content */}
            <div className="flex-1 overflow-y-auto p-6 space-y-6">
              {/* Basic Lead Info */}
              <div>
                <h4 className="text-sm font-semibold text-(--ink-soft) uppercase tracking-wide mb-3">Basic Information</h4>
                <div className="grid grid-cols-2 gap-4 bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) p-4">
                  <div>
                    <span className="text-xs text-(--ink-mute)">Full Name</span>
                    <p className="text-(--ink) mt-1">{leadInfoModalData.full_name || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-(--ink-mute)">Phone Number</span>
                    <p className="text-(--ink) mt-1"><CopyablePhone phone={leadInfoModalData.phone_number} className="text-(--ink)" /></p>
                  </div>
                  <div>
                    <span className="text-xs text-(--ink-mute)">State</span>
                    <p className="text-(--ink) mt-1">{leadInfoModalData.state || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-(--ink-mute)">Facility</span>
                    <p className="text-(--ink) mt-1">{leadInfoModalData.facility_name || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-(--ink-mute)">Sheet Name</span>
                    <p className="text-(--ink) mt-1">{leadInfoModalData.sheet_name || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-(--ink-mute)">Platform</span>
                    <p className="text-(--ink) mt-1">{leadInfoModalData.platform || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-(--ink-mute)">Created Time</span>
                    <p className="text-(--ink) mt-1">
                      {leadInfoModalData.created_at
                        ? new Date(leadInfoModalData.created_at).toLocaleString()
                        : '—'}
                    </p>
                  </div>
                  <div>
                    <span className="text-xs text-(--ink-mute)">Status</span>
                    <p className="text-(--ink) mt-1">
                      <span className={`px-2 py-1 rounded-(--r-pill) text-xs font-medium ${
                        leadInfoModalData.dialer_status === 'new' ? 'bg-(--accent-soft) text-(--accent)' :
                        leadInfoModalData.dialer_status === 'queued' ? 'bg-(--warn-soft) text-(--warn)' :
                        leadInfoModalData.dialer_status === 'calling' ? 'bg-(--accent-2-soft) text-(--accent-2)' :
                        leadInfoModalData.dialer_status === 'contacted' ? 'bg-(--ok-soft) text-(--ok)' :
                        leadInfoModalData.dialer_status === 'claimed' ? 'bg-(--accent-2-soft) text-(--accent-2)' :
                        leadInfoModalData.dialer_status === 'blocked' ? 'bg-(--crit-soft) text-(--crit)' :
                        'bg-(--surface-3) text-(--ink-soft)'
                      }`}>
                        {leadInfoModalData.dialer_status || 'new'}
                      </span>
                    </p>
                  </div>
                </div>
              </div>

              {/* Campaign/Ad Info */}
              {(leadInfoModalData.campaign_name || leadInfoModalData.adset_name || leadInfoModalData.ad_name || leadInfoModalData.form_name) && (
                <div>
                  <h4 className="text-sm font-semibold text-(--ink-soft) uppercase tracking-wide mb-3">Campaign Information</h4>
                  <div className="grid grid-cols-2 gap-4 bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) p-4">
                    {leadInfoModalData.campaign_name && (
                      <div>
                        <span className="text-xs text-(--ink-mute)">Campaign</span>
                        <p className="text-(--ink) mt-1">{leadInfoModalData.campaign_name}</p>
                      </div>
                    )}
                    {leadInfoModalData.adset_name && (
                      <div>
                        <span className="text-xs text-(--ink-mute)">Ad Set</span>
                        <p className="text-(--ink) mt-1">{leadInfoModalData.adset_name}</p>
                      </div>
                    )}
                    {leadInfoModalData.ad_name && (
                      <div>
                        <span className="text-xs text-(--ink-mute)">Ad</span>
                        <p className="text-(--ink) mt-1">{leadInfoModalData.ad_name}</p>
                      </div>
                    )}
                    {leadInfoModalData.form_name && (
                      <div>
                        <span className="text-xs text-(--ink-mute)">Form</span>
                        <p className="text-(--ink) mt-1">{leadInfoModalData.form_name}</p>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Form Responses */}
              {leadInfoModalData.form_responses && Object.keys(leadInfoModalData.form_responses).length > 0 ? (
                <div>
                  <h4 className="text-sm font-semibold text-(--ink-soft) uppercase tracking-wide mb-3">
                    Form Responses ({Object.keys(leadInfoModalData.form_responses).length} questions)
                  </h4>
                  <div className="bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) p-4 space-y-4">
                    {Object.entries(leadInfoModalData.form_responses).map(([key, value]) => {
                      const question = key
                        .split('_')
                        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                        .join(' ')

                      return (
                        <div key={key} className="pb-4 border-b border-(--hairline) last:border-0 last:pb-0">
                          <span className="text-sm font-medium text-(--accent) block mb-1">{question}?</span>
                          <p className="text-(--ink) text-base break-words bg-(--surface-3) rounded-(--r-md) p-3">
                            {typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value || '—')}
                          </p>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ) : (
                <div className="bg-(--warn-soft) border border-(--warn-line) rounded-(--r-lg) p-4">
                  <div className="flex items-center gap-2 text-(--warn)">
                    <AlertCircle className="w-5 h-5" />
                    <p className="text-sm font-medium">No form responses available for this lead</p>
                  </div>
                  <p className="text-xs text-(--ink-soft) mt-2">This lead may have been imported without form data, or the form questions were not captured.</p>
                </div>
              )}

              {/* Call History */}
              {(leadInfoModalData.attempts > 0 || leadInfoModalData.last_call_at || leadInfoModalData.last_outcome) && (
                <div>
                  <h4 className="text-sm font-semibold text-(--ink-soft) uppercase tracking-wide mb-3">Call History</h4>
                  <div className="grid grid-cols-3 gap-4 bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) p-4">
                    <div>
                      <span className="text-xs text-(--ink-mute)">Attempts</span>
                      <p className="text-(--ink) mt-1">{leadInfoModalData.attempts} / {leadInfoModalData.max_attempts}</p>
                    </div>
                    {leadInfoModalData.last_call_at && (
                      <div>
                        <span className="text-xs text-(--ink-mute)">Last Call</span>
                        <p className="text-(--ink) mt-1">{new Date(leadInfoModalData.last_call_at).toLocaleString()}</p>
                      </div>
                    )}
                    {leadInfoModalData.last_outcome && (
                      <div>
                        <span className="text-xs text-(--ink-mute)">Last Outcome</span>
                        <p className="text-(--ink) mt-1">
                          <span className={`px-2 py-1 rounded-(--r-pill) text-xs font-medium ${
                            leadInfoModalData.last_outcome === 'answered' ? 'bg-(--ok-soft) text-(--ok)' :
                            leadInfoModalData.last_outcome === 'voicemail' ? 'bg-(--accent-soft) text-(--accent)' :
                            leadInfoModalData.last_outcome === 'no-answer' ? 'bg-(--warn-soft) text-(--warn)' :
                            leadInfoModalData.last_outcome === 'busy' ? 'bg-(--accent-2-soft) text-(--accent-2)' :
                            'bg-(--surface-3) text-(--ink-soft)'
                          }`}>
                            {leadInfoModalData.last_outcome}
                          </span>
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="p-4 border-t border-(--hairline) bg-(--surface-2)">
              <button
                onClick={() => setShowLeadInfoModal(false)}
                className="w-full py-3 bg-(--accent) hover:brightness-110 text-(--accent-ink) font-medium rounded-(--r-lg) transition-all"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Compose New Message Modal */}
      {showComposeModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm z-[60] flex items-center justify-center p-4">
          <div className="bg-(--surface) border border-(--hairline) rounded-(--r-card) w-full max-w-md shadow-(--shadow-lg)">
            {/* Modal Header */}
            <div className="flex items-center justify-between p-4 border-b border-(--hairline)">
              <div className="flex items-center gap-3">
                <div className="p-2 rounded-(--r-md) bg-(--accent-soft) border border-(--accent-line)">
                  <PenSquare className="w-5 h-5 text-(--accent)" />
                </div>
                <div>
                  <h3 className="text-lg font-bold text-(--ink)">New Message</h3>
                  <p className="text-xs text-(--ink-soft)">Send to any phone number</p>
                </div>
              </div>
              <button
                onClick={resetComposeModal}
                className="p-2 rounded-(--r-md) hover:bg-(--surface-3) transition-colors"
              >
                <X className="w-5 h-5 text-(--ink-soft)" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-4 space-y-4">
              {/* Phone Number */}
              <div>
                <label className="block text-sm font-medium text-(--ink-soft) mb-1.5">Phone Number *</label>
                <div className="relative">
                  <Phone className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-(--ink-mute)" />
                  <input
                    type="tel"
                    placeholder="(555) 123-4567"
                    value={composePhone}
                    onChange={(e) => {
                      setComposePhone(e.target.value)
                      setComposeError('')
                      // Check if lead exists
                      const digits = e.target.value.replace(/\D/g, '')
                      if (digits.length >= 10) {
                        const existing = conversations.find(c =>
                          c.lead.phone_number.replace(/\D/g, '').includes(digits.slice(-10))
                        )
                        setComposeExistingLead(existing ? existing.lead.full_name || existing.lead.phone_number : null)
                      } else {
                        setComposeExistingLead(null)
                      }
                    }}
                    className="w-full pl-10 pr-4 py-2.5 bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) text-(--ink) placeholder-(--ink-mute) focus:outline-none focus:border-(--accent)"
                    autoFocus
                  />
                </div>
                {composeExistingLead && (
                  <p className="text-xs text-(--warn) mt-1 flex items-center gap-1">
                    <AlertCircle className="w-3 h-3" />
                    Lead already exists: {composeExistingLead}
                  </p>
                )}
              </div>

              {/* Name (optional) */}
              <div>
                <label className="block text-sm font-medium text-(--ink-soft) mb-1.5">Name <span className="text-(--ink-mute)">(optional)</span></label>
                <div className="relative">
                  <User className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-(--ink-mute)" />
                  <input
                    type="text"
                    placeholder="Contact name"
                    value={composeName}
                    onChange={(e) => setComposeName(e.target.value)}
                    className="w-full pl-10 pr-4 py-2.5 bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) text-(--ink) placeholder-(--ink-mute) focus:outline-none focus:border-(--accent)"
                  />
                </div>
              </div>

              {/* Message */}
              <div>
                <label className="block text-sm font-medium text-(--ink-soft) mb-1.5">Message *</label>
                <textarea
                  placeholder="Type your message..."
                  value={composeMessage}
                  onChange={(e) => { setComposeMessage(e.target.value); setComposeError('') }}
                  rows={3}
                  className="w-full px-4 py-2.5 bg-(--surface-2) border border-(--hairline) rounded-(--r-lg) text-(--ink) placeholder-(--ink-mute) focus:outline-none focus:border-(--accent) resize-none"
                  onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) handleComposeSend() }}
                />
                <p className="text-xs text-(--ink-mute) mt-1">Ctrl+Enter to send</p>
              </div>

              {/* Error */}
              {composeError && (
                <div className="flex items-center gap-2 px-3 py-2 bg-(--crit-soft) border border-(--crit-line) rounded-(--r-md)">
                  <AlertCircle className="w-4 h-4 text-(--crit) shrink-0" />
                  <p className="text-sm text-(--crit)">{composeError}</p>
                </div>
              )}

              {/* Success */}
              {composeSuccess && (
                <div className="flex items-center gap-2 px-3 py-2 bg-(--ok-soft) border border-(--ok-line) rounded-(--r-md)">
                  <CheckCircle className="w-4 h-4 text-(--ok) shrink-0" />
                  <p className="text-sm text-(--ok)">Message queued successfully!</p>
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="flex items-center gap-3 p-4 border-t border-(--hairline)">
              <button
                onClick={resetComposeModal}
                className="flex-1 py-2.5 bg-(--surface-2) hover:bg-(--surface-3) border border-(--hairline) text-(--ink-soft) rounded-(--r-lg) transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleComposeSend}
                disabled={composeSending || !composePhone.trim() || !composeMessage.trim()}
                className="flex-1 flex items-center justify-center gap-2 py-2.5 bg-(--accent) hover:brightness-110 disabled:opacity-40 disabled:cursor-not-allowed text-(--accent-ink) font-medium rounded-(--r-lg) transition-all"
              >
                {composeSending ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
                {composeSending ? 'Sending...' : 'Send'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Image Lightbox */}
      {lightboxUrl && (
        <div
          className="fixed inset-0 bg-black/80 backdrop-blur-sm z-[70] flex items-center justify-center p-4"
          onClick={() => setLightboxUrl(null)}
        >
          <button
            onClick={() => setLightboxUrl(null)}
            className="absolute top-4 right-4 p-2 bg-black/50 hover:bg-black/70 rounded-(--r-pill) transition-colors"
          >
            <X className="w-6 h-6 text-white" />
          </button>
          <img
            src={lightboxUrl}
            alt="Full size"
            className="max-w-[90vw] max-h-[85vh] object-contain rounded-(--r-md)"
            onClick={(e) => e.stopPropagation()}
          />
        </div>
      )}
    </div>
  )
}
