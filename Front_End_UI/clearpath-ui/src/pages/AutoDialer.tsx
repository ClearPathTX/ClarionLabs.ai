import { useState, useEffect, useCallback, useRef, useMemo, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import '../styles/dialer.css'
import { GlobalNav } from '../components/navigation/GlobalNav'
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
  Edit,
  Trash2,
  UserPlus,
  Mail,
  Shield,
  Hash,
  UserCheck,
  MapPin,
  ChevronDown,
  ChevronUp,
  BookOpen,
  Target,
  BarChart3,
  ArrowUpDown,
  PhoneForwarded,
  Mic,
  MicOff,
  Wifi,
  WifiOff,
  Minimize2,
} from 'lucide-react'
import { API_BASE_URL } from '../config'
import { useTwilioDeviceContext } from '../contexts/TwilioDeviceContext'
import { useBENWidget } from '../contexts/BENWidgetContext'
import { useActiveCall } from '../contexts/ActiveCallContext'

const DIALER_MODE = import.meta.env.VITE_DIALER_MODE || 'ctm'
import { FacilityCheatSheet } from '../components/FacilityCheatSheet'
import { FACILITY_NAMES } from '../data/facilityData'
import { authApi } from '../services/authApi'
import type { RepAccount } from '../services/authApi'
import { apiFetch } from '../services/apiFetch'
import { useToast } from '../components/ui/Toast'
import {
  AreaChart, Area, BarChart, Bar, PieChart, Pie, Cell,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
} from 'recharts'
import {
  fetchReportSummary, fetchDailyTrends, fetchRepLeaderboard,
  fetchFacilityBreakdown, fetchHourlyHeatmap, fetchLeadFunnel,
  fetchOutcomeDistribution, fetchStateBreakdown,
} from '../services/dialerReportsApi'
import type {
  ReportSummary, DailyTrendEntry, RepLeaderboardEntry,
  FacilityBreakdownEntry, HourlyHeatmapEntry, LeadFunnel,
  OutcomeDistribution, StateBreakdownEntry,
} from '../services/dialerReportsApi'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'

// Salesforce cloud logo icon
const SalesforceIcon = ({ className = "w-4 h-4" }: { className?: string }) => (
  <svg viewBox="0 0 24 24" fill="currentColor" className={className}>
    <path d="M10.05 3.75c1.07 0 2.07.36 2.88.97A5.08 5.08 0 0 1 16.87 3c2.68 0 4.88 2.07 5.1 4.7a3.75 3.75 0 0 1-.72 7.43h-.37a4.13 4.13 0 0 1-3.63 2.12 4.07 4.07 0 0 1-1.87-.45A4.5 4.5 0 0 1 11.25 19a4.5 4.5 0 0 1-3.38-1.52 4.88 4.88 0 0 1-1.62.27A4.88 4.88 0 0 1 1.5 12.5a4.88 4.88 0 0 1 3.18-4.57A5.25 5.25 0 0 1 10.05 3.75Z" />
  </svg>
)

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

// Countdown Timer Component - shows time until next call
const CountdownTimer = ({
  targetTime,
  className = ''
}: {
  targetTime: string | null
  className?: string
}) => {
  const [timeLeft, setTimeLeft] = useState<string>('--')
  const [colorClass, setColorClass] = useState<string>('text-gray-400')

  useEffect(() => {
    if (!targetTime) {
      setTimeLeft('Ready Now')
      setColorClass('text-emerald-400 animate-pulse font-medium')
      return
    }

    const updateCountdown = () => {
      const now = new Date().getTime()
      const target = new Date(targetTime).getTime()
      const diff = target - now

      if (diff <= 0) {
        setTimeLeft('Overdue')
        setColorClass('text-red-400')
        return
      }

      const seconds = Math.floor((diff / 1000) % 60)
      const minutes = Math.floor((diff / (1000 * 60)) % 60)
      const hours = Math.floor((diff / (1000 * 60 * 60)) % 24)
      const days = Math.floor(diff / (1000 * 60 * 60 * 24))

      if (days > 0) {
        setTimeLeft(`${days}d ${hours}h`)
        setColorClass('text-gray-400')
      } else if (hours > 0) {
        setTimeLeft(`${hours}h ${minutes}m`)
        setColorClass('text-amber-400')
      } else if (minutes > 0) {
        setTimeLeft(`${minutes}m ${seconds}s`)
        setColorClass('text-yellow-400')
      } else {
        setTimeLeft(`${seconds}s`)
        setColorClass('text-emerald-400 font-medium')
      }
    }

    updateCountdown()
    const interval = setInterval(updateCountdown, 1000)
    return () => clearInterval(interval)
  }, [targetTime])

  return <span className={`${colorClass} ${className}`}>{timeLeft}</span>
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
  attempts_today?: number
  daily_target?: number
  last_attempt_date?: string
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
  // Salesforce integration
  salesforce_lead_id?: string
  salesforce_instance_url?: string
  sf_status_override?: string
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
  // Lead context embedded at dial time (backend DialerCall schema)
  lead_name?: string
  lead_state?: string
  form_responses?: Record<string, any>
  campaign_name?: string
  ad_name?: string
  form_name?: string
  // Salesforce link — embedded so Recent Calls can show the SF icon
  // after the lead drops out of the active queue
  salesforce_lead_id?: string
  salesforce_instance_url?: string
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

interface ClaimModalData {
  lead_id: string
  call_sid: string
  lead_name: string | null
  lead_phone: string
  lead_state: string | null
  facility_name: string | null
  campaign_name: string | null
  ad_name: string | null
  form_name: string | null
  form_responses: Record<string, any> | null
  attempts: number
  last_outcome: string | null
  agent_id: number | null
  agent_name: string | null
  transfer_to_number: string | null
  timestamp: string
  // Salesforce integration
  salesforce_lead_id: string | null
  salesforce_instance_url: string | null
  // Outbound caller ID used for this call — shown in the transfer panel
  // so the rep can tell the destination facility what number to expect.
  from_number?: string | null
}

interface FacilityRepAssignment {
  rep_id: number
  rep_name: string
  is_active: boolean
}

// Extended Facility interface for Facilities tab
interface FacilityDetail {
  id: string
  name: string
  npi: string | null
  transfer_number: string | null
  external_transfer_number: string | null
  is_active: boolean
  lead_count: number
  rep_count: number
  calls_today: number
  assigned_reps: FacilityRepAssignment[]
  created_at?: string
  updated_at?: string
}

interface Rep {
  id: number
  email: string
  full_name: string | null
  role: string
}

interface RepWithStatus extends Rep {
  status: 'available' | 'busy' | 'offline' | 'on_call'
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
  ctm_queue_number?: string | null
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

// Admin Tab Types
type AutoDialerTabType = 'dialer' | 'search' | 'admin' | 'facilities' | 'history' | 'reports'

type ReportsSubTab = 'overview' | 'reps' | 'facilities' | 'leads'

// Dynamic max_attempts based on lead age (mirrors backend agent_cadences.py)
// New (0-24h): 5, Recent (24-72h): 8, Older (72-168h): 11, Stale (168h+): 13
function getDynamicMaxAttempts(createdTime: string | null | undefined, createdAt: string | null | undefined): number {
  const created = createdTime || createdAt
  if (!created) return 5
  const ageHours = (Date.now() - new Date(created).getTime()) / (1000 * 60 * 60)
  if (ageHours < 24) return 5
  if (ageHours < 72) return 8
  if (ageHours < 168) return 11
  return 13
}

// Small helper that portals its children to <body>. The claim modal has
// to escape the AutoDialer subtree because PersistentDialerHost may CSS-hide
// the dialer when the rep navigates to another route mid-call — we still
// want the modal visible on top of that other route.
const ClaimModalPortal = ({ children }: { children: ReactNode }) =>
  createPortal(children, document.body)

export const AutoDialer = () => {
  const toast = useToast()
  const twilioDevice = useTwilioDeviceContext()
  const { isOpen: isBenOpen } = useBENWidget()
  const activeCall = useActiveCall()
  const isStandaloneMode = DIALER_MODE === 'standalone'

  // Microphone permission state (standalone mode)
  const [micPermission, setMicPermission] = useState<'granted' | 'denied' | 'prompt' | 'checking'>('checking')
  const [audioTestOpen, setAudioTestOpen] = useState(false)
  const [transferPanelOpen, setTransferPanelOpen] = useState(false)
  const [transferNumber, setTransferNumber] = useState('')
  const [transferring, setTransferring] = useState(false)
  const [warmTransferActive, setWarmTransferActive] = useState(false)
  const [warmTransferDestStatus, setWarmTransferDestStatus] = useState<string>('')
  const [warmTransferInfo, setWarmTransferInfo] = useState<{ call_sid: string; transfer_to: string; facility_name?: string } | null>(null)
  const [micLevel, setMicLevel] = useState(0)
  const [micTestActive, setMicTestActive] = useState(false)
  const [testTonePlaying, setTestTonePlaying] = useState(false)
  const micTestStreamRef = useRef<MediaStream | null>(null)
  const micTestAnimRef = useRef<number | null>(null)
  const micTestAudioCtxRef = useRef<AudioContext | null>(null)

  // Core state
  const [dialerState, setDialerState] = useState<DialerState | null>(null)
  const [queue, setQueue] = useState<DialerLead[]>([])
  const [recentCalls, setRecentCalls] = useState<DialerCall[]>([])
  const [config, setConfig] = useState<DialerConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [connectionLost, setConnectionLost] = useState(false)
  const consecutiveStatusFailuresRef = useRef(0)
  const dialerStateRef = useRef<DialerState | null>(null)

  // Filter state
  const [searchTerm, setSearchTerm] = useState('')
  const [debouncedSearchTerm, setDebouncedSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('all')

  // Age group selection state (Phase 5) — supports multi-select
  const [selectedAgeGroups, setSelectedAgeGroups] = useState<string[]>(['all'])
  const [ageGroupStats, setAgeGroupStats] = useState<Record<string, { callable: number; total: number; callable_today?: number; daily_target?: number }>>({})
  const [showDecisionModal, setShowDecisionModal] = useState(false)
  const [pendingDecisionLead, setPendingDecisionLead] = useState<any>(null)

  // Persistent Lead Queue / Recent Calls panel tab
  const [drawerTab, setDrawerTab] = useState<'queue' | 'recent'>('queue')
  // Recent Calls filters
  const [recentCallsFilter, setRecentCallsFilter] = useState<'all' | 'connected' | 'voicemail' | 'no_answer' | 'failed'>('all')
  const [recentCallsSearch, setRecentCallsSearch] = useState('')

  // Pagination state
  const [currentPage, setCurrentPage] = useState(1)
  const [pageSize, setPageSize] = useState<number>(() => {
    const saved = localStorage.getItem('dialerPageSize')
    return saved ? Number(saved) : 50  // Default 50 leads per page
  })

  // Save page size to localStorage
  useEffect(() => {
    localStorage.setItem('dialerPageSize', String(pageSize))
  }, [pageSize])

  // Reset page when filters change
  useEffect(() => {
    setCurrentPage(1)
  }, [debouncedSearchTerm, statusFilter, selectedAgeGroups])

  // Check microphone permission on mount (standalone mode only)
  useEffect(() => {
    if (!isStandaloneMode) return
    navigator.permissions?.query({ name: 'microphone' as PermissionName }).then((result) => {
      setMicPermission(result.state as 'granted' | 'denied' | 'prompt')
      result.onchange = () => setMicPermission(result.state as 'granted' | 'denied' | 'prompt')
    }).catch(() => {
      // permissions API not supported — will prompt on first call
      setMicPermission('prompt')
    })
  }, [isStandaloneMode])

  // Request microphone access (standalone mode)
  const requestMicPermission = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach(t => t.stop()) // Release immediately
      setMicPermission('granted')
    } catch {
      setMicPermission('denied')
    }
  }, [])

  // Start mic level monitoring for audio test
  const startMicTest = useCallback(async (deviceId?: string) => {
    // Stop any existing test first
    if (micTestStreamRef.current) {
      micTestStreamRef.current.getTracks().forEach(t => t.stop())
      micTestStreamRef.current = null
    }
    if (micTestAnimRef.current) {
      cancelAnimationFrame(micTestAnimRef.current)
      micTestAnimRef.current = null
    }
    if (micTestAudioCtxRef.current) {
      micTestAudioCtxRef.current.close().catch(() => {})
      micTestAudioCtxRef.current = null
    }

    try {
      const constraints: MediaStreamConstraints = {
        audio: deviceId ? { deviceId: { exact: deviceId } } : true,
      }
      const stream = await navigator.mediaDevices.getUserMedia(constraints)
      micTestStreamRef.current = stream
      setMicPermission('granted')
      setMicTestActive(true)

      const audioCtx = new AudioContext()
      // Chrome suspends AudioContext until user gesture — resume it
      if (audioCtx.state === 'suspended') await audioCtx.resume()
      micTestAudioCtxRef.current = audioCtx

      const source = audioCtx.createMediaStreamSource(stream)
      const analyser = audioCtx.createAnalyser()
      analyser.fftSize = 512
      analyser.smoothingTimeConstant = 0.4
      source.connect(analyser)

      const dataArray = new Uint8Array(analyser.frequencyBinCount)
      const tick = () => {
        if (!micTestStreamRef.current) return // Stopped
        analyser.getByteFrequencyData(dataArray)
        // Use max of frequency bins for better sensitivity
        let max = 0
        for (let i = 0; i < dataArray.length; i++) {
          if (dataArray[i] > max) max = dataArray[i]
        }
        setMicLevel(Math.min(100, Math.round((max / 255) * 100)))
        micTestAnimRef.current = requestAnimationFrame(tick)
      }
      tick()
    } catch (err) {
      console.error('[AudioTest] Mic test failed:', err)
      setMicPermission('denied')
      setMicTestActive(false)
    }
  }, [])

  const stopMicTest = useCallback(() => {
    if (micTestStreamRef.current) {
      micTestStreamRef.current.getTracks().forEach(t => t.stop())
      micTestStreamRef.current = null
    }
    if (micTestAnimRef.current) {
      cancelAnimationFrame(micTestAnimRef.current)
      micTestAnimRef.current = null
    }
    if (micTestAudioCtxRef.current) {
      micTestAudioCtxRef.current.close().catch(() => {})
      micTestAudioCtxRef.current = null
    }
    setMicLevel(0)
    setMicTestActive(false)
  }, [])

  // Play a test tone through the selected output device
  const playTestTone = useCallback(async (deviceId?: string) => {
    setTestTonePlaying(true)
    try {
      const audioCtx = new AudioContext()
      const oscillator = audioCtx.createOscillator()
      const gain = audioCtx.createGain()
      oscillator.frequency.value = 440
      gain.gain.value = 0.15
      oscillator.connect(gain)

      // Try to route to specific output device if supported
      if (deviceId && 'setSinkId' in audioCtx.destination) {
        try {
          await (audioCtx.destination as unknown as { setSinkId: (id: string) => Promise<void> }).setSinkId(deviceId)
        } catch {
          // setSinkId not supported on this AudioContext — fall back to default
        }
      }

      gain.connect(audioCtx.destination)
      oscillator.start()
      // Play three ascending tones
      setTimeout(() => { oscillator.frequency.value = 554 }, 200)
      setTimeout(() => { oscillator.frequency.value = 659 }, 400)
      setTimeout(() => {
        oscillator.stop()
        audioCtx.close()
        setTestTonePlaying(false)
      }, 700)
    } catch {
      setTestTonePlaying(false)
    }
  }, [])

  // Cleanup mic test on audio panel close or unmount
  useEffect(() => {
    if (!audioTestOpen) {
      stopMicTest()
    }
  }, [audioTestOpen, stopMicTest])

  // Age group configuration with colors and icons
  const ageGroupConfig = {
    all: {
      id: 'all', label: 'All Leads', timeRange: 'All time ranges',
      icon: Users,
      colors: { bg: 'bg-purple-500/10', bgSelected: 'bg-gradient-to-br from-purple-500/30 via-violet-500/25 to-purple-600/30',
        border: 'border-purple-500/30', borderSelected: 'border-purple-400',
        text: 'text-purple-400', iconBg: 'bg-purple-500/20', countBg: 'bg-purple-500/30', ring: 'ring-purple-400/50' }
    },
    new: {
      id: 'new', label: 'New', timeRange: '0-24 hours',
      icon: Zap,
      colors: { bg: 'bg-emerald-500/10', bgSelected: 'bg-gradient-to-br from-emerald-500/30 via-green-500/25 to-emerald-600/30',
        border: 'border-emerald-500/30', borderSelected: 'border-emerald-400',
        text: 'text-emerald-400', iconBg: 'bg-emerald-500/20', countBg: 'bg-emerald-500/30', ring: 'ring-emerald-400/50' }
    },
    recent: {
      id: 'recent', label: 'Recent', timeRange: '1-7 days',
      icon: Clock,
      colors: { bg: 'bg-blue-500/10', bgSelected: 'bg-gradient-to-br from-blue-500/30 via-cyan-500/25 to-blue-600/30',
        border: 'border-blue-500/30', borderSelected: 'border-blue-400',
        text: 'text-blue-400', iconBg: 'bg-blue-500/20', countBg: 'bg-blue-500/30', ring: 'ring-blue-400/50' }
    },
    stale: {
      id: 'stale', label: 'Stale', timeRange: '7-30 days',
      icon: Database,
      colors: { bg: 'bg-gray-500/10', bgSelected: 'bg-gradient-to-br from-gray-500/30 via-slate-500/25 to-gray-600/30',
        border: 'border-gray-500/30', borderSelected: 'border-gray-400',
        text: 'text-gray-400', iconBg: 'bg-gray-500/20', countBg: 'bg-gray-500/30', ring: 'ring-gray-400/50' }
    }
  }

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

  // Helper function to get auth headers — must be useCallback to prevent
  // infinite re-render loops in useEffect dependencies that depend on this
  const getAuthHeaders = useCallback(() => {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
    }
  }, [])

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
  const statusIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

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
  const [showCheatSheetDropdown, setShowCheatSheetDropdown] = useState(false)
  const [cheatSheetModal, setCheatSheetModal] = useState<string | null>(null)

  // Facility Management State
  const [facilitiesLoading, setFacilitiesLoading] = useState(false)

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
  const [editingCtmRepId, setEditingCtmRepId] = useState<number | null>(null)
  const [ctmNumberInput, setCtmNumberInput] = useState('')
  const [ctmSaving, setCtmSaving] = useState(false)
  const [currentUserRole, setCurrentUserRole] = useState<string | null>(null)
  const adminWsRef = useRef<WebSocket | null>(null)
  const repWsRef = useRef<WebSocket | null>(null)
  const wsReconnectAttempts = useRef(0)
  const wsIntentionalClose = useRef(false)
  const wsReconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  // Throttle repeated claim-state recovery calls triggered from polling.
  const lastClaimRecoveryAtRef = useRef<number>(0)
  // Watchdog: last time we received ANY message (including server heartbeats).
  // If this goes stale, the socket is zombied and we force a reconnect — the
  // browser's onclose does not fire reliably when a connection dies silently
  // (corporate firewall, ALB idle timeout, NAT timeout), which is what caused
  // reps on long sessions to stop receiving call_transferred events and miss
  // the claim modal. Server heartbeats every 30s, so 45s without any message
  // is the zombie threshold.
  const lastWsMessageAtRef = useRef<number>(Date.now())
  const isTabVisibleRef = useRef(!document.hidden)

  // Admin Tab State (rep_admin only)
  const [activeTab, setActiveTab] = useState<AutoDialerTabType>('dialer')
  const [repsList, setRepsList] = useState<RepAccount[]>([])
  const [repsListLoading, setRepsListLoading] = useState(false)
  const [showCreateRepModal, setShowCreateRepModal] = useState(false)
  const [showEditRepModal, setShowEditRepModal] = useState(false)
  const [editingRep, setEditingRep] = useState<RepAccount | null>(null)
  const [newRepForm, setNewRepForm] = useState({ email: '', password: '', fullName: '' })
  const [editRepForm, setEditRepForm] = useState({ fullName: '', password: '', isActive: true })
  const [repFormLoading, setRepFormLoading] = useState(false)
  const [adminActivityLogs, setAdminActivityLogs] = useState<Array<{ id: string; time: Date; action: string; user: string; details: string }>>([])
  const [adminStats, setAdminStats] = useState({ totalCallsToday: 0, totalLeads: 0, conversionRate: 0, activeReps: 0 })

  // Facilities Tab State
  const [facilitiesData, setFacilitiesData] = useState<FacilityDetail[]>([])
  const [selectedFacility, setSelectedFacility] = useState<FacilityDetail | null>(null)
  const [showRepAssignmentModal, setShowRepAssignmentModal] = useState(false)
  const [facilitySearchTerm, setFacilitySearchTerm] = useState('')
  const [facilityFilter, setFacilityFilter] = useState<'all' | 'active' | 'inactive'>('all')
  const [selectedRepsForAssignment, setSelectedRepsForAssignment] = useState<Set<number>>(new Set())
  const [repsWithStatus, setRepsWithStatus] = useState<RepWithStatus[]>([])
  const [repAssignmentLoading, _setRepAssignmentLoading] = useState(false)
  const [editingTransferFacility, setEditingTransferFacility] = useState<string | null>(null)
  const [transferNumberInput, setTransferNumberInput] = useState('')
  const [savingTransferNumber, setSavingTransferNumber] = useState(false)

  // History Tab State
  const [historyData, setHistoryData] = useState<any[]>([])
  const [historyTotal, setHistoryTotal] = useState(0)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historySearchTerm, setHistorySearchTerm] = useState('')
  const [historyOutcomeFilter, setHistoryOutcomeFilter] = useState<string>('all')
  const [historyFacilityFilter, setHistoryFacilityFilter] = useState<string>('all')

  // Search Tab State (available to ALL reps)
  const [searchLeads, setSearchLeads] = useState<any[]>([])
  const [searchTotal, setSearchTotal] = useState(0)
  const [searchLoading, setSearchLoading] = useState(false)
  const [searchQuery, setSearchQuery] = useState('')
  const [searchOffset, setSearchOffset] = useState(0)
  const searchLimit = 50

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

  // Comprehensive Claim Modal state
  const [claimModalData, setClaimModalData] = useState<ClaimModalData | null>(null)
  const [isCallActive, setIsCallActive] = useState(false)
  const [decisionSubmitted, setDecisionSubmitted] = useState(false)
  const [lastDecisionType, setLastDecisionType] = useState<'claim' | 'keep_in_dialer' | null>(null)
  const [disconnectReason, setDisconnectReason] = useState<string | null>(null)
  // Ref mirror of claimModalData so long-lived WebSocket handlers can read
  // the current value without being subject to stale-closure bugs (the
  // ws.onmessage handler is set up once at mount and would otherwise read
  // whatever claimModalData was at that time — always null).
  const claimModalDataRef = useRef<ClaimModalData | null>(null)
  useEffect(() => {
    claimModalDataRef.current = claimModalData
  }, [claimModalData])

  // Mirror the claim/call state into ActiveCallContext so the global
  // <MiniCallBar/> and the portaled claim modal can render off-route.
  // We depend on the *stable setter* (referentially constant across
  // renders) so this effect only re-fires when the state we publish
  // actually changes — not every time some other piece of context
  // state changes.
  const { setClaimModalData: pubClaimModalData } = activeCall
  useEffect(() => {
    // The context's ClaimModalData is a structural subset of the local
    // shape (it carries the fields global surfaces — MiniCallBar, the
    // portaled modal — care about). The local shape adds salesforce_*,
    // transfer_to_number, from_number, etc. Cast to the published
    // narrower type; runtime is identical.
    pubClaimModalData(claimModalData as Parameters<typeof pubClaimModalData>[0])
  }, [claimModalData, pubClaimModalData])

  const { setIsCallActive: pubIsCallActive } = activeCall
  useEffect(() => {
    pubIsCallActive(isCallActive)
  }, [isCallActive, pubIsCallActive])

  const { setDisconnectReason: pubDisconnectReason } = activeCall
  useEffect(() => {
    pubDisconnectReason(disconnectReason)
  }, [disconnectReason, pubDisconnectReason])

  // Publish a flag derived from the Twilio Device's call presence so
  // surfaces can know "audio is up" even before the claim modal payload
  // arrives (a small but real window during transferred calls).
  const { setHasTwilioCall: pubHasTwilioCall } = activeCall
  useEffect(() => {
    pubHasTwilioCall(!!twilioDevice?.activeCall)
  }, [twilioDevice?.activeCall, pubHasTwilioCall])

  // Full-unmount cleanup. The PersistentDialerHost keeps AutoDialer
  // mounted across navigation, so this only fires on logout / app
  // teardown — at which point we want every global surface to reflect
  // "no call" immediately.
  useEffect(() => {
    return () => {
      pubClaimModalData(null)
      pubIsCallActive(false)
      pubDisconnectReason(null)
      pubHasTwilioCall(false)
      activeCall.setIsSubmittingDecision(false)
      activeCall.setClaimModalMinimized(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    dialerStateRef.current = dialerState
  }, [dialerState])

  // Stall detection — tracks if dialer stopped unexpectedly
  const [dialerStalled, setDialerStalled] = useState(false)
  const prevDialerStatusRef = useRef<string | null>(null)
  const intentionalStopRef = useRef(false)

  // Salesforce integration state
  const [salesforceStatuses, setSalesforceStatuses] = useState<Array<{value: string; label: string}>>([])
  const [salesforceDispositions, setSalesforceDispositions] = useState<Array<{value: string; label: string}>>([])
  const [salesforceConnected, setSalesforceConnected] = useState(false)
  const [selectedSalesforceStatus, setSelectedSalesforceStatus] = useState<string>('')
  const [selectedSalesforceDisposition, setSelectedSalesforceDisposition] = useState<string>('')
  const [callLogNotes, setCallLogNotes] = useState<string>('')
  // Whether the rep wants Salesforce Lead.OwnerId reassigned to them when
  // they submit their decision. Off by default — opt-in only.
  const [assignOwner, setAssignOwner] = useState<boolean>(false)

  // Claim-modal submission flow.
  //   isSubmittingDecision blocks the buttons + shows a spinner.
  //   submissionResult holds the per-field SF sync results returned from
  //   the backend so the modal can warn the rep about partial failures
  //   before closing.
  // Flow:
  //   1. Rep clicks Claim Lead / Keep in Dialer
  //   2. We POST and *wait*
  //   3. If any SF field sync failed, surface a banner and stop auto-close
  //      so the rep can choose to retry or close anyway.
  //   4. Otherwise → close as before
  const [isSubmittingDecision, setIsSubmittingDecision] = useState(false)
  const [submissionResult, setSubmissionResult] = useState<{
    decision: 'claim' | 'keep_in_dialer'
    sync_results: {
      keep_in_dialer: 'ok' | 'failed' | 'skipped'
      status: 'ok' | 'failed' | 'skipped'
      disposition: 'ok' | 'failed' | 'skipped'
      task: 'ok' | 'failed' | 'skipped'
      owner: 'ok' | 'failed' | 'skipped'
    }
    // Reserved for future per-field detail; kept in shape so the backend
    // response can deserialize cleanly even if unused by the modal today.
    notes_detail: Record<string, unknown>
  } | null>(null)

  // Reports Tab State (rep_admin only)
  const [reportSubTab, setReportSubTab] = useState<ReportsSubTab>('overview')
  const [reportLoading, setReportLoading] = useState(false)
  const [reportStartDate, setReportStartDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [reportEndDate, setReportEndDate] = useState(() => new Date().toISOString().slice(0, 10))
  const [reportSummary, setReportSummary] = useState<ReportSummary | null>(null)
  const [reportTrends, setReportTrends] = useState<DailyTrendEntry[]>([])
  const [repLeaderboard, setRepLeaderboard] = useState<RepLeaderboardEntry[]>([])
  const [facilityBreakdown, setFacilityBreakdown] = useState<FacilityBreakdownEntry[]>([])
  const [hourlyHeatmap, setHourlyHeatmap] = useState<HourlyHeatmapEntry[]>([])
  const [leadFunnel, setLeadFunnel] = useState<LeadFunnel | null>(null)
  const [outcomeDistribution, setOutcomeDistribution] = useState<OutcomeDistribution | null>(null)
  const [stateBreakdown, setStateBreakdown] = useState<StateBreakdownEntry[]>([])
  const [reportSortCol, setReportSortCol] = useState<string>('total_calls')
  const [reportSortAsc, setReportSortAsc] = useState(false)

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

  // Close cheat sheet dropdown when clicking outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      const target = e.target as HTMLElement
      if (showCheatSheetDropdown && !target.closest('[data-cheatsheet-dropdown]')) {
        setShowCheatSheetDropdown(false)
      }
    }
    document.addEventListener('click', handleClickOutside)
    return () => document.removeEventListener('click', handleClickOutside)
  }, [showCheatSheetDropdown])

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

  // Standalone mode: Play sound when Twilio Device call connects/disconnects
  const prevTwilioCallRef = useRef<boolean>(false)
  useEffect(() => {
    if (!isStandaloneMode) return
    const hasCall = !!twilioDevice?.activeCall
    if (hasCall && !prevTwilioCallRef.current) {
      // Call just connected — play connect sound
      playSound('connect')
    } else if (!hasCall && prevTwilioCallRef.current) {
      // Call just ended — play end sound
      playSound('end')
    }
    prevTwilioCallRef.current = hasCall
  }, [twilioDevice?.activeCall, isStandaloneMode, playSound])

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

  // Separate ref for leads fetching to allow independent polling
  const isFetchingLeadsRef = useRef(false)

  // Self-healing state recovery for the claim modal.
  // Fired on WS open (first connect + every reconnect) and whenever the
  // status poll sees a bridged call without an open modal. If the server
  // thinks the rep has a bridged call awaiting decision, open the modal —
  // even if the original call_transferred WS event was never delivered
  // (zombie socket, pub/sub drop, cross-instance race).
  // No-op when a modal is already open so we don't clobber rep input.
  const recoverClaimStateIfPending = useCallback(async () => {
    try {
      const token = authApi.getToken()
      if (!token) return
      const resp = await fetch(`${API_BASE_URL}/auto-dialer/my/claim-state`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!resp.ok) return
      const payload = await resp.json()
      if (!payload.pending || !payload.claim_modal_data) return

      // Guard: don't overwrite a modal the rep is already working in.
      if (claimModalDataRef.current) {
        console.log('[claim-state] Recovery: modal already open, skipping')
        return
      }

      const data = payload.claim_modal_data
      console.log('[claim-state] Recovery: restoring missed claim modal', data)
      setClaimModalData({
        lead_id: data.lead_id,
        call_sid: data.call_sid,
        lead_name: data.lead_name,
        lead_phone: data.lead_phone,
        lead_state: data.lead_state,
        facility_name: data.facility_name,
        campaign_name: data.campaign_name,
        ad_name: data.ad_name,
        form_name: data.form_name,
        form_responses: data.form_responses,
        attempts: data.attempts || 0,
        last_outcome: data.last_outcome,
        agent_id: data.agent_id,
        agent_name: data.agent_name,
        transfer_to_number: data.transfer_to_number,
        timestamp: new Date().toISOString(),
        salesforce_lead_id: data.salesforce_lead_id || null,
        salesforce_instance_url: data.salesforce_instance_url || null,
        from_number: data.from_number || null,
      })
      setIsCallActive(true)
      setDecisionSubmitted(false)
      setDisconnectReason(null)
      setSelectedSalesforceStatus('')
      setSelectedSalesforceDisposition('')
      setCallLogNotes('')
      setAssignOwner(false)
      setSubmissionResult(null)
      setIsSubmittingDecision(false)
    } catch (err) {
      console.warn('[claim-state] Recovery failed:', err)
    }
  }, [])

  // Fast poll: status + calls (every 5 seconds)
  const fetchStatus = useCallback(async () => {
    // Skip polling when tab is hidden — no point updating invisible UI
    if (!isTabVisibleRef.current) return
    // Prevent overlapping requests (causes ERR_INSUFFICIENT_RESOURCES)
    if (isFetchingRef.current) return
    isFetchingRef.current = true

    try {
      const authHeaders = getAuthHeaders()
      // Only fetch status, calls, and config - NOT leads (leads are slow)
      const [stateRes, callsRes, configRes] = await Promise.all([
        apiFetch(`${API_BASE_URL}/auto-dialer/my/status`, { headers: authHeaders }),
        apiFetch(`${API_BASE_URL}/auto-dialer/my/calls?limit=30`, { headers: authHeaders }),
        apiFetch(`${API_BASE_URL}/auto-dialer/my/config`, { headers: authHeaders }),
      ])

      if (stateRes.ok) {
        const state = await stateRes.json()
        setDialerState(state)
        // /my/status round-tripped — connection is healthy, reset failure tracker
        consecutiveStatusFailuresRef.current = 0
        if (connectionLost) setConnectionLost(false)
      } else {
        // Non-2xx counts as a failure (auth lapsed, 5xx, etc). The backend
        // CLIENT_STALL recovery only fires after 75s of no /my/status hits;
        // surface a banner so the rep knows the dialer state on screen is
        // stale and the stop button won't reach the server.
        consecutiveStatusFailuresRef.current += 1
        if (consecutiveStatusFailuresRef.current >= 2 && dialerStateRef.current?.status === 'running') {
          setConnectionLost(true)
        }
      }
      // Leads are fetched separately via fetchLeads() on a slower interval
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

        // Safety net: if the poll shows a bridged call but the claim modal
        // isn't open, the live call_transferred WS event was missed. Ask the
        // server for the recovery payload. Throttled to once per 10s so we
        // don't hammer the endpoint during a long-lived bridged call.
        const hasBridgedCall = activeCallsList.some(
          (c: DialerCall) => c.status === 'answered' || c.status === 'in-progress'
        )
        if (hasBridgedCall && !claimModalDataRef.current) {
          const now = Date.now()
          if (now - lastClaimRecoveryAtRef.current > 10_000) {
            lastClaimRecoveryAtRef.current = now
            recoverClaimStateIfPending()
          }
        }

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
      // Network/abort during a running session: count as a failure so the
      // banner surfaces if the connection actually stays down.
      consecutiveStatusFailuresRef.current += 1
      if (consecutiveStatusFailuresRef.current >= 2 && dialerStateRef.current?.status === 'running') {
        setConnectionLost(true)
      }
    } finally {
      setLoading(false)
      isFetchingRef.current = false
    }
  }, [currentCall?.id, addActivity, playSound, recentCalls, error])

  // Clear stale call state on initial page load ONLY
  // Runs once after first status fetch. Prevents reps from getting stuck on
  // "YOUR ACTIVE CALL" banner from previous sessions.
  const staleCheckDone = useRef(false)
  useEffect(() => {
    // Only run once, after we have initial data, and only if dialer is stopped
    if (staleCheckDone.current) return
    if (!dialerState) return // Still loading
    staleCheckDone.current = true

    if (isStandaloneMode && dialerState.status === 'stopped' && activeCalls.length > 0 && !twilioDevice?.activeCall) {
      apiFetch(`${API_BASE_URL}/auto-dialer/my/hangup`, {
        method: 'POST',
        headers: getAuthHeaders(),
      }).then(() => {
        setActiveCalls([])
        setClaimModalData(null)
        setTransferredCallNotification(null)
        setIsCallActive(false)
      }).catch(() => {})
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dialerState])

  useEffect(() => {
    fetchStatus()
    // Adaptive polling: 10s when dialer is actively running (needs faster state sync),
    // 30s when paused/stopped (WebSocket handles real-time events, polling is fallback).
    // Previously 5s for all states which was unnecessarily aggressive (720 req/hr per user).
    const pollInterval = (dialerState?.status === 'running') ? 10000 : 30000
    // Delay polling start by 3s so initial page load can reach networkidle.
    const startPollingTimeout = setTimeout(() => {
      statusIntervalRef.current = setInterval(fetchStatus, pollInterval)
    }, 3000)
    return () => {
      clearTimeout(startPollingTimeout)
      if (statusIntervalRef.current) clearInterval(statusIntervalRef.current)
    }
  }, [fetchStatus, dialerState?.status])

  // Send a best-effort stop signal when the tab is being torn down. The
  // backend also has a 120s client-heartbeat watchdog as a safety net, but
  // pagehide gives us an instant clean shutdown when the user closes the tab,
  // closes the browser, or navigates away. Only fires when the dialer is
  // actually running — pagehide on a stopped session is a no-op.
  useEffect(() => {
    const handler = () => {
      if (dialerState?.status !== 'running') return
      const token = authApi.getToken()
      if (!token) return
      // fetch with keepalive lets the request survive page teardown and
      // (unlike navigator.sendBeacon) supports the Authorization header.
      try {
        fetch(`${API_BASE_URL}/auto-dialer/my/stop`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
          keepalive: true,
        })
      } catch {}
    }
    window.addEventListener('pagehide', handler)
    return () => window.removeEventListener('pagehide', handler)
  }, [dialerState?.status])

  // Slow poll: leads from database (every 15 seconds - leads don't change often)
  // Fetches leads for the selected age group to ensure we get the right leads
  const fetchLeads = useCallback(async () => {
    if (!isTabVisibleRef.current) return
    if (isFetchingLeadsRef.current) return
    isFetchingLeadsRef.current = true

    try {
      const authHeaders = getAuthHeaders()
      // Pass age_group to get leads specifically for the selected group(s)
      // Supports comma-separated multi-select
      const ageGroupParam = !selectedAgeGroups.includes('all') ? `&age_group=${selectedAgeGroups.join(',')}` : ''
      const queueRes = await apiFetch(`${API_BASE_URL}/power-dialer-leads/?limit=1000${ageGroupParam}`, { headers: authHeaders })

      if (queueRes.ok) {
        const dbLeads = await queueRes.json()

        // Convert database leads to dialer format
        const leads = (Array.isArray(dbLeads) ? dbLeads : []).map((lead: any) => ({
          id: lead.id?.toString() || 'unknown',
          phone_number: lead.phone_number,
          name: lead.full_name || undefined,
          state: lead.state || undefined,
          source: 'database',
          account_name: lead.facility_name || lead.sheet_name,
          status: lead.dialer_status === 'do_not_call' ? 'blocked' : lead.dialer_status,
          attempts: lead.attempts || 0,
          max_attempts: getDynamicMaxAttempts(lead.created_time, lead.created_at),
          attempts_today: lead.attempts_today || 0,
          daily_target: lead.daily_target || 1,
          last_attempt_date: lead.last_attempt_date || undefined,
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
          // Salesforce integration
          salesforce_lead_id: lead.salesforce_lead_id || undefined,
          salesforce_instance_url: lead.salesforce_instance_url || undefined,
          sf_status_override: lead.sf_status_override || undefined,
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
    } catch (err) {
      console.error('Error fetching leads:', err)
    } finally {
      isFetchingLeadsRef.current = false
    }
  }, [selectedAgeGroups])

  useEffect(() => {
    fetchLeads()
    // Poll leads every 15 seconds - they don't change as often as call status
    const interval = setInterval(fetchLeads, 15000)
    return () => clearInterval(interval)
  }, [fetchLeads])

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
    // Unlock the SDK's AudioContext on this gesture. Browsers suspend any
    // AudioContext created before the first user interaction; without this
    // an auto-accepted incoming call plays silence into the rep's ears.
    // This is the most reliable gesture in the dialer flow, so we anchor
    // the unlock here in addition to the page-wide auto-unlock listener.
    twilioDevice?.unlockAudio?.()
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/start`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ config: settingsForm }),
      })
      if (res.ok) {
        fetchStatus()
      } else {
        // Handle error response
        const errorData = await res.json().catch(() => null)
        if (errorData?.detail?.error === 'NO_FACILITIES_ASSIGNED') {
          toast.error(
            errorData.detail.suggestion || 'No facilities assigned. Please contact your administrator to assign facilities to your account.'
          )
        } else {
          const message = typeof errorData?.detail === 'string'
            ? errorData.detail
            : errorData?.detail?.message || 'Failed to start dialer'
          toast.error(message)
        }
      }
    } catch (err) {
      console.error('Error starting dialer:', err)
      toast.error('Failed to start dialer. Please try again.')
    }
  }

  const handleStop = async () => {
    // Mark as intentional so stall detection doesn't show "connection lost"
    intentionalStopRef.current = true
    // Disconnect WS before state change to avoid "closed before established" error
    disconnectRepWebSocket()
    // Optimistic update
    setDialerState(prev => prev ? { ...prev, status: 'stopped' as any, is_paused: false } : prev)
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/stop`, {
        method: 'POST',
        headers: getAuthHeaders()
      })
      if (res.ok) {
        const state = await res.json()
        setDialerState(state)
      } else {
        fetchStatus() // Revert on failure
      }
    } catch (err) {
      console.error('Error stopping dialer:', err)
      fetchStatus() // Revert on error
    }
  }

  const handlePauseToggle = async () => {
    // Capture desired state BEFORE async work to avoid stale reads
    const shouldPause = !dialerState?.is_paused
    // Optimistic update — immediately reflect in UI
    setDialerState(prev => prev ? {
      ...prev,
      is_paused: shouldPause,
      status: (shouldPause ? 'paused' : 'running') as any,
    } : prev)
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/pause`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ paused: shouldPause }),
      })
      if (res.ok) {
        // Read authoritative state from response body
        const state = await res.json()
        setDialerState(state)
      } else {
        fetchStatus() // Revert on failure
      }
    } catch (err) {
      console.error('Error toggling pause:', err)
      fetchStatus() // Revert on error
    }
  }

  const handleRepAvailabilityToggle = async () => {
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/available`, {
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
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/queue`, {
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

      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/import/sheets`, {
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

      const res = await apiFetch(`${API_BASE_URL}/crm/leads?${params}`, {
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
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/queue`, {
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

  // Fetch Salesforce lead statuses (for claim modal dropdown)
  const fetchSalesforceStatuses = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/salesforce-lead-statuses`, {
        headers: getAuthHeaders()
      })

      if (res.ok) {
        const data = await res.json()
        setSalesforceStatuses(data.statuses || [])
        setSalesforceConnected(data.connected || false)
      }
    } catch (err) {
      console.error('Error fetching Salesforce statuses:', err)
      setSalesforceConnected(false)
    }
  }, [getAuthHeaders])

  // Fetch Salesforce Disposition__c picklist (for claim modal dropdown).
  // Separate endpoint from Lead Status — different SF field, different
  // picklist, same Redis-cached + rate-limited treatment on the backend.
  const fetchSalesforceDispositions = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/salesforce-dispositions`, {
        headers: getAuthHeaders()
      })

      if (res.ok) {
        const data = await res.json()
        setSalesforceDispositions(data.dispositions || [])
      }
    } catch (err) {
      console.error('Error fetching Salesforce dispositions:', err)
    }
  }, [getAuthHeaders])

  // Fetch Salesforce statuses + dispositions when claim modal opens
  useEffect(() => {
    if (claimModalData && !decisionSubmitted) {
      fetchSalesforceStatuses()
      fetchSalesforceDispositions()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [claimModalData, decisionSubmitted])

  // Fetch reps from database
  const fetchReps = async () => {
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/reps`, {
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

  const fetchAgeGroupStats = async (force = false) => {
    if (!force && !isTabVisibleRef.current) return
    try {
      const response = await apiFetch(`${API_BASE_URL}/auto-dialer/my/age-group-stats`, {
        headers: getAuthHeaders()
      })
      const data = await response.json()
      setAgeGroupStats(data.stats || {})
    } catch (error) {
      console.error('Failed to fetch age group stats:', error)
    }
  }

  const toggleAgeGroup = async (ageGroup: string) => {
    let newGroups: string[]

    if (ageGroup === 'all') {
      // "All" toggles between all and none
      newGroups = ['all']
    } else {
      // Toggle individual group in/out
      const current = selectedAgeGroups.filter(g => g !== 'all')
      if (current.includes(ageGroup)) {
        // Remove it — if nothing left, revert to 'all'
        const remaining = current.filter(g => g !== ageGroup)
        newGroups = remaining.length > 0 ? remaining : ['all']
      } else {
        // Add it
        newGroups = [...current, ageGroup]
      }
      // If all 4 individual groups selected, simplify to 'all'
      const allIndividual = ['new', 'recent', 'stale']
      if (allIndividual.every(g => newGroups.includes(g))) {
        newGroups = ['all']
      }
    }

    try {
      await apiFetch(`${API_BASE_URL}/auto-dialer/my/age-group`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ age_groups: newGroups })
      })
      setSelectedAgeGroups(newGroups)
      // Force immediate lead re-fetch (bypass debounce/ref guard)
      isFetchingLeadsRef.current = false
    } catch (error) {
      console.error('Failed to set age groups:', error)
    }
  }

  const submitLeadDecision = async (decision: 'claim' | 'keep_in_dialer') => {
    if (!pendingDecisionLead) return
    try {
      await apiFetch(`${API_BASE_URL}/auto-dialer/my/lead-decision`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ lead_id: pendingDecisionLead.id, decision })
      })
      setShowDecisionModal(false)
      setPendingDecisionLead(null)
    } catch (error) {
      console.error('Failed to submit decision:', error)
    }
  }

  // Handle claim decision from comprehensive Claim Modal.
  //
  // Behavior change (2026-04-27): we now wait for the backend response and
  // inspect per-field SF sync results before auto-closing the modal. If any
  // user-submitted field failed (notes too long is the common one), show a
  // banner and keep the modal open so the rep can fix it. Status/disposition
  // updates that already succeeded are not re-sent on retry.
  const handleClaimDecision = async (decision: 'claim' | 'keep_in_dialer') => {
    console.log('handleClaimDecision called with:', decision, 'claimModalData:', claimModalData)

    if (!claimModalData?.lead_id) {
      // No lead context — close immediately. This is the stale-modal path.
      setClaimModalData(null)
      setTransferPanelOpen(false)
      return
    }

    // Disconnect audio immediately — the call should always end when the rep
    // commits a decision, even if the SF sync ends up partial.
    if (twilioDevice?.activeCall) twilioDevice.disconnectCall()
    setIsCallActive(false)
    setIsSubmittingDecision(true)
    setSubmissionResult(null)

    let response: Response | null = null
    try {
      response = await apiFetch(`${API_BASE_URL}/auto-dialer/my/lead-decision`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({
          lead_id: claimModalData.lead_id,
          decision: decision,
          salesforce_status: selectedSalesforceStatus || undefined,
          salesforce_disposition: selectedSalesforceDisposition || undefined,
          call_log_notes: callLogNotes || undefined,
          assign_owner: assignOwner,
        })
      })
    } catch (err) {
      console.error('Decision submission failed:', err)
      setIsSubmittingDecision(false)
      toast.error('Failed to reach the server. Try again.')
      return
    }

    // Best-effort hangup so Redis state cleans up regardless of SF outcome.
    try {
      await apiFetch(`${API_BASE_URL}/auto-dialer/my/hangup`, {
        method: 'POST',
        headers: getAuthHeaders(),
      })
    } catch {}

    if (!response.ok) {
      setIsSubmittingDecision(false)
      toast.error(`Decision failed (${response.status}). Try again.`)
      return
    }

    const body = await response.json().catch(() => null)
    setIsSubmittingDecision(false)

    const syncResults = body?.sync_results ?? {}
    const notesDetail = body?.notes_detail ?? {}

    const anyFieldFailed =
      syncResults.status === 'failed' ||
      syncResults.disposition === 'failed' ||
      syncResults.task === 'failed' ||
      syncResults.owner === 'failed'

    // Surface partial Salesforce failures so the rep knows what didn't sync
    // (status/disposition/task/owner). Fields that did sync stay in SF —
    // we don't re-send on retry.
    if (anyFieldFailed) {
      setSubmissionResult({
        decision,
        sync_results: syncResults,
        notes_detail: notesDetail,
      })
      return
    }

    // Full success — close as before.
    setDecisionSubmitted(true)
    setLastDecisionType(decision)
    toast.success(decision === 'claim' ? 'Lead claimed - removed from dialer' : 'Lead kept in dialer for future calls')
    setTimeout(() => {
      setClaimModalData(null)
      setDecisionSubmitted(false)
      setLastDecisionType(null)
      setTransferPanelOpen(false)
      setSubmissionResult(null)
    }, 1500)
  }

  // Rep chose "Close anyway" on the partial-failure banner — accept that
  // some sync(s) didn't land and close the modal. Fields that DID succeed
  // remain in Salesforce.
  const handleCloseAfterPartialFailure = () => {
    if (!submissionResult) return
    const decision = submissionResult.decision
    setDecisionSubmitted(true)
    setLastDecisionType(decision)
    setSubmissionResult(null)
    setTimeout(() => {
      setClaimModalData(null)
      setDecisionSubmitted(false)
      setLastDecisionType(null)
      setTransferPanelOpen(false)
    }, 500)
  }

  // Rep chose "Edit and retry" — return to the form. Fields that already
  // landed in Salesforce won't be re-sent (the modal renders them read-only
  // when they're already "ok" in sync_results).
  const handleEditNotesAndRetry = () => {
    setSubmissionResult(null)
  }

  // Hang up the active call from anywhere in the app (mini call bar, etc.).
  // Mirrors the inline hangup button in the dialer page: drops Twilio audio
  // first, then asks the backend to terminate the parent call + clear Redis
  // state. Always flips isCallActive false so the UI updates regardless of
  // backend outcome. The claim modal stays open (or re-opens — the rep must
  // disposition the lead before it dismisses).
  //
  // Stable across renders: we read twilioDevice via a ref kept in sync
  // by the effect below. This avoids re-registering the handler with
  // ActiveCallContext every time twilioDevice changes (which happens
  // when call state inside Twilio changes), which previously left a
  // window where the handler slot was briefly cleared by the cleanup.
  const twilioDeviceRef = useRef(twilioDevice)
  useEffect(() => {
    twilioDeviceRef.current = twilioDevice
  }, [twilioDevice])

  const { setClaimModalMinimized: pubMinimized } = activeCall
  const handleGlobalHangup = useCallback(async () => {
    const td = twilioDeviceRef.current
    if (td?.activeCall) td.disconnectCall()
    try {
      const authToken = authApi.getToken()
      await apiFetch(`${API_BASE_URL}/auto-dialer/my/hangup`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(authToken && { Authorization: `Bearer ${authToken}` }),
        },
      })
    } catch (err) {
      console.error('Hangup failed:', err)
    }
    setIsCallActive(false)
    // Force the claim modal open so the rep dispositions before it
    // dismisses — never leak an undispositioned lead. If they had
    // already dismissed it, restore from the ref.
    const stashed = claimModalDataRef.current
    if (stashed) {
      setClaimModalData(stashed)
      pubMinimized(false)
    }
  }, [pubMinimized])

  // Re-open the claim modal for the *current* in-flight call. If the rep
  // dismissed the modal (e.g. clicked outside, hit the Minimize button)
  // we kept the underlying data in claimModalDataRef — restore it so
  // they can re-disposition.
  const handleReopenClaimModal = useCallback(() => {
    const stashed = claimModalDataRef.current
    if (stashed) {
      setClaimModalData(stashed)
      pubMinimized(false)
    }
  }, [pubMinimized])

  // Register hang-up + reopen handlers with ActiveCallContext so global
  // surfaces (mini call bar) can drive them. Both callbacks are stable
  // (empty dep arrays + ref-read for twilioDevice) so this effect only
  // fires on mount/unmount — no flicker where the slot is briefly
  // cleared during a re-registration.
  const { registerHandlers: regCallHandlers } = activeCall
  useEffect(() => {
    return regCallHandlers({
      hangup: handleGlobalHangup,
      reopenClaimModal: handleReopenClaimModal,
    })
  }, [regCallHandlers, handleGlobalHangup, handleReopenClaimModal])

  // =========================================================================
  // Admin Dashboard Functions (rep_admin only)
  // =========================================================================

  // Fetch current user info to check if they're a rep_admin
  const fetchCurrentUser = async () => {
    try {
      const res = await apiFetch(`${API_BASE_URL}/auth/me`, {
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
        apiFetch(`${API_BASE_URL}/auto-dialer/admin/reps/status`, {
          headers: getAuthHeaders()
        }),
        apiFetch(`${API_BASE_URL}/auto-dialer/admin/leads/unassigned`, {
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
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/admin/leads/assign`, {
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

  // =========================================================================
  // Admin Tab Functions (Rep Management)
  // =========================================================================

  // Fetch reps list for admin tab
  const fetchRepsList = async () => {
    setRepsListLoading(true)
    try {
      const reps = await authApi.listReps()
      setRepsList(reps)

      // Calculate admin stats
      const activeReps = reps.filter(r => r.is_active).length

      // Calculate stats from admin data if available
      const totalCallsToday = adminData?.reps.reduce((sum, r) => sum + r.completed_today, 0) || 0
      const totalTransfers = adminData?.reps.reduce((sum, r) => sum + r.transferred_today, 0) || 0
      const conversionRate = totalCallsToday > 0 ? Math.round((totalTransfers / totalCallsToday) * 100) : 0

      setAdminStats({
        totalCallsToday,
        totalLeads: queue.length,
        conversionRate,
        activeReps
      })
    } catch (err) {
      console.error('Error fetching reps list:', err)
      toast.error('Failed to load reps')
    } finally {
      setRepsListLoading(false)
    }
  }

  // Create new rep
  const handleCreateRep = async () => {
    if (!newRepForm.email || !newRepForm.password || !newRepForm.fullName) {
      toast.warning('Please fill in all fields')
      return
    }

    setRepFormLoading(true)
    try {
      await authApi.createRep(newRepForm.email, newRepForm.password, newRepForm.fullName)
      toast.success('Rep created successfully')
      setShowCreateRepModal(false)
      setNewRepForm({ email: '', password: '', fullName: '' })
      fetchRepsList()

      // Add to activity log
      setAdminActivityLogs(prev => [{
        id: `${Date.now()}`,
        time: new Date(),
        action: 'Created Rep',
        user: 'Admin',
        details: `Created new rep: ${newRepForm.fullName} (${newRepForm.email})`
      }, ...prev].slice(0, 50))
    } catch (err: any) {
      toast.error(err.message || 'Failed to create rep')
    } finally {
      setRepFormLoading(false)
    }
  }

  // Update rep
  const handleUpdateRep = async () => {
    if (!editingRep) return

    setRepFormLoading(true)
    try {
      const updates: { full_name?: string; is_active?: boolean; password?: string } = {}
      if (editRepForm.fullName && editRepForm.fullName !== editingRep.full_name) {
        updates.full_name = editRepForm.fullName
      }
      if (editRepForm.isActive !== editingRep.is_active) {
        updates.is_active = editRepForm.isActive
      }
      if (editRepForm.password) {
        updates.password = editRepForm.password
      }

      await authApi.updateRep(editingRep.id, updates)
      toast.success('Rep updated successfully')
      setShowEditRepModal(false)
      setEditingRep(null)
      setEditRepForm({ fullName: '', password: '', isActive: true })
      fetchRepsList()

      // Add to activity log
      setAdminActivityLogs(prev => [{
        id: `${Date.now()}`,
        time: new Date(),
        action: 'Updated Rep',
        user: 'Admin',
        details: `Updated rep: ${editingRep.full_name || editingRep.email}`
      }, ...prev].slice(0, 50))
    } catch (err: any) {
      toast.error(err.message || 'Failed to update rep')
    } finally {
      setRepFormLoading(false)
    }
  }

  // Delete rep
  const handleDeleteRep = async (rep: RepAccount) => {
    if (!confirm(`Are you sure you want to delete ${rep.full_name || rep.email}? This action cannot be undone.`)) {
      return
    }

    try {
      await authApi.deleteRep(rep.id)
      toast.success('Rep deleted successfully')
      fetchRepsList()

      // Add to activity log
      setAdminActivityLogs(prev => [{
        id: `${Date.now()}`,
        time: new Date(),
        action: 'Deleted Rep',
        user: 'Admin',
        details: `Deleted rep: ${rep.full_name || rep.email}`
      }, ...prev].slice(0, 50))
    } catch (err: any) {
      toast.error(err.message || 'Failed to delete rep')
    }
  }

  // Toggle rep active status
  const handleToggleRepActive = async (rep: RepAccount) => {
    try {
      await authApi.updateRep(rep.id, { is_active: !rep.is_active })
      toast.success(`Rep ${rep.is_active ? 'deactivated' : 'activated'}`)
      fetchRepsList()

      // Add to activity log
      setAdminActivityLogs(prev => [{
        id: `${Date.now()}`,
        time: new Date(),
        action: rep.is_active ? 'Deactivated Rep' : 'Activated Rep',
        user: 'Admin',
        details: `${rep.is_active ? 'Deactivated' : 'Activated'} rep: ${rep.full_name || rep.email}`
      }, ...prev].slice(0, 50))
    } catch (err: any) {
      toast.error(err.message || 'Failed to update rep status')
    }
  }

  // Open edit rep modal
  const openEditRepModal = (rep: RepAccount) => {
    setEditingRep(rep)
    setEditRepForm({
      fullName: rep.full_name || '',
      password: '',
      isActive: rep.is_active
    })
    setShowEditRepModal(true)
  }

  // Save CTM queue number for a rep
  const saveRepCtmNumber = async (repId: number) => {
    setCtmSaving(true)
    try {
      const token = localStorage.getItem('token')
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/admin/reps/${repId}/ctm-number`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ ctm_queue_number: ctmNumberInput || null }),
      })
      if (!res.ok) throw new Error('Failed to update CTM number')
      toast.success('CTM number updated')
      setEditingCtmRepId(null)
      setCtmNumberInput('')
      await fetchAdminDashboard()
    } catch (err: any) {
      toast.error(err.message || 'Error updating CTM number')
    } finally {
      setCtmSaving(false)
    }
  }

  // Handle tab change
  const handleTabChange = async (tab: AutoDialerTabType) => {
    setActiveTab(tab)

    if (tab === 'admin') {
      await fetchRepsList()
      await fetchAdminDashboard()
      connectAdminWebSocket()
    } else if (tab === 'facilities') {
      await fetchFacilitiesData()
      await fetchReps()
    } else if (tab === 'reports') {
      await loadReportData(reportStartDate, reportEndDate, 'overview')
    }
  }

  // ---- Reports Data Loading ----
  const loadReportData = async (start: string, end: string, subTab?: ReportsSubTab) => {
    const tab = subTab || reportSubTab
    setReportLoading(true)
    try {
      if (tab === 'overview') {
        const [summary, trends, outcomes, hourly, states] = await Promise.all([
          fetchReportSummary(start, end),
          fetchDailyTrends(start, end),
          fetchOutcomeDistribution(start, end),
          fetchHourlyHeatmap(start, end),
          fetchStateBreakdown(start, end),
        ])
        setReportSummary(summary)
        setReportTrends(trends)
        setOutcomeDistribution(outcomes)
        setHourlyHeatmap(hourly)
        setStateBreakdown(states)
      } else if (tab === 'reps') {
        const lb = await fetchRepLeaderboard(start, end)
        setRepLeaderboard(lb)
      } else if (tab === 'facilities') {
        const fb = await fetchFacilityBreakdown(start, end)
        setFacilityBreakdown(fb)
      } else if (tab === 'leads') {
        const fn = await fetchLeadFunnel(start, end)
        setLeadFunnel(fn)
      }
    } catch (err: any) {
      console.error('[Reports] Error loading data:', err)
    } finally {
      setReportLoading(false)
    }
  }

  const handleReportDateChange = (start: string, end: string) => {
    setReportStartDate(start)
    setReportEndDate(end)
    loadReportData(start, end)
  }

  const handleReportSubTabChange = (tab: ReportsSubTab) => {
    setReportSubTab(tab)
    loadReportData(reportStartDate, reportEndDate, tab)
  }

  const handleReportSort = (col: string) => {
    if (reportSortCol === col) {
      setReportSortAsc(!reportSortAsc)
    } else {
      setReportSortCol(col)
      setReportSortAsc(false)
    }
  }

  const sortedLeaderboard = useMemo(() => {
    const sorted = [...repLeaderboard]
    sorted.sort((a, b) => {
      const av = (a as any)[reportSortCol] ?? 0
      const bv = (b as any)[reportSortCol] ?? 0
      return reportSortAsc ? av - bv : bv - av
    })
    return sorted
  }, [repLeaderboard, reportSortCol, reportSortAsc])

  // Connect to rep WebSocket for real-time call notifications
  const connectRepWebSocket = () => {
    // Don't reconnect if already connected or connecting
    if (repWsRef.current && (repWsRef.current.readyState === WebSocket.OPEN || repWsRef.current.readyState === WebSocket.CONNECTING)) {
      return
    }

    wsIntentionalClose.current = false
    const token = authApi.getToken()
    if (!token) return

    const wsUrl = `${API_BASE_URL.replace('http', 'ws')}/rep/ws/calls?token=${token}`

    try {
      const ws = new WebSocket(wsUrl)
      // Assign ref immediately so disconnect can find it, and so stale
      // onclose handlers from a previous socket can detect they are outdated.
      repWsRef.current = ws

      ws.onopen = () => {
        console.log('Rep WebSocket connected for call notifications')
        wsReconnectAttempts.current = 0
        lastWsMessageAtRef.current = Date.now()
        // Self-heal: if the server has a bridged call awaiting decision,
        // pop the claim modal now. Covers the case where the call_transferred
        // event fired while the WS was zombied or dropped by pub/sub.
        // Runs on first connect AND every reconnect.
        recoverClaimStateIfPending()
      }

      ws.onmessage = (event) => {
        // Reset the watchdog on EVERY message (including heartbeats) so a
        // healthy socket never trips the zombie check.
        lastWsMessageAtRef.current = Date.now()
        const data = JSON.parse(event.data)

        if (data.type === 'call_transferred') {
          console.log('Call transferred notification:', data)
          // Show comprehensive claim modal with all lead data
          setClaimModalData({
            lead_id: data.lead_id,
            call_sid: data.call_sid,
            lead_name: data.lead_name,
            lead_phone: data.lead_phone,
            lead_state: data.lead_state,
            facility_name: data.facility_name,
            campaign_name: data.campaign_name,
            ad_name: data.ad_name,
            form_name: data.form_name,
            form_responses: data.form_responses,
            attempts: data.attempts || 0,
            last_outcome: data.last_outcome,
            agent_id: data.agent_id,
            agent_name: data.agent_name,
            transfer_to_number: data.transfer_to_number,
            timestamp: new Date().toISOString(),
            salesforce_lead_id: data.salesforce_lead_id || null,
            salesforce_instance_url: data.salesforce_instance_url || null,
            from_number: data.from_number || null,
          })
          setIsCallActive(true)
          setDecisionSubmitted(false)
          setDisconnectReason(null)
          // Reset Salesforce form fields
          setSelectedSalesforceStatus('')
          setSelectedSalesforceDisposition('')
          setCallLogNotes('')
          setAssignOwner(false)
          setSubmissionResult(null)
          setIsSubmittingDecision(false)
          // Play sound for connected call
          playSound('connect')
          // Add to activity feed
          addActivity(
            `INCOMING: ${data.lead_name || 'Unknown'} from ${data.facility_name || 'Unknown Facility'}`,
            'connected',
            data.lead_phone
          )
        }

        if (data.type === 'call_dialing') {
          console.log('Call dialing notification:', data)
          // Immediately add to activeCalls so dialing banner shows without waiting for poll
          const dialingCall: DialerCall = {
            id: data.call_sid,
            call_sid: data.call_sid,
            to_number: data.lead_phone,
            lead_name: data.lead_name,
            lead_id: '',
            from_number: '',
            status: 'dialing',
            account_name: data.facility_name,
            created_at: data.timestamp,
          }
          setActiveCalls(prev => [...prev.filter(c => c.call_sid !== data.call_sid), dialingCall])
          setSelectedCallId(data.call_sid)
          addActivity(`Dialing ${formatPhoneDisplay(data.lead_phone)}...`, 'dialing', data.lead_phone)
          playSound('ring')
          // Trigger immediate poll to get full call data from backend
          fetchStatus()
        }

        if (data.type === 'call_ended') {
          console.log('Call ended notification:', data)
          // Remove from activeCalls immediately
          setActiveCalls(prev => prev.filter(c => c.call_sid !== data.call_sid))
          // If this is the call in the claim modal, mark it as ended.
          // Read from ref (not closure) — this handler is set up once at mount
          // so closure-captured state is stale after the first call.
          const currentModal = claimModalDataRef.current
          if (currentModal && currentModal.call_sid === data.call_sid) {
            setIsCallActive(false)
            // Show disconnect reason banner if provided
            if (data.reason) {
              setDisconnectReason(data.reason)
              // Auto-dismiss after 5 seconds
              setTimeout(() => setDisconnectReason(null), 5000)
            }
          }
          // Trigger immediate poll to sync full state
          fetchStatus()
        }

        if (data.type === 'warm_transfer_status') {
          console.log('Warm transfer status:', data.destination_status)
          setWarmTransferDestStatus(data.destination_status || '')
          if (data.destination_status === 'no-answer' || data.destination_status === 'busy' || data.destination_status === 'failed') {
            toast.error(`Destination ${data.destination_status}`)
          } else if (data.destination_status === 'answered' || data.destination_status === 'in-progress') {
            toast.success('Destination answered — introduce the caller')
          }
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
        // Ignore close events from stale sockets that were replaced by a newer connection.
        // Without this guard, a stale onclose can null repWsRef (clobbering the new socket)
        // and trigger an infinite reconnect loop because wsIntentionalClose was already
        // reset to false by the newer connectRepWebSocket() call.
        if (repWsRef.current !== ws) {
          console.log('Rep WebSocket closed (stale socket, ignoring)')
          return
        }
        console.log('Rep WebSocket disconnected')
        repWsRef.current = null
        // Only auto-reconnect if this was an unexpected close (not user clicking Stop)
        if (!wsIntentionalClose.current) {
          const delay = Math.min(3000 * Math.pow(2, wsReconnectAttempts.current), 60000)
          wsReconnectAttempts.current += 1
          console.log(`Rep WebSocket reconnecting in ${delay}ms (attempt ${wsReconnectAttempts.current})`)
          wsReconnectTimer.current = setTimeout(connectRepWebSocket, delay)
        }
      }

      ws.onerror = (err) => {
        // Suppress error logging for stale sockets
        if (repWsRef.current !== ws) return
        console.error('Rep WebSocket error:', err)
      }
    } catch (err) {
      console.error('Failed to connect rep WebSocket:', err)
    }
  }

  // Disconnect rep WebSocket (intentional — suppress auto-reconnect)
  const disconnectRepWebSocket = () => {
    wsIntentionalClose.current = true
    // Cancel any pending reconnect timer from a previous close
    if (wsReconnectTimer.current) {
      clearTimeout(wsReconnectTimer.current)
      wsReconnectTimer.current = null
    }
    if (repWsRef.current) {
      repWsRef.current.close()
      repWsRef.current = null
    }
  }

  // Connect the rep WebSocket for the entire lifetime of the dialer page.
  // Was previously gated on dialer status ('running' || 'paused'), which
  // meant redialing from Recent Calls with the dialer stopped would never
  // receive the call_transferred event and the claim modal would not fire.
  // The WS is cheap to keep open; scoping it to page mount is simpler and
  // covers redial, test calls, and any future ad-hoc dial paths.
  useEffect(() => {
    connectRepWebSocket()

    // Zombie-socket watchdog. Server sends a heartbeat every 30s, so any
    // gap longer than ~45s means the connection is silently dead (onclose
    // does not always fire on zombie TCP connections). Force-close the
    // socket to trigger our reconnect path — the onclose handler handles
    // the backoff from there.
    const WATCHDOG_INTERVAL_MS = 15_000
    const ZOMBIE_THRESHOLD_MS = 45_000
    const watchdog = setInterval(() => {
      const ws = repWsRef.current
      if (!ws || ws.readyState !== WebSocket.OPEN) return
      const gapMs = Date.now() - lastWsMessageAtRef.current
      if (gapMs > ZOMBIE_THRESHOLD_MS) {
        console.warn(
          `[RepWS] Watchdog: no message in ${gapMs}ms — forcing reconnect`
        )
        // Close the zombie — our onclose handler will reconnect with backoff.
        // Do NOT null repWsRef here; the onclose stale-socket guard uses
        // identity comparison to tell the new and old sockets apart.
        try { ws.close() } catch (_) { /* already closed */ }
      }
    }, WATCHDOG_INTERVAL_MS)

    return () => {
      clearInterval(watchdog)
      disconnectRepWebSocket()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Fetch current user on mount to determine role
  useEffect(() => {
    fetchCurrentUser()
  }, [])

  // Pause polling when tab is hidden to reduce backend load
  useEffect(() => {
    const handleVisibilityChange = () => {
      isTabVisibleRef.current = !document.hidden
      if (!document.hidden) {
        // Tab became visible — fetch fresh data immediately
        fetchStatus()
      }
    }
    document.addEventListener('visibilitychange', handleVisibilityChange)
    return () => document.removeEventListener('visibilitychange', handleVisibilityChange)
  }, [fetchStatus])

  // Fetch age group stats on mount and periodically (Phase 5)
  useEffect(() => {
    fetchAgeGroupStats()
    const interval = setInterval(fetchAgeGroupStats, 30000) // Refresh every 30 seconds
    return () => clearInterval(interval)
  }, [])

  // Detect stalled dialer: if status goes from running → stopped without user action
  useEffect(() => {
    const currentStatus = dialerState?.status
    const prevStatus = prevDialerStatusRef.current
    if (prevStatus === 'running' && currentStatus === 'stopped') {
      if (intentionalStopRef.current) {
        // User clicked Stop — this is expected, not a stall
        intentionalStopRef.current = false
      } else {
        // Dialer stopped unexpectedly (likely a stall detected by backend heartbeat)
        setDialerStalled(true)
        addActivity('Dialer connection lost — click Start to resume', 'failed')
      }
    }
    if (currentStatus === 'running') {
      setDialerStalled(false)
      intentionalStopRef.current = false
    }
    prevDialerStatusRef.current = currentStatus || null
  }, [dialerState?.status])

  // Auto-close Claim Modal when both decision submitted AND call ended (only for "keep_in_dialer")
  // "claim" decisions require manual close so rep can review lead info
  useEffect(() => {
    if (decisionSubmitted && !isCallActive && claimModalData && lastDecisionType === 'keep_in_dialer') {
      const timer = setTimeout(() => {
        setClaimModalData(null)
        setDecisionSubmitted(false)
        setLastDecisionType(null)
      }, 1500)
      return () => clearTimeout(timer)
    }
  }, [decisionSubmitted, isCallActive, claimModalData, lastDecisionType])

  // Track call end - check if claimModalData's call has ended
  useEffect(() => {
    if (claimModalData) {
      const callStillActive = activeCalls.some(c => c.call_sid === claimModalData.call_sid)
      if (!callStillActive && isCallActive) {
        // Call has ended
        setIsCallActive(false)
      }
    }
  }, [activeCalls, claimModalData, isCallActive])

  // Auto-pause dialer when claim modal opens
  useEffect(() => {
    if (claimModalData && dialerState?.status === 'running' && !dialerState?.is_paused) {
      // Automatically pause the dialer when modal appears
      apiFetch(`${API_BASE_URL}/auto-dialer/my/pause`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ paused: true })
      }).then(() => {
        fetchStatus()
        addActivity('Dialer paused - claim modal active', 'paused')
      }).catch(err => {
        console.error('Error auto-pausing dialer:', err)
      })
    }
  }, [claimModalData])

  // =========================================================================
  // Facilities Tab Functions
  // =========================================================================

  // Fetch extended facility data for Facilities tab
  const fetchFacilitiesData = async () => {
    setFacilitiesLoading(true)
    try {
      // Use the admin facilities endpoint which returns facilities with real UUIDs
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/facilities/all`, { headers: getAuthHeaders() })
      if (res.ok) {
        const data = await res.json()
        // Map FacilityResponse to FacilityDetail format
        const facilitiesWithDetails: FacilityDetail[] = data.map((f: any) => ({
          id: f.id,  // Use real UUID from database
          name: f.name,
          npi: f.npi || null,
          transfer_number: f.transfer_number || null,
          external_transfer_number: f.external_transfer_number || null,
          is_active: f.is_active,
          lead_count: f.total_leads || 0,
          rep_count: f.assigned_reps_count || f.assigned_reps?.length || 0,
          calls_today: f.calls_today || 0,
          assigned_reps: (f.assigned_reps || []).map((rep: any) => ({
            rep_id: rep.rep_id,
            rep_name: rep.rep_name || rep.rep_email || `Rep ${rep.rep_id}`,
            is_active: rep.is_active !== false,
          })),
        }))
        setFacilitiesData(facilitiesWithDetails)
      } else {
        const errorData = await res.json().catch(() => ({}))
        throw new Error(errorData.detail || 'Failed to load facilities')
      }
    } catch (err: any) {
      console.error('Error fetching facilities data:', err)
      toast.error(err.message || 'Failed to load facilities')
    } finally {
      setFacilitiesLoading(false)
    }
  }

  const handleSaveTransferNumber = async (facilityName: string) => {
    const number = transferNumberInput.trim()
    if (!number) {
      toast.error('Transfer number cannot be empty')
      return
    }
    setSavingTransferNumber(true)
    try {
      const res = await apiFetch(
        `${API_BASE_URL}/auto-dialer/facilities/${encodeURIComponent(facilityName)}/transfer-number`,
        {
          method: 'PATCH',
          headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
          body: JSON.stringify({ transfer_number: number }),
        }
      )
      if (res.ok) {
        const data = await res.json()
        // Update local state
        setFacilitiesData(prev => prev.map(f =>
          f.name === facilityName ? { ...f, transfer_number: number } : f
        ))
        setEditingTransferFacility(null)
        setTransferNumberInput('')
        toast.success(`Transfer number updated for ${facilityName} (${data.leads_updated} leads backfilled)`)
      } else {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Failed to update transfer number')
      }
    } catch (err: any) {
      toast.error(err.message || 'Failed to update transfer number')
    } finally {
      setSavingTransferNumber(false)
    }
  }

  // Load facilities data when switching to facilities tab
  useEffect(() => {
    if (activeTab === 'facilities') {
      fetchFacilitiesData()
    }
  }, [activeTab])

  // Also load facilities data on mount (standalone mode) so transfer panel
  // has facility transfer numbers available without requiring a facilities tab visit
  useEffect(() => {
    if (isStandaloneMode && facilitiesData.length === 0) {
      fetchFacilitiesData()
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isStandaloneMode])

  // =========================================================================
  // History Tab Functions
  // =========================================================================

  const fetchHistory = useCallback(async () => {
    setHistoryLoading(true)
    try {
      const authHeaders = getAuthHeaders()
      const params = new URLSearchParams({ limit: '200' })
      if (historyOutcomeFilter !== 'all') params.set('outcome', historyOutcomeFilter)

      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/history?${params}`, { headers: authHeaders })
      if (res.ok) {
        const data = await res.json()
        setHistoryData(data.leads || [])
        setHistoryTotal(data.total || 0)
      } else {
        toast.error('Failed to load call history')
      }
    } catch (err) {
      console.error('Error fetching history:', err)
      toast.error('Failed to load call history')
    } finally {
      setHistoryLoading(false)
    }
  }, [historyOutcomeFilter])

  // Load history when switching to history tab or filters change
  useEffect(() => {
    if (activeTab === 'history') {
      fetchHistory()
    }
  }, [activeTab, fetchHistory])

  // Get unique facility names from history data for the filter dropdown
  const historyFacilities = useMemo(() => {
    const names = new Set(historyData.map((l: any) => l.facility_name).filter(Boolean))
    return Array.from(names).sort()
  }, [historyData])

  // Client-side search + facility filter
  const filteredHistory = useMemo(() => {
    let filtered = historyData
    // Facility filter (client-side so dropdown always has full list)
    if (historyFacilityFilter !== 'all') {
      filtered = filtered.filter((lead: any) => lead.facility_name === historyFacilityFilter)
    }
    // Search filter
    if (historySearchTerm) {
      const term = historySearchTerm.toLowerCase()
      filtered = filtered.filter((lead: any) =>
        (lead.full_name && lead.full_name.toLowerCase().includes(term)) ||
        (lead.phone_number && lead.phone_number.includes(term)) ||
        (lead.facility_name && lead.facility_name.toLowerCase().includes(term))
      )
    }
    return filtered
  }, [historyData, historySearchTerm, historyFacilityFilter])

  // =========================================================================
  // Search Tab Functions
  // =========================================================================

  const fetchSearchResults = useCallback(async (query: string, offset: number = 0) => {
    if (query.length < 3) {
      setSearchLeads([])
      setSearchTotal(0)
      return
    }

    setSearchLoading(true)
    try {
      const authHeaders = getAuthHeaders()
      const params = new URLSearchParams({
        q: query,
        limit: String(searchLimit),
        offset: String(offset),
      })

      const res = await apiFetch(`${API_BASE_URL}/power-dialer-leads/search?${params}`, {
        headers: authHeaders,
      })

      if (res.ok) {
        const data = await res.json()
        setSearchLeads(data.leads || [])
        setSearchTotal(data.total || 0)
        setSearchOffset(offset)
      }
    } catch (err) {
      console.error('Error searching leads:', err)
    } finally {
      setSearchLoading(false)
    }
  }, [])

  // Debounced search - triggers 300ms after user stops typing
  useEffect(() => {
    if (activeTab !== 'search') return
    if (searchQuery.length < 3) {
      setSearchLeads([])
      setSearchTotal(0)
      return
    }

    const timer = setTimeout(() => {
      fetchSearchResults(searchQuery, 0)
    }, 300)

    return () => clearTimeout(timer)
  }, [searchQuery, activeTab, fetchSearchResults])

  // Computed: filtered facilities based on search and filter
  const filteredFacilities = facilitiesData.filter(facility => {
    const matchesSearch = facilitySearchTerm === '' ||
      facility.name.toLowerCase().includes(facilitySearchTerm.toLowerCase()) ||
      facility.npi?.includes(facilitySearchTerm)
    const matchesFilter = facilityFilter === 'all' ||
      (facilityFilter === 'active' && facility.is_active) ||
      (facilityFilter === 'inactive' && !facility.is_active)
    return matchesSearch && matchesFilter
  })

  // Get rep status indicator color
  const getRepStatusColor = (status: string) => {
    switch (status) {
      case 'available': return 'bg-green-500'
      case 'busy': return 'bg-yellow-500'
      case 'on_call': return 'bg-red-500'
      default: return 'bg-gray-500'
    }
  }

  // Open rep assignment modal
  const handleOpenRepAssignment = (facility: FacilityDetail) => {
    setSelectedFacility(facility)
    // Pre-select currently assigned reps
    const assignedRepIds = new Set(facility.assigned_reps.map(r => r.rep_id))
    setSelectedRepsForAssignment(assignedRepIds)
    // Load reps with status - map dialer status to display status
    const repsStatus: RepWithStatus[] = reps.map(rep => {
      const adminRep = adminData?.reps.find(r => r.rep_id === rep.id)
      let status: 'available' | 'busy' | 'offline' | 'on_call' = 'offline'
      if (adminRep) {
        if (adminRep.active_calls > 0) status = 'on_call'
        else if (adminRep.dialer_status === 'running') status = 'available'
        else if (adminRep.dialer_status === 'paused') status = 'busy'
      }
      return { ...rep, status }
    })
    setRepsWithStatus(repsStatus)
    setShowRepAssignmentModal(true)
  }

  // Save rep assignments
  const handleSaveRepAssignments = async () => {
    if (!selectedFacility) return

    // Get IDs of reps that were NEWLY added (not just retained)
    const originalRepIds = new Set(selectedFacility.assigned_reps.map(r => r.rep_id))
    const newRepIds = Array.from(selectedRepsForAssignment).filter(id => !originalRepIds.has(id))

    // If no new reps to add, just close (removals already saved via DELETE)
    if (newRepIds.length === 0) {
      setShowRepAssignmentModal(false)
      fetchFacilitiesData()
      // Refresh lead stats in case current user's assignments changed
      fetchAgeGroupStats()
      return
    }

    // POST only the new reps
    try {
      const response = await apiFetch(`${API_BASE_URL}/auto-dialer/facilities/${encodeURIComponent(selectedFacility.id)}/assign-reps`, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify({ rep_ids: newRepIds }),
      })
      if (!response.ok) throw new Error('Failed to assign reps')
      toast.success('Reps assigned successfully. They should restart their dialer to see new facilities.')
      setShowRepAssignmentModal(false)
      fetchFacilitiesData()
      // Refresh lead stats in case current user was assigned
      fetchAgeGroupStats()
    } catch (err) {
      console.error('Error assigning reps:', err)
      toast.error('Failed to assign reps')
    }
  }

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

      await apiFetch(`${API_BASE_URL}/auto-dialer/my/config`, {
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
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/test-call`, {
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
      const response = await apiFetch(`${API_BASE_URL}/auto-dialer/my/block`, {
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
      const response = await apiFetch(`${API_BASE_URL}/auto-dialer/my/block/${encodeURIComponent(phoneNumber)}`, {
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

  const getLeadAge = (lead: DialerLead): { hours: number; display: string } => {
    // Use created_time (Meta Ads original) or fall back to created_at (DB insert time)
    const createdTimeStr = lead.created_time || lead.custom_data?.created_at
    if (!createdTimeStr) return { hours: Infinity, display: '—' }  // Missing dates = treat as very old

    const createdDate = new Date(createdTimeStr)
    if (isNaN(createdDate.getTime())) return { hours: Infinity, display: '—' }  // Invalid date = treat as very old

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

  // Helper to determine which age group a lead belongs to
  const getAgeGroupForLead = (ageHours: number): string => {
    if (ageHours < 24) return 'new'
    if (ageHours < 168) return 'recent'
    return 'stale'
  }

  // Get age group badge for lead display
  const getAgeGroupBadge = (lead: DialerLead) => {
    const ageGroup = getAgeGroupForLead(getLeadAge(lead).hours)

    const colors: Record<string, string> = {
      'new': 'bg-green-500/20 text-green-400 border-green-500/50',
      'recent': 'bg-blue-500/20 text-blue-400 border-blue-500/50',
      'stale': 'bg-gray-500/20 text-gray-400 border-gray-500/50',
    }

    const labels: Record<string, string> = {
      'new': 'NEW',
      'recent': 'REC',
      'stale': 'STL',
    }

    return (
      <span className={`px-2 py-0.5 text-xs font-bold rounded border ${colors[ageGroup] || colors['stale']}`}>
        {labels[ageGroup] || 'STL'}
      </span>
    )
  }

  const getLeadStatusBadge = (lead: DialerLead) => {
    // Priority: Check if claimed first
    if (lead.status === 'claimed' || lead.blocked_reason === 'claimed') {
      return (
        <span className="px-2 py-1 text-xs font-medium rounded flex items-center gap-1 bg-purple-500/20 text-purple-400">
          <UserCheck className="w-3 h-3" />
          Claimed
        </span>
      )
    }

    // Check if contacted
    if (lead.status === 'contacted' || lead.blocked_reason === 'contacted') {
      return (
        <span className="px-2 py-1 text-xs font-medium rounded flex items-center gap-1 bg-green-500/20 text-green-400">
          <CheckCircle className="w-3 h-3" />
          Contacted
        </span>
      )
    }

    // Check if blocked (other reasons)
    if (lead.status === 'blocked') {
      return (
        <span className="px-2 py-1 text-xs font-medium rounded flex items-center gap-1 bg-red-500/20 text-red-400">
          <Ban className="w-3 h-3" />
          {lead.blocked_reason === 'opt-out' ? 'Opt-Out' : 'Blocked'}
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

    // Age group filter - filter displayed leads by selected age group(s)
    const matchesAgeGroup = selectedAgeGroups.includes('all') ||
      selectedAgeGroups.includes(getAgeGroupForLead(getLeadAge(lead).hours))

    return matchesSearch && matchesStatus && matchesAgeGroup
  })

  // Pagination calculations
  const totalPages = Math.ceil(filteredLeads.length / pageSize)
  const paginatedLeads = filteredLeads.slice(
    (currentPage - 1) * pageSize,
    currentPage * pageSize
  )

  // Helper to get page numbers for pagination controls
  const getPageNumbers = (current: number, total: number): number[] => {
    if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1)

    const pages: number[] = []
    if (current <= 4) {
      for (let i = 1; i <= 5; i++) pages.push(i)
      pages.push(-1) // ellipsis marker
      pages.push(total)
    } else if (current >= total - 3) {
      pages.push(1)
      pages.push(-1)
      for (let i = total - 4; i <= total; i++) pages.push(i)
    } else {
      pages.push(1)
      pages.push(-1)
      for (let i = current - 1; i <= current + 1; i++) pages.push(i)
      pages.push(-2) // second ellipsis marker
      pages.push(total)
    }
    return pages
  }

  // Helper function to extract insurance status from form_responses
  const getInsuranceStatus = (lead: DialerLead): 'yes' | 'no' | null => {
    const responses = lead.form_responses || {}

    // Find any key containing 'insurance' (case-insensitive)
    const insuranceKey = Object.keys(responses).find(key =>
      key.toLowerCase().includes('insurance')
    )

    if (!insuranceKey) return null

    const value = String(responses[insuranceKey]).toLowerCase().trim()

    // Check for yes/no indicators
    if (value.includes('yes') || value === 'true' || value === '1') return 'yes'
    if (value.includes('no') || value === 'false' || value === '0' || value === 'none') return 'no'

    // If there's a value but it's neither yes nor no, it might be the insurance name
    // Treat having insurance info as "yes"
    if (value.length > 0) return 'yes'

    return null
  }

  // Calculate scheduled calls queue for the selected age group
  const scheduledCalls = useMemo(() => {
    // Only show leads the dialer can actually call
    // Exclude claimed, contacted, blocked, invalid, connected, duplicate statuses
    const callableStatuses = ['new', 'retry', 'scheduled', 'queued']
    const queueLeads = filteredLeads.filter(lead =>
      callableStatuses.includes(lead.status || 'new')
    )

    // Sort matching backend dialer priority: ready-now first, then fewest attempts, then newest
    const sorted = [...queueLeads].sort((a, b) => {
      // Priority 1: NULL next_retry_at (ready now) comes first
      if (!a.next_retry_at && b.next_retry_at) return -1
      if (a.next_retry_at && !b.next_retry_at) return 1
      if (!a.next_retry_at && !b.next_retry_at) {
        // Both ready now - prioritize FEWER ATTEMPTS first (matches backend ORDER BY)
        const aAttempts = a.attempts || 0
        const bAttempts = b.attempts || 0
        if (aAttempts !== bAttempts) return aAttempts - bAttempts

        // Tie-breaker: newer leads first (smaller age = newer)
        const aAge = getLeadAge(a).hours
        const bAge = getLeadAge(b).hours
        return aAge - bAge
      }

      // Priority 2: Sort by next_retry_at (soonest first)
      const aTime = new Date(a.next_retry_at!).getTime()
      const bTime = new Date(b.next_retry_at!).getTime()
      if (aTime !== bTime) return aTime - bTime

      // Priority 3: Tie-breaker - fewer attempts first, then newer leads
      const aAttempts = a.attempts || 0
      const bAttempts = b.attempts || 0
      if (aAttempts !== bAttempts) return aAttempts - bAttempts
      const aAge = getLeadAge(a).hours
      const bAge = getLeadAge(b).hours
      return aAge - bAge
    })

    // Limit to next 20 calls
    return sorted.slice(0, 20)
  }, [filteredLeads])

  // Count ready now
  const readyNowCount = scheduledCalls.filter(lead => !lead.next_retry_at).length

  // Get next call time for collapsed header
  const nextCallTime = scheduledCalls.length > 0
    ? (scheduledCalls[0].next_retry_at || null)
    : null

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

  const isAdmin = currentUserRole === 'rep_admin' || currentUserRole === 'admin'
  const dialerStatus = dialerState?.status || 'stopped'
  // DialerState.status is 'running' | 'paused' | 'stopped'. There's no
  // 'error' state from the backend; the frontend surfaces failures via
  // dialerStalled / connectionLost banners instead.
  const statusPillClass =
    dialerStatus === 'running' ? 'running'
    : dialerStatus === 'paused' ? 'paused'
    : 'stopped'

  return (
    <div className="dialer-app">
      {/* Connection-lost banner — surfaces when /my/status has failed twice
          while running. The dialer keeps placing calls server-side until
          the 75s CLIENT_STALL recovery fires; meanwhile the rep can't see
          claim modals or trust the stop button. */}
      {connectionLost && (
        <div className="dialer-conn-banner">
          <div>
            <span>Connection lost</span>
            <span className="dialer-conn-banner-msg">
              {' '}— The dialer can't reach the server. Active calls may not show in the UI and the stop button may not respond. Reload to reconnect.
            </span>
          </div>
          <button
            onClick={() => window.location.reload()}
            className="dialer-conn-banner-btn"
          >
            Reload
          </button>
        </div>
      )}

      {/* Canonical global header — sun/moon toggle, breadcrumbs, profile.
          Page-specific actions (status pill, admin shortcut, test call,
          settings, cheat-sheet, refresh) ride in the `actions` slot. */}
      <GlobalNav
        module={{ title: 'Power Dialer', path: '/auto-dialer' }}
        actions={
          <>
            <span
              className={`dialer-status-pill ${statusPillClass}`}
              title={`Dialer status: ${dialerStatus}`}
            >
              {dialerStatus.toUpperCase()}
            </span>
            {isAdmin && (
              <button
                type="button"
                onClick={openAdminDashboard}
                className="dialer-btn dialer-btn-secondary"
                title="Admin Dashboard — view all reps"
              >
                <Users size={14} />
                <span className="dialer-btn-label">Admin</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => setShowTestModal(true)}
              className="dialer-btn-icon"
              title="Test Call"
              aria-label="Test Call"
            >
              <PhoneCall size={16} />
            </button>
            <button
              type="button"
              onClick={() => setShowSettingsModal(true)}
              className="dialer-btn-icon"
              title="Settings"
              aria-label="Settings"
            >
              <Settings size={16} />
            </button>
            <div style={{ position: 'relative' }} data-cheatsheet-dropdown>
              <button
                type="button"
                onClick={() => setShowCheatSheetDropdown(!showCheatSheetDropdown)}
                className="dialer-btn-icon"
                aria-pressed={showCheatSheetDropdown}
                title="Facility Cheat Sheets"
                aria-label="Facility Cheat Sheets"
              >
                <BookOpen size={16} />
              </button>
              {showCheatSheetDropdown && (
                <div
                  className="dialer-dropdown"
                  style={{ right: 0, top: 'calc(100% + 6px)' }}
                  role="menu"
                >
                  {FACILITY_NAMES.map((facilityName) => (
                    <button
                      key={facilityName}
                      type="button"
                      onClick={() => {
                        setCheatSheetModal(facilityName)
                        setShowCheatSheetDropdown(false)
                      }}
                      className="dialer-dropdown-item"
                      role="menuitem"
                    >
                      {facilityName}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={fetchStatus}
              className="dialer-btn-icon"
              title="Refresh"
              aria-label="Refresh"
            >
              <RefreshCw size={16} />
            </button>
          </>
        }
      />

      {/* Tab strip — pill switch (BEN mode-switch idiom). Sticky below
          GlobalNav so it stays in view while the rep scrolls a tab. */}
      <div className="dialer-tabs-row">
        <div className="dialer-tabs-row-inner">
          <div className="dialer-tabs" role="tablist" aria-label="Dialer sections">
            <button
              type="button"
              role="tab"
              onClick={() => handleTabChange('dialer')}
              aria-current={activeTab === 'dialer' ? 'page' : undefined}
              className="dialer-tab"
            >
              <Phone />
              Dialer
            </button>
            <button
              type="button"
              role="tab"
              onClick={() => handleTabChange('history')}
              aria-current={activeTab === 'history' ? 'page' : undefined}
              className="dialer-tab"
            >
              <Clock />
              History
            </button>
            <button
              type="button"
              role="tab"
              onClick={() => handleTabChange('search')}
              aria-current={activeTab === 'search' ? 'page' : undefined}
              className="dialer-tab"
            >
              <Search />
              Lead Search
            </button>
            {isAdmin && (
              <>
                <button
                  type="button"
                  role="tab"
                  onClick={() => handleTabChange('admin')}
                  aria-current={activeTab === 'admin' ? 'page' : undefined}
                  className="dialer-tab"
                >
                  <Shield />
                  Admin
                </button>
                <button
                  type="button"
                  role="tab"
                  onClick={() => handleTabChange('facilities')}
                  aria-current={activeTab === 'facilities' ? 'page' : undefined}
                  className="dialer-tab"
                >
                  <Building2 />
                  Facilities
                </button>
                <button
                  type="button"
                  role="tab"
                  onClick={() => handleTabChange('reports')}
                  aria-current={activeTab === 'reports' ? 'page' : undefined}
                  className="dialer-tab"
                >
                  <BarChart3 />
                  Reports
                </button>
              </>
            )}
          </div>
        </div>
      </div>

      <main className="dialer-shell" style={{ paddingTop: 24, paddingBottom: 24 }}>
        {/* =========================================================================
            DIALER TAB CONTENT
        ========================================================================= */}
        {activeTab === 'dialer' && (
          <>
        {/* Real-time Call Transfer Notification - Shows instantly via WebSocket */}
        {/* Hidden when claimModalData is shown as the new Claim Modal replaces this */}
        {transferredCallNotification && !claimModalData && (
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
                        {isStandaloneMode ? 'Connecting to your browser now...' : 'Transferring to you now...'}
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

        {/* Multi-Call View */}
        {activeCalls.length > 0 && (
          <div className="mb-6">
            {/* YOUR ACTIVE CALL — prominent pink/purple banner. Hidden in
                standalone mode: the claim modal is the canonical connect
                surface, and this banner misleadingly fires on voicemails
                during the AMD window. The Active Calls grid below still
                renders so reps can see dialing / in-progress cards. */}
            {!isStandaloneMode && (() => {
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
                          {call.status === 'dialing'
                            ? <span className="flex items-center gap-1"><Phone className="w-3 h-3" /> Dialing</span>
                            : isRepActive
                            ? <span className="flex items-center gap-1"><Target className="w-3 h-3" /> WITH REP</span>
                            : <span className="flex items-center gap-1"><CheckCircle className="w-3 h-3" /> Live</span>
                          }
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
                          <CheckCircle className="w-4 h-4" /> LIVE CALL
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
                          <span className="text-xs text-gray-500">Today's Attempts</span>
                          <p className="text-lg font-semibold text-cyan-400">{detailLead.attempts_today || 0} / {detailLead.daily_target || 1}</p>
                          <p className="text-xs text-gray-500 mt-0.5">Lifetime: {detailLead.attempts || 0} / {detailLead.max_attempts || 5}</p>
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

        {/* ============================================================
            COCKPIT STATUS STRIP — sticky top, merges standalone banner,
            mic status, audio setup, dialer state, controls, and stats.
        ============================================================ */}
        <div className="sticky top-0 z-30 -mx-4 px-4 py-2 mb-4 bg-navy-900/85 backdrop-blur-md border-b border-navy-600/40">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            {/* Dialer state pill */}
            <div className={`flex items-center gap-2 px-3 py-1.5 rounded-full border text-sm font-semibold ${
              dialerState?.status === 'running' && !dialerState?.is_paused
                ? 'bg-green-500/15 border-green-500/40 text-green-300'
                : dialerState?.is_paused
                ? 'bg-yellow-500/15 border-yellow-500/40 text-yellow-300'
                : 'bg-navy-700/50 border-navy-500/50 text-gray-300'
            }`}>
              <span className={`inline-block w-2 h-2 rounded-full ${
                dialerState?.status === 'running' && !dialerState?.is_paused
                  ? 'bg-green-400 animate-pulse'
                  : dialerState?.is_paused
                  ? 'bg-yellow-400'
                  : 'bg-gray-500'
              }`} />
              {dialerState?.status === 'running' && !dialerState?.is_paused
                ? 'Running'
                : dialerState?.is_paused
                ? 'Paused'
                : 'Stopped'}
            </div>

            {/* Compact stat chips */}
            <div className="flex items-center gap-2 flex-wrap">
              <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-navy-800/60 border border-navy-600/50 text-sm">
                <Users className="w-3.5 h-3.5 text-gray-400" />
                <span className="text-gray-400">Queue</span>
                <span className="text-white font-bold">{totalInQueue}</span>
              </span>
              <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-navy-800/60 border border-navy-600/50 text-sm">
                <Phone className="w-3.5 h-3.5 text-cyan-400" />
                <span className="text-gray-400">Dialed</span>
                <span className="text-cyan-400 font-bold">{totalCalls}</span>
              </span>
              <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-navy-800/60 border border-navy-600/50 text-sm">
                <CheckCircle className="w-3.5 h-3.5 text-green-400" />
                <span className="text-gray-400">Conn</span>
                <span className="text-green-400 font-bold">{dialerState?.transferred_today || 0}</span>
                <span className="text-purple-300 text-xs">({connectRate}%)</span>
              </span>
              <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-navy-800/60 border border-navy-600/50 text-sm">
                <Voicemail className="w-3.5 h-3.5 text-yellow-400" />
                <span className="text-gray-400">VM</span>
                <span className="text-yellow-400 font-bold">{dialerState?.voicemails_today || 0}</span>
              </span>
              <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-navy-800/60 border border-navy-600/50 text-sm">
                <PhoneMissed className="w-3.5 h-3.5 text-orange-400" />
                <span className="text-gray-400">NA</span>
                <span className="text-orange-400 font-bold">{dialerState?.no_answers_today || 0}</span>
              </span>
            </div>

            {/* Spacer */}
            <div className="flex-1 min-w-0" />

            {/* Standalone-only indicators */}
            {isStandaloneMode && (
              <div className="flex items-center gap-2">
                <span className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium border ${
                  twilioDevice?.isRegistered
                    ? 'bg-cyan-500/10 border-cyan-500/30 text-cyan-300'
                    : 'bg-amber-500/10 border-amber-500/30 text-amber-300'
                }`} title={twilioDevice?.isRegistered ? 'Calls connect in browser' : 'Connecting to Twilio…'}>
                  {twilioDevice?.isRegistered ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
                  Standalone
                </span>
                {micPermission === 'granted' ? (
                  <span className="flex items-center gap-1 px-2 py-1 rounded-lg bg-green-500/10 border border-green-500/30 text-green-400 text-xs" title="Microphone ready">
                    <Mic className="w-3.5 h-3.5" /> Mic
                  </span>
                ) : micPermission === 'denied' ? (
                  <span className="flex items-center gap-1 px-2 py-1 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs" title="Microphone blocked — click lock icon in address bar">
                    <MicOff className="w-3.5 h-3.5" /> Blocked
                  </span>
                ) : (
                  <button
                    onClick={requestMicPermission}
                    className="flex items-center gap-1 px-2 py-1 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-400 hover:bg-amber-500/20 text-xs transition-colors"
                  >
                    <Mic className="w-3.5 h-3.5" /> Enable mic
                  </button>
                )}
                <button
                  onClick={() => { setAudioTestOpen(!audioTestOpen); if (!audioTestOpen) twilioDevice?.refreshDevices() }}
                  className={`flex items-center gap-1 px-2 py-1 rounded-lg border text-xs transition-colors ${
                    audioTestOpen
                      ? 'bg-cyan-500/20 border-cyan-500/40 text-cyan-300'
                      : 'bg-navy-700/50 border-navy-500/50 text-gray-300 hover:bg-navy-600/50'
                  }`}
                  title="Audio device setup"
                >
                  <Volume2 className="w-3.5 h-3.5" /> Audio
                </button>

                {/* Active call mini-controls — prevents losing hang-up access during Chunk A */}
                {twilioDevice?.activeCall && (
                  <>
                    <span className="flex items-center gap-1 px-2 py-1 rounded-lg bg-green-500/15 border border-green-500/40 text-green-300 text-xs font-mono" title="Active call duration">
                      <PhoneCall className="w-3.5 h-3.5 animate-pulse" />
                      {Math.floor(twilioDevice.callDuration / 60)}:{(twilioDevice.callDuration % 60).toString().padStart(2, '0')}
                    </span>
                    <button
                      onClick={twilioDevice.toggleMute}
                      className={`flex items-center gap-1 px-2 py-1 rounded-lg border text-xs transition-colors ${
                        twilioDevice.isMuted
                          ? 'bg-amber-500/20 border-amber-500/40 text-amber-300'
                          : 'bg-navy-700/50 border-navy-500/50 text-gray-300 hover:bg-navy-600/50'
                      }`}
                      title={twilioDevice.isMuted ? 'Unmute' : 'Mute'}
                    >
                      {twilioDevice.isMuted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                      {twilioDevice.isMuted ? 'Unmute' : 'Mute'}
                    </button>
                    <button
                      onClick={twilioDevice.disconnectCall}
                      className="flex items-center gap-1 px-2 py-1 rounded-lg bg-red-500/15 border border-red-500/40 text-red-300 hover:bg-red-500/25 text-xs transition-colors"
                      title="Hang up"
                    >
                      <PhoneOff className="w-3.5 h-3.5" /> Hang up
                    </button>
                  </>
                )}
              </div>
            )}

            {/* Dialer controls */}
            <div className="flex items-center gap-2">
              {dialerState?.status === 'stopped' ? (
                <button
                  onClick={() => { setDialerStalled(false); handleStart() }}
                  disabled={queue.length === 0}
                  className="flex items-center gap-1.5 px-4 py-1.5 bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-600 hover:to-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed text-white font-bold text-sm rounded-lg transition-all shadow-md shadow-green-500/25"
                >
                  <Play className="w-4 h-4" />
                  {dialerStalled ? 'Restart' : 'Start'}
                </button>
              ) : (
                <>
                  <button
                    onClick={handlePauseToggle}
                    className={`flex items-center gap-1.5 px-3 py-1.5 font-semibold rounded-lg text-sm transition-all ${
                      dialerState?.is_paused
                        ? 'bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-600 hover:to-emerald-700 text-white'
                        : 'bg-gradient-to-r from-yellow-500 to-orange-500 hover:from-yellow-600 hover:to-orange-600 text-white'
                    }`}
                  >
                    {dialerState?.is_paused ? <><Play className="w-4 h-4" /> Resume</> : <><Pause className="w-4 h-4" /> Pause</>}
                  </button>
                  <button
                    onClick={handleStop}
                    className="flex items-center gap-1.5 px-3 py-1.5 bg-gradient-to-r from-red-500 to-rose-600 hover:from-red-600 hover:to-rose-700 text-white font-semibold rounded-lg text-sm transition-all"
                  >
                    <Square className="w-4 h-4" /> Stop
                  </button>
                </>
              )}
            </div>
          </div>

          {/* Subtitle + stall banner — thin row below the strip */}
          {(dialerStalled && dialerState?.status === 'stopped') || dialerState?.status === 'stopped' || dialerState?.is_paused ? (
            <div className="mt-2 text-xs text-gray-400 flex items-center gap-2">
              {dialerStalled && dialerState?.status === 'stopped' ? (
                <span className="flex items-center gap-2 text-red-400">
                  <AlertCircle className="w-3.5 h-3.5" /> Dialer connection lost — click Start to resume.
                </span>
              ) : dialerState?.is_paused ? (
                <span>Click Resume to continue dialing.</span>
              ) : (
                <span>Add leads and click Start to begin.</span>
              )}
            </div>
          ) : dialerState?.status === 'running' && !dialerState?.is_paused ? (
            <div className="mt-2 text-xs text-gray-400">
              {queue.length} leads remaining • Calling at {config?.calls_per_minute || 5}/min
            </div>
          ) : null}
        </div>

        {/* Standalone helpers: audio panel + mic warning */}
        {isStandaloneMode && (
          <>
            {/* Audio Test Panel — expandable device selection and test */}
            {audioTestOpen && (
              <div className="mb-4 p-5 rounded-xl border border-cyan-500/20 bg-navy-800/60">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                    <Volume2 className="w-4 h-4 text-cyan-400" />
                    Audio Setup
                  </h3>
                  <button onClick={() => setAudioTestOpen(false)} className="text-gray-400 hover:text-white">
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  {/* Input (Microphone) */}
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wide font-medium mb-2 block">
                      Microphone (Input)
                    </label>
                    <select
                      className="w-full bg-navy-700/50 border border-navy-500/50 rounded-lg px-3 py-2 text-sm text-white mb-3"
                      value={twilioDevice?.selectedInputId || ''}
                      onChange={async (e) => {
                        await twilioDevice?.setInputDevice(e.target.value)
                        startMicTest(e.target.value)
                      }}
                    >
                      <option value="">Default Microphone</option>
                      {twilioDevice?.inputDevices.map(d => (
                        <option key={d.deviceId} value={d.deviceId}>{d.label}</option>
                      ))}
                    </select>

                    {/* Mic level meter */}
                    <div className="flex items-center gap-3">
                      <button
                        onClick={() => micTestActive ? stopMicTest() : startMicTest(twilioDevice?.selectedInputId || undefined)}
                        className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                          micTestActive
                            ? 'bg-green-500/20 text-green-400 border border-green-500/30'
                            : 'bg-navy-700/50 text-gray-300 border border-navy-500/50 hover:bg-navy-600/50'
                        }`}
                      >
                        <Mic className="w-3.5 h-3.5" />
                        {micTestActive ? 'Stop' : 'Test Mic'}
                      </button>
                      <div className="flex-1 h-3 bg-navy-700/50 rounded-full overflow-hidden border border-navy-500/30">
                        <div
                          className={`h-full rounded-full transition-all duration-75 ${
                            micLevel > 60 ? 'bg-green-500' : micLevel > 20 ? 'bg-cyan-500' : 'bg-gray-600'
                          }`}
                          style={{ width: `${micLevel}%` }}
                        />
                      </div>
                    </div>
                    {micTestActive && (
                      <p className="text-xs text-green-400 mt-1.5">
                        {micLevel > 10 ? 'Mic is picking up audio' : 'Listening... speak to test'}
                      </p>
                    )}
                  </div>

                  {/* Output (Speaker) */}
                  <div>
                    <label className="text-xs text-gray-400 uppercase tracking-wide font-medium mb-2 block">
                      Speaker (Output)
                    </label>
                    <select
                      className="w-full bg-navy-700/50 border border-navy-500/50 rounded-lg px-3 py-2 text-sm text-white mb-3"
                      value={twilioDevice?.selectedOutputId || ''}
                      onChange={async (e) => {
                        await twilioDevice?.setOutputDevice(e.target.value)
                      }}
                    >
                      <option value="">Default Speaker</option>
                      {twilioDevice?.outputDevices.map(d => (
                        <option key={d.deviceId} value={d.deviceId}>{d.label}</option>
                      ))}
                    </select>

                    <button
                      onClick={() => playTestTone(twilioDevice?.selectedOutputId || undefined)}
                      disabled={testTonePlaying}
                      className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                        testTonePlaying
                          ? 'bg-cyan-500/20 text-cyan-400 border border-cyan-500/30'
                          : 'bg-navy-700/50 text-gray-300 border border-navy-500/50 hover:bg-navy-600/50'
                      }`}
                    >
                      <Volume2 className="w-3.5 h-3.5" />
                      {testTonePlaying ? 'Playing...' : 'Play Test Tone'}
                    </button>
                    {testTonePlaying && (
                      <p className="text-xs text-cyan-400 mt-1.5">You should hear a tone now</p>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Microphone Permission Warning — shown when mic is blocked */}
            {micPermission === 'denied' && (
              <div className="dialer-alert warn" style={{ marginBottom: 16 }}>
                <span className="dialer-alert-dot" />
                <div>
                  <b>Microphone access is blocked</b>
                  <div style={{ fontSize: 12, color: 'var(--ink-soft)', marginTop: 4 }}>
                    Standalone mode requires microphone access to talk to leads. Click the lock icon in your browser's address bar and allow microphone access, then reload the page.
                  </div>
                </div>
              </div>
            )}

            {/* Twilio Device error — shown inline during active call */}
            {twilioDevice?.activeCall && twilioDevice.error && (
              <div className="mb-4 p-2 bg-red-500/10 border border-red-500/20 rounded-lg text-red-400 text-xs">
                {twilioDevice.error}
              </div>
            )}
          </>
        )}

        {/* ============================================================
            COCKPIT GRID — main column (queue progress + drawer-bound tables)
            + right rail (Queue Rail + Activity Rail).
        ============================================================ */}
        <div className="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-4">

          {/* Right Rail — rendered first in DOM on narrow, repositioned via xl:order-2 */}
          <aside className="xl:order-2 space-y-4 xl:sticky xl:top-[88px] xl:self-start xl:max-h-[calc(100vh-100px)] xl:overflow-y-auto">
            {/* Queue Rail — next 10 leads */}
            <div className="bg-navy-800/50 rounded-2xl border border-purple-500/20 overflow-hidden">
              <div className="px-4 py-2.5 bg-gradient-to-r from-purple-900/30 to-indigo-900/30 border-b border-purple-500/20 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Clock className="w-4 h-4 text-purple-400" />
                  <h3 className="text-sm font-semibold text-gray-200">Next up</h3>
                  {scheduledCalls.length > 0 && (
                    <span className="px-1.5 py-0.5 rounded-full bg-purple-500/20 text-purple-300 text-[10px] font-bold">
                      {scheduledCalls.length}
                    </span>
                  )}
                </div>
                {readyNowCount > 0 ? (
                  <span className="text-[10px] text-emerald-400 font-semibold animate-pulse">
                    {readyNowCount} ready
                  </span>
                ) : nextCallTime ? (
                  <span className="text-[10px] text-gray-400">
                    Next <CountdownTimer targetTime={nextCallTime} className="text-[10px]" />
                  </span>
                ) : null}
              </div>
              <div className="max-h-[420px] overflow-y-auto">
                {scheduledCalls.length === 0 ? (
                  <div className="px-4 py-6 text-center">
                    <Clock className="w-8 h-8 text-gray-600 mx-auto mb-2" />
                    <p className="text-xs text-gray-500">No calls queued</p>
                  </div>
                ) : (
                  <ul className="divide-y divide-navy-700/50">
                    {scheduledCalls.slice(0, 10).map((lead, index) => {
                      const isReadyNow = !lead.next_retry_at
                      const pct = Math.min(100, ((lead.attempts_today || 0) / (lead.daily_target || 1)) * 100)
                      return (
                        <li
                          key={lead.id}
                          className={`px-3 py-2.5 hover:bg-purple-500/10 cursor-pointer transition-colors ${
                            isReadyNow && index < 3 ? 'bg-emerald-500/5' : ''
                          }`}
                          onClick={() => { setFormResponsesLead(lead); setShowFormResponsesModal(true) }}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-center gap-1.5 min-w-0 flex-1">
                              <span className={`flex-shrink-0 text-[10px] font-bold px-1.5 py-0.5 rounded ${
                                index === 0 ? 'bg-emerald-500/20 text-emerald-400' :
                                index < 3 ? 'bg-cyan-500/20 text-cyan-400' :
                                'bg-gray-700/50 text-gray-400'
                              }`}>
                                #{index + 1}
                              </span>
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-1">
                                  <span className="text-xs font-medium text-gray-200 truncate">
                                    {lead.name || 'Unknown'}
                                  </span>
                                  {lead.salesforce_lead_id && lead.salesforce_instance_url && (
                                    <a
                                      href={`${lead.salesforce_instance_url}/lightning/r/Lead/${lead.salesforce_lead_id}/view`}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                      className="text-[#00A1E0] hover:text-[#00A1E0]/80 flex-shrink-0"
                                      title="View in Salesforce"
                                      onClick={(e) => e.stopPropagation()}
                                    >
                                      <SalesforceIcon className="w-3 h-3" />
                                    </a>
                                  )}
                                </div>
                                <div className="text-[10px] text-gray-500 font-mono truncate">
                                  {lead.phone_number}
                                </div>
                              </div>
                            </div>
                            <span className="text-[10px] text-gray-500 flex-shrink-0">
                              {isReadyNow ? (
                                <span className="text-emerald-400 font-semibold">ready</span>
                              ) : (
                                <CountdownTimer targetTime={lead.next_retry_at || null} />
                              )}
                            </span>
                          </div>
                          <div className="mt-1.5 flex items-center gap-2" title={`Lifetime: ${lead.attempts || 0}/${lead.max_attempts || 5}`}>
                            <div className="flex-1 bg-navy-700 rounded-full h-1">
                              <div
                                className="bg-gradient-to-r from-cyan-500 to-blue-500 h-1 rounded-full transition-all"
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                            <span className="text-[10px] text-gray-500 whitespace-nowrap">
                              {lead.attempts_today || 0}/{lead.daily_target || 1}
                            </span>
                          </div>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            </div>

            {/* Activity Rail — vertical stream */}
            <div className="bg-navy-800/50 rounded-2xl border border-green-500/20 overflow-hidden">
              <div className="px-4 py-2.5 bg-navy-900/40 border-b border-navy-600/50 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4 text-green-400" />
                  <h3 className="text-sm font-semibold text-gray-200">Live Activity</h3>
                </div>
                <button
                  onClick={() => setSoundEnabled(!soundEnabled)}
                  className={`p-1 rounded transition-colors ${
                    soundEnabled ? 'bg-green-500/20 text-green-400' : 'bg-gray-500/20 text-gray-400'
                  }`}
                  title={soundEnabled ? 'Sound On' : 'Sound Off'}
                >
                  {soundEnabled ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
                </button>
              </div>
              <div className="h-64 overflow-y-auto px-3 py-2">
                {activityFeed.length === 0 ? (
                  <div className="text-gray-500 text-xs py-2 text-center">Waiting for activity…</div>
                ) : (
                  <ul className="space-y-1.5">
                    {activityFeed.slice(0, 30).map((item) => (
                      <li
                        key={item.id}
                        className={`flex items-start gap-2 text-[11px] animate-fade-in rounded px-2 py-1.5 border ${
                          item.type === 'connected'
                            ? 'bg-green-500/10 text-green-400 border-green-500/20'
                            : item.type === 'dialing'
                            ? 'bg-cyan-500/10 text-cyan-400 border-cyan-500/20'
                            : item.type === 'voicemail'
                            ? 'bg-yellow-500/10 text-yellow-400 border-yellow-500/20'
                            : item.type === 'no_answer'
                            ? 'bg-orange-500/10 text-orange-400 border-orange-500/20'
                            : item.type === 'failed'
                            ? 'bg-red-500/10 text-red-400 border-red-500/20'
                            : 'bg-gray-500/10 text-gray-400 border-gray-500/20'
                        }`}
                      >
                        <span className="opacity-60 font-mono flex-shrink-0">
                          {item.time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}
                        </span>
                        <span className="break-words">{item.message}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </aside>

          {/* Main Column */}
          <div className="xl:order-1 space-y-4 min-w-0">

        {/* Age Group Selector — lives in the main column, same width as Lead Queue */}
        <div className="bg-navy-800/50 rounded-2xl border border-navy-600/50 p-6">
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

          {/* Age Group Selector Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            {Object.values(ageGroupConfig).map((group) => {
              const isSelected = group.id === 'all'
                ? selectedAgeGroups.includes('all')
                : selectedAgeGroups.includes(group.id)
              const Icon = group.icon
              const groupStats = ageGroupStats[group.id] || { callable: 0, total: 0 }
              const callableToday = groupStats.callable_today ?? groupStats.callable
              const dailyTarget = groupStats.daily_target || 0

              return (
                <button
                  key={group.id}
                  onClick={() => toggleAgeGroup(group.id)}
                  className={`
                    relative flex flex-col items-center justify-center
                    min-h-[120px] p-4 rounded-xl transition-all duration-200
                    ${isSelected
                      ? `${group.colors.bgSelected} ${group.colors.borderSelected} border-2 ring-2 ${group.colors.ring} shadow-lg`
                      : `${group.colors.bg} ${group.colors.border} border hover:bg-opacity-20 hover:scale-[1.02]`
                    }
                    active:scale-[0.98]
                    focus:outline-none focus:ring-2 ${group.colors.ring}
                  `}
                  title={`${group.label}: ${groupStats.callable.toLocaleString()} total callable, ${callableToday.toLocaleString()} still need calls today`}
                >
                  {/* Daily target badge (top-right) */}
                  {dailyTarget > 0 && group.id !== 'all' && (
                    <span className={`absolute top-2 right-2 px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wide
                      ${isSelected ? 'bg-white/20 text-white' : 'bg-navy-700 text-gray-400'}`}>
                      {dailyTarget}/day
                    </span>
                  )}

                  {/* Icon */}
                  <div className={`w-10 h-10 rounded-lg flex items-center justify-center mb-2
                    ${isSelected ? group.colors.iconBg : 'bg-navy-700/50'}`}>
                    <Icon className={`w-5 h-5 ${isSelected ? group.colors.text : 'text-gray-400'}`} />
                  </div>

                  {/* Label */}
                  <span className={`text-sm font-semibold mb-1 ${isSelected ? 'text-white' : 'text-gray-300'}`}>
                    {group.label}
                  </span>

                  {/* Time Range */}
                  <span className="text-[10px] text-gray-500 mb-2">{group.timeRange}</span>

                  {/* Count Badge — now shows "ready today" */}
                  <div className={`px-3 py-1 rounded-full font-bold flex items-baseline gap-1
                    ${isSelected ? `${group.colors.countBg} ${group.colors.text}` : 'bg-navy-600/50 text-gray-400'}`}>
                    <span className="text-lg">{callableToday.toLocaleString()}</span>
                    <span className={`text-xs ${isSelected ? 'opacity-60' : 'text-gray-500'}`}>ready today</span>
                  </div>

                  {/* Total callable (less prominent) */}
                  <span className="text-[10px] text-gray-500 mt-1">
                    {groupStats.callable.toLocaleString()} total / {groupStats.total.toLocaleString()} leads
                  </span>
                </button>
              )
            })}
          </div>

          {/* Queue Logic Info */}
          <div className="mt-4 p-3 bg-navy-700/50 rounded-lg border border-navy-600/50">
            <div className="text-xs text-gray-400 leading-relaxed">
              <span className="text-cyan-400 font-semibold">Daily Call Goals:</span>{' '}
              <span className="text-green-400 font-medium">New</span> leads get 4 calls same-day (5min, 30min, 1hr apart).{' '}
              <span className="text-blue-400 font-medium">Recent</span> leads get 3 calls/day for 6 days.{' '}
              <span className="text-gray-300 font-medium">Stale</span> leads get 1 call/day for up to 30 days.
              "Ready today" = leads that still need more calls today.
            </div>
          </div>
        </div>

        {/* Persistent Lead Queue + Recent Calls panel — lives in the main column,
            sharing horizontal space with the rails on the right. */}
        <div className="bg-navy-800/40 rounded-2xl border border-navy-600/50 overflow-hidden">
          {/* Panel header with tabs */}
          <div className="flex items-center justify-between px-5 py-3 border-b border-navy-600/60 bg-navy-900/40">
            <div className="flex items-center gap-1 bg-navy-900/60 rounded-lg p-1">
              <button
                onClick={() => setDrawerTab('queue')}
                className={`flex items-center gap-2 px-4 py-1.5 rounded-md text-sm font-semibold transition-all ${
                  drawerTab === 'queue'
                    ? 'bg-cyan-500/20 text-cyan-300 shadow-sm'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <Users className="w-4 h-4" />
                Lead Queue
                <span className="px-1.5 py-0.5 bg-navy-700 text-gray-300 text-[10px] font-bold rounded">
                  {filteredLeads.length}{filteredLeads.length !== queue.length ? `/${queue.length}` : ''}
                </span>
              </button>
              <button
                onClick={() => setDrawerTab('recent')}
                className={`flex items-center gap-2 px-4 py-1.5 rounded-md text-sm font-semibold transition-all ${
                  drawerTab === 'recent'
                    ? 'bg-cyan-500/20 text-cyan-300 shadow-sm'
                    : 'text-gray-400 hover:text-gray-200'
                }`}
              >
                <Clock className="w-4 h-4" />
                Recent Calls
                <span className="px-1.5 py-0.5 bg-navy-700 text-gray-300 text-[10px] font-bold rounded">
                  {recentCalls.length}
                </span>
              </button>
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

          {/* Panel body */}
          <div className="p-4">
            {drawerTab === 'queue' ? (
            <div><>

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
                <Select
                  value={statusFilter}
                  onValueChange={(val) => setStatusFilter(val)}
                >
                  <SelectTrigger className="px-4 py-2 bg-navy-700/50 border border-navy-600 rounded-lg text-white focus:outline-none focus:ring-2 focus:ring-cyan-500/50 focus:border-cyan-500">
                    <SelectValue placeholder="All Status" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">All Status</SelectItem>
                    <SelectItem value="new">New</SelectItem>
                    <SelectItem value="queued">Queued</SelectItem>
                    <SelectItem value="calling">Calling</SelectItem>
                    <SelectItem value="contacted">Contacted</SelectItem>
                    <SelectItem value="blocked">Blocked</SelectItem>
                    <SelectItem value="qualified">Qualified</SelectItem>
                    <SelectItem value="not_interested">Not Interested</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>

            {/* Pagination Controls */}
            {filteredLeads.length > 0 && (
              <div className="flex items-center justify-between px-3 py-3 bg-navy-700/30 rounded-lg mb-4">
                {/* Left: Page size selector */}
                <div className="flex items-center gap-2">
                  <span className="text-sm text-gray-400">Show</span>
                  <Select
                    value={pageSize.toString()}
                    onValueChange={(val) => { setPageSize(Number(val)); setCurrentPage(1); }}
                  >
                    <SelectTrigger className="bg-navy-700 border border-navy-600 rounded px-2 py-1 text-sm text-white focus:outline-none focus:ring-2 focus:ring-cyan-500/50">
                      <SelectValue placeholder="25" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="25">25</SelectItem>
                      <SelectItem value="50">50</SelectItem>
                      <SelectItem value="100">100</SelectItem>
                    </SelectContent>
                  </Select>
                  <span className="text-sm text-gray-400">per page</span>
                </div>

                {/* Center: Results count */}
                <span className="text-sm text-gray-400">
                  Showing {filteredLeads.length === 0 ? 0 : ((currentPage - 1) * pageSize) + 1}-{Math.min(currentPage * pageSize, filteredLeads.length)} of {filteredLeads.length} leads
                </span>

                {/* Right: Page navigation */}
                <div className="flex items-center gap-1">
                  <button
                    onClick={() => setCurrentPage(1)}
                    disabled={currentPage === 1}
                    className="p-1.5 rounded bg-navy-600 hover:bg-navy-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    <ChevronDown className="w-4 h-4 text-gray-300 rotate-90" />
                    <ChevronDown className="w-4 h-4 text-gray-300 rotate-90 -ml-2" />
                  </button>
                  <button
                    onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                    disabled={currentPage === 1}
                    className="p-1.5 rounded bg-navy-600 hover:bg-navy-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    <ChevronDown className="w-4 h-4 text-gray-300 rotate-90" />
                  </button>

                  {/* Page numbers */}
                  {getPageNumbers(currentPage, totalPages).map((page, idx) => (
                    page < 0 ? (
                      <span key={`ellipsis-${idx}`} className="px-2 text-gray-500">...</span>
                    ) : (
                      <button
                        key={page}
                        onClick={() => setCurrentPage(page)}
                        className={`px-3 py-1 rounded text-sm font-medium transition-colors ${
                          page === currentPage
                            ? 'bg-cyan-500 text-white'
                            : 'bg-navy-600 text-gray-300 hover:bg-navy-500'
                        }`}
                      >
                        {page}
                      </button>
                    )
                  ))}

                  <button
                    onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                    disabled={currentPage === totalPages || totalPages === 0}
                    className="p-1.5 rounded bg-navy-600 hover:bg-navy-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    <ChevronDown className="w-4 h-4 text-gray-300 -rotate-90" />
                  </button>
                  <button
                    onClick={() => setCurrentPage(totalPages)}
                    disabled={currentPage === totalPages || totalPages === 0}
                    className="p-1.5 rounded bg-navy-600 hover:bg-navy-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                  >
                    <ChevronDown className="w-4 h-4 text-gray-300 -rotate-90" />
                    <ChevronDown className="w-4 h-4 text-gray-300 -rotate-90 -ml-2" />
                  </button>
                </div>
              </div>
            )}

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
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">SF Status</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Insurance</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Created</th>
                      <th className="text-left px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Last Outcome</th>
                      <th className="text-right px-3 py-2 text-xs font-semibold text-gray-400 uppercase tracking-wider">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-navy-700/50">
                    {paginatedLeads.map((lead, idx) => (
                      <tr
                        key={lead.id}
                        className={`transition-colors ${
                          idx === 0 && dialerState?.status === 'running'
                            ? 'bg-cyan-500/10 hover:bg-cyan-500/20'
                            : 'hover:bg-navy-700/30'
                        }`}
                      >
                        <td className="px-3 py-3">
                          <span className="text-gray-500 text-xs font-medium">{(currentPage - 1) * pageSize + idx + 1}</span>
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
                          {getAgeGroupBadge(lead)}
                        </td>
                        <td className="px-3 py-3">
                          {getLeadStatusBadge(lead)}
                        </td>
                        <td className="px-3 py-3" title={`Lifetime: ${lead.attempts || 0}/${lead.max_attempts || 5}`}>
                          <div className="flex items-center gap-1.5">
                            <div className="flex-1 bg-navy-700 rounded-full h-1.5 w-16">
                              <div
                                className={`h-full rounded-full transition-all ${
                                  (lead.attempts_today || 0) >= (lead.daily_target || 1)
                                    ? 'bg-green-500'
                                    : (lead.attempts_today || 0) > 0
                                    ? 'bg-cyan-500'
                                    : 'bg-gray-600'
                                }`}
                                style={{ width: `${Math.min(100, ((lead.attempts_today || 0) / (lead.daily_target || 1)) * 100)}%` }}
                              />
                            </div>
                            <span className="text-gray-400 text-xs font-mono whitespace-nowrap">
                              {lead.attempts_today || 0}/{lead.daily_target || 1} today
                            </span>
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          {lead.sf_status_override ? (
                            <div className="text-amber-400 text-xs truncate max-w-[140px]" title={lead.sf_status_override}>
                              {lead.sf_status_override}
                            </div>
                          ) : (
                            <span className="text-gray-600">—</span>
                          )}
                        </td>
                        <td className="px-3 py-3">
                          {(() => {
                            const status = getInsuranceStatus(lead)
                            if (status === null) return <span className="text-gray-600">—</span>
                            return (
                              <span className={`inline-flex items-center px-2 py-1 rounded-md text-xs font-medium ${
                                status === 'yes'
                                  ? 'bg-green-500/20 text-green-400'
                                  : 'bg-red-500/20 text-red-400'
                              }`}>
                                {status === 'yes' ? 'Yes' : 'No'}
                              </span>
                            )
                          })()}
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
                            {lead.salesforce_lead_id && lead.salesforce_instance_url && (
                              <a
                                href={`${lead.salesforce_instance_url}/lightning/r/Lead/${lead.salesforce_lead_id}/view`}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="p-1.5 bg-[#00A1E0]/20 hover:bg-[#00A1E0]/30 text-[#00A1E0] rounded transition-colors"
                                title="View in Salesforce"
                                onClick={(e) => e.stopPropagation()}
                              >
                                <SalesforceIcon className="w-3.5 h-3.5" />
                              </a>
                            )}
                            <button
                              onClick={() => handleViewFormResponses(lead)}
                              className="p-1.5 bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-400 rounded transition-colors"
                              title="View Form Responses"
                            >
                              <Eye className="w-3.5 h-3.5" />
                            </button>
                            {lead.status !== 'blocked' && lead.status !== 'contacted' && lead.status !== 'claimed' ? (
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

              </>
            </div>
            ) : (
            <div>
              {(() => {
                // Categorize calls for filter counts
                const isConnected = (s: string) => s === 'transferred' || s === 'completed' || s === 'connected'
                const isVoicemail = (s: string) => s === 'voicemail'
                const isNoAnswer = (s: string) => s === 'no_answer' || s === 'no-answer'
                const isFailed = (s: string) => s === 'failed'
                const counts = {
                  all: recentCalls.length,
                  connected: recentCalls.filter(c => isConnected(c.status)).length,
                  voicemail: recentCalls.filter(c => isVoicemail(c.status)).length,
                  no_answer: recentCalls.filter(c => isNoAnswer(c.status)).length,
                  failed: recentCalls.filter(c => isFailed(c.status)).length,
                }
                const searchLc = recentCallsSearch.trim().toLowerCase()
                const filtered = recentCalls.filter(call => {
                  // Outcome filter
                  if (recentCallsFilter === 'connected' && !isConnected(call.status)) return false
                  if (recentCallsFilter === 'voicemail' && !isVoicemail(call.status)) return false
                  if (recentCallsFilter === 'no_answer' && !isNoAnswer(call.status)) return false
                  if (recentCallsFilter === 'failed' && !isFailed(call.status)) return false
                  // Search
                  if (searchLc) {
                    const hay = [call.lead_name, call.to_number, call.account_name, call.agent_name]
                      .filter(Boolean)
                      .join(' ')
                      .toLowerCase()
                    if (!hay.includes(searchLc)) return false
                  }
                  return true
                })

                const filterChip = (key: typeof recentCallsFilter, label: string, count: number, colorClass: string) => (
                  <button
                    onClick={() => setRecentCallsFilter(key)}
                    className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium transition-all border ${
                      recentCallsFilter === key
                        ? `${colorClass} border-current`
                        : 'bg-navy-700/40 text-gray-400 border-navy-600 hover:bg-navy-700/70'
                    }`}
                  >
                    {label}
                    <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                      recentCallsFilter === key ? 'bg-white/10' : 'bg-navy-900/40'
                    }`}>
                      {count}
                    </span>
                  </button>
                )

                return (
                  <>
                    {/* Filter + search bar */}
                    <div className="flex items-center gap-2 flex-wrap mb-3 pb-3 border-b border-navy-700/50">
                      {filterChip('all', 'All', counts.all, 'bg-cyan-500/20 text-cyan-300')}
                      {filterChip('connected', 'Connected', counts.connected, 'bg-green-500/20 text-green-300')}
                      {filterChip('voicemail', 'Voicemail', counts.voicemail, 'bg-yellow-500/20 text-yellow-300')}
                      {filterChip('no_answer', 'No Answer', counts.no_answer, 'bg-orange-500/20 text-orange-300')}
                      {filterChip('failed', 'Failed', counts.failed, 'bg-red-500/20 text-red-300')}
                      <div className="flex-1 min-w-[180px] relative">
                        <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-gray-500" />
                        <input
                          type="text"
                          value={recentCallsSearch}
                          onChange={(e) => setRecentCallsSearch(e.target.value)}
                          placeholder="Search name, phone, facility..."
                          className="w-full bg-navy-900/50 border border-navy-700 text-white text-xs rounded-lg pl-8 pr-2 py-1.5 focus:outline-none focus:border-cyan-500/60"
                        />
                      </div>
                    </div>

                    {filtered.length === 0 ? (
                      <div className="text-center py-12">
                        <Phone className="w-16 h-16 mx-auto mb-4 text-gray-600" />
                        <p className="text-gray-500">
                          {recentCalls.length === 0 ? 'No calls yet today' : 'No calls match these filters'}
                        </p>
                      </div>
                    ) : (
                      <div className="space-y-1.5 max-h-[600px] overflow-y-auto pr-2">
                        {filtered.map((call) => {
                          // Look up the lead in the queue to get salesforce + extra info
                          const linkedLead = queue.find(l => l.id === call.lead_id)
                          const statusColor =
                            isConnected(call.status) ? 'text-green-400' :
                            isVoicemail(call.status) ? 'text-yellow-400' :
                            isNoAnswer(call.status) ? 'text-orange-400' :
                            isFailed(call.status) ? 'text-red-400' :
                            'text-gray-400'
                          const statusBg =
                            isConnected(call.status) ? 'bg-green-500/10 border-green-500/30' :
                            isVoicemail(call.status) ? 'bg-yellow-500/10 border-yellow-500/30' :
                            isNoAnswer(call.status) ? 'bg-orange-500/10 border-orange-500/30' :
                            isFailed(call.status) ? 'bg-red-500/10 border-red-500/30' :
                            'bg-navy-700/30 border-navy-600/50'

                          return (
                            <div
                              key={call.id}
                              className="group flex items-center gap-3 px-3 py-2 bg-navy-700/20 hover:bg-navy-700/40 rounded-lg border border-navy-700/50 transition-colors"
                            >
                              {/* Outcome badge */}
                              <div className={`w-9 h-9 rounded-lg flex items-center justify-center border ${statusBg} flex-shrink-0`}>
                                {getCallStatusIcon(call.status)}
                              </div>

                              {/* Lead identity */}
                              <div className="min-w-0 flex-1">
                                <div className="flex items-center gap-2">
                                  <span className="text-sm text-white font-medium truncate">
                                    {call.lead_name || 'Unknown'}
                                  </span>
                                  {(() => {
                                    // Prefer the live queue lead (always freshest SF ID), but
                                    // fall back to the SF fields embedded on the call record
                                    // itself for Recent Calls after the lead drops out of the
                                    // active queue. Same pattern the form-responses button
                                    // below uses.
                                    const sfId = linkedLead?.salesforce_lead_id || call.salesforce_lead_id
                                    const sfUrl = linkedLead?.salesforce_instance_url || call.salesforce_instance_url
                                    if (!sfId || !sfUrl) return null
                                    return (
                                      <a
                                        href={`${sfUrl}/lightning/r/Lead/${sfId}/view`}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                        className="text-[#00A1E0] hover:text-[#00A1E0]/80 flex-shrink-0"
                                        title="View in Salesforce"
                                        onClick={(e) => e.stopPropagation()}
                                      >
                                        <SalesforceIcon className="w-3.5 h-3.5" />
                                      </a>
                                    )
                                  })()}
                                </div>
                                <div className="flex items-center gap-2 mt-0.5 text-xs text-gray-400">
                                  <CopyablePhone phone={call.to_number} className="text-xs" showIcon={false} />
                                  {call.account_name && (
                                    <span className="truncate">• {call.account_name}</span>
                                  )}
                                </div>
                              </div>

                              {/* AMD badge */}
                              {call.amd_result && (
                                <span className="hidden md:inline-block px-2 py-0.5 bg-navy-900/50 text-gray-400 text-[10px] rounded font-mono uppercase tracking-wider flex-shrink-0">
                                  {call.amd_result}
                                </span>
                              )}

                              {/* Status pill */}
                              <div className={`hidden sm:flex flex-col items-end flex-shrink-0 min-w-[90px]`}>
                                <span className={`text-xs font-semibold capitalize ${statusColor}`}>
                                  {call.status.replace('_', ' ').replace('-', ' ')}
                                </span>
                                <span className="text-[10px] text-gray-500">
                                  {new Date(call.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                                  {call.duration_seconds !== undefined && call.duration_seconds > 0 && ` • ${formatTime(call.duration_seconds)}`}
                                </span>
                              </div>

                              {/* Action buttons — visible on hover, always shown on mobile */}
                              <div className="flex items-center gap-1 flex-shrink-0 opacity-0 group-hover:opacity-100 transition-opacity">
                                <button
                                  onClick={async () => {
                                    if (!call.lead_id) {
                                      toast.error('Cannot redial — no lead ID on this call')
                                      return
                                    }
                                    try {
                                      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/redial-lead`, {
                                        method: 'POST',
                                        headers: getAuthHeaders(),
                                        body: JSON.stringify({ lead_id: call.lead_id }),
                                      })
                                      if (res.ok) toast.success(`Redialing ${call.lead_name || call.to_number}`)
                                      else {
                                        const err = await res.json().catch(() => ({} as any))
                                        toast.error(`Redial failed: ${err.detail || 'Unknown error'}`)
                                      }
                                    } catch {
                                      toast.error('Redial failed')
                                    }
                                  }}
                                  className="p-1.5 rounded bg-green-500/10 hover:bg-green-500/20 text-green-400 transition-colors"
                                  title="Redial this lead — counts as a real attempt"
                                >
                                  <Phone className="w-3.5 h-3.5" />
                                </button>
                                {/*
                                  Form-responses button — always rendered so Recent
                                  Calls matches the queue behavior. The modal handles
                                  the empty-form-data case with its own "No form
                                  responses available" banner, which is friendlier
                                  than a disappearing button. Prefer the live queue
                                  lead when available (freshest data), otherwise
                                  synthesize a minimal DialerLead from the call record
                                  so the modal still has identity + call context to
                                  display. Only bail out if the call has no lead_id
                                  at all (shouldn't happen in practice).
                                */}
                                {(() => {
                                  if (!linkedLead && !call.lead_id) return null
                                  const leadForModal: DialerLead = linkedLead ?? ({
                                    id: call.lead_id,
                                    phone_number: call.to_number,
                                    name: call.lead_name,
                                    facility_name: call.account_name,
                                    status: call.status,
                                    attempts: 0,
                                    form_responses: call.form_responses,
                                    campaign_name: call.campaign_name,
                                    ad_name: call.ad_name,
                                    form_name: call.form_name,
                                  } as DialerLead)
                                  return (
                                    <button
                                      onClick={() => { setFormResponsesLead(leadForModal); setShowFormResponsesModal(true) }}
                                      className="p-1.5 rounded bg-cyan-500/10 hover:bg-cyan-500/20 text-cyan-400 transition-colors"
                                      title="View lead form responses"
                                    >
                                      <FileText className="w-3.5 h-3.5" />
                                    </button>
                                  )
                                })()}
                                <button
                                  onClick={() => {
                                    navigator.clipboard.writeText(call.to_number)
                                    toast.success('Phone copied')
                                  }}
                                  className="p-1.5 rounded bg-navy-600/30 hover:bg-navy-600/60 text-gray-300 transition-colors"
                                  title="Copy phone number"
                                >
                                  <Copy className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </>
                )
              })()}
            </div>
            )}
          </div> {/* end panel body */}
        </div> {/* end panel card */}

          </div> {/* end main column (xl:order-1) */}
        </div> {/* end cockpit grid */}
          </>
        )}

        {/* =========================================================================
            ADMIN TAB CONTENT
        ========================================================================= */}
        {activeTab === 'admin' && (currentUserRole === 'rep_admin' || currentUserRole === 'admin') && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, paddingTop: 8 }}>
            {/* System Statistics */}
            <div className="dialer-kpi-grid">
              <div className="dialer-kpi">
                <div className="dialer-kpi-head">
                  <span>Total Calls Today</span>
                  <Phone className="dialer-kpi-icon" />
                </div>
                <div className="dialer-kpi-value">{adminStats.totalCallsToday}</div>
              </div>

              <div className="dialer-kpi alert">
                <div className="dialer-kpi-head">
                  <span>Total Leads</span>
                  <Users className="dialer-kpi-icon" />
                </div>
                <div className="dialer-kpi-value">{adminStats.totalLeads}</div>
              </div>

              <div className="dialer-kpi ok">
                <div className="dialer-kpi-head">
                  <span>Conversion Rate</span>
                  <TrendingUp className="dialer-kpi-icon" />
                </div>
                <div className="dialer-kpi-value">
                  {adminStats.conversionRate}
                  <span className="unit">%</span>
                </div>
              </div>

              <div className="dialer-kpi warn">
                <div className="dialer-kpi-head">
                  <span>Active Reps</span>
                  <Activity className="dialer-kpi-icon" />
                </div>
                <div className="dialer-kpi-value">{adminStats.activeReps}</div>
              </div>
            </div>

            {/* Rep Status Monitoring */}
            <section className="dialer-panel">
              <div className="dialer-panel-head">
                <div className="dialer-panel-title">
                  Rep Status Monitoring
                  <span className="sub">{adminData?.total_active_calls || 0} active calls</span>
                </div>
                <button
                  type="button"
                  onClick={fetchAdminDashboard}
                  className="dialer-btn dialer-btn-secondary"
                >
                  <RefreshCw className="w-4 h-4" />
                  <span className="dialer-btn-label">Refresh</span>
                </button>
              </div>

              {adminLoading ? (
                <div className="dialer-empty">
                  <Loader2 className="w-8 h-8 animate-spin" style={{ color: 'var(--accent)' }} />
                </div>
              ) : (!adminData?.reps || adminData.reps.length === 0) ? (
                <div className="dialer-empty">
                  <div className="dialer-empty-icon">
                    <Activity className="w-5 h-5" />
                  </div>
                  <div className="dialer-empty-title">No reps found</div>
                </div>
              ) : (
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))',
                    gap: 12,
                  }}
                >
                  {adminData.reps.map((rep) => {
                    const statusPillClass =
                      rep.dialer_status === 'running'
                        ? 'dialer-pill-ok'
                        : rep.dialer_status === 'paused'
                        ? 'dialer-pill-warn'
                        : 'dialer-pill-mute'
                    return (
                      <div key={rep.rep_id} className="dialer-queue-row" style={{ flexDirection: 'column', alignItems: 'stretch', gap: 12 }}>
                        <div className="dialer-queue-row-main" style={{ justifyContent: 'space-between', width: '100%' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
                            <div className="dialer-avatar">
                              {rep.rep_name.split(' ').map(p => p[0]).slice(0, 2).join('').toUpperCase()}
                            </div>
                            <div className="dialer-queue-row-name">{rep.rep_name}</div>
                          </div>
                          <span className={`dialer-pill ${statusPillClass}`}>
                            {rep.dialer_status}
                          </span>
                        </div>
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, fontSize: 12.5 }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                            <span
                              style={{
                                width: 8,
                                height: 8,
                                borderRadius: '50%',
                                background: rep.is_available ? 'var(--ok)' : 'var(--ink-mute)',
                                boxShadow: rep.is_available ? '0 0 8px var(--ok)' : 'none',
                              }}
                            />
                            <span style={{ color: 'var(--ink-soft)' }}>
                              {rep.is_available ? 'Available' : 'Unavailable'}
                            </span>
                          </div>
                          <div style={{ textAlign: 'right' }}>
                            <span className="dialer-num" style={{ color: 'var(--accent)' }}>{rep.active_calls}</span>
                            <span style={{ color: 'var(--ink-mute)', marginLeft: 4 }}>active</span>
                          </div>
                          <div>
                            <span className="dialer-num" style={{ color: 'var(--ok)' }}>{rep.transferred_today}</span>
                            <span style={{ color: 'var(--ink-mute)', marginLeft: 4 }}>transfers</span>
                          </div>
                          <div style={{ textAlign: 'right' }}>
                            <span className="dialer-num" style={{ color: 'var(--warn)' }}>{rep.no_answers_today}</span>
                            <span style={{ color: 'var(--ink-mute)', marginLeft: 4 }}>no answer</span>
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </section>

            {/* Rep Management Section */}
            <section className="dialer-card">
              <div
                className="dialer-panel-head"
                style={{ padding: '20px 22px', borderBottom: '1px solid var(--hairline)' }}
              >
                <div className="dialer-panel-title">
                  Rep Management
                  <span className="sub">{repsList.length} total</span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowCreateRepModal(true)}
                  className="dialer-btn dialer-btn-primary"
                >
                  <UserPlus className="w-4 h-4" />
                  Add Rep
                </button>
              </div>

              {repsListLoading ? (
                <div className="dialer-empty">
                  <Loader2 className="w-8 h-8 animate-spin" style={{ color: 'var(--accent)' }} />
                </div>
              ) : repsList.length === 0 ? (
                <div className="dialer-empty">
                  <div className="dialer-empty-icon">
                    <Users className="w-5 h-5" />
                  </div>
                  <div className="dialer-empty-title">No reps found</div>
                  <div className="dialer-empty-sub">Click "Add Rep" to create one.</div>
                </div>
              ) : (
                <div style={{ overflowX: 'auto' }}>
                  <table className="dialer-table">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Email</th>
                        <th>Role</th>
                        <th>Status</th>
                        <th>Created</th>
                        <th style={{ textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {repsList.map((rep) => (
                        <tr key={rep.id}>
                          <td>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                              <div className="dialer-avatar">
                                {(rep.full_name || rep.email).charAt(0).toUpperCase()}
                              </div>
                              <span style={{ fontWeight: 600 }}>{rep.full_name || '-'}</span>
                            </div>
                          </td>
                          <td>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6, color: 'var(--ink-soft)' }}>
                              <Mail className="w-4 h-4" style={{ color: 'var(--ink-mute)' }} />
                              {rep.email}
                            </div>
                          </td>
                          <td>
                            <span className={`dialer-badge ${rep.role === 'rep_admin' ? 'warn' : 'accent'}`}>
                              {rep.role === 'rep_admin' ? 'Admin' : 'Rep'}
                            </span>
                          </td>
                          <td>
                            <span className={`dialer-pill ${rep.is_active ? 'dialer-pill-ok' : 'dialer-pill-crit'}`}>
                              {rep.is_active ? 'Active' : 'Inactive'}
                            </span>
                          </td>
                          <td className="dialer-num" style={{ color: 'var(--ink-soft)' }}>
                            {new Date(rep.created_at).toLocaleDateString()}
                          </td>
                          <td>
                            <div className="dialer-row-action" style={{ justifyContent: 'flex-end' }}>
                              <button
                                type="button"
                                onClick={() => openEditRepModal(rep)}
                                title="Edit"
                              >
                                <Edit className="w-4 h-4" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleToggleRepActive(rep)}
                                title={rep.is_active ? 'Deactivate' : 'Activate'}
                              >
                                {rep.is_active ? <Ban className="w-4 h-4" /> : <CheckCircle className="w-4 h-4" />}
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteRep(rep)}
                                title="Delete"
                              >
                                <Trash2 className="w-4 h-4" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            {/* Activity Logs (Simplified) */}
            <section className="dialer-panel">
              <div className="dialer-panel-head">
                <div className="dialer-panel-title">
                  Activity Logs
                  <span className="sub">{adminActivityLogs.length} entries</span>
                </div>
              </div>
              <div style={{ maxHeight: 300, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 6 }}>
                {adminActivityLogs.length === 0 ? (
                  <div className="dialer-empty">
                    <div className="dialer-empty-icon">
                      <FileText className="w-5 h-5" />
                    </div>
                    <div className="dialer-empty-title">No recent activity</div>
                  </div>
                ) : (
                  adminActivityLogs.map((log) => {
                    const action = log.action
                    const badgeClass =
                      action.includes('Created') || action.includes('Activated')
                        ? 'ok'
                        : action.includes('Updated')
                        ? 'accent'
                        : action.includes('Deleted')
                        ? 'crit'
                        : action.includes('Deactivated')
                        ? 'warn'
                        : ''
                    return (
                      <div
                        key={log.id}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 14,
                          padding: '10px 12px',
                          background: 'var(--surface-2)',
                          borderRadius: 10,
                          border: '1px solid var(--hairline)',
                        }}
                      >
                        <div className="dialer-num" style={{ fontSize: 11, color: 'var(--ink-mute)', whiteSpace: 'nowrap' }}>
                          {log.time.toLocaleTimeString()}
                        </div>
                        <span className={`dialer-badge${badgeClass ? ' ' + badgeClass : ''}`}>
                          {log.action}
                        </span>
                        <div style={{ flex: 1, color: 'var(--ink-soft)', fontSize: 13 }}>{log.details}</div>
                      </div>
                    )
                  })
                )}
              </div>
            </section>
          </div>
        )}

        {/* =========================================================================
            FACILITIES TAB CONTENT
        ========================================================================= */}
        {activeTab === 'facilities' && (currentUserRole === 'rep_admin' || currentUserRole === 'admin') && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16, paddingTop: 8 }}>
            {/* Header Section */}
            <div className="dialer-toolbar" style={{ gridTemplateColumns: '1fr auto', alignItems: 'center', padding: 0 }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                <div className="dialer-eyebrow">
                  <Building2 className="w-3 h-3" />
                  Facilities
                </div>
                <div className="dialer-h2">
                  {filteredFacilities.length}
                  <span style={{ marginLeft: 8, color: 'var(--ink-mute)', fontWeight: 500, fontSize: 14 }}>
                    {filteredFacilities.length === 1 ? 'facility' : 'facilities'} found
                  </span>
                </div>
              </div>

              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
                {/* Search Input */}
                <div className="dialer-search" style={{ width: 260 }}>
                  <Search className="w-4 h-4" />
                  <input
                    type="text"
                    placeholder="Search facilities..."
                    value={facilitySearchTerm}
                    onChange={(e) => setFacilitySearchTerm(e.target.value)}
                  />
                </div>

                {/* Filter chips */}
                <div className="dialer-chip-row">
                  <button
                    type="button"
                    onClick={() => setFacilityFilter('all')}
                    className={`dialer-chip${facilityFilter === 'all' ? ' active' : ''}`}
                  >
                    All
                  </button>
                  <button
                    type="button"
                    onClick={() => setFacilityFilter('active')}
                    className={`dialer-chip${facilityFilter === 'active' ? ' active' : ''}`}
                  >
                    Active
                  </button>
                  <button
                    type="button"
                    onClick={() => setFacilityFilter('inactive')}
                    className={`dialer-chip${facilityFilter === 'inactive' ? ' active' : ''}`}
                  >
                    Inactive
                  </button>
                </div>

                {/* Refresh Button */}
                <button
                  type="button"
                  onClick={fetchFacilitiesData}
                  className="dialer-btn dialer-btn-secondary"
                >
                  <RefreshCw className="w-4 h-4" />
                  <span className="dialer-btn-label">Refresh</span>
                </button>
              </div>
            </div>

            {/* Facilities Grid */}
            {facilitiesLoading ? (
              <div className="dialer-empty">
                <Loader2 className="w-8 h-8 animate-spin" style={{ color: 'var(--accent)' }} />
                <div className="dialer-empty-sub">Loading facilities...</div>
              </div>
            ) : filteredFacilities.length === 0 ? (
              <div className="dialer-empty">
                <div className="dialer-empty-icon">
                  <Building2 className="w-5 h-5" />
                </div>
                <div className="dialer-empty-title">No facilities found</div>
                <div className="dialer-empty-sub">
                  {facilitySearchTerm || facilityFilter !== 'all'
                    ? 'Try adjusting your search or filter'
                    : 'Facilities are automatically created from leads data'}
                </div>
              </div>
            ) : (
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
                  gap: 16,
                }}
              >
                {filteredFacilities.map((facility) => {
                  const statusKind: 'ok' | 'warn' | 'mute' = !facility.is_active
                    ? 'mute'
                    : facility.rep_count === 0
                    ? 'warn'
                    : 'ok'
                  const statusLabel =
                    statusKind === 'mute'
                      ? 'Inactive'
                      : statusKind === 'warn'
                      ? 'No reps'
                      : 'Active'
                  const statusPillClass =
                    statusKind === 'ok'
                      ? 'dialer-pill-ok'
                      : statusKind === 'warn'
                      ? 'dialer-pill-warn'
                      : 'dialer-pill-mute'
                  return (
                    <div
                      key={facility.id}
                      className="dialer-panel"
                      style={{ gap: 14 }}
                    >
                      {/* Card Header */}
                      <div className="dialer-panel-head">
                        <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
                          <div className="dialer-avatar lg" style={{ color: facility.is_active ? 'var(--accent)' : 'var(--ink-mute)' }}>
                            <Building2 className="w-5 h-5" />
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div className="dialer-panel-title" style={{ fontSize: 14 }}>
                              {facility.name}
                            </div>
                            {facility.npi && (
                              <div
                                className="dialer-num"
                                style={{
                                  display: 'flex',
                                  alignItems: 'center',
                                  gap: 4,
                                  fontSize: 11,
                                  color: 'var(--ink-mute)',
                                  marginTop: 2,
                                }}
                              >
                                <Hash className="w-3 h-3" />
                                NPI: {facility.npi}
                              </div>
                            )}
                          </div>
                        </div>
                        <span className={`dialer-pill ${statusPillClass}`}>{statusLabel}</span>
                      </div>

                      {/* Stats Row */}
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
                        <div
                          style={{
                            background: 'var(--surface-2)',
                            border: '1px solid var(--hairline)',
                            borderRadius: 10,
                            padding: '10px 8px',
                            textAlign: 'center',
                          }}
                        >
                          <div className="dialer-num" style={{ fontSize: 18, color: 'var(--ink)' }}>
                            {facility.lead_count}
                          </div>
                          <div
                            style={{
                              fontFamily: 'var(--f-mono)',
                              fontSize: 9,
                              fontWeight: 700,
                              letterSpacing: '0.16em',
                              textTransform: 'uppercase',
                              color: 'var(--ink-mute)',
                              marginTop: 2,
                            }}
                          >
                            Leads
                          </div>
                        </div>
                        <div
                          style={{
                            background: 'var(--surface-2)',
                            border: '1px solid var(--hairline)',
                            borderRadius: 10,
                            padding: '10px 8px',
                            textAlign: 'center',
                          }}
                        >
                          <div className="dialer-num" style={{ fontSize: 18, color: 'var(--ink)' }}>
                            {facility.rep_count}
                          </div>
                          <div
                            style={{
                              fontFamily: 'var(--f-mono)',
                              fontSize: 9,
                              fontWeight: 700,
                              letterSpacing: '0.16em',
                              textTransform: 'uppercase',
                              color: 'var(--ink-mute)',
                              marginTop: 2,
                            }}
                          >
                            Reps
                          </div>
                        </div>
                        <div
                          style={{
                            background: 'var(--surface-2)',
                            border: '1px solid var(--hairline)',
                            borderRadius: 10,
                            padding: '10px 8px',
                            textAlign: 'center',
                          }}
                        >
                          <div className="dialer-num" style={{ fontSize: 18, color: 'var(--ink)' }}>
                            {facility.calls_today}
                          </div>
                          <div
                            style={{
                              fontFamily: 'var(--f-mono)',
                              fontSize: 9,
                              fontWeight: 700,
                              letterSpacing: '0.16em',
                              textTransform: 'uppercase',
                              color: 'var(--ink-mute)',
                              marginTop: 2,
                            }}
                          >
                            Calls
                          </div>
                        </div>
                      </div>

                      {/* Transfer Number (CTM) */}
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 8,
                          fontSize: 13,
                          minHeight: 28,
                        }}
                      >
                        {editingTransferFacility === facility.name ? (
                          <>
                            <Phone className="w-4 h-4" style={{ color: 'var(--ink-mute)' }} />
                            <input
                              type="text"
                              value={transferNumberInput}
                              onChange={(e) => setTransferNumberInput(e.target.value)}
                              placeholder="+18441234567"
                              className="dialer-input"
                              style={{ flex: 1, padding: '6px 10px', fontSize: 12.5, fontFamily: 'var(--f-mono)', color: 'var(--accent)' }}
                              autoFocus
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') handleSaveTransferNumber(facility.name)
                                if (e.key === 'Escape') {
                                  setEditingTransferFacility(null)
                                  setTransferNumberInput('')
                                }
                              }}
                            />
                            <button
                              type="button"
                              onClick={() => handleSaveTransferNumber(facility.name)}
                              disabled={savingTransferNumber}
                              className="dialer-btn-icon"
                              style={{ width: 32, height: 32, color: 'var(--ok)' }}
                              title="Save"
                            >
                              {savingTransferNumber ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingTransferFacility(null)
                                setTransferNumberInput('')
                              }}
                              className="dialer-btn-icon"
                              style={{ width: 32, height: 32 }}
                              title="Cancel"
                            >
                              <X className="w-4 h-4" />
                            </button>
                          </>
                        ) : (
                          <>
                            <Phone className="w-4 h-4" style={{ color: 'var(--ink-mute)' }} />
                            <span style={{ color: 'var(--ink-mute)', fontFamily: 'var(--f-mono)', fontSize: 11, letterSpacing: '0.12em', textTransform: 'uppercase' }}>
                              CTM
                            </span>
                            {facility.transfer_number ? (
                              <span className="dialer-num" style={{ color: 'var(--accent)' }}>
                                {formatPhoneDisplay(facility.transfer_number)}
                              </span>
                            ) : (
                              <span style={{ color: 'var(--ink-mute)', fontStyle: 'italic' }}>Not set</span>
                            )}
                            <button
                              type="button"
                              onClick={() => {
                                setEditingTransferFacility(facility.name)
                                setTransferNumberInput(facility.transfer_number || '')
                              }}
                              className="dialer-btn-icon"
                              style={{ width: 28, height: 28, marginLeft: 'auto' }}
                              title="Edit CTM number"
                            >
                              <Edit className="w-3.5 h-3.5" />
                            </button>
                          </>
                        )}
                      </div>

                      {/* External Transfer Number */}
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13 }}>
                        <PhoneForwarded className="w-4 h-4" style={{ color: 'var(--accent-2)' }} />
                        <span style={{ color: 'var(--ink-mute)', fontFamily: 'var(--f-mono)', fontSize: 11, letterSpacing: '0.12em', textTransform: 'uppercase' }}>
                          Transfer
                        </span>
                        {facility.external_transfer_number ? (
                          <span className="dialer-num" style={{ color: 'var(--accent-2)' }}>
                            {formatPhoneDisplay(facility.external_transfer_number)}
                          </span>
                        ) : (
                          <span style={{ color: 'var(--ink-mute)', fontStyle: 'italic' }}>Not set</span>
                        )}
                      </div>

                      {/* Assigned Reps Preview */}
                      {facility.assigned_reps.length > 0 && (
                        <div className="dialer-chip-row">
                          {facility.assigned_reps.slice(0, 3).map((rep) => (
                            <span key={rep.rep_id} className="dialer-chip active" style={{ cursor: 'default' }}>
                              {rep.rep_name}
                            </span>
                          ))}
                          {facility.assigned_reps.length > 3 && (
                            <span className="dialer-chip" style={{ cursor: 'default' }}>
                              +{facility.assigned_reps.length - 3} more
                            </span>
                          )}
                        </div>
                      )}

                      {/* Action Buttons */}
                      <div style={{ display: 'flex', gap: 8, paddingTop: 12, borderTop: '1px solid var(--hairline)' }}>
                        <button
                          type="button"
                          onClick={() => handleOpenRepAssignment(facility)}
                          className="dialer-btn dialer-btn-primary"
                          style={{ flex: 1, justifyContent: 'center' }}
                        >
                          <UserPlus className="w-4 h-4" />
                          Assign Reps
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}

            {/* Legend */}
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                gap: 20,
                fontSize: 12.5,
                color: 'var(--ink-soft)',
                paddingTop: 12,
                borderTop: '1px solid var(--hairline)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="dialer-pill dialer-pill-ok" style={{ padding: '2px 8px', fontSize: 9 }}>
                  Active
                </span>
                <span>with reps</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="dialer-pill dialer-pill-warn" style={{ padding: '2px 8px', fontSize: 9 }}>
                  No reps
                </span>
                <span>assigned</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="dialer-pill dialer-pill-mute" style={{ padding: '2px 8px', fontSize: 9 }}>
                  Inactive
                </span>
                <span>facility disabled</span>
              </div>
            </div>
          </div>
        )}
        {/* =========================================================================
            HISTORY TAB CONTENT
        ========================================================================= */}
        {activeTab === 'history' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            {/* Header Section */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 16,
                flexWrap: 'wrap',
              }}
            >
              <div className="dialer-section-head">
                <div className="dialer-section-head-icon ok">
                  <Clock className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="dialer-section-head-title">Call History</h2>
                  <p className="dialer-section-head-sub">{historyTotal} leads dialed</p>
                </div>
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                {/* Search */}
                <div className="dialer-search" style={{ minWidth: 240, padding: '8px 12px' }}>
                  <Search className="w-4 h-4" />
                  <input
                    type="text"
                    placeholder="Search name or phone..."
                    value={historySearchTerm}
                    onChange={(e) => setHistorySearchTerm(e.target.value)}
                  />
                </div>

                {/* Outcome Filter */}
                <select
                  value={historyOutcomeFilter}
                  onChange={(e) => setHistoryOutcomeFilter(e.target.value)}
                  className="dialer-select"
                  style={{ width: 'auto', padding: '8px 12px' }}
                >
                  <option value="all">All Outcomes</option>
                  <option value="contacted">Contacted</option>
                  <option value="transferred">Transferred</option>
                  <option value="voicemail">Voicemail</option>
                  <option value="no-answer">No Answer</option>
                  <option value="busy">Busy</option>
                  <option value="failed">Failed</option>
                </select>

                {/* Facility Filter */}
                <select
                  value={historyFacilityFilter}
                  onChange={(e) => setHistoryFacilityFilter(e.target.value)}
                  className="dialer-select"
                  style={{ width: 'auto', padding: '8px 12px' }}
                >
                  <option value="all">All Facilities</option>
                  {historyFacilities.map((name: string) => (
                    <option key={name} value={name}>{name}</option>
                  ))}
                </select>

                {/* Refresh */}
                <button
                  onClick={fetchHistory}
                  className="dialer-btn-icon"
                  title="Refresh history"
                >
                  <RefreshCw className={`w-4 h-4 ${historyLoading ? 'animate-spin' : ''}`} />
                </button>
              </div>
            </div>

            {/* Loading State */}
            {historyLoading && (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  padding: '48px 24px',
                  gap: 12,
                  color: 'var(--ink-soft)',
                }}
              >
                <Loader2 className="w-7 h-7 animate-spin" style={{ color: 'var(--accent)' }} />
                <span>Loading call history...</span>
              </div>
            )}

            {/* Empty State */}
            {!historyLoading && filteredHistory.length === 0 && (
              <div className="dialer-empty">
                <div className="dialer-empty-icon">
                  <Clock className="w-6 h-6" />
                </div>
                <div className="dialer-empty-title">No call history yet</div>
                <div className="dialer-empty-sub">
                  {historySearchTerm || historyOutcomeFilter !== 'all' || historyFacilityFilter !== 'all'
                    ? 'No leads match your current filters'
                    : 'Start dialing to see your call history here'}
                </div>
              </div>
            )}

            {/* History Cards Grid */}
            {!historyLoading && filteredHistory.length > 0 && (
              <div className="dialer-cards-grid">
                {filteredHistory.map((lead: any) => {
                  // Outcome → semantic pill
                  const outcomePillClass = (() => {
                    switch (lead.last_outcome) {
                      case 'contacted':
                      case 'transferred':
                        return 'dialer-pill dialer-pill-ok'
                      case 'voicemail':
                      case 'busy':
                        return 'dialer-pill dialer-pill-warn'
                      case 'failed':
                        return 'dialer-pill dialer-pill-crit'
                      case 'screening':
                        return 'dialer-pill dialer-pill-rose'
                      case 'no-answer':
                      default:
                        return 'dialer-pill dialer-pill-mute'
                    }
                  })()
                  const statusPillClass = (() => {
                    switch (lead.dialer_status) {
                      case 'contacted':
                        return 'dialer-pill dialer-pill-ok'
                      case 'do_not_call':
                      case 'invalid':
                        return 'dialer-pill dialer-pill-crit'
                      case 'retry':
                      case 'new':
                        return 'dialer-pill dialer-pill-accent'
                      case 'calling':
                        return 'dialer-pill dialer-pill-warn'
                      case 'not_interested':
                      default:
                        return 'dialer-pill dialer-pill-mute'
                    }
                  })()
                  const attempts = lead.attempts || 0
                  const maxAttempts = lead.max_attempts || 5
                  const progressPct = Math.min((attempts / maxAttempts) * 100, 100)
                  const progressClass =
                    attempts >= maxAttempts ? 'crit' :
                    attempts > maxAttempts / 2 ? 'warn' : ''

                  // Relative time
                  const lastCallAt = lead.last_call_at ? new Date(lead.last_call_at) : null
                  let timeAgo = ''
                  if (lastCallAt) {
                    const diffMs = Date.now() - lastCallAt.getTime()
                    const diffMin = Math.floor(diffMs / 60000)
                    if (diffMin < 1) timeAgo = 'Just now'
                    else if (diffMin < 60) timeAgo = `${diffMin}m ago`
                    else if (diffMin < 1440) timeAgo = `${Math.floor(diffMin / 60)}h ago`
                    else timeAgo = `${Math.floor(diffMin / 1440)}d ago`
                  }

                  return (
                    <div key={lead.id} className="dialer-history-card">
                      {/* Top: Name + State */}
                      <div className="dialer-history-card-head">
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div className="dialer-history-card-name">
                            {lead.full_name || 'Unknown'}
                          </div>
                          <div className="dialer-history-card-phone">{lead.phone_number}</div>
                        </div>
                        {lead.state && (
                          <span className="dialer-badge" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                            <MapPin className="w-3 h-3" />
                            {lead.state}
                          </span>
                        )}
                      </div>

                      {/* Facility + Actions */}
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                        <div className="dialer-history-card-meta" style={{ minWidth: 0 }}>
                          <Building2 className="icon" />
                          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                            {lead.facility_name || 'Unknown'}
                          </span>
                        </div>
                        <div className="dialer-row-action">
                          {/* View Form Responses */}
                          {lead.form_responses && Object.keys(lead.form_responses).length > 0 && (
                            <button
                              onClick={() => handleViewFormResponses(lead as DialerLead)}
                              title="View Form Responses"
                            >
                              <Eye className="w-3.5 h-3.5" />
                            </button>
                          )}
                          {/* Block / Unblock */}
                          {lead.dialer_status === 'do_not_call' ? (
                            <button
                              onClick={async () => { await handleUnblockLead(lead.phone_number); fetchHistory() }}
                              title="Unblock Lead"
                              style={{ color: 'var(--ok)' }}
                            >
                              <CheckCheck className="w-3.5 h-3.5" />
                            </button>
                          ) : lead.dialer_status !== 'contacted' && lead.dialer_status !== 'claimed' ? (
                            <button
                              onClick={async () => { await handleBlockLead(String(lead.id), 'manual'); fetchHistory() }}
                              title="Block / Do Not Contact"
                              style={{ color: 'var(--crit)' }}
                            >
                              <Ban className="w-3.5 h-3.5" />
                            </button>
                          ) : null}
                        </div>
                      </div>

                      {/* Attempts Progress Bar */}
                      <div className="dialer-progress">
                        <div className="dialer-progress-label">
                          <span>Attempts</span>
                          <b>{attempts}/{maxAttempts}</b>
                        </div>
                        <div className="dialer-progress-track">
                          <div
                            className={`dialer-progress-fill ${progressClass}`}
                            style={{ width: `${progressPct}%` }}
                          />
                        </div>
                      </div>

                      {/* Bottom: Outcome + Status + Time */}
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                          {lead.last_outcome && (
                            <span className={outcomePillClass}>
                              {lead.last_outcome === 'no-answer' ? 'No Answer' :
                               lead.last_outcome.charAt(0).toUpperCase() + lead.last_outcome.slice(1)}
                            </span>
                          )}
                          <span className={statusPillClass}>
                            {lead.dialer_status === 'do_not_call' ? 'DNC' :
                             lead.dialer_status === 'not_interested' ? 'Exhausted' :
                             lead.dialer_status.charAt(0).toUpperCase() + lead.dialer_status.slice(1)}
                          </span>
                        </div>
                        {timeAgo && (
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, color: 'var(--ink-mute)' }}>
                            <Clock className="w-3 h-3" />
                            {timeAgo}
                          </span>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            )}

            {/* Results Summary */}
            {!historyLoading && filteredHistory.length > 0 && (
              <div style={{ textAlign: 'center', fontSize: 12.5, color: 'var(--ink-mute)', padding: '8px 0' }}>
                Showing {filteredHistory.length} of {historyTotal} leads
              </div>
            )}
          </div>
        )}

        {/* =========================================================================
            SEARCH TAB CONTENT - Available to ALL reps
        ========================================================================= */}
        {activeTab === 'search' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            {/* Header */}
            <div className="dialer-section-head">
              <div className="dialer-section-head-icon">
                <Search className="w-5 h-5" />
              </div>
              <div>
                <h2 className="dialer-section-head-title">Lead Search</h2>
                <p className="dialer-section-head-sub">
                  {searchTotal > 0 ? `${searchTotal.toLocaleString()} results found` : 'Search any lead across all facilities'}
                </p>
              </div>
            </div>

            {/* Search Input */}
            <div className="dialer-search" style={{ maxWidth: 640, position: 'relative', padding: '12px 14px' }}>
              <Search className="w-5 h-5" />
              <input
                type="text"
                placeholder="Search by name, phone number, or facility (min 3 characters)..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                autoFocus
              />
              {searchQuery && (
                <button
                  onClick={() => { setSearchQuery(''); setSearchLeads([]); setSearchTotal(0) }}
                  className="dialer-btn-ghost"
                  style={{ padding: 4, borderRadius: 8 }}
                >
                  <X className="w-4 h-4" />
                </button>
              )}
            </div>

            {/* Min chars hint */}
            {searchQuery.length > 0 && searchQuery.length < 3 && (
              <p style={{ fontSize: 13, color: 'var(--ink-mute)' }}>Type at least 3 characters to search...</p>
            )}

            {/* Loading */}
            {searchLoading && (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  padding: '48px 24px',
                  gap: 12,
                  color: 'var(--ink-soft)',
                }}
              >
                <Loader2 className="w-7 h-7 animate-spin" style={{ color: 'var(--accent)' }} />
                <span>Searching leads...</span>
              </div>
            )}

            {/* No results */}
            {!searchLoading && searchQuery.length >= 3 && searchLeads.length === 0 && (
              <div className="dialer-empty">
                <div className="dialer-empty-icon">
                  <Search className="w-6 h-6" />
                </div>
                <div className="dialer-empty-title">No leads found</div>
                <div className="dialer-empty-sub">Try a different search term</div>
              </div>
            )}

            {/* Results Table */}
            {!searchLoading && searchLeads.length > 0 && (
              <div className="dialer-card">
                <div style={{ overflowX: 'auto' }}>
                  <table className="dialer-table">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Phone</th>
                        <th>State</th>
                        <th>Facility</th>
                        <th>SF Status</th>
                        <th>Dialer Status</th>
                        <th>In Queue</th>
                        <th>Created</th>
                        <th style={{ textAlign: 'right' }}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {searchLeads.map((lead: any) => {
                        const statusPillClass = (() => {
                          switch (lead.dialer_status) {
                            case 'contacted':
                              return 'dialer-pill dialer-pill-ok'
                            case 'claimed':
                              return 'dialer-pill dialer-pill-rose'
                            case 'do_not_call':
                            case 'invalid':
                              return 'dialer-pill dialer-pill-crit'
                            case 'new':
                            case 'retry':
                            case 'scheduled':
                              return 'dialer-pill dialer-pill-accent'
                            case 'calling':
                              return 'dialer-pill dialer-pill-warn'
                            case 'not_interested':
                            case 'duplicate':
                            default:
                              return 'dialer-pill dialer-pill-mute'
                          }
                        })()

                        return (
                          <tr key={lead.id}>
                            <td>
                              <div style={{ color: 'var(--ink)', fontWeight: 600 }}>{lead.full_name || '—'}</div>
                            </td>
                            <td>
                              <span className="num" style={{ color: 'var(--accent)', fontSize: 12 }}>{lead.phone_number}</span>
                            </td>
                            <td>
                              {lead.state ? (
                                <span className="dialer-badge accent">{lead.state}</span>
                              ) : (
                                <span style={{ color: 'var(--ink-mute)' }}>—</span>
                              )}
                            </td>
                            <td>
                              <span style={{ color: 'var(--accent-2)', fontSize: 12 }}>{lead.facility_name || '—'}</span>
                            </td>
                            <td>
                              {lead.sf_status_override ? (
                                <div
                                  style={{
                                    color: 'var(--warn)',
                                    fontSize: 12,
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'nowrap',
                                    maxWidth: 140,
                                  }}
                                  title={lead.sf_status_override}
                                >
                                  {lead.sf_status_override}
                                </div>
                              ) : (
                                <span style={{ color: 'var(--ink-mute)' }}>—</span>
                              )}
                            </td>
                            <td>
                              <span className={statusPillClass}>{lead.dialer_status}</span>
                            </td>
                            <td>
                              <span
                                style={{
                                  fontSize: 12,
                                  fontWeight: 600,
                                  color: lead.keep_in_dialer ? 'var(--ok)' : 'var(--ink-mute)',
                                }}
                              >
                                {lead.keep_in_dialer ? 'Yes' : 'No'}
                              </span>
                            </td>
                            <td className="num" style={{ color: 'var(--ink-soft)', fontSize: 12 }}>
                              {lead.created_time
                                ? new Date(lead.created_time).toLocaleDateString()
                                : lead.created_at
                                ? new Date(lead.created_at).toLocaleDateString()
                                : '—'}
                            </td>
                            <td>
                              <div className="dialer-row-action" style={{ justifyContent: 'flex-end', display: 'flex' }}>
                                {/* Salesforce Link */}
                                {lead.salesforce_lead_id && lead.salesforce_instance_url && (
                                  <a
                                    href={`${lead.salesforce_instance_url}/lightning/r/Lead/${lead.salesforce_lead_id}/view`}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    title="View in Salesforce"
                                    onClick={(e) => e.stopPropagation()}
                                    style={{
                                      padding: 6,
                                      borderRadius: 8,
                                      display: 'grid',
                                      placeItems: 'center',
                                      color: '#00A1E0',
                                      transition: '120ms',
                                    }}
                                  >
                                    <SalesforceIcon className="w-3.5 h-3.5" />
                                  </a>
                                )}
                                {/* View Form Responses */}
                                {lead.form_responses && Object.keys(lead.form_responses).length > 0 && (
                                  <button
                                    onClick={() => handleViewFormResponses({
                                      id: String(lead.id),
                                      phone_number: lead.phone_number,
                                      status: lead.dialer_status,
                                      attempts: lead.attempts || 0,
                                      full_name: lead.full_name,
                                      facility_name: lead.facility_name,
                                      sheet_name: lead.sheet_name,
                                      platform: lead.platform,
                                      created_time: lead.created_time,
                                      campaign_name: lead.campaign_name,
                                      adset_name: lead.adset_name,
                                      ad_name: lead.ad_name,
                                      form_name: lead.form_name,
                                      form_responses: lead.form_responses,
                                      max_attempts: lead.max_attempts,
                                      last_call_at: lead.last_call_at,
                                      last_outcome: lead.last_outcome,
                                    } as DialerLead)}
                                    title="View Form Responses"
                                  >
                                    <Eye className="w-3.5 h-3.5" />
                                  </button>
                                )}
                                {/* Block / Unblock */}
                                {lead.dialer_status === 'do_not_call' ? (
                                  <button
                                    onClick={async () => {
                                      await handleUnblockLead(lead.phone_number)
                                      fetchSearchResults(searchQuery, searchOffset)
                                    }}
                                    title="Unblock Lead"
                                    style={{ color: 'var(--ok)' }}
                                  >
                                    <CheckCheck className="w-3.5 h-3.5" />
                                  </button>
                                ) : lead.dialer_status !== 'contacted' && lead.dialer_status !== 'claimed' ? (
                                  <>
                                    <button
                                      onClick={async () => {
                                        await handleBlockLead(String(lead.id), 'manual')
                                        fetchSearchResults(searchQuery, searchOffset)
                                      }}
                                      title="Block / Do Not Contact"
                                      style={{ color: 'var(--crit)' }}
                                    >
                                      <Ban className="w-3.5 h-3.5" />
                                    </button>
                                    <button
                                      onClick={async () => {
                                        await handleBlockLead(String(lead.id), 'opt-out')
                                        fetchSearchResults(searchQuery, searchOffset)
                                      }}
                                      title="Opt-Out Request"
                                      style={{ color: 'var(--warn)' }}
                                    >
                                      <ShieldOff className="w-3.5 h-3.5" />
                                    </button>
                                  </>
                                ) : null}
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Pagination */}
                <div className="dialer-tfoot">
                  <span>
                    Showing{' '}
                    <span className="dialer-num" style={{ color: 'var(--ink)' }}>
                      {searchOffset + 1}–{Math.min(searchOffset + searchLimit, searchTotal)}
                    </span>{' '}
                    of{' '}
                    <span className="dialer-num" style={{ color: 'var(--ink)' }}>
                      {searchTotal.toLocaleString()}
                    </span>
                  </span>
                  <div className="dialer-pager">
                    <button
                      onClick={() => fetchSearchResults(searchQuery, Math.max(0, searchOffset - searchLimit))}
                      disabled={searchOffset === 0}
                    >
                      Previous
                    </button>
                    <button
                      onClick={() => fetchSearchResults(searchQuery, searchOffset + searchLimit)}
                      disabled={searchOffset + searchLimit >= searchTotal}
                    >
                      Next
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* Initial empty state */}
            {!searchLoading && searchQuery.length === 0 && (
              <div className="dialer-empty">
                <div className="dialer-empty-icon">
                  <Search className="w-6 h-6" />
                </div>
                <div className="dialer-empty-title">Search All Leads</div>
                <div className="dialer-empty-sub">
                  Search by name, phone number, or facility name across the entire database
                </div>
              </div>
            )}
          </div>
        )}

        {/* =========================================================================
            REPORTS TAB CONTENT (rep_admin only)
        ========================================================================= */}
        {activeTab === 'reports' && (currentUserRole === 'rep_admin' || currentUserRole === 'admin') && (
          <div className="space-y-6">
            {/* Header + Date Range */}
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-rose-500 to-red-600 flex items-center justify-center shadow-lg shadow-rose-500/30">
                  <BarChart3 className="w-6 h-6 text-white" />
                </div>
                <div>
                  <h2 className="text-xl font-bold text-white">Dialer Reports</h2>
                  <p className="text-gray-400 text-sm">In-depth analytics &amp; performance metrics</p>
                </div>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                {[
                  { label: 'Today', days: 0 },
                  { label: '7d', days: 6 },
                  { label: '30d', days: 29 },
                  { label: '90d', days: 89 },
                ].map(p => {
                  const end = new Date().toISOString().slice(0, 10)
                  const sd = new Date(); sd.setDate(sd.getDate() - p.days)
                  const start = sd.toISOString().slice(0, 10)
                  const isActive = reportStartDate === start && reportEndDate === end
                  return (
                    <button
                      key={p.label}
                      onClick={() => handleReportDateChange(start, end)}
                      className={`px-3 py-1.5 text-xs font-medium rounded-xl border transition-all ${
                        isActive
                          ? 'bg-rose-500/20 border-rose-500/50 text-rose-300'
                          : 'bg-navy-800/50 border-navy-600/30 text-gray-400 hover:border-rose-500/30 hover:text-rose-300'
                      }`}
                    >
                      {p.label}
                    </button>
                  )
                })}
                <div className="flex items-center gap-2 ml-2">
                  <input
                    type="date"
                    value={reportStartDate}
                    onChange={e => handleReportDateChange(e.target.value, reportEndDate)}
                    className="px-3 py-1.5 bg-navy-900/80 border border-cyan-500/20 text-white text-xs rounded-xl focus:border-cyan-500/50 focus:outline-none"
                  />
                  <span className="text-cyan-500/40 text-xs">to</span>
                  <input
                    type="date"
                    value={reportEndDate}
                    onChange={e => handleReportDateChange(reportStartDate, e.target.value)}
                    className="px-3 py-1.5 bg-navy-900/80 border border-cyan-500/20 text-white text-xs rounded-xl focus:border-cyan-500/50 focus:outline-none"
                  />
                </div>
              </div>
            </div>

            {/* Sub-tabs */}
            <div className="flex items-center gap-1 bg-navy-900/60 rounded-2xl p-1 border border-cyan-500/10 w-fit">
              {([
                { key: 'overview' as ReportsSubTab, label: 'Overview', icon: <Activity className="w-4 h-4" /> },
                { key: 'reps' as ReportsSubTab, label: 'Reps', icon: <Users className="w-4 h-4" /> },
                { key: 'facilities' as ReportsSubTab, label: 'Facilities', icon: <Building2 className="w-4 h-4" /> },
                { key: 'leads' as ReportsSubTab, label: 'Leads', icon: <Target className="w-4 h-4" /> },
              ]).map(t => (
                <button
                  key={t.key}
                  onClick={() => handleReportSubTabChange(t.key)}
                  className={`flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium transition-all duration-200 ${
                    reportSubTab === t.key
                      ? 'bg-gradient-to-r from-navy-800 to-navy-700 text-white shadow-lg border border-rose-500/20'
                      : 'text-gray-500 hover:text-gray-300 hover:bg-navy-800/40'
                  }`}
                >
                  <span className={reportSubTab === t.key ? 'text-rose-400' : ''}>{t.icon}</span>
                  {t.label}
                </button>
              ))}
            </div>

            {/* Loading State */}
            {reportLoading && (
              <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/20 p-12 text-center">
                <div className="w-10 h-10 rounded-full border-3 border-rose-500/30 border-t-rose-400 animate-spin mx-auto mb-3" />
                <p className="text-cyan-100/70 text-sm">Loading report data...</p>
              </div>
            )}

            {/* ===== OVERVIEW SUB-TAB ===== */}
            {reportSubTab === 'overview' && !reportLoading && reportSummary && (
              <>
                {/* KPI Cards Row 1 */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {[
                    { label: 'Total Calls', value: reportSummary.total_calls.toLocaleString(), icon: <Phone className="w-3.5 h-3.5" />, gradient: 'from-blue-500 to-cyan-600', sub: `${reportSummary.active_reps} reps active` },
                    { label: 'Truly Connected', value: reportSummary.truly_connected_calls.toLocaleString(), icon: <PhoneCall className="w-3.5 h-3.5" />, gradient: 'from-emerald-500 to-teal-600', sub: `${reportSummary.true_connection_rate}% rate` },
                    { label: 'No Answer', value: reportSummary.no_answers.toLocaleString(), icon: <VolumeX className="w-3.5 h-3.5" />, gradient: 'from-slate-500 to-gray-600', sub: `${reportSummary.screening_detected} screening` },
                    { label: 'Transfer Rate', value: `${reportSummary.transfer_rate}%`, icon: <PhoneForwarded className="w-3.5 h-3.5" />, gradient: 'from-violet-500 to-purple-600', sub: `${reportSummary.calls_transferred.toLocaleString()} transfers` },
                  ].map(card => (
                    <div key={card.label} className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 hover:border-cyan-500/30 transition-all p-4">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] text-gray-500 font-medium uppercase tracking-wider">{card.label}</span>
                        <div className={`w-7 h-7 rounded-lg bg-gradient-to-br ${card.gradient} flex items-center justify-center`}>
                          <span className="text-white">{card.icon}</span>
                        </div>
                      </div>
                      <div className="text-2xl font-bold text-white tracking-tight">{card.value}</div>
                      {card.sub && <div className="text-[11px] text-gray-500 mt-0.5">{card.sub}</div>}
                    </div>
                  ))}
                </div>

                {/* KPI Cards Row 2 */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  {[
                    { label: 'Avg Talk Time', value: `${reportSummary.avg_talk_time}s`, icon: <Clock className="w-3.5 h-3.5" />, gradient: 'from-amber-500 to-orange-600', sub: `${Math.round(reportSummary.total_talk_time / 60)} min total` },
                    { label: 'Calls/Rep/Day', value: reportSummary.calls_per_rep_per_day.toString(), icon: <TrendingUp className="w-3.5 h-3.5" />, gradient: 'from-cyan-500 to-blue-600', sub: `${reportSummary.days_in_range} days` },
                    { label: 'Lead Claim Rate', value: `${reportSummary.leads_claimed_rate}%`, icon: <CheckCircle className="w-3.5 h-3.5" />, gradient: 'from-emerald-500 to-green-600', sub: `${reportSummary.leads_claimed} claimed / ${reportSummary.unique_leads_called} called` },
                    { label: 'Utilization', value: `${reportSummary.utilization_rate}%`, icon: <Activity className="w-3.5 h-3.5" />, gradient: 'from-pink-500 to-rose-600', sub: `${Math.round(reportSummary.total_session_time / 3600)}h session time` },
                  ].map(card => (
                    <div key={card.label} className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 hover:border-cyan-500/30 transition-all p-4">
                      <div className="flex items-center justify-between mb-2">
                        <span className="text-[11px] text-gray-500 font-medium uppercase tracking-wider">{card.label}</span>
                        <div className={`w-7 h-7 rounded-lg bg-gradient-to-br ${card.gradient} flex items-center justify-center`}>
                          <span className="text-white">{card.icon}</span>
                        </div>
                      </div>
                      <div className="text-2xl font-bold text-white tracking-tight">{card.value}</div>
                      {card.sub && <div className="text-[11px] text-gray-500 mt-0.5">{card.sub}</div>}
                    </div>
                  ))}
                </div>

                {/* Daily Volume Trend Chart */}
                <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                  <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Daily Call Volume</h3>
                  {reportTrends.length > 0 ? (
                    <ResponsiveContainer width="100%" height={280}>
                      <AreaChart data={reportTrends} margin={{ top: 5, right: 5, bottom: 0, left: 5 }}>
                        <defs>
                          <linearGradient id="gradConnected" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.3} />
                            <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.02} />
                          </linearGradient>
                          <linearGradient id="gradVoicemail" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#f59e0b" stopOpacity={0.3} />
                            <stop offset="100%" stopColor="#f59e0b" stopOpacity={0.02} />
                          </linearGradient>
                          <linearGradient id="gradNoAnswer" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#6b7280" stopOpacity={0.3} />
                            <stop offset="100%" stopColor="#6b7280" stopOpacity={0.02} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="date" tick={{ fontSize: 10, fill: '#6b7280' }} />
                        <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} width={40} />
                        <Tooltip
                          contentStyle={{ background: '#0f172a', border: '1px solid #164e63', borderRadius: '12px', fontSize: '12px' }}
                          labelStyle={{ color: '#94a3b8' }}
                        />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Area type="monotone" dataKey="connected" name="Connected" stackId="1" stroke="#22d3ee" strokeWidth={2} fill="url(#gradConnected)" />
                        <Area type="monotone" dataKey="voicemails" name="Voicemail" stackId="1" stroke="#f59e0b" strokeWidth={1.5} fill="url(#gradVoicemail)" />
                        <Area type="monotone" dataKey="no_answers" name="No Answer" stackId="1" stroke="#6b7280" strokeWidth={1} fill="url(#gradNoAnswer)" />
                      </AreaChart>
                    </ResponsiveContainer>
                  ) : (
                    <p className="text-sm text-gray-600 text-center py-8">No data for selected range</p>
                  )}
                </div>

                {/* Outcome Distribution + Hourly Heatmap side by side */}
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  {/* Outcome Donut */}
                  <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                    <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Call Outcomes</h3>
                    {outcomeDistribution && outcomeDistribution.outcomes.length > 0 ? (
                      <div className="flex items-center gap-6">
                        <ResponsiveContainer width="50%" height={200}>
                          <PieChart>
                            <Pie
                              data={outcomeDistribution.outcomes as unknown as Record<string, unknown>[]}
                              dataKey="count"
                              nameKey="outcome"
                              cx="50%"
                              cy="50%"
                              innerRadius={50}
                              outerRadius={80}
                              paddingAngle={2}
                            >
                              {outcomeDistribution.outcomes.map((entry, i) => {
                                const colors: Record<string, string> = {
                                  Connected: '#22d3ee', 'No Answer': '#6b7280',
                                  Voicemail: '#f59e0b', Busy: '#a78bfa', Screening: '#fb923c', Failed: '#ef4444', Pending: '#475569',
                                }
                                return <Cell key={i} fill={colors[entry.outcome] || '#475569'} />
                              })}
                            </Pie>
                            <Tooltip contentStyle={{ background: '#0f172a', border: '1px solid #164e63', borderRadius: '8px', fontSize: '12px' }} />
                          </PieChart>
                        </ResponsiveContainer>
                        <div className="flex-1 space-y-2">
                          {outcomeDistribution.outcomes.map(o => {
                            const colors: Record<string, string> = {
                              Connected: '#22d3ee', 'No Answer': '#6b7280',
                              Voicemail: '#f59e0b', Busy: '#a78bfa', Screening: '#fb923c', Failed: '#ef4444',
                            }
                            return (
                              <div key={o.outcome} className="flex items-center justify-between">
                                <div className="flex items-center gap-2">
                                  <div className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: colors[o.outcome] || '#475569' }} />
                                  <span className="text-xs text-gray-400">{o.outcome}</span>
                                </div>
                                <div className="flex items-center gap-3">
                                  <span className="text-xs font-medium text-white">{o.count.toLocaleString()}</span>
                                  <span className="text-xs text-gray-500 w-12 text-right">{o.percentage}%</span>
                                </div>
                              </div>
                            )
                          })}
                        </div>
                      </div>
                    ) : (
                      <p className="text-sm text-gray-600 text-center py-8">No data</p>
                    )}
                  </div>

                  {/* Hourly Heatmap */}
                  <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                    <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Calls by Hour (ET)</h3>
                    {hourlyHeatmap.length > 0 ? (
                      <ResponsiveContainer width="100%" height={200}>
                        <BarChart data={hourlyHeatmap.filter(h => h.total_calls > 0)} margin={{ top: 5, right: 5, bottom: 0, left: 5 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                          <XAxis
                            dataKey="hour"
                            tick={{ fontSize: 10, fill: '#6b7280' }}
                            tickFormatter={(h: number) => `${h % 12 || 12}${h < 12 ? 'a' : 'p'}`}
                          />
                          <YAxis tick={{ fontSize: 10, fill: '#6b7280' }} width={30} />
                          <Tooltip
                            contentStyle={{ background: '#0f172a', border: '1px solid #164e63', borderRadius: '8px', fontSize: '12px' }}
                            formatter={(val: number, name: string) => [val, name]}
                          />
                          <Bar dataKey="connected_calls" name="Connected" fill="#22d3ee" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    ) : (
                      <p className="text-sm text-gray-600 text-center py-8">No data</p>
                    )}
                  </div>
                </div>

                {/* State Breakdown */}
                {stateBreakdown.length > 0 && (
                  <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                    <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Calls by State (Top 20)</h3>
                    <div className="space-y-2">
                      {stateBreakdown.map(s => {
                        const maxCalls = stateBreakdown[0]?.total_calls || 1
                        return (
                          <div key={s.state} className="flex items-center gap-3">
                            <div className="w-8 text-right">
                              <span className="text-xs font-bold text-gray-300">{s.state}</span>
                            </div>
                            <div className="flex-1 relative">
                              <div className="h-7 rounded-lg bg-navy-900/60 overflow-hidden flex">
                                <div
                                  className="h-full bg-cyan-500/30 border-l-2 border-cyan-400 flex items-center px-2 transition-all"
                                  style={{ width: `${Math.max((s.connected / maxCalls) * 100, 1)}%` }}
                                >
                                  {s.connected > 0 && <span className="text-[10px] font-medium text-white whitespace-nowrap">{s.connected}</span>}
                                </div>
                              </div>
                            </div>
                            <div className="w-20 text-right flex items-center justify-end gap-2">
                              <span className="text-xs text-gray-400">{s.total_calls}</span>
                              <span className="text-[10px] text-gray-500">({s.connection_rate}%)</span>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )}
              </>
            )}

            {/* ===== REPS SUB-TAB ===== */}
            {reportSubTab === 'reps' && !reportLoading && (
              <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Rep Leaderboard</h3>
                {sortedLeaderboard.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-navy-700/40">
                          {[
                            { key: 'rep_name', label: 'Rep' },
                            { key: 'total_calls', label: 'Calls' },
                            { key: 'connected_calls', label: 'Connected' },
                            { key: 'voicemails', label: 'Voicemail' },
                            { key: 'transfers', label: 'Transfers' },
                            { key: 'true_connection_rate', label: 'Conn %' },
                            { key: 'transfer_rate', label: 'Transfer %' },
                            { key: 'avg_talk_time', label: 'Avg Talk' },
                            { key: 'leads_claimed', label: 'Claimed' },
                            { key: 'claim_rate', label: 'Claim %' },
                            { key: 'calls_per_day', label: 'Calls/Day' },
                            { key: 'utilization_rate', label: 'Util %' },
                            { key: 'days_active', label: 'Days' },
                          ].map(col => (
                            <th
                              key={col.key}
                              onClick={() => handleReportSort(col.key)}
                              className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-3 cursor-pointer hover:text-cyan-400 transition-colors whitespace-nowrap"
                            >
                              <div className="flex items-center gap-1">
                                {col.label}
                                {reportSortCol === col.key ? (
                                  reportSortAsc ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />
                                ) : (
                                  <ArrowUpDown className="w-3 h-3 opacity-30" />
                                )}
                              </div>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {sortedLeaderboard.map(rep => (
                          <tr key={rep.rep_id} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                            <td className="py-2.5 pr-3 text-white font-medium whitespace-nowrap">{rep.rep_name}</td>
                            <td className="py-2.5 pr-3 text-gray-300">{rep.total_calls}</td>
                            <td className="py-2.5 pr-3">
                              <span className="text-emerald-400 font-medium">{rep.connected_calls}</span>
                            </td>
                            <td className="py-2.5 pr-3">
                              <span className={rep.voicemails > 0 ? 'text-amber-400' : 'text-gray-500'}>{rep.voicemails}</span>
                            </td>
                            <td className="py-2.5 pr-3 text-cyan-300">{rep.transfers}</td>
                            <td className="py-2.5 pr-3">
                              <span className={`font-medium ${rep.true_connection_rate >= 30 ? 'text-emerald-400' : rep.true_connection_rate >= 15 ? 'text-amber-400' : 'text-rose-400'}`}>
                                {rep.true_connection_rate}%
                              </span>
                            </td>
                            <td className="py-2.5 pr-3">
                              <span className={`font-medium ${rep.transfer_rate >= 50 ? 'text-emerald-400' : rep.transfer_rate >= 25 ? 'text-amber-400' : 'text-rose-400'}`}>
                                {rep.transfer_rate}%
                              </span>
                            </td>
                            <td className="py-2.5 pr-3 text-gray-300">{rep.avg_talk_time}s</td>
                            <td className="py-2.5 pr-3 text-cyan-300">{rep.leads_claimed}</td>
                            <td className="py-2.5 pr-3">
                              <span className={`font-medium ${rep.claim_rate >= 20 ? 'text-emerald-400' : rep.claim_rate >= 10 ? 'text-amber-400' : 'text-gray-400'}`}>
                                {rep.claim_rate}%
                              </span>
                            </td>
                            <td className="py-2.5 pr-3 text-gray-300">{rep.calls_per_day}</td>
                            <td className="py-2.5 pr-3">
                              <span className={`font-medium ${rep.utilization_rate >= 70 ? 'text-emerald-400' : rep.utilization_rate >= 40 ? 'text-amber-400' : 'text-rose-400'}`}>
                                {rep.utilization_rate}%
                              </span>
                            </td>
                            <td className="py-2.5 pr-3 text-gray-400">{rep.days_active}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-sm text-gray-600 text-center py-8">No rep data for selected range</p>
                )}
              </div>
            )}

            {/* ===== FACILITIES SUB-TAB ===== */}
            {reportSubTab === 'facilities' && !reportLoading && (
              <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Facility Performance</h3>
                {facilityBreakdown.length > 0 ? (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-navy-700/40">
                          {['Facility', 'Calls', 'Transfers', 'Transfer %', 'Total Leads', 'Claimed', 'Claim %', 'New Leads'].map(h => (
                            <th key={h} className="text-left text-[11px] font-medium text-gray-500 uppercase tracking-wider pb-2 pr-4 whitespace-nowrap">{h}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {facilityBreakdown.map(fac => (
                          <tr key={fac.facility_name} className="border-b border-navy-800/30 hover:bg-navy-800/30 transition-colors">
                            <td className="py-2.5 pr-4 text-white font-medium max-w-[200px] truncate">{fac.facility_name}</td>
                            <td className="py-2.5 pr-4 text-gray-300">{fac.total_calls.toLocaleString()}</td>
                            <td className="py-2.5 pr-4 text-cyan-300">{fac.transfers.toLocaleString()}</td>
                            <td className="py-2.5 pr-4">
                              <div className="flex items-center gap-2">
                                <div className="w-16 h-2 bg-navy-900/60 rounded-full overflow-hidden">
                                  <div className="h-full bg-cyan-500/60 rounded-full" style={{ width: `${Math.min(fac.transfer_rate, 100)}%` }} />
                                </div>
                                <span className="text-xs text-gray-400">{fac.transfer_rate}%</span>
                              </div>
                            </td>
                            <td className="py-2.5 pr-4 text-gray-300">{fac.total_leads.toLocaleString()}</td>
                            <td className="py-2.5 pr-4 text-emerald-400">{fac.claimed_leads.toLocaleString()}</td>
                            <td className="py-2.5 pr-4">
                              <div className="flex items-center gap-2">
                                <div className="w-16 h-2 bg-navy-900/60 rounded-full overflow-hidden">
                                  <div className="h-full bg-emerald-500/60 rounded-full" style={{ width: `${Math.min(fac.claim_rate, 100)}%` }} />
                                </div>
                                <span className="text-xs text-gray-400">{fac.claim_rate}%</span>
                              </div>
                            </td>
                            <td className="py-2.5 pr-4">
                              <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${
                                fac.new_leads > 0 ? 'bg-amber-500/20 text-amber-400' : 'bg-gray-800 text-gray-500'
                              }`}>
                                {fac.new_leads}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-sm text-gray-600 text-center py-8">No facility data for selected range</p>
                )}
              </div>
            )}

            {/* ===== LEADS SUB-TAB ===== */}
            {reportSubTab === 'leads' && !reportLoading && leadFunnel && (
              <>
                {/* Lead Funnel Visualization */}
                <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                  <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Lead Funnel</h3>
                  <div className="space-y-3">
                    {(() => {
                      const stages = [
                        { label: 'Total Leads', count: leadFunnel.total_leads, color: '#6366f1' },
                        { label: 'Contacted', count: leadFunnel.contacted, color: '#3b82f6' },
                        { label: 'Connected', count: leadFunnel.connected, color: '#22d3ee' },
                        { label: 'Claimed', count: leadFunnel.claimed, color: '#10b981' },
                        { label: 'Claimed (Period)', count: leadFunnel.claimed_in_range, color: '#34d399' },
                      ]
                      const maxCount = Math.max(...stages.map(s => s.count), 1)
                      return stages.map(s => (
                        <div key={s.label} className="flex items-center gap-3">
                          <div className="w-28 text-right">
                            <span className="text-xs font-medium text-gray-300">{s.label}</span>
                          </div>
                          <div className="flex-1 relative">
                            <div className="h-9 rounded-lg bg-navy-900/60 overflow-hidden">
                              <div
                                className="h-full rounded-lg transition-all duration-500 flex items-center px-3"
                                style={{
                                  width: `${Math.max((s.count / maxCount) * 100, 2)}%`,
                                  backgroundColor: s.color + '33',
                                  borderLeft: `3px solid ${s.color}`,
                                }}
                              >
                                <span className="text-sm font-bold text-white">{s.count.toLocaleString()}</span>
                              </div>
                            </div>
                          </div>
                          <div className="w-14 text-right">
                            <span className="text-xs text-gray-500">
                              {maxCount > 0 ? ((s.count / stages[0].count) * 100).toFixed(1) : 0}%
                            </span>
                          </div>
                        </div>
                      ))
                    })()}
                  </div>
                </div>

                {/* Funnel KPIs + Status Breakdown */}
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                    <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Key Metrics</h3>
                    <div className="grid grid-cols-2 gap-4">
                      <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                        <div className="text-gray-400 text-xs uppercase tracking-wide mb-1">Avg Attempts to Claim</div>
                        <div className="text-2xl font-bold text-cyan-400">{leadFunnel.avg_attempts_to_claim}</div>
                      </div>
                      <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                        <div className="text-gray-400 text-xs uppercase tracking-wide mb-1">Exhausted Leads</div>
                        <div className="text-2xl font-bold text-rose-400">{leadFunnel.exhausted.toLocaleString()}</div>
                        <div className="text-[11px] text-gray-500">Max attempts reached, unclaimed</div>
                      </div>
                      <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                        <div className="text-gray-400 text-xs uppercase tracking-wide mb-1">Claim Rate (All Time)</div>
                        <div className="text-2xl font-bold text-emerald-400">
                          {leadFunnel.total_leads > 0 ? ((leadFunnel.claimed / leadFunnel.total_leads) * 100).toFixed(1) : 0}%
                        </div>
                      </div>
                      <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                        <div className="text-gray-400 text-xs uppercase tracking-wide mb-1">Contact Rate</div>
                        <div className="text-2xl font-bold text-blue-400">
                          {leadFunnel.total_leads > 0 ? ((leadFunnel.contacted / leadFunnel.total_leads) * 100).toFixed(1) : 0}%
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/15 p-5">
                    <h3 className="text-sm font-semibold text-gray-300 uppercase tracking-wider mb-4">Lead Status Distribution</h3>
                    <div className="space-y-2">
                      {Object.entries(leadFunnel.status_breakdown)
                        .sort(([, a], [, b]) => b - a)
                        .map(([status, count]) => {
                          const maxVal = Math.max(...Object.values(leadFunnel.status_breakdown), 1)
                          const statusColors: Record<string, string> = {
                            new: '#3b82f6', queued: '#8b5cf6', calling: '#f59e0b',
                            contacted: '#22d3ee', qualified: '#10b981', not_interested: '#6b7280',
                            invalid: '#ef4444', duplicate: '#f97316',
                          }
                          return (
                            <div key={status} className="flex items-center gap-3">
                              <div className="w-24 text-right">
                                <span className="text-xs text-gray-400 capitalize">{status.replace('_', ' ')}</span>
                              </div>
                              <div className="flex-1 h-6 bg-navy-900/60 rounded overflow-hidden">
                                <div
                                  className="h-full rounded flex items-center px-2 transition-all"
                                  style={{
                                    width: `${Math.max((count / maxVal) * 100, 2)}%`,
                                    backgroundColor: (statusColors[status] || '#475569') + '44',
                                    borderLeft: `2px solid ${statusColors[status] || '#475569'}`,
                                  }}
                                >
                                  <span className="text-[10px] font-medium text-white">{count.toLocaleString()}</span>
                                </div>
                              </div>
                            </div>
                          )
                        })}
                    </div>
                  </div>
                </div>
              </>
            )}

            {/* Empty state when no data loaded yet */}
            {!reportLoading && !reportSummary && reportSubTab === 'overview' && (
              <div className="bg-gradient-to-br from-navy-800/90 to-navy-900/90 backdrop-blur-xl rounded-2xl border border-cyan-500/20 p-12 text-center">
                <BarChart3 className="w-16 h-16 text-gray-600 mx-auto mb-4" />
                <h3 className="text-lg font-medium text-gray-400 mb-2">No Report Data</h3>
                <p className="text-gray-500 text-sm">Select a date range to generate reports</p>
              </div>
            )}
          </div>
        )}

      </main>

      {/* Rep Assignment Modal */}
      {showRepAssignmentModal && selectedFacility && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <div className="bg-navy-800 rounded-2xl border border-purple-500/30 w-full max-w-lg max-h-[80vh] overflow-hidden shadow-2xl shadow-purple-500/20">
            {/* Modal Header */}
            <div className="flex items-center justify-between p-6 border-b border-navy-700 bg-gradient-to-r from-purple-500/10 to-pink-500/10">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-purple-500/20 flex items-center justify-center">
                  <UserPlus className="w-5 h-5 text-purple-400" />
                </div>
                <div>
                  <h3 className="text-lg font-semibold text-white">Assign Reps</h3>
                  <p className="text-sm text-gray-400">{selectedFacility.name}</p>
                </div>
              </div>
              <button
                onClick={() => setShowRepAssignmentModal(false)}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            {/* Modal Content */}
            <div className="p-6 overflow-y-auto max-h-[50vh]">
              {/* Currently Assigned */}
              {selectedRepsForAssignment.size > 0 && (
                <div className="mb-6">
                  <h4 className="text-sm font-medium text-gray-400 uppercase tracking-wide mb-3">Currently Assigned</h4>
                  <div className="space-y-2">
                    {Array.from(selectedRepsForAssignment).map((repId) => {
                      const rep = repsWithStatus.find(r => r.id === repId) || reps.find(r => r.id === repId)
                      if (!rep) return null
                      const repWithSt = rep as RepWithStatus
                      return (
                        <div
                          key={repId}
                          className="flex items-center justify-between p-3 bg-purple-500/10 border border-purple-500/30 rounded-xl"
                        >
                          <div className="flex items-center gap-3">
                            <div className={`w-2.5 h-2.5 rounded-full ${getRepStatusColor(repWithSt.status || 'offline')}`} />
                            <span className="text-white font-medium">{rep.full_name || rep.email}</span>
                            {repWithSt.status && (
                              <span className="text-xs text-gray-400 capitalize">({repWithSt.status.replace('_', ' ')})</span>
                            )}
                          </div>
                          <button
                            onClick={async () => {
                              try {
                                // Call DELETE endpoint to actually remove the rep from the facility
                                const res = await apiFetch(`${API_BASE_URL}/auto-dialer/facilities/${encodeURIComponent(selectedFacility.id)}/reps/${repId}`, {
                                  method: 'DELETE',
                                  headers: getAuthHeaders(),
                                })
                                if (res.ok) {
                                  // Update local state after successful deletion
                                  const newSet = new Set(selectedRepsForAssignment)
                                  newSet.delete(repId)
                                  setSelectedRepsForAssignment(newSet)
                                  toast.success('Rep removed from facility. They should restart their dialer to update.')
                                  // Sync selectedFacility to prevent stale data when saving
                                  if (selectedFacility) {
                                    setSelectedFacility({
                                      ...selectedFacility,
                                      assigned_reps: selectedFacility.assigned_reps.filter(r => r.rep_id !== repId),
                                      rep_count: selectedFacility.rep_count - 1
                                    })
                                  }
                                  // Refresh the facilities list to update the grid immediately
                                  fetchFacilitiesData()
                                  // Refresh lead stats in case current user was unassigned
                                  fetchAgeGroupStats()
                                } else {
                                  const error = await res.json().catch(() => ({ detail: 'Failed to remove rep' }))
                                  toast.error(error.detail || 'Failed to remove rep')
                                }
                              } catch (err) {
                                console.error('Error removing rep:', err)
                                toast.error('Failed to remove rep from facility')
                              }
                            }}
                            className="p-1.5 text-red-400 hover:bg-red-500/20 rounded-lg transition-colors"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      )
                    })}
                  </div>
                </div>
              )}

              {/* Available Reps */}
              <div>
                <h4 className="text-sm font-medium text-gray-400 uppercase tracking-wide mb-3">Available Reps</h4>
                <div className="space-y-2">
                  {repsWithStatus.filter(r => !selectedRepsForAssignment.has(r.id)).length === 0 ? (
                    <p className="text-gray-500 text-sm py-4 text-center">All reps are assigned to this facility</p>
                  ) : (
                    repsWithStatus.filter(r => !selectedRepsForAssignment.has(r.id)).map((rep) => (
                      <label
                        key={rep.id}
                        className="flex items-center gap-3 p-3 bg-navy-700/30 hover:bg-navy-700/50 rounded-xl cursor-pointer transition-colors"
                      >
                        <input
                          type="checkbox"
                          checked={selectedRepsForAssignment.has(rep.id)}
                          onChange={(e) => {
                            const newSet = new Set(selectedRepsForAssignment)
                            if (e.target.checked) {
                              newSet.add(rep.id)
                            } else {
                              newSet.delete(rep.id)
                            }
                            setSelectedRepsForAssignment(newSet)
                          }}
                          className="w-4 h-4 rounded border-navy-600 bg-navy-700 text-purple-500 focus:ring-purple-500 cursor-pointer"
                        />
                        <div className={`w-2.5 h-2.5 rounded-full ${getRepStatusColor(rep.status)}`} />
                        <span className="text-white flex-1">{rep.full_name || rep.email}</span>
                        <span className="text-xs text-gray-400 capitalize">{rep.status.replace('_', ' ')}</span>
                      </label>
                    ))
                  )}
                </div>
              </div>

              {/* Status Legend */}
              <div className="flex items-center gap-4 mt-6 pt-4 border-t border-navy-700 text-xs text-gray-500">
                <div className="flex items-center gap-1.5">
                  <div className="w-2 h-2 rounded-full bg-green-400" />
                  <span>Available</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-2 h-2 rounded-full bg-yellow-400" />
                  <span>Busy</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-2 h-2 rounded-full bg-red-400" />
                  <span>On Call</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <div className="w-2 h-2 rounded-full bg-gray-400" />
                  <span>Offline</span>
                </div>
              </div>
            </div>

            {/* Modal Footer */}
            <div className="flex gap-3 p-6 border-t border-navy-700 bg-navy-900/30">
              <button
                onClick={() => setShowRepAssignmentModal(false)}
                className="flex-1 px-4 py-3 border border-navy-600 text-gray-400 hover:text-white hover:border-navy-500 rounded-xl transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveRepAssignments}
                disabled={repAssignmentLoading}
                className="flex-1 flex items-center justify-center gap-2 px-4 py-3 bg-gradient-to-r from-purple-500 to-pink-600 hover:from-purple-600 hover:to-pink-700 text-white font-medium rounded-xl disabled:opacity-50 transition-all"
              >
                {repAssignmentLoading ? (
                  <Loader2 className="w-5 h-5 animate-spin" />
                ) : (
                  <>
                    <Check className="w-5 h-5" />
                    Save Assignments
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Create Rep Modal */}
      {showCreateRepModal && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-navy-800 rounded-2xl shadow-2xl w-full max-w-md border border-cyan-500/30">
            <div className="p-6 border-b border-navy-700">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold text-white flex items-center gap-2">
                  <UserPlus className="w-5 h-5 text-amber-400" />
                  Create New Rep
                </h2>
                <button
                  onClick={() => setShowCreateRepModal(false)}
                  className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
                >
                  <X className="w-5 h-5 text-gray-400" />
                </button>
              </div>
            </div>

            <div className="p-6 space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-2">Full Name</label>
                <input
                  type="text"
                  value={newRepForm.fullName}
                  onChange={(e) => setNewRepForm({ ...newRepForm, fullName: e.target.value })}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  placeholder="John Doe"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-2">Email</label>
                <input
                  type="email"
                  value={newRepForm.email}
                  onChange={(e) => setNewRepForm({ ...newRepForm, email: e.target.value })}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  placeholder="john@example.com"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-2">Password</label>
                <input
                  type="password"
                  value={newRepForm.password}
                  onChange={(e) => setNewRepForm({ ...newRepForm, password: e.target.value })}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  placeholder="********"
                />
              </div>
            </div>

            <div className="p-6 border-t border-navy-700 flex gap-3">
              <button
                onClick={() => setShowCreateRepModal(false)}
                className="flex-1 px-4 py-3 bg-navy-700 hover:bg-navy-600 text-white font-medium rounded-xl transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleCreateRep}
                disabled={repFormLoading}
                className="flex-1 px-4 py-3 bg-gradient-to-r from-amber-500 to-orange-600 hover:from-amber-600 hover:to-orange-700 text-white font-medium rounded-xl transition-all disabled:opacity-50 flex items-center justify-center gap-2"
              >
                {repFormLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                Create Rep
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Edit Rep Modal */}
      {showEditRepModal && editingRep && (
        <div className="fixed inset-0 bg-black/70 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-navy-800 rounded-2xl shadow-2xl w-full max-w-md border border-cyan-500/30">
            <div className="p-6 border-b border-navy-700">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold text-white flex items-center gap-2">
                  <Edit className="w-5 h-5 text-blue-400" />
                  Edit Rep
                </h2>
                <button
                  onClick={() => {
                    setShowEditRepModal(false)
                    setEditingRep(null)
                  }}
                  className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
                >
                  <X className="w-5 h-5 text-gray-400" />
                </button>
              </div>
            </div>

            <div className="p-6 space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-2">Email (read-only)</label>
                <input
                  type="email"
                  value={editingRep.email}
                  disabled
                  className="w-full px-4 py-3 bg-navy-900 border border-navy-600 rounded-xl text-gray-500 cursor-not-allowed"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-2">Full Name</label>
                <input
                  type="text"
                  value={editRepForm.fullName}
                  onChange={(e) => setEditRepForm({ ...editRepForm, fullName: e.target.value })}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  placeholder="John Doe"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-2">New Password (leave blank to keep current)</label>
                <input
                  type="password"
                  value={editRepForm.password}
                  onChange={(e) => setEditRepForm({ ...editRepForm, password: e.target.value })}
                  className="w-full px-4 py-3 bg-navy-700 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  placeholder="********"
                />
              </div>
              <div className="flex items-center gap-3">
                <input
                  type="checkbox"
                  id="rep-active"
                  checked={editRepForm.isActive}
                  onChange={(e) => setEditRepForm({ ...editRepForm, isActive: e.target.checked })}
                  className="w-5 h-5 rounded border-navy-600 bg-navy-700 text-cyan-500 focus:ring-cyan-500"
                />
                <label htmlFor="rep-active" className="text-gray-300">Active</label>
              </div>
            </div>

            <div className="p-6 border-t border-navy-700 flex gap-3">
              <button
                onClick={() => {
                  setShowEditRepModal(false)
                  setEditingRep(null)
                }}
                className="flex-1 px-4 py-3 bg-navy-700 hover:bg-navy-600 text-white font-medium rounded-xl transition-colors"
              >
                Cancel
              </button>
              <button
                onClick={handleUpdateRep}
                disabled={repFormLoading}
                className="flex-1 px-4 py-3 bg-gradient-to-r from-blue-500 to-cyan-600 hover:from-blue-600 hover:to-cyan-700 text-white font-medium rounded-xl transition-all disabled:opacity-50 flex items-center justify-center gap-2"
              >
                {repFormLoading && <Loader2 className="w-4 h-4 animate-spin" />}
                Save Changes
              </button>
            </div>
          </div>
        </div>
      )}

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
                    <Select
                      value={crmFilter}
                      onValueChange={(val) => setCrmFilter(val)}
                    >
                      <SelectTrigger className="px-4 py-2 bg-navy-700 border border-navy-600 rounded-xl text-white focus:outline-none focus:border-cyan-500">
                        <SelectValue placeholder="All Leads" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All Leads</SelectItem>
                        <SelectItem value="new">New</SelectItem>
                        <SelectItem value="contacted">Contacted</SelectItem>
                        <SelectItem value="qualified">Qualified</SelectItem>
                      </SelectContent>
                    </Select>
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
        <div
          className="dialer-modal-overlay"
          onClick={(e) => { if (e.target === e.currentTarget) setShowTestModal(false) }}
        >
          <div className="dialer-modal" onClick={(e) => e.stopPropagation()}>
            <div className="dialer-modal-head">
              <div className="dialer-modal-title">
                <Phone size={16} />
                <span>Test Call</span>
              </div>
              <button
                type="button"
                onClick={() => setShowTestModal(false)}
                className="dialer-modal-close"
                aria-label="Close test call"
              >
                <X size={16} />
              </button>
            </div>

            <div className="dialer-modal-body">
              <p style={{ fontSize: 13, color: 'var(--ink-soft)', margin: 0 }}>
                Make a single test call to verify the system is working correctly.
              </p>
              <div className="dialer-field">
                <label className="dialer-field-label">Phone number</label>
                <input
                  type="tel"
                  value={testPhone}
                  onChange={(e) => setTestPhone(e.target.value)}
                  placeholder="+1 (555) 123-4567"
                  className="dialer-input"
                />
              </div>
            </div>

            <div className="dialer-modal-foot">
              <button
                type="button"
                onClick={() => setShowTestModal(false)}
                className="dialer-btn-secondary"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleTestCall}
                disabled={!testPhone || testLoading}
                className="dialer-btn-primary"
              >
                {testLoading ? 'Calling…' : 'Call Now'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Form Responses Modal */}
      {showFormResponsesModal && formResponsesLead && (
        <div
          className="dialer-modal-overlay"
          onClick={(e) => { if (e.target === e.currentTarget) setShowFormResponsesModal(false) }}
        >
          <div className="dialer-modal lg" onClick={(e) => e.stopPropagation()}>
            <div className="dialer-modal-head">
              <div className="dialer-modal-title">
                <FileText size={16} />
                <span>Lead Information</span>
                <span className="dialer-modal-title-sub">
                  {formResponsesLead.full_name || 'Unknown'}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setShowFormResponsesModal(false)}
                className="dialer-modal-close"
                aria-label="Close lead information"
              >
                <X size={16} />
              </button>
            </div>

            <div className="dialer-modal-body">
              {/* Basic Lead Info */}
              <div>
                <div className="dialer-field-label" style={{ marginBottom: 10 }}>Basic Information</div>
                <div className="dialer-card" style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 14, padding: 16 }}>
                  <div>
                    <span className="dialer-field-label">Full Name</span>
                    <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.full_name || '—'}</p>
                  </div>
                  <div>
                    <span className="dialer-field-label">Phone Number</span>
                    <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}><CopyablePhone phone={formResponsesLead.phone_number} /></p>
                  </div>
                  <div>
                    <span className="dialer-field-label">State</span>
                    <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.state || '—'}</p>
                  </div>
                  <div>
                    <span className="dialer-field-label">Facility</span>
                    <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.facility_name || '—'}</p>
                  </div>
                  <div>
                    <span className="dialer-field-label">Sheet Name</span>
                    <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.sheet_name || '—'}</p>
                  </div>
                  <div>
                    <span className="dialer-field-label">Platform</span>
                    <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.platform || '—'}</p>
                  </div>
                  <div>
                    <span className="dialer-field-label">Created Time</span>
                    <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>
                      {formResponsesLead.created_time
                        ? new Date(formResponsesLead.created_time).toLocaleString()
                        : '—'}
                    </p>
                  </div>
                  <div>
                    <span className="dialer-field-label">Status</span>
                    <p style={{ margin: '4px 0 0' }}>
                      <span className={
                        formResponsesLead.status === 'new' ? 'dialer-pill dialer-pill-accent' :
                        formResponsesLead.status === 'queued' ? 'dialer-pill dialer-pill-warn' :
                        formResponsesLead.status === 'calling' ? 'dialer-pill dialer-pill-rose' :
                        formResponsesLead.status === 'contacted' ? 'dialer-pill dialer-pill-ok' :
                        formResponsesLead.status === 'claimed' ? 'dialer-pill dialer-pill-rose' :
                        formResponsesLead.status === 'blocked' ? 'dialer-pill dialer-pill-crit' :
                        'dialer-pill dialer-pill-mute'
                      }>
                        {formResponsesLead.status === 'claimed' ? 'Claimed' : formResponsesLead.status}
                      </span>
                    </p>
                  </div>
                </div>
              </div>

              {/* Campaign/Ad Info */}
              {(formResponsesLead.campaign_name || formResponsesLead.adset_name || formResponsesLead.ad_name || formResponsesLead.form_name) && (
                <div>
                  <div className="dialer-field-label" style={{ marginBottom: 10 }}>Campaign Information</div>
                  <div className="dialer-card" style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 14, padding: 16 }}>
                    {formResponsesLead.campaign_name && (
                      <div>
                        <span className="dialer-field-label">Campaign</span>
                        <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.campaign_name}</p>
                      </div>
                    )}
                    {formResponsesLead.adset_name && (
                      <div>
                        <span className="dialer-field-label">Ad Set</span>
                        <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.adset_name}</p>
                      </div>
                    )}
                    {formResponsesLead.ad_name && (
                      <div>
                        <span className="dialer-field-label">Ad</span>
                        <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.ad_name}</p>
                      </div>
                    )}
                    {formResponsesLead.form_name && (
                      <div>
                        <span className="dialer-field-label">Form</span>
                        <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.form_name}</p>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Custom Data (form_responses) */}
              {formResponsesLead.form_responses && Object.keys(formResponsesLead.form_responses).length > 0 ? (
                <div>
                  <div className="dialer-field-label" style={{ marginBottom: 10 }}>
                    Form Responses ({Object.keys(formResponsesLead.form_responses).length} questions)
                  </div>
                  <div className="dialer-card" style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 14 }}>
                    {Object.entries(formResponsesLead.form_responses).map(([key, value], idx, arr) => {
                      const question = key
                        .split('_')
                        .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                        .join(' ')

                      return (
                        <div
                          key={key}
                          style={{
                            paddingBottom: idx === arr.length - 1 ? 0 : 14,
                            borderBottom: idx === arr.length - 1 ? 'none' : '1px solid var(--hairline)',
                          }}
                        >
                          <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--accent)', display: 'block', marginBottom: 4 }}>{question}?</span>
                          <p style={{
                            color: 'var(--ink)',
                            fontSize: 14,
                            wordBreak: 'break-word',
                            background: 'var(--surface-2)',
                            borderRadius: 8,
                            padding: 12,
                            margin: 0,
                          }}>
                            {typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value || '—')}
                          </p>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ) : (
                <div className="dialer-alert warn">
                  <span className="dialer-alert-dot" />
                  <div>
                    <b>No form responses available for this lead</b>
                    <div style={{ fontSize: 12, color: 'var(--ink-soft)', marginTop: 4 }}>
                      This lead may have been imported without form data, or the form questions were not captured.
                    </div>
                  </div>
                </div>
              )}

              {/* Call Tracking Info */}
              {(formResponsesLead.attempts || formResponsesLead.last_call_at || formResponsesLead.last_outcome) && (
                <div>
                  <div className="dialer-field-label" style={{ marginBottom: 10 }}>Call History</div>
                  <div className="dialer-card" style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 14, padding: 16 }}>
                    {formResponsesLead.attempts !== undefined && (
                      <div>
                        <span className="dialer-field-label">Attempts</span>
                        <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{formResponsesLead.attempts} / {formResponsesLead.max_attempts || 5}</p>
                      </div>
                    )}
                    {formResponsesLead.last_call_at && (
                      <div>
                        <span className="dialer-field-label">Last Call</span>
                        <p style={{ color: 'var(--ink)', margin: '4px 0 0', fontSize: 13 }}>{new Date(formResponsesLead.last_call_at).toLocaleString()}</p>
                      </div>
                    )}
                    {formResponsesLead.last_outcome && (
                      <div>
                        <span className="dialer-field-label">Last Outcome</span>
                        <p style={{ margin: '4px 0 0' }}>
                          <span className={
                            formResponsesLead.last_outcome === 'answered' ? 'dialer-pill dialer-pill-ok' :
                            formResponsesLead.last_outcome === 'voicemail' ? 'dialer-pill dialer-pill-accent' :
                            formResponsesLead.last_outcome === 'no-answer' ? 'dialer-pill dialer-pill-warn' :
                            formResponsesLead.last_outcome === 'busy' ? 'dialer-pill dialer-pill-warn' :
                            'dialer-pill dialer-pill-mute'
                          }>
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
                  <div className="dialer-field-label" style={{ marginBottom: 10 }}>Raw Form Responses JSON</div>
                  <div className="dialer-card" style={{ padding: 16, overflowX: 'auto' }}>
                    <pre style={{ fontSize: 12, color: 'var(--ink-soft)', fontFamily: 'var(--f-mono)', margin: 0 }}>
                      {JSON.stringify(formResponsesLead.form_responses, null, 2)}
                    </pre>
                  </div>
                </div>
              )}
            </div>

            <div className="dialer-modal-foot">
              <button
                type="button"
                onClick={() => setShowFormResponsesModal(false)}
                className="dialer-btn-primary"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Connected Call Decision Modal (Phase 5) */}
      {showDecisionModal && pendingDecisionLead && (
        <div className="dialer-modal-overlay">
          <div className="dialer-modal" onClick={(e) => e.stopPropagation()}>
            <div className="dialer-modal-head">
              <div className="dialer-modal-title">
                <PhoneIncoming size={16} style={{ color: 'var(--ok)' }} />
                <span>Call Connected</span>
              </div>
            </div>

            <div className="dialer-modal-body">
              <div className="dialer-card" style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 8 }}>
                <p style={{ margin: 0, fontSize: 13 }}>
                  <span className="dialer-field-label" style={{ marginRight: 8 }}>Name</span>
                  <span style={{ color: 'var(--ink)', fontWeight: 500 }}>
                    {pendingDecisionLead.first_name} {pendingDecisionLead.last_name}
                  </span>
                </p>
                <p style={{ margin: 0, fontSize: 13 }}>
                  <span className="dialer-field-label" style={{ marginRight: 8 }}>Phone</span>
                  <span style={{ color: 'var(--ink)', fontWeight: 500 }}>{pendingDecisionLead.phone_number}</span>
                </p>
                <p style={{ margin: 0, fontSize: 13 }}>
                  <span className="dialer-field-label" style={{ marginRight: 8 }}>Facility</span>
                  <span style={{ color: 'var(--ink)', fontWeight: 500 }}>{pendingDecisionLead.facility_name}</span>
                </p>
              </div>
              <p style={{ color: 'var(--ink-soft)', margin: 0, fontSize: 13 }}>
                What would you like to do with this lead?
              </p>
            </div>

            <div className="dialer-modal-foot">
              <button
                type="button"
                onClick={() => submitLeadDecision('keep_in_dialer')}
                className="dialer-btn-secondary"
              >
                Keep in Dialer
              </button>
              <button
                type="button"
                onClick={() => submitLeadDecision('claim')}
                className="dialer-btn-primary"
              >
                Claim Lead
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Comprehensive Claim Modal - Shows ALL lead data when call connects.
          Backdrop dims to /40 when the BEN drawer is open so the rep can see
          and interact with the eligibility tool while still on the call.
          Portaled to <body> so the modal stays visible even when AutoDialer
          itself is hidden (rep navigated to /crm or /ben mid-call).
          Hidden (but data preserved) when activeCall.claimModalMinimized
          is true — see the Minimize button in the header. */}
      {claimModalData && !activeCall.claimModalMinimized && (
        <ClaimModalPortal>
        <div className={`fixed inset-0 ${isBenOpen ? 'bg-black/40' : 'bg-black/70'} backdrop-blur-sm flex items-center justify-center z-[60]`}>
          <div className="bg-navy-800 rounded-2xl shadow-2xl max-w-2xl w-full mx-4 border border-navy-600 overflow-hidden animate-fade-in max-h-[90vh] flex flex-col">
            {/* Header — green gradient when active, red when ended */}
            <div className={`p-6 ${isCallActive ? 'bg-gradient-to-r from-green-600 via-emerald-500 to-teal-500' : 'bg-gradient-to-r from-red-700 via-red-600 to-red-500'}`}>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-4">
                  <div className={`w-14 h-14 rounded-full flex items-center justify-center ${isCallActive ? 'bg-white/20 animate-pulse' : 'bg-white/20'}`}>
                    {isCallActive ? <PhoneIncoming className="w-7 h-7 text-white" /> : <PhoneOff className="w-7 h-7 text-white" />}
                  </div>
                  <div>
                    <div className={`font-medium uppercase tracking-wider flex items-center gap-2 ${isCallActive ? 'text-white/80 text-xs' : 'text-white text-sm'}`}>
                      {isCallActive && <span className="inline-block w-2.5 h-2.5 bg-white rounded-full animate-ping" />}
                      {isCallActive ? 'CALL IN PROGRESS' : (disconnectReason || 'CALL ENDED')}
                    </div>
                    <div className="text-white text-2xl font-bold">
                      {claimModalData.lead_name || 'Unknown Caller'}
                    </div>
                    <div className="flex items-center gap-3 mt-1">
                      <CopyablePhone
                        phone={claimModalData.lead_phone}
                        className="text-lg text-white/90 font-mono"
                      />
                      {claimModalData.lead_state && (
                        <span className="px-2.5 py-0.5 bg-white/20 text-white rounded-lg text-sm font-medium flex items-center gap-1">
                          <MapPin className="w-3.5 h-3.5" />
                          {claimModalData.lead_state}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
                <div className="flex items-start gap-3">
                  <div className="text-right">
                    <div className="text-white/70 text-xs uppercase tracking-wide">Duration</div>
                    <div className="text-white text-2xl font-mono font-bold">
                      <CallTimer startTime={claimModalData.timestamp} />
                    </div>
                  </div>
                  {/* Minimize — hides the modal without dispositioning so the
                      rep can interact with the BEN slideout, navigate to
                      another page, etc. We keep claimModalData populated
                      (so the MiniCallBar can still show the caller's name
                      / phone) and just flip the minimized flag — the
                      portaled modal JSX checks that flag and hides. The
                      "Claim" button on MiniCallBar flips it back to false.
                      Disabled while a decision is mid-submission so we
                      don't orphan a pending Salesforce sync. */}
                  <button
                    type="button"
                    onClick={() => activeCall.setClaimModalMinimized(true)}
                    disabled={isSubmittingDecision}
                    className="text-white/80 hover:text-white p-1.5 rounded-lg hover:bg-white/10 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
                    aria-label="Minimize claim modal"
                    title="Minimize — call stays active"
                  >
                    <Minimize2 className="w-5 h-5" />
                  </button>
                </div>
              </div>
            </div>

            {/* Standalone Mode: Audio Status Bar with call controls */}
            {isStandaloneMode && isCallActive && (
              <div className="bg-cyan-500/10 border-t border-b border-cyan-500/20 px-6 py-2.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    {twilioDevice?.activeCall ? (
                      <>
                        <span className="inline-block w-2 h-2 bg-green-400 rounded-full animate-pulse" />
                        <Mic className="w-4 h-4 text-cyan-400" />
                        <span className="text-cyan-300 text-xs font-medium">Audio connected — speaking through browser</span>
                      </>
                    ) : (
                      <>
                        <span className="inline-block w-2 h-2 bg-amber-400 rounded-full animate-pulse" />
                        <span className="text-amber-300 text-xs font-medium">Connecting audio...</span>
                      </>
                    )}
                  </div>
                  {twilioDevice?.activeCall && (
                    <div className="flex items-center gap-2">
                      <button
                        onClick={twilioDevice.toggleMute}
                        className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
                          twilioDevice.isMuted
                            ? 'bg-amber-500/20 text-amber-400 hover:bg-amber-500/30'
                            : 'bg-navy-700/50 text-gray-300 hover:bg-navy-600/50'
                        }`}
                      >
                        {twilioDevice.isMuted ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
                        {twilioDevice.isMuted ? 'Unmute' : 'Mute'}
                      </button>
                      {!decisionSubmitted && !warmTransferActive && (
                        <button
                          onClick={() => {
                            setTransferPanelOpen(true)
                            // Scroll the transfer panel into view after it opens
                            setTimeout(() => {
                              document.getElementById('transfer-panel-anchor')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
                            }, 50)
                          }}
                          className="flex items-center gap-1.5 px-3 py-1.5 bg-blue-500/20 text-blue-300 hover:bg-blue-500/30 rounded-lg text-xs font-medium transition-all"
                          title="Warm or blind transfer to facility / number"
                        >
                          <PhoneForwarded className="w-3.5 h-3.5" />
                          Transfer
                        </button>
                      )}
                      <button
                        onClick={twilioDevice.disconnectCall}
                        className="flex items-center gap-1.5 px-3 py-1.5 bg-red-500/20 text-red-400 hover:bg-red-500/30 rounded-lg text-xs font-medium transition-all"
                      >
                        <PhoneOff className="w-3.5 h-3.5" />
                        Hang Up
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Disconnect Reason Banner */}
            {disconnectReason && (
              <div className="bg-red-500/20 border-t border-b border-red-500/30 px-6 py-3 animate-pulse">
                <div className="flex items-center gap-2">
                  <PhoneOff className="w-5 h-5 text-red-400 flex-shrink-0" />
                  <p className="text-red-400 text-sm font-semibold">{disconnectReason}</p>
                </div>
              </div>
            )}

            {/* Dialer Paused Indicator */}
            {dialerState?.is_paused && (
              <div className="bg-yellow-500/20 border-t border-b border-yellow-500/30 px-6 py-3">
                <div className="flex items-center gap-2">
                  <Pause className="w-5 h-5 text-yellow-400 flex-shrink-0" />
                  <p className="text-yellow-400 text-sm font-medium">
                    Dialer is paused - click Resume when ready for next call
                  </p>
                </div>
              </div>
            )}

            {/* Content - Scrollable */}
            <div className="p-6 overflow-y-auto flex-1 min-h-0">
              {/* Facility & Campaign Grid */}
              <div className="grid grid-cols-2 gap-4 mb-5">
                <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                  <div className="flex items-center gap-2 text-gray-400 text-xs uppercase tracking-wide mb-1.5">
                    <Building2 className="w-3.5 h-3.5" />
                    Facility
                  </div>
                  <div className="text-white font-medium text-lg">
                    {claimModalData.facility_name || 'Unknown'}
                  </div>
                </div>
                <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                  <div className="flex items-center gap-2 text-gray-400 text-xs uppercase tracking-wide mb-1.5">
                    <TrendingUp className="w-3.5 h-3.5" />
                    Campaign
                  </div>
                  <div className="text-white font-medium text-lg">
                    {claimModalData.campaign_name || 'Unknown'}
                  </div>
                </div>
              </div>

              {/* Ad & Form Name Grid - Only if available */}
              {(claimModalData.ad_name || claimModalData.form_name) && (
                <div className="grid grid-cols-2 gap-4 mb-5">
                  {claimModalData.ad_name && (
                    <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                      <div className="flex items-center gap-2 text-gray-400 text-xs uppercase tracking-wide mb-1.5">
                        <Zap className="w-3.5 h-3.5" />
                        Ad Name
                      </div>
                      <div className="text-white font-medium">
                        {claimModalData.ad_name}
                      </div>
                    </div>
                  )}
                  {claimModalData.form_name && (
                    <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                      <div className="flex items-center gap-2 text-gray-400 text-xs uppercase tracking-wide mb-1.5">
                        <FileText className="w-3.5 h-3.5" />
                        Form Name
                      </div>
                      <div className="text-white font-medium">
                        {claimModalData.form_name}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Call History Section */}
              <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600 mb-5">
                <div className="flex items-center gap-2 text-gray-400 text-xs uppercase tracking-wide mb-3">
                  <Clock className="w-3.5 h-3.5" />
                  Call History
                </div>
                <div className="grid grid-cols-3 gap-4">
                  <div>
                    <div className="text-gray-500 text-xs">Attempts</div>
                    <div className="text-cyan-400 font-bold text-xl">{claimModalData.attempts}</div>
                  </div>
                  <div>
                    <div className="text-gray-500 text-xs">Last Outcome</div>
                    <div className="text-white font-medium">
                      {claimModalData.last_outcome || 'First Call'}
                    </div>
                  </div>
                  <div>
                    <div className="text-gray-500 text-xs">Agent</div>
                    <div className="text-white font-medium">
                      {claimModalData.agent_name || 'Unassigned'}
                    </div>
                  </div>
                </div>
              </div>

              {/* Form Responses Section - All Key-Value Pairs */}
              {claimModalData.form_responses && Object.keys(claimModalData.form_responses).length > 0 && (
                <div className="bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                  <div className="flex items-center gap-2 text-gray-400 text-xs uppercase tracking-wide mb-3">
                    <FileText className="w-3.5 h-3.5" />
                    Form Responses
                  </div>
                  <div className="space-y-2 max-h-40 overflow-y-auto">
                    {Object.entries(claimModalData.form_responses).map(([key, value]) => (
                      <div key={key} className="flex justify-between items-start py-2 border-b border-navy-700 last:border-0">
                        <span className="text-gray-400 text-sm capitalize">
                          {key.replace(/_/g, ' ')}
                        </span>
                        <span className="text-white text-sm font-medium text-right max-w-[60%] break-words">
                          {String(value) || '-'}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Salesforce Integration Section */}
              {salesforceConnected && salesforceStatuses.length > 0 && (
                <div className="mt-5 bg-navy-900/60 rounded-xl p-4 border border-navy-600">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2 text-gray-400 text-xs uppercase tracking-wide">
                      <FileText className="w-3.5 h-3.5" />
                      Salesforce Update (Optional)
                    </div>
                    {claimModalData?.salesforce_lead_id && claimModalData?.salesforce_instance_url && (
                      <a
                        href={`${claimModalData.salesforce_instance_url}/lightning/r/Lead/${claimModalData.salesforce_lead_id}/view`}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="flex items-center gap-1.5 px-2.5 py-1 bg-[#00A1E0]/20 hover:bg-[#00A1E0]/30 text-[#00A1E0] rounded-lg transition-colors border border-[#00A1E0]/50 text-xs font-medium"
                        title="View this lead in Salesforce"
                      >
                        <SalesforceIcon className="w-3.5 h-3.5" />
                        View in Salesforce
                      </a>
                    )}
                  </div>

                  {/* Status Dropdown */}
                  <div className="mb-4">
                    <label className="block text-gray-400 text-sm mb-2">Lead Status</label>
                    <select
                      value={selectedSalesforceStatus}
                      onChange={(e) => setSelectedSalesforceStatus(e.target.value)}
                      className="w-full bg-navy-800 border border-navy-600 rounded-lg px-3 py-2 text-white focus:outline-none focus:border-cyan-500 transition-colors"
                    >
                      <option value="">-- No Change --</option>
                      {salesforceStatuses.map((status) => (
                        <option key={status.value} value={status.value}>
                          {status.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  {/* Disposition Dropdown — writes to Lead.Disposition__c on SF.
                      Only renders if the org has dispositions configured, so
                      tenants without this custom picklist don't see an empty
                      control. */}
                  {salesforceDispositions.length > 0 && (
                    <div className="mb-4">
                      <label className="block text-gray-400 text-sm mb-2">Disposition</label>
                      <select
                        value={selectedSalesforceDisposition}
                        onChange={(e) => setSelectedSalesforceDisposition(e.target.value)}
                        className="w-full bg-navy-800 border border-navy-600 rounded-lg px-3 py-2 text-white focus:outline-none focus:border-cyan-500 transition-colors"
                      >
                        <option value="">-- No Change --</option>
                        {salesforceDispositions.map((d) => (
                          <option key={d.value} value={d.value}>
                            {d.label}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  {/* Activity Log Notes — saved as a Salesforce Task */}
                  <div className="mb-4">
                    <label className="block text-gray-400 text-sm mb-2">
                      Activity Log Notes (saved as Task)
                    </label>
                    <textarea
                      value={callLogNotes}
                      onChange={(e) => setCallLogNotes(e.target.value)}
                      maxLength={5000}
                      rows={3}
                      placeholder="Follow-up actions, next steps, etc..."
                      className="w-full bg-navy-800 border border-navy-600 rounded-lg px-3 py-2 text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 transition-colors resize-none"
                    />
                    <div className="text-gray-500 text-xs mt-1 text-right">
                      {callLogNotes.length} / 5000 characters
                    </div>
                  </div>

                  {/* Assign-as-owner toggle. Defaults off — reps opt in only
                      when they actually want to take ownership of the lead
                      in Salesforce. */}
                  <label className="flex items-center gap-2 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={assignOwner}
                      onChange={(e) => setAssignOwner(e.target.checked)}
                      className="w-4 h-4 accent-cyan-500"
                    />
                    <span className="text-gray-300 text-sm">
                      Assign me as the owner of this lead in Salesforce
                    </span>
                  </label>
                </div>
              )}
              {/* Warm Transfer Active — Complete/Cancel buttons */}
              {isStandaloneMode && warmTransferActive && warmTransferInfo && (
                <div className="mt-4 pt-4 border-t border-blue-500/40">
                  <div className="p-4 rounded-xl border-2 border-blue-500/40 bg-blue-500/10">
                    <div className="flex items-center justify-between mb-3">
                      <div>
                        <div className="text-xs text-blue-300 uppercase tracking-wide mb-1">Warm Transfer In Progress</div>
                        <div className="text-sm text-white font-medium">
                          → {warmTransferInfo.facility_name || warmTransferInfo.transfer_to}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="inline-block w-2 h-2 rounded-full bg-blue-400 animate-pulse" />
                        <span className="text-xs text-blue-300">
                          {warmTransferDestStatus === 'answered' || warmTransferDestStatus === 'in-progress' ? 'Connected' :
                           warmTransferDestStatus === 'ringing' ? 'Ringing...' :
                           warmTransferDestStatus === 'no-answer' ? 'No answer' :
                           warmTransferDestStatus === 'busy' ? 'Busy' :
                           warmTransferDestStatus === 'failed' ? 'Failed' :
                           'Starting...'}
                        </span>
                      </div>
                    </div>
                    {/* Explainer: which button does what */}
                    <div className="mb-3 grid grid-cols-2 gap-2 text-[11px] leading-snug">
                      <div className="p-2 rounded-lg bg-green-500/5 border border-green-500/20">
                        <div className="font-semibold text-green-300 mb-0.5">Complete Transfer</div>
                        <div className="text-gray-300">You drop off. Lead stays connected to facility — successful handoff.</div>
                      </div>
                      <div className="p-2 rounded-lg bg-red-500/5 border border-red-500/20">
                        <div className="font-semibold text-red-300 mb-0.5">Cancel Transfer</div>
                        <div className="text-gray-300">Facility drops off. You stay on the call with the lead.</div>
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={async () => {
                          try {
                            await apiFetch(`${API_BASE_URL}/auto-dialer/my/complete-warm-transfer`, {
                              method: 'POST',
                              headers: getAuthHeaders(),
                              body: JSON.stringify({ call_sid: warmTransferInfo.call_sid }),
                            })
                            toast.success('Transfer completed')
                            setWarmTransferActive(false)
                            setWarmTransferInfo(null)
                            setWarmTransferDestStatus('')
                            setIsCallActive(false)
                            setTransferPanelOpen(false)
                            setTimeout(() => { setClaimModalData(null); setDecisionSubmitted(false) }, 1500)
                          } catch {
                            toast.error('Failed to complete transfer')
                          }
                        }}
                        title="You drop off the call. Lead + facility stay connected — successful handoff."
                        className="flex-1 px-4 py-2 bg-green-600 hover:bg-green-700 text-white rounded-lg text-sm font-semibold transition-colors flex items-center justify-center gap-2"
                      >
                        <CheckCircle className="w-4 h-4" />
                        Complete Transfer
                      </button>
                      <button
                        onClick={async () => {
                          try {
                            await apiFetch(`${API_BASE_URL}/auto-dialer/my/cancel-warm-transfer`, {
                              method: 'POST',
                              headers: getAuthHeaders(),
                              body: JSON.stringify({ call_sid: warmTransferInfo.call_sid }),
                            })
                            toast.info('Transfer cancelled — back on call with lead')
                            setWarmTransferActive(false)
                            setWarmTransferInfo(null)
                            setWarmTransferDestStatus('')
                          } catch {
                            toast.error('Failed to cancel transfer')
                          }
                        }}
                        title="Facility drops off. You stay on the call with the lead — use if the intro didn't work out."
                        className="flex-1 px-4 py-2 bg-red-500/20 border border-red-500/40 text-red-400 hover:bg-red-500/30 rounded-lg text-sm font-semibold transition-colors flex items-center justify-center gap-2"
                      >
                        <X className="w-4 h-4" />
                        Cancel Transfer
                      </button>
                    </div>
                  </div>
                </div>
              )}

              {/* Transfer Call — inside scrollable content area */}
              {isStandaloneMode && isCallActive && !decisionSubmitted && !warmTransferActive && (
                <div
                  id="transfer-panel-anchor"
                  style={{
                    marginTop: 16,
                    paddingTop: 16,
                    borderTop: '1px solid var(--hairline)',
                  }}
                >
                  <button
                    type="button"
                    onClick={() => setTransferPanelOpen(!transferPanelOpen)}
                    className="dialer-btn-secondary"
                    style={{ width: '100%', justifyContent: 'center', gap: 8 }}
                  >
                    <PhoneForwarded size={14} />
                    {transferPanelOpen ? 'Hide Transfer Options' : 'Transfer Call'}
                  </button>

                  {transferPanelOpen && (
                    <div
                      className="dialer-card"
                      style={{ marginTop: 12, padding: 14, display: 'flex', flexDirection: 'column', gap: 12 }}
                    >
                      {/* Caller ID pill — lets the rep tell the destination
                          what inbound number to watch for. Shown only if the
                          backend included from_number in the claim payload. */}
                      {claimModalData?.from_number && (
                        <div className="dialer-alert info" style={{ padding: '8px 12px' }}>
                          <PhoneIncoming size={14} style={{ color: 'var(--accent)', flexShrink: 0 }} />
                          <div style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                            <span style={{ color: 'var(--ink-soft)' }}>Destination will see incoming call from</span>
                            <CopyablePhone
                              phone={claimModalData.from_number}
                              className=""
                            />
                          </div>
                        </div>
                      )}
                      {/* Manual number input with Blind and Warm buttons */}
                      <div className="dialer-field">
                        <label className="dialer-field-label">Transfer to</label>
                        <input
                          type="tel"
                          placeholder="+1 (555) 123-4567"
                          value={transferNumber}
                          onChange={(e) => setTransferNumber(e.target.value)}
                          className="dialer-input"
                        />
                        <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!transferNumber.trim()) return
                              setTransferring(true)
                              try {
                                const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/warm-transfer`, {
                                  method: 'POST',
                                  headers: getAuthHeaders(),
                                  body: JSON.stringify({ transfer_to: transferNumber }),
                                })
                                if (res.ok) {
                                  const data = await res.json()
                                  toast.info('Warm transfer started — destination ringing')
                                  setWarmTransferActive(true)
                                  setWarmTransferInfo({ call_sid: data.call_sid, transfer_to: transferNumber })
                                  setWarmTransferDestStatus('ringing')
                                  setTransferNumber('')
                                  setTransferPanelOpen(false)
                                } else {
                                  const err = await res.text()
                                  toast.error(`Warm transfer failed: ${err}`)
                                }
                              } catch {
                                toast.error('Warm transfer failed')
                              }
                              setTransferring(false)
                            }}
                            disabled={transferring || !transferNumber.trim()}
                            className="dialer-btn-primary"
                            style={{ flex: 1 }}
                            title="Stay on the call, introduce the lead"
                          >
                            Warm Transfer
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              if (!transferNumber.trim()) return
                              setTransferring(true)
                              try {
                                const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/transfer`, {
                                  method: 'POST',
                                  headers: getAuthHeaders(),
                                  body: JSON.stringify({ transfer_to: transferNumber }),
                                })
                                if (res.ok) {
                                  toast.success('Call transferred')
                                  setIsCallActive(false)
                                  setTransferPanelOpen(false)
                                  setTransferNumber('')
                                  setTimeout(() => { setClaimModalData(null); setDecisionSubmitted(false) }, 2000)
                                } else {
                                  const err = await res.text()
                                  toast.error(`Transfer failed: ${err}`)
                                }
                              } catch {
                                toast.error('Transfer failed')
                              }
                              setTransferring(false)
                            }}
                            disabled={transferring || !transferNumber.trim()}
                            className="dialer-btn-secondary"
                            style={{ flex: 1 }}
                            title="Blind transfer — rep drops immediately"
                          >
                            Blind Transfer
                          </button>
                        </div>
                      </div>

                      {/* Facility transfer numbers */}
                      {facilitiesData.filter(f => f.external_transfer_number).length > 0 && (
                        <div>
                          <div className="dialer-field-label" style={{ marginBottom: 8 }}>Facilities (Warm Transfer)</div>
                          <div style={{ display: 'flex', flexDirection: 'column', gap: 4, maxHeight: 128, overflowY: 'auto' }}>
                            {facilitiesData.filter(f => f.external_transfer_number).map(f => (
                              <button
                                key={f.id}
                                type="button"
                                onClick={async () => {
                                  setTransferring(true)
                                  try {
                                    const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/warm-transfer`, {
                                      method: 'POST',
                                      headers: getAuthHeaders(),
                                      body: JSON.stringify({ transfer_to: f.external_transfer_number }),
                                    })
                                    if (res.ok) {
                                      const data = await res.json()
                                      toast.info(`Warm transfer to ${f.name} — ringing`)
                                      setWarmTransferActive(true)
                                      setWarmTransferInfo({ call_sid: data.call_sid, transfer_to: f.external_transfer_number!, facility_name: f.name })
                                      setWarmTransferDestStatus('ringing')
                                      setTransferPanelOpen(false)
                                    } else {
                                      const err = await res.text()
                                      toast.error(`Transfer failed: ${err}`)
                                    }
                                  } catch {
                                    toast.error('Transfer failed')
                                  }
                                  setTransferring(false)
                                }}
                                disabled={transferring}
                                className="dialer-btn-secondary"
                                style={{ width: '100%', justifyContent: 'space-between', textAlign: 'left' }}
                              >
                                <span style={{ fontSize: 13, color: 'var(--ink)' }}>{f.name}</span>
                                <span style={{ fontSize: 12, color: 'var(--ink-soft)', fontFamily: 'var(--f-mono)' }}>{f.external_transfer_number}</span>
                              </button>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Footer with Action Buttons */}
            <div className="p-6 bg-navy-900/40 border-t border-navy-600">
              {/* Status Indicator */}
              <div className="flex items-center justify-center gap-2 mb-4">
                {isCallActive ? (
                  <>
                    <span className="inline-block w-2.5 h-2.5 bg-green-500 rounded-full animate-pulse" />
                    <span className="text-green-400 text-sm font-medium">Call Active</span>
                  </>
                ) : (
                  <>
                    <span className="inline-block w-2.5 h-2.5 bg-red-500 rounded-full" />
                    <span className="text-red-400 text-sm font-semibold">{disconnectReason || 'Call Ended'}</span>
                  </>
                )}
                {decisionSubmitted && (
                  <span className="ml-3 px-2.5 py-0.5 bg-green-500/20 text-green-400 rounded-lg text-sm font-medium flex items-center gap-1">
                    <Check className="w-3.5 h-3.5" />
                    Decision Submitted
                  </span>
                )}
              </div>

              {/* Hangup Button — ALWAYS visible in standalone mode claim modal.
                  Never hidden. If the rep hears audio, they must be able to hang up.
                  Covers: call active, call "ended" but audio still playing, stuck states. */}
              {isStandaloneMode && (
                <button
                  onClick={async () => {
                    // Disconnect browser audio first
                    if (twilioDevice?.activeCall) twilioDevice.disconnectCall()
                    // End call via backend API (terminates parent Twilio call + cleans up Redis)
                    try {
                      const authToken = authApi.getToken()
                      await apiFetch(`${API_BASE_URL}/auto-dialer/my/hangup`, {
                        method: 'POST',
                        headers: {
                          'Content-Type': 'application/json',
                          ...(authToken && { Authorization: `Bearer ${authToken}` }),
                        },
                      })
                    } catch (err) {
                      console.error('Hangup failed:', err)
                    }
                    // Always update UI regardless of backend result
                    setIsCallActive(false)
                  }}
                  className={`w-full mb-3 py-3 px-6 rounded-xl font-semibold transition-all flex items-center justify-center gap-2 ${
                    isCallActive
                      ? 'bg-red-500/20 border border-red-500/40 text-red-400 hover:bg-red-500/30'
                      : 'bg-orange-500/20 border border-orange-500/30 text-orange-400 hover:bg-orange-500/30'
                  }`}
                >
                  <PhoneOff className="w-5 h-5" />
                  {isCallActive ? 'Hang Up Call' : 'End Call & Disconnect Audio'}
                </button>
              )}

              {/* Salesforce sync banner — only shown when the backend reports
                  a partial failure or a truncation warning. Blocks the modal
                  from auto-closing so the rep can decide what to do. */}
              {submissionResult && (() => {
                const sr = submissionResult.sync_results
                const anyFailed =
                  sr.status === 'failed' ||
                  sr.disposition === 'failed' ||
                  sr.task === 'failed' ||
                  sr.owner === 'failed'

                return (
                  <div className="mb-3 p-4 rounded-xl border bg-red-500/10 border-red-500/40 text-red-200">
                    <div className="flex items-start gap-3">
                      <AlertCircle className="w-5 h-5 flex-shrink-0 mt-0.5 text-red-300" />
                      <div className="flex-1 min-w-0">
                        <div className="font-semibold text-red-300 mb-1">
                          Some Salesforce updates failed
                        </div>
                        <ul className="text-sm space-y-0.5 leading-snug">
                          {sr.status === 'ok' && <li>✓ Status updated</li>}
                          {sr.status === 'failed' && <li>✗ Status update failed</li>}
                          {sr.disposition === 'ok' && <li>✓ Disposition updated</li>}
                          {sr.disposition === 'failed' && <li>✗ Disposition update failed</li>}
                          {sr.task === 'ok' && <li>✓ Activity log task created</li>}
                          {sr.task === 'failed' && <li>✗ Activity log task failed</li>}
                          {sr.owner === 'ok' && <li>✓ You're now the Salesforce owner</li>}
                          {sr.owner === 'failed' && <li>✗ Owner reassignment failed</li>}
                        </ul>
                      </div>
                    </div>
                    <div className="flex gap-2 mt-3">
                      {anyFailed && (
                        <button
                          onClick={handleEditNotesAndRetry}
                          className="flex-1 px-4 py-2 bg-white/10 hover:bg-white/20 text-white rounded-lg text-sm font-semibold transition-colors"
                        >
                          Edit and try again
                        </button>
                      )}
                      <button
                        onClick={handleCloseAfterPartialFailure}
                        className="flex-1 px-4 py-2 bg-white/5 hover:bg-white/10 border border-white/20 text-white rounded-lg text-sm font-semibold transition-colors"
                      >
                        Close anyway
                      </button>
                    </div>
                  </div>
                )
              })()}

              {/* Action Buttons */}
              {!decisionSubmitted && !submissionResult ? (
                <div className="flex gap-4">
                  <button
                    onClick={() => handleClaimDecision('claim')}
                    disabled={isSubmittingDecision}
                    className="flex-1 bg-gradient-to-r from-purple-600 to-pink-600 hover:from-purple-700 hover:to-pink-700 text-white py-4 px-6 rounded-xl font-bold text-lg transition-all shadow-lg shadow-purple-500/30 hover:shadow-purple-500/50 flex items-center justify-center gap-2 disabled:opacity-60 disabled:cursor-not-allowed"
                  >
                    {isSubmittingDecision ? (
                      <>
                        <RefreshCw className="w-5 h-5 animate-spin" />
                        Saving...
                      </>
                    ) : (
                      <>
                        <UserCheck className="w-5 h-5" />
                        Claim Lead
                      </>
                    )}
                  </button>
                  <button
                    onClick={() => handleClaimDecision('keep_in_dialer')}
                    disabled={isSubmittingDecision}
                    className="flex-1 bg-gradient-to-r from-blue-600 to-cyan-600 hover:from-blue-700 hover:to-cyan-700 text-white py-4 px-6 rounded-xl font-bold text-lg transition-all shadow-lg shadow-blue-500/30 hover:shadow-blue-500/50 flex items-center justify-center gap-2 disabled:opacity-60 disabled:cursor-not-allowed"
                  >
                    {isSubmittingDecision ? (
                      <>
                        <RefreshCw className="w-5 h-5 animate-spin" />
                        Saving...
                      </>
                    ) : (
                      <>
                        <RefreshCw className="w-5 h-5" />
                        Keep in Dialer
                      </>
                    )}
                  </button>
                </div>
              ) : lastDecisionType === 'claim' ? (
                <button
                  onClick={() => {
                    setClaimModalData(null)
                    setDecisionSubmitted(false)
                    setLastDecisionType(null)
                  }}
                  className="w-full bg-gradient-to-r from-gray-600 to-gray-700 hover:from-gray-700 hover:to-gray-800 text-white py-4 px-6 rounded-xl font-bold text-lg transition-all flex items-center justify-center gap-2"
                >
                  <X className="w-5 h-5" />
                  Close
                </button>
              ) : (
                <div className="text-center text-gray-400 text-sm">
                  {isCallActive ? 'Modal will close when call ends...' : 'Closing...'}
                </div>
              )}
            </div>
          </div>
        </div>
        </ClaimModalPortal>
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
                          {/* CTM Queue Number */}
                          <div className="mt-3 pt-3 border-t border-navy-600">
                            {editingCtmRepId === rep.rep_id ? (
                              <div className="flex items-center gap-2">
                                <input
                                  type="text"
                                  value={ctmNumberInput}
                                  onChange={(e) => setCtmNumberInput(e.target.value)}
                                  placeholder="+1XXXXXXXXXX"
                                  className="flex-1 px-2 py-1 text-xs bg-navy-800 border border-navy-600 rounded text-white focus:outline-none focus:border-cyan-500"
                                />
                                <button
                                  onClick={() => saveRepCtmNumber(rep.rep_id)}
                                  disabled={ctmSaving}
                                  className="px-2 py-1 text-xs bg-cyan-500 hover:bg-cyan-600 disabled:bg-cyan-500/50 text-white rounded transition-colors"
                                >
                                  {ctmSaving ? '...' : 'Save'}
                                </button>
                                <button
                                  onClick={() => { setEditingCtmRepId(null); setCtmNumberInput('') }}
                                  className="px-2 py-1 text-xs text-gray-400 hover:text-white transition-colors"
                                >
                                  ✕
                                </button>
                              </div>
                            ) : (
                              <div className="flex items-center justify-between text-xs">
                                <span className="text-gray-500">CTM:</span>
                                <button
                                  onClick={() => { setEditingCtmRepId(rep.rep_id); setCtmNumberInput(rep.ctm_queue_number || '') }}
                                  className="text-gray-400 hover:text-cyan-400 transition-colors"
                                >
                                  {rep.ctm_queue_number || 'Not configured — click to set'}
                                </button>
                              </div>
                            )}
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
                          <Select
                            value={selectedRepForAssign?.toString() || '__none__'}
                            onValueChange={(val) => setSelectedRepForAssign(val === '__none__' ? null : parseInt(val))}
                          >
                            <SelectTrigger className="px-3 py-2 bg-navy-800 border border-navy-600 rounded-lg text-white focus:outline-none focus:border-cyan-500">
                              <SelectValue placeholder="Select Rep..." />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="__none__">Select Rep...</SelectItem>
                              {reps.map((rep) => (
                                <SelectItem key={rep.id} value={rep.id.toString()}>
                                  {rep.full_name || rep.email}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>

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

      {/* Facility Cheat Sheet Modal */}
      {cheatSheetModal && (
        <FacilityCheatSheet
          facilityName={cheatSheetModal}
          onClose={() => setCheatSheetModal(null)}
        />
      )}

    </div>
  )
}
