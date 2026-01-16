import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Phone,
  PhoneOff,
  PhoneCall,
  PhoneIncoming,
  Play,
  Pause,
  Square,
  Users,
  Clock,
  CheckCircle,
  XCircle,
  Voicemail,
  PhoneMissed,
  Settings,
  Plus,
  ArrowLeft,
  RefreshCw,
  FileSpreadsheet,
  Database,
  Upload,
  TrendingUp,
  Zap,
  AlertCircle,
  X,
  Activity,
  Volume2,
  VolumeX,
  Building2,
  Ban,
  ShieldOff,
  CheckCheck,
  Loader2,
  Search,
  Filter,
  Eye,
  FileText,
  Copy,
  Check,
} from 'lucide-react'
import { API_BASE_URL } from '../config'
import { authApi } from '../services/authApi'
import { useToast } from '../components/ui/Toast'

// Call Timer Component - shows elapsed time since call started
const CallTimer = ({ startTime }: { startTime: string }) => {
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    if (!startTime) return

    const start = new Date(startTime).getTime()
    if (isNaN(start)) return

    // Update immediately
    const now = Date.now()
    setElapsed(Math.max(0, Math.floor((now - start) / 1000)))

    // Then update every second
    const interval = setInterval(() => {
      const now = Date.now()
      setElapsed(Math.max(0, Math.floor((now - start) / 1000)))
    }, 1000)

    return () => clearInterval(interval)
  }, [startTime])

  const minutes = Math.floor(elapsed / 60)
  const seconds = elapsed % 60

  return (
    <span className="font-mono text-sm">
      {minutes}:{seconds.toString().padStart(2, '0')}
    </span>
  )
}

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
    e.stopPropagation() // Prevent row clicks etc
    try {
      // Copy raw digits for easy pasting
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
          className={`p-1 rounded transition-all ${
            copied
              ? 'bg-green-500/20 text-green-400'
              : 'opacity-0 group-hover:opacity-100 bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-400'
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

// Types
interface DialerState {
  status: 'running' | 'paused' | 'stopped'
  is_paused: boolean
  rep_available: boolean
  active_calls: number
  queued_leads: number
  completed_today: number
  transferred_today: number
  voicemails_today: number
  no_answers_today: number
  started_at: string | null
  paused_at: string | null
  last_call_at: string | null
}

interface DialerLead {
  id: string
  phone_number: string
  name?: string
  area_code?: string
  state?: string
  source?: string
  account_id?: string
  account_name?: string
  status: string
  attempts: number
  max_attempts?: number
  last_outcome?: string
  next_retry_at?: string
  blocked_at?: string
  blocked_reason?: string
  last_call_at?: string
  form_responses?: Record<string, any>
  custom_data?: Record<string, any>
  // Additional fields from database for display
  full_name?: string
  facility_name?: string
  sheet_name?: string
  platform?: string
  created_time?: string
  campaign_name?: string
  adset_name?: string
  ad_name?: string
  form_name?: string
}

interface DialerCall {
  id: string
  lead_id: string
  call_sid: string
  from_number: string
  to_number: string
  status: string
  amd_result?: string
  duration_seconds?: number
  transferred_at?: string
  created_at: string
  // Transfer info
  transfer_to_number?: string
  transfer_to_name?: string
  account_id?: string
  account_name?: string
  // Agent info
  agent_id?: number
  agent_name?: string
  lead_name?: string
}

interface DialerConfig {
  transfer_message: string
  rep_phone_number: string
  calls_per_minute: number
  use_amd: boolean
  from_numbers: string[]
  dial_all_accounts: boolean
  selected_account_ids: string[]
}

interface FacilityRepAssignment {
  rep_id: number
  rep_name: string
  is_active: boolean
}

interface Facility {
  name: string
  lead_count: number
  transfer_number: string | null
  assigned_reps: FacilityRepAssignment[]
}

interface Rep {
  id: number
  email: string
  full_name: string | null
  role: string
}

// Admin Dashboard Types
interface RepSessionStatus {
  rep_id: number
  rep_name: string
  dialer_status: 'running' | 'paused' | 'stopped'
  is_available: boolean
  active_calls: number
  completed_today: number
  transferred_today: number
  no_answers_today: number
}

interface AdminDashboardData {
  reps: RepSessionStatus[]
  total_active_calls: number
}

interface FacilityLeadSummary {
  facility_name: string
  unassigned_count: number
}

type LeadSourceTab = 'manual' | 'sheets' | 'crm'

export const AutoDialer = () => {
  const navigate = useNavigate()
  const toast = useToast()

  // Core state
  const [dialerState, setDialerState] = useState<DialerState | null>(null)
  const [queue, setQueue] = useState<DialerLead[]>([])
  const [recentCalls, setRecentCalls] = useState<DialerCall[]>([])
  const [config, setConfig] = useState<DialerConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Filter state
  const [searchTerm, setSearchTerm] = useState('')
  const [debouncedSearchTerm, setDebouncedSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('all')

  // Age group selection state (Phase 5)
  const [selectedAgeGroup, setSelectedAgeGroup] = useState<string>('all')
  const [ageGroupStats, setAgeGroupStats] = useState<Record<string, number>>({})
  const [showDecisionModal, setShowDecisionModal] = useState(false)
  const [pendingDecisionLead, setPendingDecisionLead] = useState<any>(null)

  // Debounce search term to avoid excessive filtering on every keystroke
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearchTerm(searchTerm)
    }, 300) // 300ms debounce

    return () => clearTimeout(timer)
  }, [searchTerm])

  // Form responses modal
  const [formResponsesLead, setFormResponsesLead] = useState<DialerLead | null>(null)
  const [showFormResponsesModal, setShowFormResponsesModal] = useState(false)

  // Helper function to get auth headers
  const getAuthHeaders = () => {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
    }
  }

  const handleViewFormResponses = (lead: DialerLead) => {
    console.log('=== VIEW FORM RESPONSES DEBUG ===')
    console.log('Lead ID:', lead.id)
    console.log('form_responses type:', typeof lead.form_responses)
    console.log('form_responses value:', lead.form_responses)
    console.log('form_responses keys:', lead.form_responses ? Object.keys(lead.form_responses) : 'null/undefined')
    console.log('================================')
    setFormResponsesLead(lead)
    setShowFormResponsesModal(true)
  }

  // Current active call tracking
  const [currentCall, setCurrentCall] = useState<DialerCall | null>(null)
  const [activeCalls, setActiveCalls] = useState<DialerCall[]>([]) // All active calls
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null) // Which call is expanded
  const [callTimer, setCallTimer] = useState(0)
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Live Activity Feed
  interface ActivityItem {
    id: string
    time: Date
    message: string
    phone?: string
    type: 'dialing' | 'connected' | 'ended' | 'voicemail' | 'no_answer' | 'failed' | 'paused' | 'resumed'
  }
  const [activityFeed, setActivityFeed] = useState<ActivityItem[]>([])
  const lastCallCountRef = useRef<number>(0)
  const lastCallIdsRef = useRef<Set<string>>(new Set())
  const soundEnabledRef = useRef<boolean>(true)
  const [soundEnabled, setSoundEnabled] = useState(true)
  const isFetchingRef = useRef<boolean>(false) // Prevent overlapping requests

  // Modals
  const [showAddLeadsModal, setShowAddLeadsModal] = useState(false)
  const [showSettingsModal, setShowSettingsModal] = useState(false)
  const [showTestModal, setShowTestModal] = useState(false)
  const [showFacilitiesModal, setShowFacilitiesModal] = useState(false)

  // Facility Management State (facilities come from leads)
  const [facilities, setFacilities] = useState<Facility[]>([])
  const [facilitiesLoading, setFacilitiesLoading] = useState(false)
  const [editingFacility, setEditingFacility] = useState<string | null>(null)

  // Reps from database
  const [reps, setReps] = useState<Rep[]>([])

  // Admin Dashboard State (rep_admin only)
  const [showAdminDashboard, setShowAdminDashboard] = useState(false)
  const [adminData, setAdminData] = useState<AdminDashboardData | null>(null)
  const [adminLoading, setAdminLoading] = useState(false)
  const [unassignedLeads, setUnassignedLeads] = useState<FacilityLeadSummary[]>([])
  const [selectedFacilityForAssign, setSelectedFacilityForAssign] = useState<string | null>(null)
  const [selectedRepForAssign, setSelectedRepForAssign] = useState<number | null>(null)
  const [assignOverwrite, setAssignOverwrite] = useState(false)
  const [assignLoading, setAssignLoading] = useState(false)
  const [currentUserRole, setCurrentUserRole] = useState<string | null>(null)
  const adminWsRef = useRef<WebSocket | null>(null)
  const repWsRef = useRef<WebSocket | null>(null)

  // Real-time transferred call notification state
  const [transferredCallNotification, setTransferredCallNotification] = useState<{
    lead_name: string | null
    lead_phone: string
    facility_name: string | null
    lead_state: string | null
    form_responses: Record<string, any> | null
    call_sid: string
    timestamp: string
  } | null>(null)

  // Add Leads Modal State
  const [leadSourceTab, setLeadSourceTab] = useState<LeadSourceTab>('manual')
  const [manualLeadsText, setManualLeadsText] = useState('')
  const [sheetsUrl, setSheetsUrl] = useState('')
  const [sheetsLoading, setSheetsLoading] = useState(false)
  const [crmFilter, setCrmFilter] = useState('all')
  const [crmLeads, setCrmLeads] = useState<DialerLead[]>([])
  const [crmLoading, setCrmLoading] = useState(false)
  const [selectedCrmLeads, setSelectedCrmLeads] = useState<Set<string>>(new Set())

  // Settings State
  const [settingsForm, setSettingsForm] = useState({
    transfer_message: 'This is Forward Recovery. Please hold while I transfer you to a live representative.',
    rep_phone_number: '',
    calls_per_minute: 5,
    use_amd: true,
    hipaa_compliant_number: '',
  })

  // Test call
  const [testPhone, setTestPhone] = useState('')
  const [testLoading, setTestLoading] = useState(false)

  // Stats calculations
  const totalCalls = (dialerState?.transferred_today || 0) +
                     (dialerState?.voicemails_today || 0) +
                     (dialerState?.no_answers_today || 0)
  const connectRate = totalCalls > 0
    ? Math.round((dialerState?.transferred_today || 0) / totalCalls * 100)
    : 0
  const totalInQueue = queue.length
  const completedFromQueue = (dialerState?.completed_today || 0)

  // =========================================================================
  // Sound & Activity Helpers
  // =========================================================================

  const playSound = useCallback((type: 'ring' | 'connect' | 'end') => {
    if (!soundEnabledRef.current) return

    // Create audio context for sounds
    try {
      const AudioContextClass = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      const audioCtx = new AudioContextClass()
      const oscillator = audioCtx.createOscillator()
      const gainNode = audioCtx.createGain()

      oscillator.connect(gainNode)
      gainNode.connect(audioCtx.destination)

      if (type === 'ring') {
        // Ringing sound - two tones
        oscillator.frequency.value = 440
        gainNode.gain.value = 0.1
        oscillator.start()
        setTimeout(() => { oscillator.frequency.value = 480 }, 100)
        setTimeout(() => oscillator.stop(), 200)
      } else if (type === 'connect') {
        // Success sound - ascending
        oscillator.frequency.value = 523
        gainNode.gain.value = 0.15
        oscillator.start()
        setTimeout(() => { oscillator.frequency.value = 659 }, 100)
        setTimeout(() => { oscillator.frequency.value = 784 }, 200)
        setTimeout(() => oscillator.stop(), 400)
      } else if (type === 'end') {
        // End sound - descending
        oscillator.frequency.value = 440
        gainNode.gain.value = 0.08
        oscillator.start()
        setTimeout(() => { oscillator.frequency.value = 349 }, 100)
        setTimeout(() => oscillator.stop(), 200)
      }
    } catch {
      console.log('Audio not available')
    }
  }, [])

  const addActivity = useCallback((message: string, type: ActivityItem['type'], phone?: string) => {
    const newItem: ActivityItem = {
      id: `${Date.now()}-${Math.random()}`,
      time: new Date(),
      message,
      phone,
      type,
    }
    setActivityFeed(prev => [newItem, ...prev].slice(0, 50)) // Keep last 50 items
  }, [])

  // =========================================================================
  // Data Fetching
  // =========================================================================

  const fetchStatus = useCallback(async () => {
    // Prevent overlapping requests (causes ERR_INSUFFICIENT_RESOURCES)
    if (isFetchingRef.current) return
    isFetchingRef.current = true

    try {
      const authHeaders = getAuthHeaders()
      const [stateRes, queueRes, callsRes, configRes] = await Promise.all([
        fetch(`${API_BASE_URL}/auto-dialer/my/status`, { headers: authHeaders }),
        fetch(`${API_BASE_URL}/power-dialer-leads/?limit=1000`, { headers: authHeaders }), // Fetch from database instead of in-memory queue
        fetch(`${API_BASE_URL}/auto-dialer/my/calls?limit=30`, { headers: authHeaders }),
        fetch(`${API_BASE_URL}/auto-dialer/my/config`, { headers: authHeaders }),
      ])

      if (stateRes.ok) {
        const state = await stateRes.json()
        setDialerState(state)
      }
      if (queueRes.ok) {
        const dbLeads = await queueRes.json()

        // Convert database leads to dialer format
        const leads = dbLeads.map((lead: any) => ({
          id: lead.id.toString(),
          phone_number: lead.phone_number,
          name: lead.full_name || undefined,
          state: lead.state || undefined,
          source: 'database',
          account_name: lead.facility_name || lead.sheet_name,
          status: lead.dialer_status === 'do_not_call' ? 'blocked' : lead.dialer_status,
          attempts: lead.attempts || 0,
          max_attempts: lead.max_attempts || 7,
          last_outcome: lead.last_outcome || undefined,
          next_retry_at: lead.next_retry_at || undefined,
          blocked_at: lead.blocked_at || undefined,
          blocked_reason: lead.blocked_reason || undefined,
          last_call_at: lead.last_call_at || undefined,
          // Additional database fields for display
          full_name: lead.full_name || undefined,
          facility_name: lead.facility_name || undefined,
          sheet_name: lead.sheet_name || undefined,
          platform: lead.platform || undefined,
          created_time: lead.created_time || undefined,
          campaign_name: lead.campaign_name || undefined,
          adset_name: lead.adset_name || undefined,
          ad_name: lead.ad_name || undefined,
          form_name: lead.form_name || undefined,
          form_responses: lead.form_responses || undefined,
          custom_data: {
            created_at: lead.created_at,
            campaign: lead.campaign_name,
            ad_name: lead.ad_name,
            form_name: lead.form_name,
            ...(lead.form_responses || {})
          }
        }))

        setQueue(leads)
      }
      if (callsRes.ok) {
        const calls = await callsRes.json()
        setRecentCalls(calls)

        // Track new calls for activity feed
        const currentIds = new Set<string>(calls.map((c: DialerCall) => c.id))

        // Detect new calls (dialing)
        calls.forEach((call: DialerCall) => {
          if (!lastCallIdsRef.current.has(call.id)) {
            // New call detected
            if (call.status === 'dialing') {
              addActivity(`Dialing ${formatPhoneDisplay(call.to_number)}...`, 'dialing', call.to_number)
              playSound('ring')
            } else if (call.status === 'answered' || call.status === 'in-progress') {
              addActivity(`CONNECTED! ${formatPhoneDisplay(call.to_number)}`, 'connected', call.to_number)
              playSound('connect')
            } else if (call.status === 'completed' || call.status === 'transferred') {
              addActivity(`Call ended: ${formatPhoneDisplay(call.to_number)}`, 'ended', call.to_number)
            } else if (call.status === 'voicemail') {
              addActivity(`Voicemail detected: ${formatPhoneDisplay(call.to_number)}`, 'voicemail', call.to_number)
            } else if (call.status === 'no_answer' || call.status === 'no-answer') {
              addActivity(`No answer: ${formatPhoneDisplay(call.to_number)}`, 'no_answer', call.to_number)
            } else if (call.status === 'failed') {
              addActivity(`Call failed: ${formatPhoneDisplay(call.to_number)}`, 'failed', call.to_number)
            }
          } else {
            // Existing call - check for status changes
            const prevCalls = recentCalls.find((c: DialerCall) => c.id === call.id)
            if (prevCalls && prevCalls.status !== call.status) {
              if (call.status === 'answered' || call.status === 'in-progress') {
                addActivity(`CONNECTED! ${formatPhoneDisplay(call.to_number)}`, 'connected', call.to_number)
                playSound('connect')
              } else if (call.status === 'completed' || call.status === 'transferred') {
                addActivity(`Call ended: ${formatPhoneDisplay(call.to_number)} (${call.duration_seconds || 0}s)`, 'ended', call.to_number)
                playSound('end')
              } else if (call.status === 'voicemail') {
                addActivity(`Voicemail: ${formatPhoneDisplay(call.to_number)}`, 'voicemail', call.to_number)
              } else if (call.status === 'no_answer' || call.status === 'no-answer') {
                addActivity(`No answer: ${formatPhoneDisplay(call.to_number)}`, 'no_answer', call.to_number)
              }
            }
          }
        })

        lastCallIdsRef.current = currentIds
        lastCallCountRef.current = calls.length

        // Find ALL active calls (not just one)
        const activeCallsList = calls.filter((c: DialerCall) =>
          c.status === 'dialing' || c.status === 'answered' || c.status === 'in-progress'
        )
        setActiveCalls(activeCallsList)

        // Keep currentCall logic for backward compatibility / fallback
        const activeCall = activeCallsList[0] || null
        if (activeCall && activeCall.id !== currentCall?.id) {
          setCurrentCall(activeCall)
        } else if (!activeCall) {
          setCurrentCall(null)
        }

        // Auto-select first call if nothing is selected
        if (activeCallsList.length > 0 && !selectedCallId) {
          setSelectedCallId(activeCallsList[0].id)
        } else if (activeCallsList.length === 0) {
          setSelectedCallId(null)
        }
      }
      if (configRes.ok) {
        const cfg = await configRes.json()
        setConfig(cfg)
        setSettingsForm({
          transfer_message: cfg.transfer_message || settingsForm.transfer_message,
          rep_phone_number: cfg.rep_phone_number || '',
          calls_per_minute: cfg.calls_per_minute || 5,
          use_amd: cfg.use_amd ?? true,
          hipaa_compliant_number: cfg.hipaa_compliant_number || '',
        })
      }

      setError(null)
    } catch (err) {
      // Only log once per error cycle, not every 3 seconds
      if (!error) {
        console.error('Error fetching dialer status:', err)
      }
      setError('Failed to connect to dialer service')
    } finally {
      setLoading(false)
      isFetchingRef.current = false
    }
  }, [currentCall?.id, queue, addActivity, playSound, recentCalls, error])

  useEffect(() => {
    fetchStatus()
    // Poll every 2 seconds - balances real-time feel with resource efficiency
    // 1 second was too aggressive and could cause ERR_INSUFFICIENT_RESOURCES
    const interval = setInterval(fetchStatus, 2000)
    return () => clearInterval(interval)
  }, [fetchStatus])

  // Sync soundEnabled state with ref
  useEffect(() => {
    soundEnabledRef.current = soundEnabled
  }, [soundEnabled])

  // Call timer
  useEffect(() => {
    if (currentCall && (currentCall.status === 'answered' || currentCall.status === 'in-progress')) {
      timerRef.current = setInterval(() => {
        setCallTimer(prev => prev + 1)
      }, 1000)
    } else {
      if (timerRef.current) {
        clearInterval(timerRef.current)
        timerRef.current = null
      }
      setCallTimer(0)
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [currentCall?.status])

  // =========================================================================
  // Dialer Controls
  // =========================================================================

  const handleStart = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/my/start`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ config: settingsForm }),
      })
      if (res.ok) fetchStatus()
    } catch (err) {
      console.error('Error starting dialer:', err)
    }
  }

  const handleStop = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/my/stop`, {
        method: 'POST',
        headers: getAuthHeaders()
      })
      if (res.ok) fetchStatus()
    } catch (err) {
      console.error('Error stopping dialer:', err)
    }
  }

  const handlePauseToggle = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/my/pause`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ paused: !dialerState?.is_paused }),
      })
      if (res.ok) fetchStatus()
    } catch (err) {
      console.error('Error toggling pause:', err)
    }
  }

  const handleRepAvailabilityToggle = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/my/available`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ available: !dialerState?.rep_available }),
      })
      if (res.ok) {
        fetchStatus()
        addActivity(
          !dialerState?.rep_available ? 'Rep marked as available - dialing will resume' : 'Rep marked as unavailable - dialing will pause',
          !dialerState?.rep_available ? 'resumed' : 'paused'
        )
      }
    } catch (err) {
      console.error('Error toggling rep availability:', err)
    }
  }

  // =========================================================================
  // Lead Management
  // =========================================================================

  const handleAddManualLeads = async () => {
    const lines = manualLeadsText.trim().split('\n').filter(Boolean)
    const leads = lines.map((line, idx) => {
      const parts = line.split(',').map((p) => p.trim())
      return {
        id: `lead-${Date.now()}-${idx}`,
        phone_number: parts[0]?.startsWith('+1') ? parts[0] : `+1${parts[0]?.replace(/\D/g, '')}`,
        name: parts[1] || undefined,
        source: 'manual',
      }
    })

    if (leads.length === 0) return

    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/my/queue`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ leads }),
      })
      if (res.ok) {
        setShowAddLeadsModal(false)
        setManualLeadsText('')
        fetchStatus()
      }
    } catch (err) {
      console.error('Error adding leads:', err)
    }
  }

  const handleImportFromSheets = async () => {
    if (!sheetsUrl) return
    setSheetsLoading(true)

    try {
      // Extract sheet ID from URL
      const match = sheetsUrl.match(/\/d\/([a-zA-Z0-9-_]+)/)
      const sheetId = match ? match[1] : sheetsUrl

      const res = await fetch(`${API_BASE_URL}/auto-dialer/import/sheets`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ sheet_id: sheetId }),
      })

      if (res.ok) {
        const data = await res.json()
        setShowAddLeadsModal(false)
        setSheetsUrl('')
        fetchStatus()
        toast.success(`Imported ${data.added} leads from Google Sheets`)
      } else {
        const err = await res.json()
        toast.error(`Failed to import: ${err.detail || 'Unknown error'}`)
      }
    } catch (err) {
      console.error('Error importing from sheets:', err)
      toast.error('Failed to import from Google Sheets')
    } finally {
      setSheetsLoading(false)
    }
  }

  const handleLoadCrmLeads = async () => {
    setCrmLoading(true)
    try {
      const params = new URLSearchParams()
      if (crmFilter !== 'all') params.append('status', crmFilter)
      params.append('limit', '100')

      const res = await fetch(`${API_BASE_URL}/crm/leads?${params}`, {
        headers: getAuthHeaders()
      })
      if (res.ok) {
        const data = await res.json()
        interface CrmLeadData {
          id?: string | number
          phone?: string
          phone_number?: string
          name?: string
          first_name?: string
          last_name?: string
          status?: string
          campaign_name?: string
        }
        const leads = (data.leads || data).map((lead: CrmLeadData) => ({
          id: lead.id?.toString() || `crm-${Date.now()}`,
          phone_number: lead.phone || lead.phone_number || '',
          name: lead.name || `${lead.first_name || ''} ${lead.last_name || ''}`.trim(),
          source: 'crm',
          custom_data: {
            status: lead.status,
            campaign: lead.campaign_name,
          }
        })).filter((l: DialerLead) => l.phone_number)
        setCrmLeads(leads)
      }
    } catch (err) {
      console.error('Error loading CRM leads:', err)
    } finally {
      setCrmLoading(false)
    }
  }

  const handleAddSelectedCrmLeads = async () => {
    const leads = crmLeads.filter(l => selectedCrmLeads.has(l.id))
    if (leads.length === 0) return

    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/my/queue`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ leads }),
      })
      if (res.ok) {
        setShowAddLeadsModal(false)
        setSelectedCrmLeads(new Set())
        fetchStatus()
      }
    } catch (err) {
      console.error('Error adding CRM leads:', err)
    }
  }


  // =========================================================================
  // Facility Management (facilities come from leads, not a separate table)
  // =========================================================================

  const fetchFacilities = async () => {
    setFacilitiesLoading(true)
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/facilities`, { headers: getAuthHeaders() })
      if (res.ok) {
        const data = await res.json()
        setFacilities(data)
      }
    } catch (err) {
      console.error('Error fetching facilities:', err)
    } finally {
      setFacilitiesLoading(false)
    }
  }

  // Fetch reps from database
  const fetchReps = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/reps`, {
        headers: getAuthHeaders()
      })
      if (res.ok) {
        const data = await res.json()
        setReps(data)
      }
    } catch (err) {
      console.error('Error fetching reps:', err)
    }
  }

  // =========================================================================
  // Age Group Selection Functions (Phase 5)
  // =========================================================================

  const fetchAgeGroupStats = async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/auto-dialer/my/age-group-stats`, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      })
      const data = await response.json()
      setAgeGroupStats(data.stats || {})
    } catch (error) {
      console.error('Failed to fetch age group stats:', error)
    }
  }

  const setAgeGroup = async (ageGroup: string) => {
    try {
      await fetch(`${API_BASE_URL}/auto-dialer/my/age-group`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('token')}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ age_group: ageGroup })
      })
      setSelectedAgeGroup(ageGroup)
    } catch (error) {
      console.error('Failed to set age group:', error)
    }
  }

  const submitLeadDecision = async (decision: 'claim' | 'keep_in_dialer') => {
    if (!pendingDecisionLead) return
    try {
      await fetch(`${API_BASE_URL}/auto-dialer/my/lead-decision`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('token')}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ lead_id: pendingDecisionLead.id, decision })
      })
      setShowDecisionModal(false)
      setPendingDecisionLead(null)
    } catch (error) {
      console.error('Failed to submit decision:', error)
    }
  }

  // =========================================================================
  // Admin Dashboard Functions (rep_admin only)
  // =========================================================================

  // Fetch current user info to check if they're a rep_admin
  const fetchCurrentUser = async () => {
    try {
      const res = await fetch(`${API_BASE_URL}/auth/me`, {
        headers: getAuthHeaders()
      })
      if (res.ok) {
        const user = await res.json()
        setCurrentUserRole(user.role)
      }
    } catch (err) {
      console.error('Error fetching current user:', err)
    }
  }

  // Fetch admin dashboard data
  const fetchAdminDashboard = async () => {
    setAdminLoading(true)
    try {
      const [statusRes, unassignedRes] = await Promise.all([
        fetch(`${API_BASE_URL}/auto-dialer/admin/reps/status`, {
          headers: getAuthHeaders()
        }),
        fetch(`${API_BASE_URL}/auto-dialer/admin/leads/unassigned`, {
          headers: getAuthHeaders()
        })
      ])

      if (statusRes.ok) {
        const data = await statusRes.json()
        setAdminData(data)
      }
      if (unassignedRes.ok) {
        const data = await unassignedRes.json()
        setUnassignedLeads(data)
      }
    } catch (err) {
      console.error('Error fetching admin dashboard:', err)
      toast.error('Failed to load admin dashboard')
    } finally {
      setAdminLoading(false)
    }
  }

  // Assign leads to a rep
  const handleAssignLeads = async () => {
    if (!selectedFacilityForAssign || !selectedRepForAssign) {
      toast.warning('Please select a facility and rep')
      return
    }

    setAssignLoading(true)
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/admin/leads/assign`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          facility_name: selectedFacilityForAssign,
          rep_id: selectedRepForAssign,
          overwrite_existing: assignOverwrite
        })
      })

      if (res.ok) {
        const result = await res.json()
        toast.success(`Assigned ${result.assigned_count} leads${result.skipped_count > 0 ? ` (${result.skipped_count} skipped)` : ''}`)
        setSelectedFacilityForAssign(null)
        setSelectedRepForAssign(null)
        setAssignOverwrite(false)
        fetchAdminDashboard() // Refresh
      } else {
        const err = await res.json()
        toast.error(err.detail || 'Failed to assign leads')
      }
    } catch (err) {
      console.error('Error assigning leads:', err)
      toast.error('Failed to assign leads')
    } finally {
      setAssignLoading(false)
    }
  }

  // Connect to admin WebSocket for real-time updates
  const connectAdminWebSocket = () => {
    const token = authApi.getToken()
    if (!token) return

    const wsUrl = `${API_BASE_URL.replace('http', 'ws')}/admin/ws/dashboard?token=${token}`

    try {
      const ws = new WebSocket(wsUrl)

      ws.onopen = () => {
        console.log('Admin WebSocket connected')
      }

      ws.onmessage = (event) => {
        const data = JSON.parse(event.data)

        if (data.type === 'initial_state' || data.type === 'rep_status_update') {
          // Update admin data
          if (data.reps) {
            setAdminData({
              reps: data.reps,
              total_active_calls: data.reps.reduce((sum: number, r: RepSessionStatus) => sum + r.active_calls, 0)
            })
          }
        }

        if (data.type === 'heartbeat') {
          // Send pong
          ws.send(JSON.stringify({ type: 'ping' }))
        }
      }

      ws.onclose = () => {
        console.log('Admin WebSocket disconnected')
        adminWsRef.current = null
      }

      ws.onerror = (err) => {
        console.error('Admin WebSocket error:', err)
      }

      adminWsRef.current = ws
    } catch (err) {
      console.error('Failed to connect admin WebSocket:', err)
    }
  }

  // Open admin dashboard
  const openAdminDashboard = async () => {
    await fetchReps()
    await fetchAdminDashboard()
    connectAdminWebSocket()
    setShowAdminDashboard(true)
  }

  // Close admin dashboard
  const closeAdminDashboard = () => {
    if (adminWsRef.current) {
      adminWsRef.current.close()
      adminWsRef.current = null
    }
    setShowAdminDashboard(false)
  }

  // Connect to rep WebSocket for real-time call notifications
  const connectRepWebSocket = () => {
    // Don't reconnect if already connected
    if (repWsRef.current && repWsRef.current.readyState === WebSocket.OPEN) {
      return
    }

    const token = authApi.getToken()
    if (!token) return

    const wsUrl = `${API_BASE_URL.replace('http', 'ws')}/rep/ws/calls?token=${token}`

    try {
      const ws = new WebSocket(wsUrl)

      ws.onopen = () => {
        console.log('Rep WebSocket connected for call notifications')
      }

      ws.onmessage = (event) => {
        const data = JSON.parse(event.data)

        if (data.type === 'call_transferred') {
          console.log('Call transferred notification:', data)
          // Show notification with lead info
          setTransferredCallNotification({
            lead_name: data.lead_name,
            lead_phone: data.lead_phone,
            facility_name: data.facility_name,
            lead_state: data.lead_state,
            form_responses: data.form_responses,
            call_sid: data.call_sid,
            timestamp: data.timestamp,
          })
          // Play sound for connected call
          playSound('connect')
          // Add to activity feed
          addActivity(
            `INCOMING: ${data.lead_name || 'Unknown'} from ${data.facility_name || 'Unknown Facility'}`,
            'connected',
            data.lead_phone
          )
          // Auto-clear notification after 30 seconds (call should be visible in active calls by then)
          setTimeout(() => {
            setTransferredCallNotification(null)
          }, 30000)
        }

        if (data.type === 'heartbeat') {
          // Send pong
          ws.send(JSON.stringify({ type: 'ping' }))
        }

        // Handle call connected decision required (Phase 5)
        if (data.event === 'call_connected_decision_required') {
          setPendingDecisionLead(data.lead)
          setShowDecisionModal(true)
        }
      }

      ws.onclose = () => {
        console.log('Rep WebSocket disconnected')
        repWsRef.current = null
        // Reconnect after 3 seconds if dialer is still running
        if (dialerState?.status === 'running') {
          setTimeout(connectRepWebSocket, 3000)
        }
      }

      ws.onerror = (err) => {
        console.error('Rep WebSocket error:', err)
      }

      repWsRef.current = ws
    } catch (err) {
      console.error('Failed to connect rep WebSocket:', err)
    }
  }

  // Disconnect rep WebSocket
  const disconnectRepWebSocket = () => {
    if (repWsRef.current) {
      repWsRef.current.close()
      repWsRef.current = null
    }
  }

  // Connect/disconnect rep WebSocket based on dialer status
  useEffect(() => {
    if (dialerState?.status === 'running') {
      connectRepWebSocket()
    } else {
      disconnectRepWebSocket()
    }

    // Cleanup on unmount
    return () => {
      disconnectRepWebSocket()
    }
  }, [dialerState?.status])

  // Fetch current user on mount to determine role
  useEffect(() => {
    fetchCurrentUser()
  }, [])

  // Fetch age group stats on mount and periodically (Phase 5)
  useEffect(() => {
    fetchAgeGroupStats()
    const interval = setInterval(fetchAgeGroupStats, 30000) // Refresh every 30 seconds
    return () => clearInterval(interval)
  }, [])

  // Assign a rep to a facility
  const handleAssignRepToFacility = async (facilityName: string, repId: number) => {
    const rep = reps.find(r => r.id === repId)
    if (!rep) return

    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/facilities/assign-rep`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          facility_name: facilityName,
          rep_id: repId,
          rep_name: rep.full_name || rep.email
        }),
      })
      if (res.ok) {
        toast.success(`Assigned ${rep.full_name || rep.email} to ${facilityName}`)
        fetchFacilities()
      }
    } catch (err) {
      console.error('Error assigning rep to facility:', err)
      toast.error('Failed to assign rep')
    }
  }

  // Remove a rep from a facility
  const handleRemoveRepFromFacility = async (facilityName: string, repId: number) => {
    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/facilities/remove-rep`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          facility_name: facilityName,
          rep_id: repId
        }),
      })
      if (res.ok) {
        toast.success('Rep removed from facility')
        fetchFacilities()
      }
    } catch (err) {
      console.error('Error removing rep from facility:', err)
      toast.error('Failed to remove rep')
    }
  }

  // Load facilities on mount
  useEffect(() => {
    fetchFacilities()
  }, [])

  // =========================================================================
  // Settings
  // =========================================================================

  const handleSaveSettings = async () => {
    try {
      const formattedPhone = settingsForm.rep_phone_number.startsWith('+1')
        ? settingsForm.rep_phone_number
        : `+1${settingsForm.rep_phone_number.replace(/\D/g, '')}`

      // Format HIPAA number if provided
      const formattedHipaaNumber = settingsForm.hipaa_compliant_number
        ? (settingsForm.hipaa_compliant_number.startsWith('+1')
          ? settingsForm.hipaa_compliant_number
          : `+1${settingsForm.hipaa_compliant_number.replace(/\D/g, '')}`)
        : ''

      await fetch(`${API_BASE_URL}/auto-dialer/my/config`, {
        method: 'PUT',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          ...settingsForm,
          rep_phone_number: formattedPhone,
          hipaa_compliant_number: formattedHipaaNumber,
        }),
      })
      setShowSettingsModal(false)
      fetchStatus()
    } catch (err) {
      console.error('Error saving settings:', err)
    }
  }

  // =========================================================================
  // Test Call
  // =========================================================================

  const handleTestCall = async () => {
    if (!testPhone) return
    setTestLoading(true)

    try {
      const res = await fetch(`${API_BASE_URL}/auto-dialer/my/test-call`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          to_phone: testPhone.startsWith('+1') ? testPhone : `+1${testPhone.replace(/\D/g, '')}`,
        }),
      })
      if (res.ok) {
        setShowTestModal(false)
        setTestPhone('')
        fetchStatus()
        toast.success('Test call initiated')
      } else {
        const err = await res.json()
        toast.error(`Failed: ${err.detail || 'Unknown error'}`)
      }
    } catch (err) {
      console.error('Error making test call:', err)
      toast.error('Failed to make test call')
    } finally {
      setTestLoading(false)
    }
  }

  // =========================================================================
  // Block / Unblock Lead Handlers
  // =========================================================================

  const handleBlockLead = async (leadId: string, reason: 'manual' | 'opt-out') => {
    try {
      const response = await fetch(`${API_BASE_URL}/auto-dialer/my/block`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ lead_id: leadId, reason })
      })

      if (response.ok) {
        toast.success(`Lead blocked (${reason === 'manual' ? 'Do Not Contact' : 'Opt-Out'})`)
        fetchStatus() // Refresh to update queue
      } else {
        toast.error('Failed to block lead')
      }
    } catch (error) {
      console.error('Error blocking lead:', error)
      toast.error('Error blocking lead')
    }
  }

  const handleUnblockLead = async (phoneNumber: string) => {
    try {
      const response = await fetch(`${API_BASE_URL}/auto-dialer/my/block/${encodeURIComponent(phoneNumber)}`, {
        method: 'DELETE',
        headers: getAuthHeaders()
      })

      if (response.ok) {
        toast.success('Lead unblocked - can be added back to queue')
        fetchStatus() // Refresh to update queue
      } else {
        toast.error('Failed to unblock lead')
      }
    } catch (error) {
      console.error('Error unblocking lead:', error)
      toast.error('Error unblocking lead')
    }
  }

  // =========================================================================
  // Helpers
  // =========================================================================

  const formatTime = (seconds: number) => {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}:${secs.toString().padStart(2, '0')}`
  }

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

  const getCallStatusIcon = (status: string) => {
    switch (status) {
      case 'transferred':
      case 'completed':
        return <CheckCircle className="w-4 h-4 text-green-400" />
      case 'voicemail':
        return <Voicemail className="w-4 h-4 text-yellow-400" />
      case 'no_answer':
      case 'no-answer':
        return <PhoneMissed className="w-4 h-4 text-orange-400" />
      case 'busy':
        return <PhoneOff className="w-4 h-4 text-orange-400" />
      case 'failed':
        return <XCircle className="w-4 h-4 text-red-400" />
      case 'dialing':
        return <Phone className="w-4 h-4 text-cyan-400 animate-pulse" />
      case 'answered':
      case 'in-progress':
        return <PhoneCall className="w-4 h-4 text-green-400 animate-pulse" />
      default:
        return <Phone className="w-4 h-4 text-gray-400" />
    }
  }

  const getStatusBadge = (status: string) => {
    const colors: Record<string, string> = {
      running: 'bg-green-500/20 text-green-400 border-green-500/30',
      paused: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30',
      stopped: 'bg-gray-500/20 text-gray-400 border-gray-500/30',
    }
    return colors[status] || colors.stopped
  }

  const getLeadAge = (lead: DialerLead): { hours: number; display: string } => {
    if (!lead.created_time) return { hours: 0, display: '—' }

    const createdDate = new Date(lead.created_time)
    const now = new Date()
    const ageMs = now.getTime() - createdDate.getTime()
    const ageHours = ageMs / (1000 * 60 * 60)

    if (ageHours < 1) {
      const mins = Math.floor((ageMs / (1000 * 60)))
      return { hours: ageHours, display: `${mins}m` }
    } else if (ageHours < 24) {
      return { hours: ageHours, display: `${Math.floor(ageHours)}h` }
    } else {
      const days = Math.floor(ageHours / 24)
      return { hours: ageHours, display: `${days}d` }
    }
  }

  const getAgentIdForLead = (lead: DialerLead): number => {
    const age = getLeadAge(lead).hours

    // Match agent_cadences.py logic
    if (age < 24) return 1        // Day 1 (0-24h)
    if (age < 48) return 2        // Day 2 (24-48h)
    if (age < 72) return 3        // Day 3 (48-72h)
    if (age < 96) return 4        // Day 4 (72-96h)
    if (age < 120) return 5       // Day 5 (96-120h)
    if (age < 144) return 6       // Day 6 (120-144h)
    if (age < 168) return 7       // Day 7 (144-168h)
    return 8                      // Stale (168+h)
  }

  const getAgentBadge = (agentId: number) => {
    const colors: Record<number, string> = {
      1: 'bg-red-500/20 text-red-400 border-red-500/50',      // Day 1 - Hot
      2: 'bg-orange-500/20 text-orange-400 border-orange-500/50', // Day 2
      3: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/50', // Day 3
      4: 'bg-lime-500/20 text-lime-400 border-lime-500/50',   // Day 4
      5: 'bg-green-500/20 text-green-400 border-green-500/50', // Day 5
      6: 'bg-cyan-500/20 text-cyan-400 border-cyan-500/50',   // Day 6
      7: 'bg-blue-500/20 text-blue-400 border-blue-500/50',   // Day 7
      8: 'bg-gray-500/20 text-gray-400 border-gray-500/50',   // Stale
    }

    return (
      <span className={`px-2 py-0.5 text-xs font-bold rounded border ${colors[agentId] || colors[8]}`}>
        A{agentId}
      </span>
    )
  }

  const getLeadStatusBadge = (lead: DialerLead) => {
    // Priority: Check if blocked first
    if (lead.status === 'blocked' || lead.status === 'contacted') {
      const isContacted = lead.status === 'contacted' || lead.blocked_reason === 'contacted'
      return (
        <span className={`px-2 py-1 text-xs font-medium rounded flex items-center gap-1 ${
          isContacted
            ? 'bg-green-500/20 text-green-400'
            : 'bg-red-500/20 text-red-400'
        }`}>
          {isContacted ? (
            <>
              <CheckCircle className="w-3 h-3" />
              Contacted
            </>
          ) : (
            <>
              <Ban className="w-3 h-3" />
              {lead.blocked_reason === 'opt-out' ? 'Opt-Out' : 'Blocked'}
            </>
          )}
        </span>
      )
    }

    // Show last outcome if available
    if (lead.last_outcome) {
      switch (lead.last_outcome) {
        case 'voicemail':
          return (
            <span className="px-2 py-1 text-xs font-medium rounded bg-gray-500/20 text-gray-400 flex items-center gap-1">
              <Voicemail className="w-3 h-3" />
              Voicemail
            </span>
          )
        case 'no_answer':
        case 'no-answer':
          return (
            <span className="px-2 py-1 text-xs font-medium rounded bg-orange-500/20 text-orange-400 flex items-center gap-1">
              <PhoneMissed className="w-3 h-3" />
              No Answer
            </span>
          )
        case 'answered':
          return (
            <span className="px-2 py-1 text-xs font-medium rounded bg-green-500/20 text-green-400 flex items-center gap-1">
              <PhoneCall className="w-3 h-3" />
              Answered
            </span>
          )
        case 'busy':
          return (
            <span className="px-2 py-1 text-xs font-medium rounded bg-yellow-500/20 text-yellow-400 flex items-center gap-1">
              <PhoneOff className="w-3 h-3" />
              Busy
            </span>
          )
      }
    }

    // Status-based badges
    switch (lead.status) {
      case 'in_progress':
        return (
          <span className="px-2 py-1 text-xs font-medium rounded bg-cyan-500/20 text-cyan-400 flex items-center gap-1">
            <Loader2 className="w-3 h-3 animate-spin" />
            Calling
          </span>
        )
      case 'scheduled':
        return (
          <span className="px-2 py-1 text-xs font-medium rounded bg-orange-500/20 text-orange-400 flex items-center gap-1">
            <Clock className="w-3 h-3" />
            Scheduled
          </span>
        )
      case 'failed':
        return (
          <span className="px-2 py-1 text-xs font-medium rounded bg-red-500/20 text-red-400 flex items-center gap-1">
            <XCircle className="w-3 h-3" />
            Failed
          </span>
        )
      case 'completed':
        return (
          <span className="px-2 py-1 text-xs font-medium rounded bg-gray-500/20 text-gray-400 flex items-center gap-1">
            <CheckCheck className="w-3 h-3" />
            Complete
          </span>
        )
      default:
        return (
          <span className="px-2 py-1 text-xs font-medium rounded bg-yellow-500/20 text-yellow-400 flex items-center gap-1">
            <Clock className="w-3 h-3" />
            Pending
          </span>
        )
    }
  }

  // =========================================================================
  // Filter Leads
  // =========================================================================

  const filteredLeads = queue.filter(lead => {
    // Search filter (using debounced value for performance)
    const matchesSearch = debouncedSearchTerm === '' ||
      lead.name?.toLowerCase().includes(debouncedSearchTerm.toLowerCase()) ||
      lead.phone_number.includes(debouncedSearchTerm) ||
      lead.account_name?.toLowerCase().includes(debouncedSearchTerm.toLowerCase()) ||
      lead.custom_data?.campaign?.toLowerCase().includes(debouncedSearchTerm.toLowerCase()) ||
      lead.custom_data?.ad_name?.toLowerCase().includes(debouncedSearchTerm.toLowerCase())

    // Status filter
    const matchesStatus = statusFilter === 'all' || lead.status === statusFilter

    return matchesSearch && matchesStatus
  })

  // =========================================================================
  // Render
  // =========================================================================

  if (loading) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900 flex items-center justify-center">
        <div className="text-center">
          <div className="animate-spin w-12 h-12 border-3 border-cyan-500 border-t-transparent rounded-full mx-auto mb-4" />
          <p className="text-gray-400">Loading Power Dialer...</p>
        </div>
      </div>
    )
  }

  // Compute selected call and lead for detail view
  const detailCall = selectedCallId ? activeCalls.find(c => c.id === selectedCallId) : null
  const detailLead = detailCall ? queue.find(l => l.id === detailCall.lead_id) : null

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-navy-900/80 border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-40 backdrop-blur-xl">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            {/* Logo - links to home/command center */}
            <button
              onClick={() => navigate('/home')}
              className="flex items-center gap-3 p-2 -ml-2 hover:bg-navy-700/50 rounded-xl transition-colors group"
              title="Back to Command Center"
            >
              <div className="relative">
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-20 group-hover:opacity-40 blur transition duration-300" />
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-9 w-9 object-contain" />
              </div>
              <ArrowLeft className="w-4 h-4 text-gray-400 group-hover:text-cyan-400 transition-colors" />
            </button>
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-orange-500 to-red-600 flex items-center justify-center">
                <Zap className="w-5 h-5 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-white">Power Dialer</h1>
                <p className="text-xs text-gray-400">Continuous Auto-Dial System</p>
              </div>
            </div>
            <span className={`ml-4 px-3 py-1 text-xs font-medium rounded-full border ${getStatusBadge(dialerState?.status || 'stopped')}`}>
              {dialerState?.status?.toUpperCase() || 'STOPPED'}
            </span>
          </div>

          <div className="flex items-center gap-2">
            {/* Admin Dashboard Button - Only visible to rep_admin */}
            {currentUserRole === 'rep_admin' && (
              <button
                onClick={openAdminDashboard}
                className="flex items-center gap-2 px-3 py-2 bg-gradient-to-r from-amber-500/20 to-orange-500/20 hover:from-amber-500/30 hover:to-orange-500/30 text-amber-400 rounded-lg transition-colors border border-amber-500/30"
                title="Admin Dashboard - View all reps"
              >
                <Users className="w-4 h-4" />
                <span className="text-sm font-medium">Admin</span>
              </button>
            )}
            <button
              onClick={() => {
                fetchFacilities()
                fetchReps()  // Load reps from database
                setShowFacilitiesModal(true)
              }}
              className="flex items-center gap-2 px-3 py-2 bg-purple-500/20 hover:bg-purple-500/30 text-purple-400 rounded-lg transition-colors"
              title="Manage Facilities"
            >
              <Building2 className="w-4 h-4" />
              <span className="text-sm font-medium">Facilities</span>
              {facilities.length > 0 && (
                <span className="px-1.5 py-0.5 text-xs bg-purple-500/30 rounded-full">
                  {facilities.length}
                </span>
              )}
            </button>
            <button
              onClick={() => setShowTestModal(true)}
              className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              title="Test Call"
            >
              <PhoneCall className="w-5 h-5 text-gray-400" />
            </button>
            <button
              onClick={() => setShowSettingsModal(true)}
              className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              title="Settings"
            >
              <Settings className="w-5 h-5 text-gray-400" />
            </button>
            <button
              onClick={fetchStatus}
              className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              title="Refresh"
            >
              <RefreshCw className="w-5 h-5 text-gray-400" />
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-6">
        {/* Real-time Call Transfer Notification - Shows instantly via WebSocket */}
        {transferredCallNotification && (
          <div className="mb-6 animate-pulse">
            <div className="p-6 rounded-2xl bg-gradient-to-r from-green-600/50 via-emerald-500/50 to-teal-500/50 border-4 border-green-400 shadow-2xl shadow-green-500/50 relative overflow-hidden">
              {/* Animated background */}
              <div className="absolute inset-0 bg-gradient-to-r from-green-500/30 via-emerald-500/30 to-green-500/30 animate-pulse" />

              {/* Content */}
              <div className="relative z-10">
                {/* Header */}
                <div className="flex items-center justify-between mb-4">
                  <div className="flex items-center gap-3">
                    <div className="w-16 h-16 rounded-full bg-green-500/50 flex items-center justify-center animate-bounce">
                      <PhoneIncoming className="w-8 h-8 text-white" />
                    </div>
                    <div>
                      <div className="text-green-200 text-sm font-bold uppercase tracking-widest flex items-center gap-2">
                        <span className="inline-block w-3 h-3 bg-green-400 rounded-full animate-ping" />
                        INCOMING CALL - LEAD ANSWERED!
                      </div>
                      <div className="text-white text-xs mt-1">
                        Transferring to you now...
                      </div>
                    </div>
                  </div>
                  <button
                    onClick={() => setTransferredCallNotification(null)}
                    className="p-2 rounded-lg bg-white/10 hover:bg-white/20 transition-colors"
                  >
                    <X className="w-5 h-5 text-white" />
                  </button>
                </div>

                {/* Lead Info */}
                <div className="bg-navy-900/60 rounded-xl p-5 border border-green-400/30">
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                    {/* Lead Name */}
                    <div className="md:col-span-2">
                      <div className="text-green-300 text-xs font-medium uppercase tracking-wide mb-1">Caller</div>
                      <div className="text-4xl font-bold text-white">
                        {transferredCallNotification.lead_name || 'Unknown Caller'}
                      </div>
                      <div className="flex items-center gap-4 mt-2">
                        <CopyablePhone phone={transferredCallNotification.lead_phone} className="text-xl text-cyan-300 font-mono" />
                        {transferredCallNotification.lead_state && (
                          <span className="px-3 py-1 bg-blue-500/30 text-blue-300 rounded-lg text-sm font-medium">
                            {transferredCallNotification.lead_state}
                          </span>
                        )}
                      </div>
                    </div>

                    {/* Facility */}
                    <div className="space-y-2">
                      {transferredCallNotification.facility_name && (
                        <div>
                          <div className="text-green-300 text-xs uppercase">Facility</div>
                          <div className="text-white font-medium text-lg">{transferredCallNotification.facility_name}</div>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Form Responses Preview */}
                  {transferredCallNotification.form_responses && Object.keys(transferredCallNotification.form_responses).length > 0 && (
                    <div className="mt-4 pt-4 border-t border-green-400/20">
                      <div className="text-green-300 text-xs font-medium uppercase tracking-wide mb-2">Lead Details:</div>
                      <div className="flex flex-wrap gap-2">
                        {Object.entries(transferredCallNotification.form_responses).slice(0, 4).map(([key, value]) => (
                          <span key={key} className="px-3 py-1.5 bg-cyan-500/20 text-cyan-200 rounded-lg text-sm">
                            <span className="text-cyan-400">{key}:</span> {String(value)}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}

        {error && (
          <div className="mb-6 p-4 bg-red-500/10 border border-red-500/30 rounded-xl flex items-center gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
            <span className="text-red-400">{error}</span>
          </div>
        )}

        {/* Multi-Call View - Show ALL active calls */}
        {activeCalls.length > 0 && (
          <div className="mb-6">
            {/* YOUR ACTIVE CALL - Prominent banner for the transferred/connected call */}
            {(() => {
              // Find the call that's been transferred to the rep (answered/in-progress with transfer info)
              const repActiveCall = activeCalls.find(c =>
                (c.status === 'answered' || c.status === 'in-progress') &&
                (c.transfer_to_name || c.transfer_to_number)
              )
              const repActiveLead = repActiveCall ? queue.find(l => l.id === repActiveCall.lead_id) : null

              if (!repActiveCall) return null

              return (
                <div className="mb-6 animate-pulse-slow">
                  <div className="p-6 rounded-2xl bg-gradient-to-r from-purple-600/40 via-pink-500/40 to-red-500/40 border-4 border-purple-400 shadow-2xl shadow-purple-500/50 relative overflow-hidden">
                    {/* Animated background glow */}
                    <div className="absolute inset-0 bg-gradient-to-r from-purple-500/20 via-pink-500/20 to-purple-500/20 animate-pulse" />

                    {/* Content */}
                    <div className="relative z-10">
                      {/* Header */}
                      <div className="flex items-center justify-between mb-4">
                        <div className="flex items-center gap-3">
                          <div className="w-16 h-16 rounded-full bg-purple-500/50 flex items-center justify-center animate-bounce">
                            <PhoneCall className="w-8 h-8 text-white" />
                          </div>
                          <div>
                            <div className="text-purple-200 text-sm font-bold uppercase tracking-widest flex items-center gap-2">
                              <span className="inline-block w-3 h-3 bg-green-400 rounded-full animate-ping" />
                              YOUR ACTIVE CALL
                            </div>
                            <div className="text-white text-xs mt-1">
                              Connected to {repActiveCall.transfer_to_name || 'Rep'}
                            </div>
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="text-4xl font-mono font-bold text-white">
                            <CallTimer startTime={repActiveCall.created_at} />
                          </div>
                          <div className="text-purple-200 text-xs uppercase tracking-wide">Duration</div>
                        </div>
                      </div>

                      {/* Lead Info - Large and Prominent */}
                      <div className="bg-navy-900/60 rounded-xl p-5 border border-purple-400/30">
                        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                          {/* Lead Name - Most Important */}
                          <div className="md:col-span-2">
                            <div className="text-purple-300 text-xs font-medium uppercase tracking-wide mb-1">Speaking With</div>
                            <div className="text-4xl font-bold text-white">
                              {repActiveLead?.full_name || repActiveLead?.name || repActiveCall.lead_name || 'Unknown Caller'}
                            </div>
                            <div className="flex items-center gap-4 mt-2">
                              <CopyablePhone phone={repActiveCall.to_number} className="text-xl text-cyan-300 font-mono" />
                              {repActiveLead?.state && (
                                <span className="px-3 py-1 bg-blue-500/30 text-blue-300 rounded-lg text-sm font-medium">
                                  {repActiveLead.state}
                                </span>
                              )}
                            </div>
                          </div>

                          {/* Quick Info */}
                          <div className="space-y-2">
                            {repActiveLead?.facility_name && (
                              <div>
                                <div className="text-purple-300 text-xs uppercase">Facility</div>
                                <div className="text-white font-medium">{repActiveLead.facility_name}</div>
                              </div>
                            )}
                            {repActiveCall.account_name && (
                              <div>
                                <div className="text-purple-300 text-xs uppercase">Account</div>
                                <div className="text-cyan-300 font-medium">{repActiveCall.account_name}</div>
                              </div>
                            )}
                            {repActiveLead?.attempts !== undefined && (
                              <div>
                                <div className="text-purple-300 text-xs uppercase">Call Attempt</div>
                                <div className="text-white font-medium">#{(repActiveLead.attempts || 0) + 1}</div>
                              </div>
                            )}
                          </div>
                        </div>

                        {/* Key Form Response Preview - What they want */}
                        {repActiveLead?.form_responses && Object.keys(repActiveLead.form_responses).length > 0 && (
                          <div className="mt-4 pt-4 border-t border-purple-400/20">
                            <div className="text-purple-300 text-xs font-medium uppercase tracking-wide mb-2">What They're Looking For:</div>
                            <div className="flex flex-wrap gap-2">
                              {Object.entries(repActiveLead.form_responses).slice(0, 3).map(([key, value]) => (
                                <span key={key} className="px-3 py-1.5 bg-cyan-500/20 text-cyan-200 rounded-lg text-sm">
                                  <span className="font-medium">{key.replace(/_/g, ' ')}:</span> {String(value).substring(0, 50)}
                                </span>
                              ))}
                              {Object.keys(repActiveLead.form_responses).length > 3 && (
                                <button
                                  onClick={() => {
                                    setFormResponsesLead(repActiveLead)
                                    setShowFormResponsesModal(true)
                                  }}
                                  className="px-3 py-1.5 bg-purple-500/30 text-purple-200 rounded-lg text-sm hover:bg-purple-500/40 transition-colors"
                                >
                                  +{Object.keys(repActiveLead.form_responses).length - 3} more...
                                </button>
                              )}
                            </div>
                          </div>
                        )}
                      </div>

                      {/* Action hint */}
                      <div className="mt-4 text-center text-purple-200 text-sm">
                        Click any card below to see more details • Scroll down for full lead information
                      </div>
                    </div>
                  </div>
                </div>
              )
            })()}

            {/* Active Calls Grid */}
            <div className="mb-4">
              <h2 className="text-xl font-bold text-white mb-3 flex items-center gap-2">
                <PhoneIncoming className="w-6 h-6 text-green-400" />
                Active Calls ({activeCalls.length})
              </h2>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
                {activeCalls.map((call) => {
                  const lead = queue.find(l => l.id === call.lead_id)
                  const isSelected = selectedCallId === call.id
                  const isTransferred = call.status === 'answered' || call.status === 'in-progress'
                  const isRepActive = isTransferred && (call.transfer_to_name || call.transfer_to_number)

                  return (
                    <div
                      key={call.id}
                      onClick={() => setSelectedCallId(call.id)}
                      className={`
                        p-4 rounded-xl cursor-pointer transition-all relative
                        ${isRepActive
                          ? 'bg-gradient-to-br from-purple-500/40 via-pink-500/30 to-purple-600/40 border-2 border-purple-400 shadow-xl shadow-purple-500/40 ring-2 ring-purple-300/50'
                          : isSelected
                          ? 'bg-gradient-to-br from-green-500/30 via-emerald-500/30 to-cyan-500/30 border-2 border-green-400 shadow-lg shadow-green-500/30'
                          : 'bg-navy-800/50 border border-navy-600/50 hover:border-green-500/50'
                        }
                      `}
                    >
                      {/* REP ACTIVE Badge - Only for transferred calls */}
                      {isRepActive && (
                        <div className="absolute -top-2 -right-2 px-2 py-1 bg-purple-500 text-white text-xs font-bold rounded-lg shadow-lg animate-pulse flex items-center gap-1">
                          <span className="w-2 h-2 bg-green-400 rounded-full animate-ping" />
                          REP ACTIVE
                        </div>
                      )}

                      {/* Header: Agent Badge + Timer */}
                      <div className="flex items-center justify-between mb-2">
                        {/* Agent Badge */}
                        {call.agent_name ? (
                          <span className="text-xs px-2 py-0.5 bg-blue-500/30 border border-blue-500/50 rounded text-blue-300 font-bold">
                            {call.agent_name.split(' - ')[0]}
                          </span>
                        ) : (
                          <span className="text-xs px-2 py-0.5 bg-gray-500/30 border border-gray-500/50 rounded text-gray-400">
                            Agent
                          </span>
                        )}
                        {/* Live Timer */}
                        <div className={`flex items-center gap-1 ${isRepActive ? 'text-purple-300' : 'text-green-400'}`}>
                          <Clock className="w-3 h-3" />
                          <CallTimer startTime={call.created_at} />
                        </div>
                      </div>

                      {/* Call Status Badge */}
                      <div className="flex items-center justify-between mb-2">
                        <span className={`text-xs font-bold uppercase tracking-wider ${
                          call.status === 'dialing' ? 'text-yellow-400' : isRepActive ? 'text-purple-300' : 'text-green-400'
                        }`}>
                          {call.status === 'dialing' ? '📞 Dialing' : isRepActive ? '🎯 WITH REP' : '✅ Live'}
                        </span>
                        {isRepActive && call.transfer_to_name && (
                          <span className="text-xs px-2 py-0.5 bg-purple-500/50 border border-purple-400 rounded text-white font-bold">
                            → {call.transfer_to_name}
                          </span>
                        )}
                      </div>

                      {/* Lead Name */}
                      <div className="text-lg font-bold text-white truncate">
                        {lead?.full_name || lead?.name || call.lead_name || 'Unknown'}
                      </div>

                      {/* Phone Number */}
                      <div className="text-sm text-gray-300 mb-2">
                        <CopyablePhone phone={call.to_number} className="text-gray-300" />
                      </div>

                      {/* Account/Facility */}
                      {call.account_name && (
                        <div className="text-xs text-cyan-400 truncate">
                          {call.account_name}
                        </div>
                      )}

                      {/* Click to expand hint */}
                      {isSelected && (
                        <div className="text-xs text-green-400 mt-2 flex items-center gap-1">
                          <Eye className="w-3 h-3" />
                          Details below
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>

            {/* Expanded Detail View - Only show for ANSWERED/TRANSFERRED calls */}
            {detailCall && detailLead && (detailCall.status === 'answered' || detailCall.status === 'in-progress') && (
              <div className="p-8 rounded-2xl bg-gradient-to-br from-green-500/20 via-emerald-500/20 to-cyan-500/20 border-2 border-green-500/50 shadow-2xl shadow-green-500/20">
                  {/* Header: Call Status & Timer */}
                  <div className="flex items-center justify-between mb-6 pb-6 border-b border-green-500/30">
                    <div className="flex items-center gap-4">
                      <div className="w-20 h-20 rounded-full bg-green-500/30 flex items-center justify-center animate-pulse">
                        <PhoneIncoming className="w-10 h-10 text-green-400 animate-bounce" />
                      </div>
                      <div>
                        <div className="text-sm text-green-400 font-bold uppercase tracking-wider mb-1 flex items-center gap-2">
                          ✅ LIVE CALL
                          {detailCall.transfer_to_name && (
                            <span className="px-3 py-1 bg-purple-500/30 border border-purple-500/50 rounded-lg text-purple-300 text-xs font-bold">
                              → Transferring to {detailCall.transfer_to_name}
                            </span>
                          )}
                        </div>
                        <div className="text-4xl font-bold text-white">
                          {detailLead.full_name || detailLead.name || 'Unknown Caller'}
                        </div>
                        <div className="text-xl text-gray-300 mt-1"><CopyablePhone phone={detailCall.to_number} className="text-gray-300" /></div>
                        {detailCall.transfer_to_number && (
                          <div className="text-sm text-purple-300 mt-2 flex items-center gap-2">
                            <Phone className="w-4 h-4" />
                            <span className="flex items-center gap-1">Rep Phone: <CopyablePhone phone={detailCall.transfer_to_number} className="text-purple-300" /></span>
                          </div>
                        )}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="text-5xl font-mono font-bold text-white">
                        {formatTime(callTimer)}
                      </div>
                      <div className="text-sm text-gray-400 uppercase tracking-wide">Call Duration</div>
                      {detailCall.account_name && (
                        <div className="text-sm text-cyan-400 mt-2">
                          Account: {detailCall.account_name}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Lead Information Grid */}
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
                    {/* Basic Info */}
                    <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-600/50">
                      <div className="flex items-center gap-2 mb-3">
                        <Building2 className="w-5 h-5 text-cyan-400" />
                        <h3 className="text-sm font-bold text-cyan-400 uppercase tracking-wide">Facility Info</h3>
                      </div>
                      <div className="space-y-2">
                        <div>
                          <span className="text-xs text-gray-500">Facility Name</span>
                          <p className="text-lg font-semibold text-white">{detailLead.facility_name || detailLead.account_name || '—'}</p>
                        </div>
                        {detailLead.state && (
                          <div>
                            <span className="text-xs text-gray-500">State</span>
                            <p className="text-md text-white">{detailLead.state}</p>
                          </div>
                        )}
                        {detailLead.sheet_name && (
                          <div>
                            <span className="text-xs text-gray-500">Source Sheet</span>
                            <p className="text-md text-white">{detailLead.sheet_name}</p>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Campaign Info */}
                    {(detailLead.campaign_name || detailLead.ad_name || detailLead.form_name) && (
                      <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-600/50">
                        <div className="flex items-center gap-2 mb-3">
                          <Zap className="w-5 h-5 text-purple-400" />
                          <h3 className="text-sm font-bold text-purple-400 uppercase tracking-wide">Campaign Source</h3>
                        </div>
                        <div className="space-y-2">
                          {detailLead.campaign_name && (
                            <div>
                              <span className="text-xs text-gray-500">Campaign</span>
                              <p className="text-md text-white">{detailLead.campaign_name}</p>
                            </div>
                          )}
                          {detailLead.ad_name && (
                            <div>
                              <span className="text-xs text-gray-500">Ad</span>
                              <p className="text-md text-white">{detailLead.ad_name}</p>
                            </div>
                          )}
                          {detailLead.form_name && (
                            <div>
                              <span className="text-xs text-gray-500">Form</span>
                              <p className="text-md text-white">{detailLead.form_name}</p>
                            </div>
                          )}
                        </div>
                      </div>
                    )}

                    {/* Call History */}
                    <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-600/50">
                      <div className="flex items-center gap-2 mb-3">
                        <Clock className="w-5 h-5 text-yellow-400" />
                        <h3 className="text-sm font-bold text-yellow-400 uppercase tracking-wide">Call History</h3>
                      </div>
                      <div className="space-y-2">
                        <div>
                          <span className="text-xs text-gray-500">Previous Attempts</span>
                          <p className="text-lg font-semibold text-white">{detailLead.attempts || 0} / {detailLead.max_attempts || 7}</p>
                        </div>
                        {detailLead.last_outcome && (
                          <div>
                            <span className="text-xs text-gray-500">Last Outcome</span>
                            <p className="text-md text-white capitalize">{detailLead.last_outcome.replace(/-|_/g, ' ')}</p>
                          </div>
                        )}
                        {detailLead.created_time && (
                          <div>
                            <span className="text-xs text-gray-500">Lead Created</span>
                            <p className="text-md text-white">{new Date(detailLead.created_time).toLocaleString()}</p>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Form Responses - Key Questions */}
                  {detailLead.form_responses && Object.keys(detailLead.form_responses).length > 0 && (
                    <div className="mt-6 bg-cyan-500/10 rounded-xl p-5 border border-cyan-500/30">
                      <div className="flex items-center gap-2 mb-4">
                        <FileText className="w-6 h-6 text-cyan-400" />
                        <h3 className="text-lg font-bold text-cyan-400 uppercase tracking-wide">Form Responses - What They Want ({Object.keys(detailLead.form_responses).length} questions)</h3>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                        {Object.entries(detailLead.form_responses)
                          .slice(0, 6) // Show first 6 responses
                          .map(([key, value]) => {
                            // Convert key to readable question format
                            const question = key
                              .split('_')
                              .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                              .join(' ')

                            return (
                              <div key={key} className="bg-navy-800/50 rounded-lg p-3 border border-cyan-500/30">
                                <span className="text-xs font-medium text-cyan-400 uppercase tracking-wide">{question}?</span>
                                <p className="text-white font-semibold mt-2 break-words">
                                  {typeof value === 'object' ? JSON.stringify(value) : String(value || '—')}
                                </p>
                              </div>
                            )
                          })}
                      </div>
                      {Object.keys(detailLead.form_responses).length > 6 && (
                        <button
                          onClick={() => handleViewFormResponses(detailLead)}
                          className="mt-4 flex items-center gap-2 text-cyan-400 hover:text-cyan-300 transition-colors"
                        >
                          <Eye className="w-4 h-4" />
                          <span className="text-sm font-medium">View All {Object.keys(detailLead.form_responses).length} Responses</span>
                        </button>
                      )}
                    </div>
                  )}

                  {/* Quick Action Reminder */}
                  <div className="mt-6 p-4 bg-yellow-500/10 border border-yellow-500/30 rounded-lg flex items-start gap-3">
                    <AlertCircle className="w-5 h-5 text-yellow-400 flex-shrink-0 mt-0.5" />
                    <div>
                      <p className="text-yellow-400 font-semibold">Rep Talking Points:</p>
                      <ul className="text-yellow-300 text-sm mt-2 space-y-1 list-disc list-inside">
                        <li>Greet by name: "{detailLead.full_name || detailLead.name}"</li>
                        {detailLead.facility_name && <li>Reference facility: "{detailLead.facility_name}"</li>}
                        {detailLead.custom_data && Object.entries(detailLead.custom_data).slice(0, 2).map(([key, value]) => (
                          <li key={key}>Address their {key.replace(/_/g, ' ')}: "{String(value)}"</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              )}
          </div>
        )}

        {/* Main Control Panel */}
        <div className="mb-6">
          <div className={`p-6 rounded-2xl border-2 transition-all ${
            dialerState?.status === 'running' && !dialerState?.is_paused
              ? 'bg-green-500/10 border-green-500/50'
              : dialerState?.is_paused
              ? 'bg-yellow-500/10 border-yellow-500/50'
              : 'bg-navy-800/50 border-navy-600/50'
          }`}>
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="flex items-center gap-4">
                <div className={`w-4 h-4 rounded-full ${
                  dialerState?.status === 'running' && !dialerState?.is_paused
                    ? 'bg-green-500 animate-pulse'
                    : dialerState?.is_paused
                    ? 'bg-yellow-500'
                    : 'bg-gray-500'
                }`} />
                <div>
                  <h2 className="text-xl font-bold text-white">
                    {dialerState?.status === 'running' && !dialerState?.is_paused
                      ? 'Dialing in Progress'
                      : dialerState?.is_paused
                      ? 'Dialer Paused'
                      : 'Dialer Stopped'}
                  </h2>
                  <p className="text-sm text-gray-400">
                    {dialerState?.status === 'running' && !dialerState?.is_paused
                      ? `${queue.length} leads remaining • Calling at ${config?.calls_per_minute || 5}/min`
                      : dialerState?.is_paused
                      ? 'Click Resume to continue dialing'
                      : 'Add leads and click Start to begin'}
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-3">
                {dialerState?.status === 'stopped' ? (
                  <button
                    onClick={handleStart}
                    disabled={queue.length === 0}
                    className="flex items-center gap-2 px-8 py-4 bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-600 hover:to-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed text-white font-bold text-lg rounded-xl transition-all shadow-lg shadow-green-500/25"
                  >
                    <Play className="w-6 h-6" />
                    Start Dialer
                  </button>
                ) : (
                  <>
                    <button
                      onClick={handlePauseToggle}
                      className={`flex items-center gap-2 px-6 py-4 font-bold rounded-xl transition-all ${
                        dialerState?.is_paused
                          ? 'bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-600 hover:to-emerald-700 text-white'
                          : 'bg-gradient-to-r from-yellow-500 to-orange-500 hover:from-yellow-600 hover:to-orange-600 text-white'
                      }`}
                    >
                      {dialerState?.is_paused ? (
                        <>
                          <Play className="w-5 h-5" />
                          Resume
                        </>
                      ) : (
                        <>
                          <Pause className="w-5 h-5" />
                          Pause
                        </>
                      )}
                    </button>
                    <button
                      onClick={handleStop}
                      className="flex items-center gap-2 px-6 py-4 bg-gradient-to-r from-red-500 to-rose-600 hover:from-red-600 hover:to-rose-700 text-white font-bold rounded-xl transition-all"
                    >
                      <Square className="w-5 h-5" />
                      Stop
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Stats Dashboard */}
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-4 mb-6">
          <div className="bg-navy-800/50 rounded-xl border border-navy-600/50 p-4">
            <div className="flex items-center gap-2 text-gray-400 text-sm mb-1">
              <Users className="w-4 h-4" />
              Queue
            </div>
            <div className="text-3xl font-bold text-white">{totalInQueue}</div>
            <div className="text-xs text-gray-500">leads remaining</div>
          </div>

          <div className="bg-navy-800/50 rounded-xl border border-navy-600/50 p-4">
            <div className="flex items-center gap-2 text-gray-400 text-sm mb-1">
              <Phone className="w-4 h-4" />
              Dialed
            </div>
            <div className="text-3xl font-bold text-cyan-400">{totalCalls}</div>
            <div className="text-xs text-gray-500">calls today</div>
          </div>

          <div className="bg-navy-800/50 rounded-xl border border-navy-600/50 p-4">
            <div className="flex items-center gap-2 text-gray-400 text-sm mb-1">
              <CheckCircle className="w-4 h-4" />
              Connected
            </div>
            <div className="text-3xl font-bold text-green-400">{dialerState?.transferred_today || 0}</div>
            <div className="text-xs text-gray-500">transferred</div>
          </div>

          <div className="bg-navy-800/50 rounded-xl border border-navy-600/50 p-4">
            <div className="flex items-center gap-2 text-gray-400 text-sm mb-1">
              <TrendingUp className="w-4 h-4" />
              Connect Rate
            </div>
            <div className="text-3xl font-bold text-purple-400">{connectRate}%</div>
            <div className="text-xs text-gray-500">success rate</div>
          </div>

          <div className="bg-navy-800/50 rounded-xl border border-navy-600/50 p-4">
            <div className="flex items-center gap-2 text-gray-400 text-sm mb-1">
              <Voicemail className="w-4 h-4" />
              Voicemail
            </div>
            <div className="text-3xl font-bold text-yellow-400">{dialerState?.voicemails_today || 0}</div>
            <div className="text-xs text-gray-500">detected</div>
          </div>

          <div className="bg-navy-800/50 rounded-xl border border-navy-600/50 p-4">
            <div className="flex items-center gap-2 text-gray-400 text-sm mb-1">
              <PhoneMissed className="w-4 h-4" />
              No Answer
            </div>
            <div className="text-3xl font-bold text-orange-400">{dialerState?.no_answers_today || 0}</div>
            <div className="text-xs text-gray-500">missed</div>
          </div>
        </div>

        {/* Age Group Selector (Phase 5) */}
        <div className="mb-6 bg-navy-800/50 rounded-2xl border border-navy-600/50 p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-lg font-semibold text-white flex items-center gap-2">
              <Clock className="w-5 h-5 text-cyan-400" />
              Select Age Group
            </h2>
            <div className="flex items-center gap-4">
              <div className="text-xs text-gray-400">
                Active Calls: {dialerState?.active_calls || 0}
              </div>
              <button
                onClick={handleRepAvailabilityToggle}
                className={`px-3 py-1 rounded-lg font-semibold text-xs transition-all flex items-center gap-1.5 ${
                  dialerState?.rep_available
                    ? 'bg-green-500/20 text-green-400 hover:bg-green-500/30 border border-green-500/50'
                    : 'bg-red-500/20 text-red-400 hover:bg-red-500/30 border border-red-500/50'
                }`}
                title="Toggle rep availability (controls whether dialer makes calls)"
              >
                <Users className="w-3 h-3" />
                {dialerState?.rep_available ? 'Available' : 'Unavailable'}
              </button>
            </div>
          </div>

          <div className="flex gap-2 flex-wrap">
            {[
              { id: 'all', label: 'All', color: 'gray' },
              { id: 'new', label: 'New (0-24h)', color: 'green' },
              { id: 'recent', label: 'Recent (1-3d)', color: 'blue' },
              { id: 'older', label: 'Older (3-7d)', color: 'yellow' },
              { id: 'stale', label: 'Stale (7d+)', color: 'gray' }
            ].map(group => (
              <button
                key={group.id}
                onClick={() => setAgeGroup(group.id)}
                className={`px-4 py-2 rounded-lg font-medium transition-colors ${
                  selectedAgeGroup === group.id
                    ? 'bg-purple-600 text-white'
                    : 'bg-navy-700/50 hover:bg-navy-600/50 text-gray-300 border border-navy-600'
                }`}
              >
                {group.label}
                <span className={`ml-2 px-2 py-0.5 rounded text-sm ${
                  selectedAgeGroup === group.id
                    ? 'bg-white/20'
                    : 'bg-navy-600/50'
                }`}>
                  {ageGroupStats[group.id] || 0}
                </span>
              </button>
            ))}
          </div>

          {/* Queue Logic Info */}
          <div className="mt-4 p-3 bg-navy-700/50 rounded-lg border border-navy-600/50">
            <div className="text-xs text-gray-400 leading-relaxed">
              <span className="text-cyan-400 font-semibold">Age Group Filter:</span> Select an age group to focus on specific lead segments.
              Newer leads have higher priority and more aggressive callback schedules.
            </div>
          </div>
        </div>

        {/* Queue Progress Bar */}
        {totalInQueue > 0 && (
          <div className="mb-6 bg-navy-800/50 rounded-xl border border-navy-600/50 p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm text-gray-400">Queue Progress</span>
              <span className="text-sm text-white font-medium">
                {completedFromQueue} / {completedFromQueue + totalInQueue} leads
              </span>
            </div>
            <div className="h-3 bg-navy-700 rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-cyan-500 to-blue-500 transition-all duration-500"
                style={{
                  width: `${(completedFromQueue / (completedFromQueue + totalInQueue)) * 100}%`
                }}
              />
            </div>
          </div>
        )}

        {/* Live Activity Feed */}
        <div className="mb-6 bg-navy-800/50 rounded-2xl border border-navy-600/50 p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <Activity className="w-4 h-4 text-green-400" />
              Live Activity
            </h2>
            <button
              onClick={() => setSoundEnabled(!soundEnabled)}
              className={`p-1.5 rounded-lg transition-colors ${
                soundEnabled ? 'bg-green-500/20 text-green-400' : 'bg-gray-500/20 text-gray-400'
              }`}
              title={soundEnabled ? 'Sound On' : 'Sound Off'}
            >
              {soundEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
            </button>
          </div>
          <div className="flex gap-2 overflow-x-auto pb-2 scrollbar-thin">
            {activityFeed.length === 0 ? (
              <div className="text-gray-500 text-sm py-2">Waiting for activity...</div>
            ) : (
              activityFeed.slice(0, 10).map((item) => (
                <div
                  key={item.id}
                  className={`flex-shrink-0 px-3 py-2 rounded-lg text-xs font-medium whitespace-nowrap animate-fade-in ${
                    item.type === 'connected'
                      ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                      : item.type === 'dialing'
                      ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30'
                      : item.type === 'voicemail'
                      ? 'bg-yellow-500/20 text-yellow-400 border border-yellow-500/30'
                      : item.type === 'no_answer'
                      ? 'bg-orange-500/20 text-orange-400 border border-orange-500/30'
                      : item.type === 'failed'
                      ? 'bg-red-500/20 text-red-400 border border-red-500/30'
                      : 'bg-gray-500/20 text-gray-400 border border-gray-500/30'
                  }`}
                >
                  <span className="opacity-60 mr-2">
                    {item.time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                  </span>
                  {item.message}
                </div>
              ))
            )}
          </div>
        </div>

        {/* Main Content Grid */}
        <div className="grid grid-cols-1 gap-6">
          {/* Lead Queue - Full Width Table */}
          <div className="bg-navy-800/50 rounded-2xl border border-navy-600/50 p-6">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-3">
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <Users className="w-5 h-5 text-cyan-400" />
                  Lead Queue
                </h2>
                <span className="px-3 py-1 bg-cyan-500/20 text-cyan-400 rounded-lg text-sm font-semibold">
                  {filteredLeads.length} {filteredLeads.length !== queue.length && `/ ${queue.length}`} leads
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={fetchStatus}
                  className="p-2 bg-purple-500/20 hover:bg-purple-500/30 text-purple-400 rounded-lg transition-colors"
                  title="Refresh leads from database"
                >
                  <RefreshCw className="w-4 h-4" />
                </button>
                <span className="text-xs text-gray-400 flex items-center gap-1.5">
                  <Database className="w-3.5 h-3.5" />
                  Live sync (1s)
                </span>
              </div>
            </div>

            {/* Search and Filters */}
            <div className="flex items-center gap-3 mb-4">
              <div className="flex-1 relative">
                <Search className="absolute left-3 top-1/2 transform -translate-y-1/2 w-4 h-4 text-gray-500" />
                <input
                  type="text"
                  placeholder="Search by name, phone, campaign, ad..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  className="w-full pl-10 pr-4 py-2 bg-navy-700/50 border border-navy-600 rounded-lg text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500"
                />
              </div>
              <div className="flex items-center gap-2">
                <Filter className="w-4 h-4 text-gray-400" />
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="px-4 py-2 bg-navy-700/50 border border-navy-600 rounded-lg text-white focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500"
                >
                  <option value="all">All Status</option>
                  <option value="new">New</option>
                  <option value="queued">Queued</option>
                  <option value="calling">Calling</option>
                  <option value="contacted">Contacted</option>
                  <option value="blocked">Blocked</option>
                  <option value="qualified">Qualified</option>
                  <option value="not_interested">Not Interested</option>
                </select>
              </div>
            </div>

            {filteredLeads.length === 0 ? (
              <div className="text-center py-12">
                {queue.length === 0 ? (
                  <>
                    <Database className="w-16 h-16 mx-auto mb-4 text-gray-600" />
                    <p className="text-gray-500 mb-2">No leads in database</p>
                    <p className="text-xs text-gray-600">
                      Leads will appear here automatically when added to power_dialer_leads
                    </p>
                  </>
                ) : (
                  <>
                    <Search className="w-16 h-16 mx-auto mb-4 text-gray-600" />
                    <p className="text-gray-500 mb-2">No leads match your filters</p>
                    <button
                      onClick={() => {
                        setSearchTerm('')
                        setStatusFilter('all')
                      }}
                      className="px-4 py-2 bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-400 rounded-lg transition-colors text-sm"
                    >
                      Clear Filters
                    </button>
                  </>
                )}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-navy-700/80 backdrop-blur-sm">
                    <tr className="border-b border-navy-600">
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">#</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Name</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Phone</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">State</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Age</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Agent</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Status</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Attempts</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Campaign</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Ad</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Form</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Created</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Last Outcome</th>
                      <th className="text-right px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-700/50">
                    {filteredLeads.map((lead, idx) => (
                      <tr
                        key={lead.id}
                        className={`transition-colors ${
                          idx === 0 && dialerState?.status === 'running'
                            ? 'bg-cyan-500/10 hover:bg-cyan-500/20'
                            : 'hover:bg-navy-700/30'
                        }`}
                      >
                        <td className="px-3 py-3">
                          {idx === 0 && dialerState?.status === 'running' ? (
                            <div className="w-6 h-6 rounded-full bg-cyan-500/30 flex items-center justify-center">
                              <Phone className="w-3 h-3 text-cyan-400 animate-pulse" />
                            </div>
                          ) : (
                            <span className="text-gray-500 text-xs font-medium">{idx + 1}</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <div className="text-white font-medium">{lead.name || '—'}</div>
                          {lead.account_name && (
                            <div className="text-xs text-purple-400 mt-0.5">{lead.account_name}</div>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <CopyablePhone phone={lead.phone_number} className="text-cyan-400 font-mono text-xs" />
                        </td>
                        <td className="px-3 py-3">
                          {lead.state ? (
                            <span className="inline-flex items-center px-2 py-1 rounded-md bg-blue-500/20 text-blue-400 text-xs font-medium">
                              {lead.state}
                            </span>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <span className="text-white font-mono text-sm font-semibold">{getLeadAge(lead).display}</span>
                        </td>
                        <td className="px-3 py-3">
                          {getAgentBadge(getAgentIdForLead(lead))}
                        </td>
                        <td className="px-3 py-3">
                          {getLeadStatusBadge(lead)}
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center gap-1.5">
                            <div className="flex-1 bg-navy-700 rounded-full h-1.5 w-16">
                              <div
                                className={`h-full rounded-full transition-all ${
                                  (lead.attempts || 0) >= (lead.max_attempts || 6)
                                    ? 'bg-red-500'
                                    : (lead.attempts || 0) > (lead.max_attempts || 6) / 2
                                    ? 'bg-yellow-500'
                                    : 'bg-green-500'
                                }`}
                                style={{ width: `${((lead.attempts || 0) / (lead.max_attempts || 6)) * 100}%` }}
                              />
                            </div>
                            <span className="text-gray-400 text-xs font-mono whitespace-nowrap">
                              {lead.attempts || 0}/{lead.max_attempts || 6}
                            </span>
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          {lead.custom_data?.campaign ? (
                            <div className="text-green-400 text-xs truncate max-w-[150px]" title={lead.custom_data.campaign}>
                              {lead.custom_data.campaign}
                            </div>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          {lead.custom_data?.ad_name ? (
                            <div className="text-orange-400 text-xs truncate max-w-[120px]" title={lead.custom_data.ad_name}>
                              {lead.custom_data.ad_name}
                            </div>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          {lead.custom_data?.form_name ? (
                            <div className="text-pink-400 text-xs truncate max-w-[120px]" title={lead.custom_data.form_name}>
                              {lead.custom_data.form_name}
                            </div>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          {lead.custom_data?.created_at ? (
                            <div className="text-xs text-gray-400 whitespace-nowrap">
                              {new Date(lead.custom_data.created_at).toLocaleDateString()}
                              <div className="text-[10px] text-gray-600">
                                {new Date(lead.custom_data.created_at).toLocaleTimeString()}
                              </div>
                            </div>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          {lead.last_outcome ? (
                            <span className={`inline-flex items-center px-2 py-1 rounded-md text-xs font-medium ${
                              lead.last_outcome === 'answered' ? 'bg-green-500/20 text-green-400' :
                              lead.last_outcome === 'voicemail' ? 'bg-yellow-500/20 text-yellow-400' :
                              lead.last_outcome === 'no-answer' ? 'bg-orange-500/20 text-orange-400' :
                              'bg-gray-500/20 text-gray-400'
                            }`}>
                              {lead.last_outcome}
                            </span>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              onClick={() => handleViewFormResponses(lead)}
                              className="p-1.5 bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-400 rounded transition-colors"
                              title="View Form Responses"
                            >
                              <Eye className="w-3.5 h-3.5" />
                            </button>
                            {lead.status !== 'blocked' && lead.status !== 'contacted' ? (
                              <>
                                <button
                                  onClick={() => handleBlockLead(lead.id, 'manual')}
                                  className="p-1.5 bg-red-500/20 hover:bg-red-500/30 text-red-400 rounded transition-colors"
                                  title="Block / Do Not Contact"
                                >
                                  <Ban className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  onClick={() => handleBlockLead(lead.id, 'opt-out')}
                                  className="p-1.5 bg-orange-500/20 hover:bg-orange-500/30 text-orange-400 rounded transition-colors"
                                  title="Opt-Out Request"
                                >
                                  <ShieldOff className="w-3.5 h-3.5" />
                                </button>
                              </>
                            ) : (
                              <button
                                onClick={() => handleUnblockLead(lead.phone_number)}
                                className="p-1.5 bg-green-500/20 hover:bg-green-500/30 text-green-400 rounded transition-colors"
                                title="Unblock Lead"
                              >
                                <CheckCheck className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Recent Calls */}
          <div className="bg-navy-800/50 rounded-2xl border border-navy-600/50 p-6">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                <Clock className="w-5 h-5 text-cyan-400" />
                Recent Calls
              </h2>
              <span className="text-sm text-gray-400">{recentCalls.length} calls</span>
            </div>

            {recentCalls.length === 0 ? (
              <div className="text-center py-12">
                <Phone className="w-16 h-16 mx-auto mb-4 text-gray-600" />
                <p className="text-gray-500">No calls yet today</p>
              </div>
            ) : (
              <div className="space-y-2 max-h-[500px] overflow-y-auto pr-2">
                {recentCalls.map((call) => (
                  <div
                    key={call.id}
                    className="flex items-center justify-between p-4 bg-navy-700/30 hover:bg-navy-700/50 rounded-xl transition-colors"
                  >
                    <div className="flex items-center gap-4">
                      <div className="w-10 h-10 rounded-full bg-navy-600 flex items-center justify-center">
                        {getCallStatusIcon(call.status)}
                      </div>
                      <div>
                        <div className="text-white font-medium">
                          <CopyablePhone phone={call.to_number} />
                        </div>
                        <div className="text-xs text-gray-400">
                          {new Date(call.created_at).toLocaleTimeString()}
                          {call.amd_result && ` • AMD: ${call.amd_result}`}
                        </div>
                      </div>
                    </div>
                    <div className="text-right">
                      <div className={`text-sm font-medium capitalize ${
                        call.status === 'transferred' || call.status === 'completed'
                          ? 'text-green-400'
                          : call.status === 'voicemail'
                          ? 'text-yellow-400'
                          : call.status === 'no_answer' || call.status === 'no-answer'
                          ? 'text-orange-400'
                          : call.status === 'failed'
                          ? 'text-red-400'
                          : 'text-gray-400'
                      }`}>
                        {call.status.replace('_', ' ').replace('-', ' ')}
                      </div>
                      {call.duration_seconds !== undefined && call.duration_seconds > 0 && (
                        <div className="text-xs text-gray-500">
                          {formatTime(call.duration_seconds)}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </main>

      {/* Add Leads Modal */}
      {showAddLeadsModal && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="bg-navy-800 rounded-2xl border border-navy-600 w-full max-w-2xl max-h-[90vh] overflow-hidden">
            <div className="flex items-center justify-between p-6 border-b border-navy-600">
              <h3 className="text-xl font-bold text-white">Add Leads</h3>
              <button
                onClick={() => setShowAddLeadsModal(false)}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            {/* Source Tabs */}
            <div className="flex border-b border-navy-600">
              <button
                onClick={() => setLeadSourceTab('manual')}
                className={`flex-1 flex items-center justify-center gap-2 px-4 py-3 transition-colors ${
                  leadSourceTab === 'manual'
                    ? 'text-cyan-400 border-b-2 border-cyan-400 bg-cyan-500/10'
                    : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
                }`}
              >
                <Upload className="w-4 h-4" />
                Manual Entry
              </button>
              <button
                onClick={() => setLeadSourceTab('sheets')}
                className={`flex-1 flex items-center justify-center gap-2 px-4 py-3 transition-colors ${
                  leadSourceTab === 'sheets'
                    ? 'text-cyan-400 border-b-2 border-cyan-400 bg-cyan-500/10'
                    : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
                }`}
              >
                <FileSpreadsheet className="w-4 h-4" />
                Google Sheets
              </button>
              <button
                onClick={() => {
                  setLeadSourceTab('crm')
                  if (crmLeads.length === 0) handleLoadCrmLeads()
                }}
                className={`flex-1 flex items-center justify-center gap-2 px-4 py-3 transition-colors ${
                  leadSourceTab === 'crm'
                    ? 'text-cyan-400 border-b-2 border-cyan-400 bg-cyan-500/10'
                    : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
                }`}
              >
                <Database className="w-4 h-4" />
                From CRM
              </button>
            </div>

            <div className="p-6 overflow-y-auto max-h-[60vh]">
              {/* Manual Entry Tab */}
              {leadSourceTab === 'manual' && (
                <div>
                  <p className="text-gray-400 text-sm mb-4">
                    Enter phone numbers, one per line. Optionally add name after a comma.
                  </p>

                  <textarea
                    value={manualLeadsText}
                    onChange={(e) => setManualLeadsText(e.target.value)}
                    placeholder="2392706650, John Doe&#10;5551234567, Jane Smith&#10;8005551234"
                    rows={10}
                    className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 font-mono text-sm"
                  />
                  <div className="flex justify-end mt-4">
                    <button
                      onClick={handleAddManualLeads}
                      disabled={!manualLeadsText.trim()}
                      className="flex items-center gap-2 px-6 py-3 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-600 hover:to-blue-700 text-white font-medium rounded-xl disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                    >
                      <Plus className="w-5 h-5" />
                      Add {manualLeadsText.trim().split('\n').filter(Boolean).length || 0} Leads
                    </button>
                  </div>
                </div>
              )}

              {/* Google Sheets Tab */}
              {leadSourceTab === 'sheets' && (
                <div>
                  <p className="text-gray-400 text-sm mb-4">
                    Paste a Google Sheets URL or Sheet ID. The sheet should have phone numbers in the first column and optional names in the second column.
                  </p>
                  <input
                    type="text"
                    value={sheetsUrl}
                    onChange={(e) => setSheetsUrl(e.target.value)}
                    placeholder="https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit"
                    className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 mb-4"
                  />
                  <div className="flex justify-end">
                    <button
                      onClick={handleImportFromSheets}
                      disabled={!sheetsUrl.trim() || sheetsLoading}
                      className="flex items-center gap-2 px-6 py-3 bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-600 hover:to-emerald-700 text-white font-medium rounded-xl disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                    >
                      {sheetsLoading ? (
                        <>
                          <RefreshCw className="w-5 h-5 animate-spin" />
                          Importing...
                        </>
                      ) : (
                        <>
                          <FileSpreadsheet className="w-5 h-5" />
                          Import from Sheets
                        </>
                      )}
                    </button>
                  </div>
                </div>
              )}

              {/* CRM Tab */}
              {leadSourceTab === 'crm' && (
                <div>
                  <div className="flex items-center gap-4 mb-4">
                    <select
                      value={crmFilter}
                      onChange={(e) => setCrmFilter(e.target.value)}
                      className="px-4 py-2 bg-navy-700 border border-navy-600 rounded-xl text-white focus:outline-none focus:border-cyan-500"
                    >
                      <option value="all">All Leads</option>
                      <option value="new">New</option>
                      <option value="contacted">Contacted</option>
                      <option value="qualified">Qualified</option>
                    </select>
                    <button
                      onClick={handleLoadCrmLeads}
                      disabled={crmLoading}
                      className="px-4 py-2 bg-navy-700 hover:bg-navy-600 text-white rounded-xl transition-colors"
                    >
                      {crmLoading ? 'Loading...' : 'Refresh'}
                    </button>
                  </div>

                  {crmLeads.length === 0 ? (
                    <div className="text-center py-8 text-gray-500">
                      {crmLoading ? 'Loading CRM leads...' : 'No leads found'}
                    </div>
                  ) : (
                    <>
                      <div className="space-y-2 max-h-64 overflow-y-auto mb-4">
                        {crmLeads.map((lead) => (
                          <label
                            key={lead.id}
                            className={`flex items-center gap-3 p-3 rounded-xl cursor-pointer transition-colors ${
                              selectedCrmLeads.has(lead.id)
                                ? 'bg-cyan-500/20 border border-cyan-500/30'
                                : 'bg-navy-700/30 hover:bg-navy-700/50'
                            }`}
                          >
                            <input
                              type="checkbox"
                              checked={selectedCrmLeads.has(lead.id)}
                              onChange={(e) => {
                                const newSet = new Set(selectedCrmLeads)
                                if (e.target.checked) {
                                  newSet.add(lead.id)
                                } else {
                                  newSet.delete(lead.id)
                                }
                                setSelectedCrmLeads(newSet)
                              }}
                              className="w-5 h-5 rounded border-navy-500 bg-navy-700 text-cyan-500 focus:ring-cyan-500"
                            />
                            <div className="flex-1">
                              <div className="text-white font-medium">{lead.name}</div>
                              <div className="text-sm text-gray-400"><CopyablePhone phone={lead.phone_number} className="text-gray-400" /></div>
                            </div>
                            {lead.custom_data?.status && (
                              <span className="text-xs text-gray-500 bg-navy-600 px-2 py-1 rounded">
                                {lead.custom_data.status}
                              </span>
                            )}
                          </label>
                        ))}
                      </div>
                      <div className="flex items-center justify-between">
                        <button
                          onClick={() => {
                            if (selectedCrmLeads.size === crmLeads.length) {
                              setSelectedCrmLeads(new Set())
                            } else {
                              setSelectedCrmLeads(new Set(crmLeads.map(l => l.id)))
                            }
                          }}
                          className="text-sm text-cyan-400 hover:text-cyan-300"
                        >
                          {selectedCrmLeads.size === crmLeads.length ? 'Deselect All' : 'Select All'}
                        </button>
                        <button
                          onClick={handleAddSelectedCrmLeads}
                          disabled={selectedCrmLeads.size === 0}
                          className="flex items-center gap-2 px-6 py-3 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-600 hover:to-blue-700 text-white font-medium rounded-xl disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                        >
                          <Plus className="w-5 h-5" />
                          Add {selectedCrmLeads.size} Leads
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Settings Modal */}
      {showSettingsModal && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="bg-navy-800 rounded-2xl border border-navy-600 w-full max-w-lg">
            <div className="flex items-center justify-between p-6 border-b border-navy-600">
              <h3 className="text-xl font-bold text-white flex items-center gap-2">
                <Settings className="w-5 h-5 text-cyan-400" />
                Dialer Settings
              </h3>
              <button
                onClick={() => setShowSettingsModal(false)}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            <div className="p-6 space-y-5">
              {/* HIPAA Compliant Number - Required for Healthcare */}
              <div className="p-4 bg-green-500/10 border border-green-500/30 rounded-xl">
                <label className="block text-sm text-green-400 font-medium mb-2">
                  HIPAA Compliant Number *
                </label>
                <input
                  type="tel"
                  value={settingsForm.hipaa_compliant_number}
                  onChange={(e) => setSettingsForm({ ...settingsForm, hipaa_compliant_number: e.target.value })}
                  placeholder="+1 (XXX) XXX-XXXX"
                  className="w-full px-4 py-3 bg-navy-700 border border-green-500/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-green-500"
                />
                <p className="text-xs text-green-400/70 mt-1">
                  Twilio HIPAA-eligible number. All outbound calls will use this number for healthcare compliance.
                </p>
              </div>

              <div>
                <label className="block text-sm text-gray-400 mb-2">Rep Phone Number *</label>
                <input
                  type="tel"
                  value={settingsForm.rep_phone_number}
                  onChange={(e) => setSettingsForm({ ...settingsForm, rep_phone_number: e.target.value })}
                  placeholder="(239) 270-6650"
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                />
                <p className="text-xs text-gray-500 mt-1">
                  Calls will be transferred to this number when a lead answers.
                </p>
              </div>

              <div>
                <label className="block text-sm text-gray-400 mb-2">Transfer Message</label>
                <textarea
                  value={settingsForm.transfer_message}
                  onChange={(e) => setSettingsForm({ ...settingsForm, transfer_message: e.target.value })}
                  rows={3}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                />
                <p className="text-xs text-gray-500 mt-1">
                  This message plays when someone answers the call (uses ElevenLabs AI voice).
                </p>
              </div>

              <div>
                <label className="block text-sm text-gray-400 mb-2">Calls Per Minute</label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={settingsForm.calls_per_minute}
                  onChange={(e) => setSettingsForm({ ...settingsForm, calls_per_minute: parseInt(e.target.value) || 5 })}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white focus:outline-none focus:border-cyan-500"
                />
                <p className="text-xs text-gray-500 mt-1">
                  Rate limit for outbound calls. Higher = faster dialing.
                </p>
              </div>

              <div className="flex items-center justify-between p-4 bg-navy-700/50 rounded-xl">
                <div>
                  <div className="text-white font-medium">Voicemail Detection (AMD)</div>
                  <div className="text-xs text-gray-400">Auto-detect and skip voicemails</div>
                </div>
                <button
                  onClick={() => setSettingsForm({ ...settingsForm, use_amd: !settingsForm.use_amd })}
                  className={`w-12 h-6 rounded-full transition-colors ${
                    settingsForm.use_amd ? 'bg-cyan-500' : 'bg-navy-600'
                  }`}
                >
                  <div className={`w-5 h-5 rounded-full bg-white transition-transform ${
                    settingsForm.use_amd ? 'translate-x-6' : 'translate-x-0.5'
                  }`} />
                </button>
              </div>
            </div>

            <div className="flex gap-3 p-6 border-t border-navy-600">
              <button
                onClick={() => setShowSettingsModal(false)}
                className="flex-1 px-4 py-3 border border-navy-600 text-gray-400 rounded-xl hover:bg-navy-700 transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveSettings}
                className="flex-1 px-4 py-3 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-600 hover:to-blue-700 text-white font-medium rounded-xl transition-all"
              >
                Save Settings
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Test Call Modal */}
      {showTestModal && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <div className="bg-navy-800 rounded-2xl border border-navy-600 w-full max-w-md">
            <div className="flex items-center justify-between p-6 border-b border-navy-600">
              <h3 className="text-xl font-bold text-white">Test Call</h3>
              <button
                onClick={() => setShowTestModal(false)}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            <div className="p-6">
              <p className="text-gray-400 text-sm mb-4">
                Make a single test call to verify the system is working correctly.
              </p>
              <input
                type="tel"
                value={testPhone}
                onChange={(e) => setTestPhone(e.target.value)}
                placeholder="Enter phone number"
                className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 mb-4"
              />
              <div className="flex gap-3">
                <button
                  onClick={() => setShowTestModal(false)}
                  className="flex-1 px-4 py-3 border border-navy-600 text-gray-400 rounded-xl hover:bg-navy-700 transition-colors"
                >
                  Cancel
                </button>
                <button
                  onClick={handleTestCall}
                  disabled={!testPhone || testLoading}
                  className="flex-1 px-4 py-3 bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-600 hover:to-emerald-700 text-white font-medium rounded-xl disabled:opacity-50 transition-all"
                >
                  {testLoading ? 'Calling...' : 'Call Now'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Facilities Modal - shows facilities from leads with rep assignment */}
      {showFacilitiesModal && (
        <div className="fixed inset-0 bg-black flex items-center justify-center z-50 p-4">
          <div className="bg-navy-900 rounded-2xl border border-navy-600 w-full max-w-2xl max-h-[90vh] overflow-hidden">
            <div className="flex items-center justify-between p-6 border-b border-navy-600">
              <h3 className="text-xl font-bold text-white flex items-center gap-2">
                <Building2 className="w-5 h-5 text-purple-400" />
                Manage Facilities
              </h3>
              <button
                onClick={() => setShowFacilitiesModal(false)}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto max-h-[70vh]">
              <p className="text-gray-400 text-sm mb-4">
                Facilities are automatically detected from your leads. Assign reps to each facility to route calls.
              </p>

              {/* Facility List */}
              <div className="mb-6">
                <h4 className="text-white font-medium mb-3">
                  Facilities ({facilities.length})
                </h4>

                {facilitiesLoading ? (
                  <div className="text-center py-8 text-gray-400">
                    <Loader2 className="w-6 h-6 mx-auto mb-2 animate-spin" />
                    Loading facilities...
                  </div>
                ) : facilities.length === 0 ? (
                  <div className="text-center py-8">
                    <Building2 className="w-12 h-12 mx-auto mb-3 text-gray-600" />
                    <p className="text-gray-500">No facilities found</p>
                    <p className="text-gray-600 text-sm">Import leads to see facilities</p>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {facilities.map((facility) => (
                      <div
                        key={facility.name}
                        className="p-4 rounded-xl bg-navy-700 border border-navy-600 hover:bg-navy-600 transition-colors"
                      >
                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-3">
                            <div className="w-10 h-10 rounded-xl bg-purple-600 flex items-center justify-center">
                              <Building2 className="w-5 h-5 text-white" />
                            </div>
                            <div className="flex-1">
                              <div className="flex items-center gap-3 flex-wrap">
                                <span className="text-white font-medium">{facility.name}</span>
                                {/* Transfer Number */}
                                {facility.transfer_number && (
                                  <span className="px-2 py-0.5 text-xs text-gray-400 bg-navy-800 rounded border border-navy-600">
                                    Transfer: {facility.transfer_number}
                                  </span>
                                )}
                                {/* Rep Badges */}
                                {facility.assigned_reps && facility.assigned_reps.length > 0 && (
                                  facility.assigned_reps.map((assignment) => (
                                    <span
                                      key={assignment.rep_id}
                                      className={`px-3 py-1 text-white text-sm font-bold rounded-full shadow-lg bg-gradient-to-r from-cyan-500 to-blue-500 shadow-cyan-500/30 ${!assignment.is_active ? 'opacity-50' : ''}`}
                                    >
                                      {assignment.rep_name}
                                    </span>
                                  ))
                                )}
                              </div>
                            </div>
                          </div>
                          <div className="flex items-center gap-4">
                            <div className="text-right">
                              <div className="text-lg font-bold text-white">{facility.lead_count}</div>
                              <div className="text-xs text-gray-500">leads</div>
                            </div>
                          </div>
                        </div>

                        {/* Rep Management */}
                        {editingFacility === facility.name ? (
                          <div className="mt-3 pt-3 border-t border-navy-600 space-y-3">
                            {/* Current assigned reps */}
                            {facility.assigned_reps && facility.assigned_reps.length > 0 && (
                              <div className="space-y-2">
                                <div className="text-xs text-gray-400 font-medium">Assigned Reps:</div>
                                {facility.assigned_reps.map((assignment) => (
                                  <div key={assignment.rep_id} className="flex items-center gap-2 bg-navy-800 p-2 rounded-lg border border-navy-600">
                                    <span className="text-white text-sm flex-1">{assignment.rep_name}</span>
                                    <button
                                      onClick={() => handleRemoveRepFromFacility(facility.name, assignment.rep_id)}
                                      className="p-1 text-red-400 hover:bg-red-600 hover:text-white rounded transition-colors"
                                      title="Remove rep"
                                    >
                                      <X className="w-3 h-3" />
                                    </button>
                                  </div>
                                ))}
                              </div>
                            )}

                            {/* Add new rep */}
                            <div className="space-y-2">
                              <div className="flex gap-2 items-center">
                                <select
                                  className="flex-1 px-3 py-1.5 bg-navy-700 border border-navy-600 rounded-lg text-white text-sm focus:outline-none focus:border-cyan-500 cursor-pointer"
                                  id={`rep-select-${facility.name}`}
                                >
                                  <option value="">-- Select Rep --</option>
                                  {reps
                                    .filter(rep => !facility.assigned_reps?.some(a => a.rep_id === rep.id))
                                    .map((rep) => (
                                      <option key={rep.id} value={rep.id}>
                                        {rep.full_name || rep.email} {rep.role === 'rep_admin' ? '(Admin)' : ''}
                                      </option>
                                    ))}
                                </select>
                                <button
                                  onClick={() => {
                                    const repSelect = document.getElementById(`rep-select-${facility.name}`) as HTMLSelectElement
                                    if (!repSelect.value) {
                                      toast.warning('Please select a rep from the dropdown')
                                      return
                                    }
                                    handleAssignRepToFacility(facility.name, parseInt(repSelect.value))
                                    repSelect.value = ''
                                  }}
                                  className="px-4 py-1.5 bg-green-500 hover:bg-green-600 text-white text-sm font-medium rounded-lg transition-colors"
                                >
                                  + Add
                                </button>
                              </div>
                              <div className="flex justify-end">
                                <button
                                  onClick={() => setEditingFacility(null)}
                                  className="px-4 py-1.5 bg-cyan-500 hover:bg-cyan-600 text-white text-sm font-medium rounded-lg transition-colors"
                                >
                                  Done
                                </button>
                              </div>
                            </div>
                          </div>
                        ) : (
                          <div className="mt-3 pt-3 border-t border-navy-600">
                            <div className="flex items-center justify-between">
                              <div className="flex flex-col gap-1 text-sm">
                                <span className="text-gray-400">
                                  Transfers to: <span className="text-green-400 font-medium">
                                    {formatPhoneDisplay(facility.transfer_number || '+18447079193')}
                                  </span>
                                  {!facility.transfer_number && (
                                    <span className="text-gray-500 text-xs ml-1">(default)</span>
                                  )}
                                </span>
                                {facility.assigned_reps && facility.assigned_reps.length > 0 ? (
                                  <span className="text-gray-500 text-xs">
                                    {facility.assigned_reps.length} rep{facility.assigned_reps.length > 1 ? 's' : ''} assigned
                                  </span>
                                ) : (
                                  <span className="text-gray-500 text-xs italic">No reps assigned</span>
                                )}
                              </div>
                              <button
                                onClick={() => setEditingFacility(facility.name)}
                                className="px-4 py-2 bg-gradient-to-r from-cyan-500 to-blue-500 hover:from-cyan-600 hover:to-blue-600 text-white text-sm font-bold rounded-lg shadow-lg shadow-cyan-500/30 transition-all"
                              >
                                Manage Reps
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            <div className="flex gap-3 p-6 border-t border-navy-600">
              <button
                onClick={() => setShowFacilitiesModal(false)}
                className="flex-1 px-4 py-3 bg-gradient-to-r from-purple-500 to-purple-600 hover:from-purple-600 hover:to-purple-700 text-white font-medium rounded-xl transition-all"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Form Responses Modal */}
      {showFormResponsesModal && formResponsesLead && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-navy-800 rounded-2xl border border-navy-600 shadow-2xl max-w-3xl w-full max-h-[80vh] overflow-hidden flex flex-col">
            {/* Header */}
            <div className="flex items-center justify-between p-6 border-b border-navy-600">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-cyan-500/20 rounded-lg">
                  <FileText className="w-6 h-6 text-cyan-400" />
                </div>
                <div>
                  <h3 className="text-xl font-semibold text-white">Lead Information</h3>
                  <p className="text-sm text-gray-400 mt-0.5 flex items-center gap-1">
                    {formResponsesLead.full_name || 'Unknown Name'} • <CopyablePhone phone={formResponsesLead.phone_number} className="text-gray-400" />
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowFormResponsesModal(false)}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            {/* Content */}
            <div className="flex-1 overflow-y-auto p-6 space-y-6">
              {/* Basic Lead Info */}
              <div>
                <h4 className="text-sm font-semibold text-gray-400 uppercase tracking-wide mb-3">Basic Information</h4>
                <div className="grid grid-cols-2 gap-4 bg-navy-900/50 rounded-xl p-4">
                  <div>
                    <span className="text-xs text-gray-500">Full Name</span>
                    <p className="text-white mt-1">{formResponsesLead.full_name || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-gray-500">Phone Number</span>
                    <p className="text-white mt-1"><CopyablePhone phone={formResponsesLead.phone_number} /></p>
                  </div>
                  <div>
                    <span className="text-xs text-gray-500">State</span>
                    <p className="text-white mt-1">{formResponsesLead.state || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-gray-500">Facility</span>
                    <p className="text-white mt-1">{formResponsesLead.facility_name || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-gray-500">Sheet Name</span>
                    <p className="text-white mt-1">{formResponsesLead.sheet_name || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-gray-500">Platform</span>
                    <p className="text-white mt-1">{formResponsesLead.platform || '—'}</p>
                  </div>
                  <div>
                    <span className="text-xs text-gray-500">Created Time</span>
                    <p className="text-white mt-1">
                      {formResponsesLead.created_time
                        ? new Date(formResponsesLead.created_time).toLocaleString()
                        : '—'}
                    </p>
                  </div>
                  <div>
                    <span className="text-xs text-gray-500">Status</span>
                    <p className="text-white mt-1">
                      <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                        formResponsesLead.status === 'new' ? 'bg-blue-500/20 text-blue-400' :
                        formResponsesLead.status === 'queued' ? 'bg-yellow-500/20 text-yellow-400' :
                        formResponsesLead.status === 'calling' ? 'bg-purple-500/20 text-purple-400' :
                        formResponsesLead.status === 'contacted' ? 'bg-green-500/20 text-green-400' :
                        formResponsesLead.status === 'blocked' ? 'bg-red-500/20 text-red-400' :
                        'bg-gray-500/20 text-gray-400'
                      }`}>
                        {formResponsesLead.status}
                      </span>
                    </p>
                  </div>
                </div>
              </div>

              {/* Campaign/Ad Info */}
              {(formResponsesLead.campaign_name || formResponsesLead.adset_name || formResponsesLead.ad_name || formResponsesLead.form_name) && (
                <div>
                  <h4 className="text-sm font-semibold text-gray-400 uppercase tracking-wide mb-3">Campaign Information</h4>
                  <div className="grid grid-cols-2 gap-4 bg-navy-900/50 rounded-xl p-4">
                    {formResponsesLead.campaign_name && (
                      <div>
                        <span className="text-xs text-gray-500">Campaign</span>
                        <p className="text-white mt-1">{formResponsesLead.campaign_name}</p>
                      </div>
                    )}
                    {formResponsesLead.adset_name && (
                      <div>
                        <span className="text-xs text-gray-500">Ad Set</span>
                        <p className="text-white mt-1">{formResponsesLead.adset_name}</p>
                      </div>
                    )}
                    {formResponsesLead.ad_name && (
                      <div>
                        <span className="text-xs text-gray-500">Ad</span>
                        <p className="text-white mt-1">{formResponsesLead.ad_name}</p>
                      </div>
                    )}
                    {formResponsesLead.form_name && (
                      <div>
                        <span className="text-xs text-gray-500">Form</span>
                        <p className="text-white mt-1">{formResponsesLead.form_name}</p>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Custom Data (form_responses) */}
              {formResponsesLead.form_responses && Object.keys(formResponsesLead.form_responses).length > 0 ? (
                <div>
                  <h4 className="text-sm font-semibold text-gray-400 uppercase tracking-wide mb-3">Form Responses ({Object.keys(formResponsesLead.form_responses).length} questions)</h4>
                  <div className="bg-navy-900/50 rounded-xl p-4 space-y-4">
                    {Object.entries(formResponsesLead.form_responses).map(([key, value]) => {
                      // Convert key to readable question format
                      const question = key
                        .split('_')
                        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                        .join(' ')

                      return (
                        <div key={key} className="pb-4 border-b border-navy-700 last:border-0 last:pb-0">
                          <span className="text-sm font-medium text-cyan-400 block mb-1">{question}?</span>
                          <p className="text-white text-base break-words bg-navy-800/50 rounded-lg p-3">
                            {typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value || '—')}
                          </p>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ) : (
                <div className="bg-yellow-500/10 border border-yellow-500/30 rounded-xl p-4">
                  <div className="flex items-center gap-2 text-yellow-400">
                    <AlertCircle className="w-5 h-5" />
                    <p className="text-sm font-medium">No form responses available for this lead</p>
                  </div>
                  <p className="text-xs text-gray-400 mt-2">This lead may have been imported without form data, or the form questions were not captured.</p>
                </div>
              )}

              {/* Call Tracking Info */}
              {(formResponsesLead.attempts || formResponsesLead.last_call_at || formResponsesLead.last_outcome) && (
                <div>
                  <h4 className="text-sm font-semibold text-gray-400 uppercase tracking-wide mb-3">Call History</h4>
                  <div className="grid grid-cols-3 gap-4 bg-navy-900/50 rounded-xl p-4">
                    {formResponsesLead.attempts !== undefined && (
                      <div>
                        <span className="text-xs text-gray-500">Attempts</span>
                        <p className="text-white mt-1">{formResponsesLead.attempts} / {formResponsesLead.max_attempts || 6}</p>
                      </div>
                    )}
                    {formResponsesLead.last_call_at && (
                      <div>
                        <span className="text-xs text-gray-500">Last Call</span>
                        <p className="text-white mt-1">{new Date(formResponsesLead.last_call_at).toLocaleString()}</p>
                      </div>
                    )}
                    {formResponsesLead.last_outcome && (
                      <div>
                        <span className="text-xs text-gray-500">Last Outcome</span>
                        <p className="text-white mt-1">
                          <span className={`px-2 py-1 rounded-full text-xs font-medium ${
                            formResponsesLead.last_outcome === 'answered' ? 'bg-green-500/20 text-green-400' :
                            formResponsesLead.last_outcome === 'voicemail' ? 'bg-blue-500/20 text-blue-400' :
                            formResponsesLead.last_outcome === 'no-answer' ? 'bg-yellow-500/20 text-yellow-400' :
                            formResponsesLead.last_outcome === 'busy' ? 'bg-orange-500/20 text-orange-400' :
                            'bg-gray-500/20 text-gray-400'
                          }`}>
                            {formResponsesLead.last_outcome}
                          </span>
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Raw JSON (for debugging) */}
              {formResponsesLead.form_responses && Object.keys(formResponsesLead.form_responses).length > 0 && (
                <div>
                  <h4 className="text-sm font-semibold text-gray-400 uppercase tracking-wide mb-3">Raw Form Responses JSON</h4>
                  <div className="bg-navy-900 rounded-xl p-4 overflow-x-auto">
                    <pre className="text-xs text-gray-300 font-mono">
                      {JSON.stringify(formResponsesLead.form_responses, null, 2)}
                    </pre>
                  </div>
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="p-6 border-t border-navy-600">
              <button
                onClick={() => setShowFormResponsesModal(false)}
                className="w-full px-4 py-3 bg-cyan-500 hover:bg-cyan-600 text-white font-medium rounded-xl transition-all"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Connected Call Decision Modal (Phase 5) */}
      {showDecisionModal && pendingDecisionLead && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
          <div className="bg-navy-800 rounded-2xl shadow-xl p-6 max-w-md w-full mx-4 border border-navy-600">
            <h2 className="text-xl font-bold text-white mb-4 flex items-center gap-2">
              <PhoneIncoming className="w-6 h-6 text-green-400" />
              Call Connected!
            </h2>
            <div className="mb-4 space-y-2 bg-navy-900/50 rounded-xl p-4">
              <p className="text-gray-300">
                <span className="text-gray-500">Name:</span>{' '}
                <span className="text-white font-medium">{pendingDecisionLead.first_name} {pendingDecisionLead.last_name}</span>
              </p>
              <p className="text-gray-300">
                <span className="text-gray-500">Phone:</span>{' '}
                <span className="text-white font-medium">{pendingDecisionLead.phone_number}</span>
              </p>
              <p className="text-gray-300">
                <span className="text-gray-500">Facility:</span>{' '}
                <span className="text-white font-medium">{pendingDecisionLead.facility_name}</span>
              </p>
            </div>
            <p className="text-gray-400 mb-6">What would you like to do with this lead?</p>
            <div className="flex gap-3">
              <button
                onClick={() => submitLeadDecision('claim')}
                className="flex-1 bg-purple-600 hover:bg-purple-700 text-white py-3 px-4 rounded-xl font-medium transition-colors"
              >
                Claim Lead
              </button>
              <button
                onClick={() => submitLeadDecision('keep_in_dialer')}
                className="flex-1 bg-blue-600 hover:bg-blue-700 text-white py-3 px-4 rounded-xl font-medium transition-colors"
              >
                Keep in Dialer
              </button>
            </div>
          </div>
        </div>
      )}

      {/* CSS Animations */}
      <style>{`
        @keyframes fade-in {
          from {
            opacity: 0;
            transform: translateX(-10px);
          }
          to {
            opacity: 1;
            transform: translateX(0);
          }
        }
        .animate-fade-in {
          animation: fade-in 0.3s ease-out;
        }
        @keyframes pulse-slow {
          0%, 100% {
            opacity: 1;
          }
          50% {
            opacity: 0.8;
          }
        }
        .animate-pulse-slow {
          animation: pulse-slow 2s ease-in-out infinite;
        }
      `}</style>

      {/* Admin Dashboard Modal */}
      {showAdminDashboard && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-navy-800 rounded-2xl shadow-2xl w-full max-w-5xl max-h-[90vh] overflow-hidden border border-cyan-500/30">
            {/* Header */}
            <div className="p-6 border-b border-navy-700 flex items-center justify-between bg-gradient-to-r from-amber-500/10 to-orange-500/10">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-amber-500 to-orange-600 flex items-center justify-center">
                  <Users className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h2 className="text-xl font-bold text-white">Admin Dashboard</h2>
                  <p className="text-sm text-gray-400">Real-time rep status & lead assignment</p>
                </div>
              </div>
              <button
                onClick={closeAdminDashboard}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            {/* Content */}
            <div className="p-6 overflow-y-auto max-h-[calc(90vh-180px)]">
              {adminLoading ? (
                <div className="flex items-center justify-center py-12">
                  <Loader2 className="w-8 h-8 text-cyan-500 animate-spin" />
                </div>
              ) : (
                <div className="space-y-6">
                  {/* Rep Status Grid */}
                  <div>
                    <h3 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
                      <Activity className="w-5 h-5 text-cyan-400" />
                      Rep Status
                      <span className="text-sm text-gray-400 font-normal ml-2">
                        ({adminData?.total_active_calls || 0} active calls)
                      </span>
                    </h3>
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
                      {adminData?.reps.map((rep) => (
                        <div
                          key={rep.rep_id}
                          className={`p-4 rounded-xl border transition-all ${
                            rep.dialer_status === 'running'
                              ? 'bg-green-500/10 border-green-500/30'
                              : rep.dialer_status === 'paused'
                              ? 'bg-yellow-500/10 border-yellow-500/30'
                              : 'bg-navy-700/50 border-navy-600'
                          }`}
                        >
                          <div className="flex items-center justify-between mb-3">
                            <span className="font-medium text-white">{rep.rep_name}</span>
                            <span className={`px-2 py-1 text-xs font-medium rounded-full ${
                              rep.dialer_status === 'running'
                                ? 'bg-green-500/20 text-green-400'
                                : rep.dialer_status === 'paused'
                                ? 'bg-yellow-500/20 text-yellow-400'
                                : 'bg-gray-500/20 text-gray-400'
                            }`}>
                              {rep.dialer_status.toUpperCase()}
                            </span>
                          </div>
                          <div className="grid grid-cols-2 gap-2 text-sm">
                            <div className="flex items-center gap-2">
                              <div className={`w-2 h-2 rounded-full ${rep.is_available ? 'bg-green-400' : 'bg-gray-400'}`} />
                              <span className="text-gray-400">{rep.is_available ? 'Available' : 'Unavailable'}</span>
                            </div>
                            <div className="text-right">
                              <span className="text-cyan-400 font-medium">{rep.active_calls}</span>
                              <span className="text-gray-500 ml-1">active</span>
                            </div>
                            <div>
                              <span className="text-green-400 font-medium">{rep.transferred_today}</span>
                              <span className="text-gray-500 ml-1">transfers</span>
                            </div>
                            <div className="text-right">
                              <span className="text-orange-400 font-medium">{rep.no_answers_today}</span>
                              <span className="text-gray-500 ml-1">no answer</span>
                            </div>
                          </div>
                        </div>
                      ))}
                      {(!adminData?.reps || adminData.reps.length === 0) && (
                        <div className="col-span-full text-center py-8 text-gray-400">
                          No reps found
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Lead Assignment Section */}
                  <div className="border-t border-navy-700 pt-6">
                    <h3 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
                      <Database className="w-5 h-5 text-purple-400" />
                      Lead Assignment
                    </h3>

                    {/* Unassigned Leads by Facility */}
                    <div className="mb-4">
                      <h4 className="text-sm font-medium text-gray-400 mb-2">Unassigned Leads by Facility</h4>
                      <div className="flex flex-wrap gap-2">
                        {unassignedLeads.map((facility) => (
                          <button
                            key={facility.facility_name}
                            onClick={() => setSelectedFacilityForAssign(facility.facility_name)}
                            className={`px-3 py-2 rounded-lg text-sm transition-colors ${
                              selectedFacilityForAssign === facility.facility_name
                                ? 'bg-purple-500/30 text-purple-300 border border-purple-500'
                                : 'bg-navy-700 text-gray-300 hover:bg-navy-600'
                            }`}
                          >
                            {facility.facility_name}
                            <span className="ml-2 px-1.5 py-0.5 bg-navy-900 rounded text-xs">
                              {facility.unassigned_count}
                            </span>
                          </button>
                        ))}
                        {unassignedLeads.length === 0 && (
                          <span className="text-gray-500 text-sm">No unassigned leads</span>
                        )}
                      </div>
                    </div>

                    {/* Assignment Form */}
                    {selectedFacilityForAssign && (
                      <div className="bg-navy-700/50 rounded-xl p-4 space-y-4">
                        <div className="flex items-center gap-2 text-sm text-gray-300">
                          <span>Assign leads from</span>
                          <span className="font-medium text-purple-400">{selectedFacilityForAssign}</span>
                          <span>to:</span>
                        </div>

                        <div className="flex flex-wrap items-center gap-4">
                          <select
                            value={selectedRepForAssign || ''}
                            onChange={(e) => setSelectedRepForAssign(e.target.value ? parseInt(e.target.value) : null)}
                            className="px-3 py-2 bg-navy-800 border border-navy-600 rounded-lg text-white focus:outline-none focus:border-cyan-500"
                          >
                            <option value="">Select Rep...</option>
                            {reps.map((rep) => (
                              <option key={rep.id} value={rep.id}>
                                {rep.full_name || rep.email}
                              </option>
                            ))}
                          </select>

                          <label className="flex items-center gap-2 text-sm text-gray-400">
                            <input
                              type="checkbox"
                              checked={assignOverwrite}
                              onChange={(e) => setAssignOverwrite(e.target.checked)}
                              className="w-4 h-4 rounded border-navy-600 bg-navy-800 text-cyan-500 focus:ring-cyan-500"
                            />
                            Reassign already-assigned leads
                          </label>

                          <button
                            onClick={handleAssignLeads}
                            disabled={!selectedRepForAssign || assignLoading}
                            className="px-4 py-2 bg-purple-500 hover:bg-purple-600 disabled:bg-purple-500/50 text-white font-medium rounded-lg transition-colors flex items-center gap-2"
                          >
                            {assignLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                            Assign Leads
                          </button>

                          <button
                            onClick={() => {
                              setSelectedFacilityForAssign(null)
                              setSelectedRepForAssign(null)
                              setAssignOverwrite(false)
                            }}
                            className="px-3 py-2 text-gray-400 hover:text-white transition-colors"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="p-4 border-t border-navy-700 flex justify-between items-center">
              <button
                onClick={fetchAdminDashboard}
                className="flex items-center gap-2 px-3 py-2 text-gray-400 hover:text-white transition-colors"
              >
                <RefreshCw className="w-4 h-4" />
                Refresh
              </button>
              <button
                onClick={closeAdminDashboard}
                className="px-4 py-2 bg-navy-700 hover:bg-navy-600 text-white rounded-lg transition-colors"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  )
}
