import { useState, useEffect, useRef } from 'react'
import { ClarionMark } from '../components/brand/ClarionMark'
import {
  Shield,
  Plus,
  X,
  CheckCircle,
  XCircle,
  Clock,
  AlertCircle,
  ChevronRight,
  ChevronDown,
  ChevronLeft,
  RefreshCw,
  ArrowLeft,
  Edit3,
  Download,
  MoreHorizontal,
  Users,
  Building2,
  Pill,
  FileText,
  Home,
  DollarSign,
  Layers,
  UserCheck,
  Info,
  Search,
  Filter,
  RotateCcw,
  BarChart3,
  TrendingUp,
  TrendingDown,
  Activity,
  MapPin,
  Zap,
  Timer,
  Play,
  Pause,
  Copy,
  Check,
  Calendar,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { API_URL } from '../config'
import { authApi } from '../services/authApi'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from 'recharts'
import { USMapChart } from '../components/USMapChart'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import type { StatePerformance } from '../services/metaAdsApi'

const API_BASE = API_URL

// Auth header helper - all /ben/ endpoints require JWT authentication
const getAuthHeaders = (includeContentType = false): HeadersInit => {
  const token = authApi.getToken()
  const headers: HeadersInit = { 'X-Requested-With': 'XMLHttpRequest' }
  if (token) headers['Authorization'] = `Bearer ${token}`
  if (includeContentType) headers['Content-Type'] = 'application/json'
  return headers
}

// Types
interface Payer {
  id: string
  name: string
  eligibility_supported: boolean
}

interface Benefit {
  id: string
  code?: string
  name?: string
  service_type_codes?: string[]
  service_types?: string[]
  coverage_level?: string
  coverage_level_code?: string
  is_in_network?: boolean
  in_plan_network_indicator?: string
  benefit_amount?: number
  benefit_percent?: number
  benefit_quantity?: number
  benefit_quantity_qualifier?: string
  benefit_quantity_qualifier_name?: string
  time_qualifier?: string
  time_qualifier_code?: string
  auth_or_cert_indicator?: string
  additional_info?: string[]
  // Plan and service details
  place_of_service?: string
  place_of_service_code?: string
  plan_coverage?: string
  insurance_type?: string
  insurance_type_code?: string
  description?: string
  message_text?: string
  // Entity/Contact info
  entity_identifier?: string
  entity_name?: string
  entity_member_id?: string
  entity_phone?: string
  entity_fax?: string
  entity_url?: string
  entity_contact_name?: string
  entity_address?: { address1?: string; city?: string; state?: string; postalCode?: string }
  entity_npi?: string
  entity_taxonomy?: string
}

interface EligibilityCheck {
  id: string
  patient_id: string
  policy_id: string
  status: string
  is_active?: boolean
  coverage_status?: string
  // Plan-status matcher outputs (ClickUp 86e12jq67). matched_plan_status is one of
  // "Active" | "Inactive" | "Mixed" | "Unknown" (null for legacy rows). When the
  // entered policy can't be reliably matched to a specific planStatus entry and
  // the 271 returned disagreeing statuses, this is "Mixed" and other_active_plans
  // surfaces any Active plans the member has on file for agent follow-up.
  matched_plan_status?: string | null
  matched_plan_details?: string | null
  other_active_plans?: Array<{
    plan_details?: string | null
    status?: string | null
    status_code?: string | null
    service_type_codes?: string[] | null
  }> | null
  // Payer AAA rejection (X12 271 Loop 2100). When payer_error_code is set the
  // coverage_status will be 'Payer Rejected' and the agent should re-check the
  // entered patient/policy details. payer_error_user_message is a short, agent-
  // facing translation of the AAA code derived server-side.
  payer_error_code?: string | null
  payer_error_description?: string | null
  payer_error_resolution?: string | null
  payer_error_location?: string | null
  payer_error_user_message?: string | null
  plan_name?: string
  plan_type?: string
  plan_begin_date?: string
  plan_end_date?: string

  // Provider/Facility info used in request (for network accuracy)
  provider_npi_used?: string
  provider_name_used?: string
  provider_taxonomy_used?: string
  service_codes_used?: string[]

  // Subscriber info from response
  subscriber_name?: string
  subscriber_member_id?: string
  subscriber_group_number?: string
  subscriber_address?: { line1?: string; line2?: string; city?: string; state?: string; zip?: string }
  subscriber_dob_from_response?: string
  subscriber_gender_from_response?: string

  // Dependent info
  dependent_name?: string
  dependent_relationship?: string
  dependent_dob_from_response?: string

  // Payer info from response
  payer_name_from_response?: string
  payer_id_from_response?: string
  payer_contact_info?: { phone?: string; fax?: string; email?: string; url?: string }

  // Additional plan details
  plan_number?: string
  group_number_from_response?: string
  group_name?: string
  plan_description?: string
  plan_network_id?: string
  plan_network_description?: string
  eligibility_begin_date?: string
  eligibility_end_date?: string

  // Deductibles (in-network)
  ind_deductible_total?: number
  ind_deductible_met?: number
  ind_deductible_remaining?: number
  fam_deductible_total?: number
  fam_deductible_met?: number
  fam_deductible_remaining?: number

  // Deductibles (out-of-network)
  ind_deductible_oon_total?: number
  ind_deductible_oon_met?: number
  ind_deductible_oon_remaining?: number
  fam_deductible_oon_total?: number
  fam_deductible_oon_met?: number
  fam_deductible_oon_remaining?: number

  // Out-of-pocket (in-network)
  ind_oop_max?: number
  ind_oop_met?: number
  ind_oop_remaining?: number
  fam_oop_max?: number
  fam_oop_met?: number
  fam_oop_remaining?: number

  // Out-of-pocket (out-of-network)
  ind_oop_oon_max?: number
  ind_oop_oon_met?: number
  ind_oop_oon_remaining?: number
  fam_oop_oon_max?: number
  fam_oop_oon_met?: number
  fam_oop_oon_remaining?: number

  // Copay/coinsurance
  copay_amount?: number
  coinsurance_percent?: number
  copay_oon_amount?: number
  coinsurance_oon_percent?: number

  // Mental health (in-network)
  mh_copay?: number
  mh_coinsurance_percent?: number
  mh_inpatient_days_allowed?: number
  mh_inpatient_days_used?: number
  mh_inpatient_days_remaining?: number
  mh_outpatient_visits_allowed?: number
  mh_outpatient_visits_used?: number
  mh_outpatient_visits_remaining?: number

  // Mental health (out-of-network)
  mh_copay_oon?: number
  mh_coinsurance_oon_percent?: number
  mh_inpatient_days_oon_allowed?: number
  mh_inpatient_days_oon_remaining?: number
  mh_outpatient_visits_oon_allowed?: number
  mh_outpatient_visits_oon_remaining?: number

  // Substance abuse (in-network)
  sa_copay?: number
  sa_coinsurance_percent?: number
  sa_inpatient_days_allowed?: number
  sa_inpatient_days_used?: number
  sa_inpatient_days_remaining?: number
  sa_detox_days_allowed?: number
  sa_detox_days_used?: number
  sa_detox_days_remaining?: number

  // Substance abuse (out-of-network)
  sa_copay_oon?: number
  sa_coinsurance_oon_percent?: number
  sa_inpatient_days_oon_allowed?: number
  sa_inpatient_days_oon_remaining?: number
  sa_detox_days_oon_allowed?: number
  sa_detox_days_oon_remaining?: number

  // Hospital/facility
  hospital_inpatient_copay?: number
  hospital_inpatient_coinsurance?: number
  hospital_outpatient_copay?: number
  hospital_outpatient_coinsurance?: number
  urgent_care_copay?: number
  er_copay?: number

  // Pharmacy
  pharmacy_deductible?: number
  pharmacy_deductible_remaining?: number
  rx_generic_copay?: number
  rx_brand_copay?: number
  rx_specialty_copay?: number
  rx_mail_order_copay?: number
  pbm_name?: string
  pbm_phone?: string
  pbm_member_id?: string
  drug_formulary_number?: string

  // Carve-outs
  mh_carveout_name?: string
  mh_carveout_phone?: string
  mh_carveout_member_id?: string
  sa_carveout_name?: string
  sa_carveout_phone?: string
  sa_carveout_member_id?: string
  administered_by_name?: string
  administered_by_id?: string

  // Lifetime/annual limits
  lifetime_max?: number
  lifetime_remaining?: number
  annual_benefit_max?: number
  annual_benefit_remaining?: number

  // Residential/PHP/IOP
  residential_days_allowed?: number
  residential_days_used?: number
  residential_days_remaining?: number
  residential_copay?: number
  residential_coinsurance?: number
  php_days_allowed?: number
  php_days_remaining?: number
  php_copay?: number
  iop_days_allowed?: number
  iop_days_remaining?: number
  iop_copay?: number

  // Medicare/Medicaid
  medicare_part?: string
  medicare_mbi?: string
  medicaid_recipient_id?: string
  is_medicare?: boolean
  is_medicaid?: boolean
  is_managed_care?: boolean

  // COB (Coordination of Benefits)
  cob_indicator?: string
  other_insurance_info?: { payer_name?: string; policy_number?: string; relationship?: string }

  // Authorization
  prior_auth_required?: boolean
  prior_auth_phone?: string
  referral_required?: boolean
  payer_notes?: string
  benefits?: Benefit[]
  created_at: string
  response_received_at?: string
  stedi_eligibility_search_id?: string
  error_message?: string
}

interface EligibilityListItem {
  id: string
  patient_id: string
  policy_id: string
  patient_name: string
  payer_name: string
  member_id: string
  status: string
  is_active?: boolean
  coverage_status?: string
  created_at: string
  // New fields for enhanced list view
  plan_type?: string
  facility_name?: string
  verified_by_name?: string
  verified_by_id?: string
  patient_state?: string
}

// Filter options from backend
interface FilterOptions {
  payers: string[]
  facilities: string[]
  plan_types: string[]
  users: { id: string; name: string }[]
  coverage_statuses: string[]
}

// Extended check with patient/policy info for results view
interface ExtendedCheck extends EligibilityCheck {
  patient_first_name?: string
  patient_last_name?: string
  patient_dob?: string
  patient_gender?: string
  payer_name?: string
  member_id?: string
  group_number?: string
  subscriber_relationship?: string
}

// Insurance Discovery types
interface DiscoveredCoverage {
  payer_id: string
  payer_name: string
  member_id?: string
  group_number?: string
  plan_name?: string
  subscriber_name?: string
  coverage_active: boolean
  coverage_start_date?: string
  coverage_end_date?: string
  confidence_score?: number
}

interface InsuranceDiscoveryResponse {
  patient_first_name: string
  patient_last_name: string
  patient_dob: string
  coverages: DiscoveredCoverage[]
  search_timestamp: string
}

// Batch eligibility types
interface BatchStatusResponse {
  batch_id: string
  status: 'pending' | 'processing' | 'completed' | 'failed'
  total_checks: number
  completed_checks: number
  failed_checks: number
  submitted_at: string
  completed_at?: string
  results?: BatchCheckResult[]
}

interface BatchCheckResult {
  patient_first_name: string
  patient_last_name: string
  member_id: string
  payer_name: string
  status: string
  is_active?: boolean
  error_message?: string
}

// Facility service rates for cost estimation
interface FacilityServiceRate {
  id: string
  service_code: string
  service_name: string
  service_category: string
  daily_rate: number
  typical_stay_days: number | null
  is_active: boolean
}

// Dashboard Analytics Types
interface DashboardSummary {
  total_patients: number
  total_vobs: number
  total_facilities: number
  active_coverage_rate: number
  total_vobs_period: number
  // Period comparison
  vobs_previous_period: number
  vobs_change_percent: number | null
  patients_previous_period: number
  patients_change_percent: number | null
  // Success/Error metrics
  success_count: number
  error_count: number
  success_rate: number
  // Processing time
  avg_processing_time_seconds: number | null
}

interface VOBsByDay {
  date: string
  count: number
}

interface VOBsByState {
  state: string
  state_name: string
  count: number
}

interface PayerCount {
  payer_name: string
  count: number
}

interface PlanTypeCount {
  plan_type: string
  count: number
}

interface InsuranceTypeCount {
  insurance_type: string
  count: number
}

interface WorkflowStatusCount {
  status: string
  count: number
}

interface PriorityCount {
  priority: string
  count: number
}

interface PayerDenialRate {
  payer_name: string
  total_vobs: number
  active_count: number
  inactive_count: number
  denial_rate: number
}

interface DashboardData {
  summary: DashboardSummary
  vobs_by_day: VOBsByDay[]
  vobs_by_state: VOBsByState[]
  top_payers: PayerCount[]
  plan_types: PlanTypeCount[]
  insurance_types: InsuranceTypeCount[]
  workflow_status: WorkflowStatusCount[]
  priority_distribution: PriorityCount[]
  payer_denial_rates: PayerDenialRate[]
}

// Chart colors matching ClarionLabs.AI theme
const CHART_COLORS = [
  '#06b6d4', // cyan-500
  '#3b82f6', // blue-500
  '#8b5cf6', // purple-500
  '#ec4899', // pink-500
  '#f59e0b', // amber-500
  '#10b981', // emerald-500
]

// Behavioral-health STC codes a response may use for services a BH facility bills.
// AI/AJ/AK = SA; MH/A4-A8/BH/BJ = mental health; 82/83 = psychiatric facility types.
const BEHAVIORAL_HEALTH_STCS = new Set([
  'AI', 'AJ', 'AK', 'MH', 'A4', 'A5', 'A6', 'A7', 'A8', 'BH', 'BJ', '82', '83',
])

// Filter benefits relevant to a behavioral-health facility. When the check ran with
// explicit service_codes_used, match on those; otherwise fall back to keyword + STC
// allowlist. Keep Summary and VOB Details tabs in sync — a BCBS BlueCard-routed
// response often returns OON benefits tagged only under MH/ER/generic STCs (no
// "substance" text anywhere), and a narrower filter hides them entirely.
export const filterBehavioralHealthBenefits = (
  benefits: Benefit[] | undefined,
  serviceCodesUsed: string[],
): Benefit[] => {
  if (!benefits) return []
  if (serviceCodesUsed.length > 0) {
    return benefits.filter(b =>
      b.service_type_codes?.some(code => serviceCodesUsed.includes(code))
    )
  }
  return benefits.filter(b =>
    b.service_types?.some((st: string) =>
      st?.toLowerCase().includes('substance') ||
      st?.toLowerCase().includes('rehab') ||
      st?.toLowerCase().includes('residential') ||
      st?.toLowerCase().includes('detox') ||
      st?.toLowerCase().includes('mental health') ||
      st?.toLowerCase().includes('psychiatric')
    ) ||
    b.name?.toLowerCase().includes('substance') ||
    b.name?.toLowerCase().includes('rehab') ||
    b.name?.toLowerCase().includes('residential') ||
    b.name?.toLowerCase().includes('detox') ||
    b.name?.toLowerCase().includes('mental') ||
    b.name?.toLowerCase().includes('psychiatric') ||
    b.service_type_codes?.some(code => BEHAVIORAL_HEALTH_STCS.has(code))
  )
}

// Tri/quad-state coverage status for the UI. Four end-states the agent acts on:
//   ACTIVE          — matcher pinned the entered policy to an Active plan; benefits apply.
//   INACTIVE        — matcher pinned it to an Inactive plan; no usable coverage.
//   NEEDS FOLLOW-UP — matcher couldn't confidently attribute the response to the entered
//                     policy. Covers backend "Mixed" (multiple plans, none matched the
//                     entered one) and "Unknown" (no usable plan-status data).
//   PAYER REJECTED  — Stedi/payer returned an AAA error (e.g. "Subscriber/Insured Not
//                     Found"). The agent needs to re-check the entered details, not
//                     interpret as conservative tooling. Distinct from INACTIVE because
//                     the lookup itself was rejected — there is no coverage signal.
// coverage_status is authoritative for the follow-up / rejected cases; is_active otherwise.
// ClickUp 86e12jq67 + follow-up.
export const getCoverageStatusUI = (
  check: { is_active?: boolean | null; coverage_status?: string | null },
): { label: string; textColor: string } => {
  const cs = (check.coverage_status || '').toLowerCase()
  if (cs === 'payer rejected') {
    return { label: 'PAYER REJECTED', textColor: 'text-red-400' }
  }
  if (cs.startsWith('mixed') || cs === 'unknown') {
    return { label: 'NEEDS FOLLOW-UP', textColor: 'text-amber-400' }
  }
  return check.is_active
    ? { label: 'ACTIVE', textColor: 'text-emerald-400' }
    : { label: 'INACTIVE', textColor: 'text-red-400' }
}

// True when the matcher couldn't confidently say the 271's benefits belong to the
// *entered* policy. Four cases qualify:
//   - Inactive: the entered policy was matched but is terminated — benefits in the
//     271 belong to a different plan the payer also returned.
//   - Mixed:    the matcher couldn't pin any planStatus entry to the entered
//     policy (group_number didn't substring-match, plan_name was too generic to
//     fuzzy-match). Benefits could be from any of the returned plans — quoting
//     them risks treating another plan's benefits as the entered plan's.
//   - Unknown:  matcher saw no usable plan-status data at all.
//   - Payer Rejected: the payer rejected the lookup (AAA error). There are no
//     benefits returned at all, so no detail panel is meaningful.
// In all four, callers hide benefit detail panels and rely on the alert/banner
// + status pill to direct the agent to re-verify.
// Active and null (legacy/pre-matcher rows) keep the normal benefit-detail view.
export const shouldSuppressBenefitDetails = (
  check: { matched_plan_status?: string | null; coverage_status?: string | null },
): boolean => {
  const s = check.matched_plan_status
  if (s === 'Inactive' || s === 'Mixed' || s === 'Unknown') return true
  return (check.coverage_status || '').toLowerCase() === 'payer rejected'
}

// Parse user-entered DOB in a variety of formats → ISO YYYY-MM-DD.
// Accepts: MM/DD/YYYY, M/D/YYYY, MM-DD-YYYY, MM/DD/YY, YYYY-MM-DD, YYYYMMDD.
// Returns the original string unchanged if unparseable so in-progress typing isn't lost.
const parseDobToISO = (raw: string): string => {
  const trimmed = (raw || '').trim()
  if (!trimmed) return ''
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return trimmed
  let m = /^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{4})$/.exec(trimmed)
  if (m) return `${m[3]}-${m[1].padStart(2, '0')}-${m[2].padStart(2, '0')}`
  m = /^(\d{1,2})[\/\-](\d{1,2})[\/\-](\d{2})$/.exec(trimmed)
  if (m) {
    const yy = parseInt(m[3], 10)
    // 2-digit years: 30+ → 1900s, else → 2000s. Reasonable for DOB data.
    const yyyy = yy >= 30 ? 1900 + yy : 2000 + yy
    return `${yyyy}-${m[1].padStart(2, '0')}-${m[2].padStart(2, '0')}`
  }
  m = /^(\d{4})(\d{2})(\d{2})$/.exec(trimmed)
  if (m) return `${m[1]}-${m[2]}-${m[3]}`
  return trimmed
}

// ISO YYYY-MM-DD → MM/DD/YYYY for display in the text input.
const dobToDisplay = (iso: string): string => {
  if (!iso) return ''
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
    const [y, mo, d] = iso.split('-')
    return `${mo}/${d}/${y}`
  }
  return iso
}

// Pasteable DOB input — free-form MM/DD/YYYY text that normalizes to ISO on blur.
// Calendar icon opens the native date picker for users who prefer clicking.
const DobInput = ({
  value,
  onChange,
  required,
  className,
  placeholder = 'MM/DD/YYYY',
}: {
  value: string
  onChange: (iso: string) => void
  required?: boolean
  className?: string
  placeholder?: string
}) => {
  const [draft, setDraft] = useState(dobToDisplay(value))
  useEffect(() => {
    setDraft(dobToDisplay(value))
  }, [value])
  const pickerRef = useRef<HTMLInputElement>(null)
  return (
    <div className="relative">
      <input
        type="text"
        inputMode="numeric"
        autoComplete="bday"
        placeholder={placeholder}
        required={required}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={(e) => {
          const iso = parseDobToISO(e.target.value)
          onChange(iso)
          setDraft(dobToDisplay(iso))
        }}
        onPaste={(e) => {
          const pasted = e.clipboardData.getData('text')
          const iso = parseDobToISO(pasted)
          if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) {
            e.preventDefault()
            onChange(iso)
            setDraft(dobToDisplay(iso))
          }
        }}
        className={className}
      />
      <input
        ref={pickerRef}
        type="date"
        value={/^\d{4}-\d{2}-\d{2}$/.test(value) ? value : ''}
        onChange={(e) => {
          onChange(e.target.value)
          setDraft(dobToDisplay(e.target.value))
        }}
        className="absolute inset-y-0 right-2 w-0 h-0 opacity-0"
        tabIndex={-1}
        aria-label="Pick date from calendar"
      />
      <button
        type="button"
        onClick={() => {
          const el = pickerRef.current as unknown as { showPicker?: () => void } | null
          if (el?.showPicker) el.showPicker()
          else pickerRef.current?.focus()
        }}
        className="absolute inset-y-0 right-2 flex items-center text-(--ink-soft) hover:text-emerald-400"
        aria-label="Open calendar"
      >
        <Calendar className="w-4 h-4" />
      </button>
    </div>
  )
}

export const BEN = () => {
  const navigate = useNavigate()

  // State
  const [copiedField, setCopiedField] = useState<string | null>(null)
  const copyField = (key: string, value: string) => {
    if (!value || value === '-') return
    navigator.clipboard.writeText(value)
    setCopiedField(key)
    setTimeout(() => setCopiedField(null), 1500)
  }
  const [showModal, setShowModal] = useState(false)
  const [showAdditionalInfo, setShowAdditionalInfo] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [view, setView] = useState<'list' | 'results' | 'dashboard'>('list')
  const [payerSearch, setPayerSearch] = useState('')
  const [showPayerDropdown, setShowPayerDropdown] = useState(false)
  const [payerAutoMatched, setPayerAutoMatched] = useState(false)

  // Dashboard state
  const [dashboardData, setDashboardData] = useState<DashboardData | null>(null)
  const [dashboardLoading, setDashboardLoading] = useState(false)
  const [dashboardError, setDashboardError] = useState<string | null>(null)
  const [dashboardDateRange, setDashboardDateRange] = useState<'7d' | '30d' | 'custom'>('7d')
  const [dashboardStartDate, setDashboardStartDate] = useState(() => {
    const d = new Date()
    d.setDate(d.getDate() - 7)
    return d.toISOString().split('T')[0]
  })
  const [dashboardEndDate, setDashboardEndDate] = useState(() => new Date().toISOString().split('T')[0])
  const [autoRefresh, setAutoRefresh] = useState(false)

  // Insurance Discovery state
  const [showDiscoveryModal, setShowDiscoveryModal] = useState(false)
  const [discoveryLoading, setDiscoveryLoading] = useState(false)
  const [discoveryResults, setDiscoveryResults] = useState<DiscoveredCoverage[] | null>(null)
  const [discoveryError, setDiscoveryError] = useState<string | null>(null)

  // Smart Verify state
  const [showSmartVerifyModal, setShowSmartVerifyModal] = useState(false)
  const [smartVerifyLoading, setSmartVerifyLoading] = useState(false)
  const [smartVerifyResult, setSmartVerifyResult] = useState<any | null>(null)
  const [smartVerifyError, setSmartVerifyError] = useState<string | null>(null)
  const [smartVerifyForm, setSmartVerifyForm] = useState({
    first_name: '', last_name: '', date_of_birth: '', member_id: '', gender: '',
    state: '', payer_stedi_id: '', payer_name: '',
  })

  // Batch upload state
  const [showBatchModal, setShowBatchModal] = useState(false)
  const [batchLoading, setBatchLoading] = useState(false)
  const [batchFile, setBatchFile] = useState<File | null>(null)
  const [batchResults, setBatchResults] = useState<BatchStatusResponse | null>(null)

  // Results view state
  const [activeTab, setActiveTab] = useState<'coverage' | 'details' | 'out_network' | 'in_network' | 'history'>('coverage')
  const [serviceFilter, setServiceFilter] = useState<'all' | 'rehab' | 'mental_health' | 'medical'>('all')

  // List filter/search state
  const [listSearch, setListSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive' | 'error'>('all')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [sortBy, setSortBy] = useState<'date' | 'name' | 'status' | 'payer' | 'facility'>('date')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')
  const [currentPage, setCurrentPage] = useState(1)
  const [showFilters, setShowFilters] = useState(false)
  const itemsPerPage = 10

  // Advanced filter state
  const [filterOptions, setFilterOptions] = useState<FilterOptions | null>(null)
  const [payerFilter, setPayerFilter] = useState('')
  const [facilityFilter, setFacilityFilter] = useState('')
  const [planTypeFilter, setPlanTypeFilter] = useState('')
  const [userFilter, setUserFilter] = useState('')

  // Bulk selection state
  const [selectedChecks, setSelectedChecks] = useState<Set<string>>(new Set())
  const [selectAll, setSelectAll] = useState(false)

  // Edit modal state
  const [showEditModal, setShowEditModal] = useState(false)
  const [editTab, setEditTab] = useState<'workflow' | 'patient' | 'policy'>('workflow')
  const [editLoading, setEditLoading] = useState(false)
  const [editFetching, setEditFetching] = useState(false)
  const [editError, setEditError] = useState<string | null>(null)
  const [editPatientForm, setEditPatientForm] = useState({ first_name: '', last_name: '', date_of_birth: '', gender: '', phone: '' })
  const [editPolicyForm, setEditPolicyForm] = useState({ payer_name: '', member_id: '', group_number: '', plan_type: '', subscriber_relationship: 'self' })
  const [editWorkflowForm, setEditWorkflowForm] = useState({ workflow_status: 'new', priority: 'normal', internal_notes: '', due_date: '', tags: [] as string[] })

  // Re-verify state
  const [reVerifyLoading, setReVerifyLoading] = useState(false)

  // Delete state
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false)
  const [deleteLoading, setDeleteLoading] = useState(false)
  const [deleteMode, setDeleteMode] = useState<'single' | 'bulk'>('single')
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null)

  // More options dropdown
  const [showMoreOptions, setShowMoreOptions] = useState(false)

  // Data
  const [payers, setPayers] = useState<Payer[]>([])
  const [recentChecks, setRecentChecks] = useState<EligibilityListItem[]>([])
  const [currentCheck, setCurrentCheck] = useState<ExtendedCheck | null>(null)
  const [facilityServices, setFacilityServices] = useState<FacilityServiceRate[]>([])

  // Form state
  const [formData, setFormData] = useState({
    member_id: '',
    first_name: '',
    last_name: '',
    date_of_birth: '',
    as_of_date: new Date().toISOString().split('T')[0],
    payer_id: '',
    payer_name: '',
    group_number: '',
    gender: '',
    phone: '',
    // Address fields for state tracking
    address_line1: '',
    city: '',
    state: '',
    zip_code: '',
    // Dependent / subscriber fields — when patient is NOT the insurance holder
    is_dependent: false,
    subscriber_relationship: 'Self',
    subscriber_first_name: '',
    subscriber_last_name: '',
    subscriber_dob: '',
  })

  // Insurance Discovery form state
  const [discoveryFormData, setDiscoveryFormData] = useState({
    first_name: '',
    last_name: '',
    date_of_birth: '',
    address_line1: '',
    city: '',
    state: '',
    zip_code: '',
  })

  // Load initial data
  useEffect(() => {
    loadPayers()
    loadRecentChecks()
    loadFacilityServices()
    loadFilterOptions()
  }, [])

  // Load filter options
  const loadFilterOptions = async () => {
    try {
      const res = await fetch(`${API_BASE}/ben/eligibility/filter-options`, {
        headers: getAuthHeaders(),
      })
      if (res.ok) {
        const data = await res.json()
        setFilterOptions(data)
      }
    } catch (err) {
      console.error('Failed to load filter options:', err)
    }
  }

  // Load dashboard data when view changes to dashboard or date range changes
  useEffect(() => {
    if (view === 'dashboard') {
      loadDashboardData()
    }
  }, [view, dashboardStartDate, dashboardEndDate])

  // Auto-refresh every 5 minutes when enabled
  useEffect(() => {
    if (!autoRefresh || view !== 'dashboard') return
    const interval = setInterval(() => {
      loadDashboardData()
    }, 5 * 60 * 1000) // 5 minutes
    return () => clearInterval(interval)
  }, [autoRefresh, view, dashboardStartDate, dashboardEndDate])

  // Update date range when preset changes
  useEffect(() => {
    const today = new Date()
    if (dashboardDateRange === '7d') {
      const start = new Date()
      start.setDate(today.getDate() - 7)
      setDashboardStartDate(start.toISOString().split('T')[0])
      setDashboardEndDate(today.toISOString().split('T')[0])
    } else if (dashboardDateRange === '30d') {
      const start = new Date()
      start.setDate(today.getDate() - 30)
      setDashboardStartDate(start.toISOString().split('T')[0])
      setDashboardEndDate(today.toISOString().split('T')[0])
    }
  }, [dashboardDateRange])

  const loadDashboardData = async () => {
    setDashboardLoading(true)
    setDashboardError(null)
    try {
      const res = await fetch(
        `${API_BASE}/ben/analytics/dashboard?start_date=${dashboardStartDate}&end_date=${dashboardEndDate}`,
        { headers: getAuthHeaders() }
      )
      if (!res.ok) throw new Error('Failed to load dashboard data')
      const data = await res.json()
      setDashboardData(data)
    } catch (err) {
      console.error('Failed to load dashboard:', err)
      setDashboardError(err instanceof Error ? err.message : 'Failed to load dashboard')
    } finally {
      setDashboardLoading(false)
    }
  }

  // Export dashboard data to CSV
  const exportDashboardToCSV = () => {
    if (!dashboardData) return

    const rows: string[] = []

    // Summary section
    rows.push('B.E.N. Dashboard Export')
    rows.push(`Date Range: ${dashboardStartDate} to ${dashboardEndDate}`)
    rows.push('')
    rows.push('SUMMARY METRICS')
    rows.push(`Total Patients,${dashboardData.summary.total_patients}`)
    rows.push(`Total VOBs,${dashboardData.summary.total_vobs}`)
    rows.push(`VOBs This Period,${dashboardData.summary.total_vobs_period}`)
    rows.push(`VOBs Previous Period,${dashboardData.summary.vobs_previous_period}`)
    rows.push(`VOB Change %,${dashboardData.summary.vobs_change_percent ?? 'N/A'}`)
    rows.push(`Total Facilities,${dashboardData.summary.total_facilities}`)
    rows.push(`Active Coverage Rate,${dashboardData.summary.active_coverage_rate}%`)
    rows.push(`Success Rate,${dashboardData.summary.success_rate}%`)
    rows.push(`Success Count,${dashboardData.summary.success_count}`)
    rows.push(`Error Count,${dashboardData.summary.error_count}`)
    rows.push(`Avg Processing Time (sec),${dashboardData.summary.avg_processing_time_seconds ?? 'N/A'}`)
    rows.push('')

    // VOBs by Day
    rows.push('VOBs BY DAY')
    rows.push('Date,Count')
    dashboardData.vobs_by_day.forEach(d => rows.push(`${d.date},${d.count}`))
    rows.push('')

    // VOBs by State
    rows.push('VOBs BY STATE')
    rows.push('State,State Name,Count')
    dashboardData.vobs_by_state.forEach(s => rows.push(`${s.state},"${s.state_name}",${s.count}`))
    rows.push('')

    // Top Payers
    rows.push('TOP PAYERS')
    rows.push('Payer Name,VOB Count')
    dashboardData.top_payers.forEach(p => rows.push(`"${p.payer_name}",${p.count}`))
    rows.push('')

    // Payer Denial Rates
    if (dashboardData.payer_denial_rates?.length > 0) {
      rows.push('PAYER DENIAL RATES')
      rows.push('Payer Name,Total VOBs,Active,Inactive,Denial Rate %')
      dashboardData.payer_denial_rates.forEach(p =>
        rows.push(`"${p.payer_name}",${p.total_vobs},${p.active_count},${p.inactive_count},${p.denial_rate}`)
      )
      rows.push('')
    }

    // Plan Types
    rows.push('PLAN TYPES')
    rows.push('Plan Type,Count')
    dashboardData.plan_types.forEach(p => rows.push(`${p.plan_type},${p.count}`))
    rows.push('')

    // Insurance Types
    rows.push('INSURANCE TYPES')
    rows.push('Type,Count')
    dashboardData.insurance_types.forEach(i => rows.push(`${i.insurance_type},${i.count}`))
    rows.push('')

    // Workflow Status
    rows.push('WORKFLOW STATUS')
    rows.push('Status,Count')
    dashboardData.workflow_status.forEach(w => rows.push(`${w.status},${w.count}`))

    // Create and download file
    const csvContent = rows.join('\n')
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = `ben-dashboard-${dashboardStartDate}-to-${dashboardEndDate}.csv`
    link.click()
    URL.revokeObjectURL(link.href)
  }

  // Smart payer search - calls API with search query and patient state
  const searchPayers = async (query: string, patientState?: string, autoSelect = false) => {
    try {
      if (!query || query.length < 2) {
        // Load all payers if no search query
        const res = await fetch(`${API_BASE}/ben/payers/all`, {
          headers: getAuthHeaders(),
        })
        const data = await res.json()
        setPayers(data.payers || [])
        return
      }

      // Smart search with state prioritization and member ID scoring
      const params = new URLSearchParams({ q: query })
      if (patientState) {
        params.append('state', patientState)
      }
      if (formData.member_id) {
        params.append('member_id', formData.member_id)
      }

      const res = await fetch(`${API_BASE}/ben/payers/search?${params}`, {
        headers: getAuthHeaders(),
      })
      const data = await res.json()
      setPayers(data.payers || [])

      // Auto-select if backend returned a high-confidence best match
      if (autoSelect && data.best_match && !formData.payer_id) {
        setFormData(prev => ({
          ...prev,
          payer_id: data.best_match.id,
          payer_name: data.best_match.name,
        }))
        setPayerSearch(data.best_match.name)
        setShowPayerDropdown(false)
        setPayerAutoMatched(true)
      }
    } catch (err) {
      console.error('Failed to search payers:', err)
    }
  }

  // Debounced payer search
  useEffect(() => {
    const timer = setTimeout(() => {
      if (showPayerDropdown) {
        searchPayers(payerSearch, formData.state, true)
      }
    }, 300)
    return () => clearTimeout(timer)
  }, [payerSearch, formData.state, showPayerDropdown])

  // When member_id or state changes while a BCBS payer is searched but not yet
  // precisely identified: re-run the search so the backend can use the alpha prefix
  // or state to resolve the correct home plan (e.g. VMY → Florida Blue).
  useEffect(() => {
    if (!payerSearch) return
    const isBcbsSearch = ['blue cross', 'bcbs', 'bluecross', 'blue shield'].some(kw =>
      payerSearch.toLowerCase().includes(kw)
    )
    const isUnresolved = !formData.payer_id || formData.payer_id === ''
    if (isBcbsSearch && isUnresolved && (formData.member_id?.length >= 6 || formData.state)) {
      searchPayers(payerSearch, formData.state, true)
    }
  }, [formData.member_id, formData.state])

  // Auto-identify payer from member ID alone — no need to touch the Insurance Payer field.
  // If member ID looks like a BCBS ID (2-5 alpha prefix + digits) and no payer is set yet,
  // silently search for the payer and auto-fill the field.
  useEffect(() => {
    const mid = formData.member_id
    if (!mid || mid.length < 6) return
    if (formData.payer_id) return
    if (/^[A-Z]{2,5}\d/i.test(mid)) {
      searchPayers('blue cross', formData.state, true)
      setPayerSearch('blue cross')
    }
  }, [formData.member_id])

  const runSmartVerify = async () => {
    const { first_name, last_name, date_of_birth, member_id } = smartVerifyForm
    if (!first_name || !last_name || !date_of_birth || !member_id) return
    setSmartVerifyLoading(true)
    setSmartVerifyError(null)
    setSmartVerifyResult(null)
    try {
      const res = await fetch(`${API_BASE}/ben/smart-verify`, {
        method: 'POST',
        headers: { ...getAuthHeaders(), 'Content-Type': 'application/json' },
        body: JSON.stringify({
          first_name: first_name.trim(),
          last_name: last_name.trim(),
          date_of_birth,
          member_id: member_id.trim(),
          gender: smartVerifyForm.gender || undefined,
          state: smartVerifyForm.state || undefined,
          payer_stedi_id: smartVerifyForm.payer_stedi_id || undefined,
          payer_name: smartVerifyForm.payer_name || undefined,
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Smart verify failed')
      setSmartVerifyResult(data)
      if (data.status === 'verified') {
        // Refresh checks list so new check appears if it was saved
        loadRecentChecks()
      }
    } catch (err: any) {
      setSmartVerifyError(err.message || 'Verification failed')
    } finally {
      setSmartVerifyLoading(false)
    }
  }

  const loadPayers = async () => {
    try {
      // Load all payers initially from smart payer database
      const res = await fetch(`${API_BASE}/ben/payers/all`, {
        headers: getAuthHeaders(),
      })
      const data = await res.json()
      setPayers(data.payers || [])
    } catch (err) {
      console.error('Failed to load payers:', err)
    }
  }

  const loadFacilityServices = async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/facility-services`, {
        headers: getAuthHeaders(true),
      })
      if (res.ok) {
        const data = await res.json()
        setFacilityServices(data.filter((s: FacilityServiceRate) => s.is_active && s.daily_rate > 0))
      }
    } catch (err) {
      console.error('Failed to load facility services:', err)
    }
  }

  const loadRecentChecks = async () => {
    try {
      const res = await fetch(`${API_BASE}/ben/eligibility/checks?page_size=100`, {
        headers: getAuthHeaders(),
      })
      const data = await res.json()
      setRecentChecks(data.checks || [])
    } catch (err) {
      console.error('Failed to load checks:', err)
    }
  }

  // Filter and sort checks
  const getFilteredChecks = () => {
    let filtered = [...recentChecks]

    // Search filter
    if (listSearch) {
      const search = listSearch.toLowerCase()
      filtered = filtered.filter(c =>
        c.patient_name?.toLowerCase().includes(search) ||
        c.member_id?.toLowerCase().includes(search) ||
        c.payer_name?.toLowerCase().includes(search) ||
        c.facility_name?.toLowerCase().includes(search) ||
        c.verified_by_name?.toLowerCase().includes(search)
      )
    }

    // Status filter
    if (statusFilter !== 'all') {
      filtered = filtered.filter(c => {
        if (statusFilter === 'active') return c.status === 'success' && c.is_active
        if (statusFilter === 'inactive') return c.status === 'success' && !c.is_active
        if (statusFilter === 'error') return c.status === 'error'
        return true
      })
    }

    // Advanced filters
    if (payerFilter) {
      filtered = filtered.filter(c => c.payer_name === payerFilter)
    }
    if (facilityFilter) {
      filtered = filtered.filter(c => c.facility_name === facilityFilter)
    }
    if (planTypeFilter) {
      filtered = filtered.filter(c => c.plan_type === planTypeFilter)
    }
    if (userFilter) {
      filtered = filtered.filter(c => c.verified_by_id === userFilter)
    }

    // Date filter
    if (dateFrom) {
      filtered = filtered.filter(c => new Date(c.created_at) >= new Date(dateFrom))
    }
    if (dateTo) {
      const toDate = new Date(dateTo)
      toDate.setHours(23, 59, 59, 999)
      filtered = filtered.filter(c => new Date(c.created_at) <= toDate)
    }

    // Sort
    filtered.sort((a, b) => {
      let comparison = 0
      if (sortBy === 'date') {
        comparison = new Date(a.created_at).getTime() - new Date(b.created_at).getTime()
      } else if (sortBy === 'name') {
        comparison = (a.patient_name || '').localeCompare(b.patient_name || '')
      } else if (sortBy === 'status') {
        const statusOrder = { success: a.is_active ? 0 : 1, error: 2, pending: 3 }
        const aOrder = statusOrder[a.status as keyof typeof statusOrder] ?? 3
        const bOrder = statusOrder[b.status as keyof typeof statusOrder] ?? 3
        comparison = aOrder - bOrder
      } else if (sortBy === 'payer') {
        comparison = (a.payer_name || '').localeCompare(b.payer_name || '')
      } else if (sortBy === 'facility') {
        comparison = (a.facility_name || '').localeCompare(b.facility_name || '')
      }
      return sortOrder === 'desc' ? -comparison : comparison
    })

    return filtered
  }

  const filteredChecks = getFilteredChecks()
  const totalPages = Math.ceil(filteredChecks.length / itemsPerPage)
  const paginatedChecks = filteredChecks.slice((currentPage - 1) * itemsPerPage, currentPage * itemsPerPage)

  // Time ago helper
  const timeAgo = (dateStr: string) => {
    const date = new Date(dateStr)
    const now = new Date()
    const diffMs = now.getTime() - date.getTime()
    const diffMins = Math.floor(diffMs / 60000)
    const diffHours = Math.floor(diffMs / 3600000)
    const diffDays = Math.floor(diffMs / 86400000)

    if (diffMins < 1) return 'Just now'
    if (diffMins < 60) return `${diffMins}m ago`
    if (diffHours < 24) return `${diffHours}h ago`
    if (diffDays < 7) return `${diffDays}d ago`
    return formatDate(dateStr)
  }

  // Export to CSV
  const exportToCSV = () => {
    const headers = ['Patient Name', 'Payer', 'Member ID', 'Plan Type', 'Facility', 'Status', 'Coverage', 'Verified By', 'Date']
    const rows = filteredChecks.map(c => [
      c.patient_name,
      c.payer_name,
      c.member_id,
      c.plan_type || '',
      c.facility_name || '',
      c.status,
      getCoverageStatusUI(c).label,
      c.verified_by_name || '',
      formatDate(c.created_at)
    ])

    const csvContent = [headers, ...rows].map(row => row.map(cell => `"${cell || ''}"`).join(',')).join('\n')
    const blob = new Blob([csvContent], { type: 'text/csv' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `eligibility-checks-${new Date().toISOString().split('T')[0]}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  // Reset filters
  const resetFilters = () => {
    setListSearch('')
    setStatusFilter('all')
    setDateFrom('')
    setDateTo('')
    setSortBy('date')
    setSortOrder('desc')
    setCurrentPage(1)
    // Reset advanced filters
    setPayerFilter('')
    setFacilityFilter('')
    setPlanTypeFilter('')
    setUserFilter('')
    // Clear bulk selection
    setSelectedChecks(new Set())
    setSelectAll(false)
  }

  // Handle select all checkbox
  const handleSelectAll = () => {
    if (selectAll) {
      setSelectedChecks(new Set())
    } else {
      setSelectedChecks(new Set(paginatedChecks.map(c => c.id)))
    }
    setSelectAll(!selectAll)
  }

  // Handle individual checkbox
  const handleSelectCheck = (checkId: string) => {
    const newSelected = new Set(selectedChecks)
    if (newSelected.has(checkId)) {
      newSelected.delete(checkId)
    } else {
      newSelected.add(checkId)
    }
    setSelectedChecks(newSelected)
    setSelectAll(newSelected.size === paginatedChecks.length)
  }

  // ---- EDIT MODAL ----
  const openEditModal = async () => {
    if (!currentCheck) return
    setEditError(null)
    setEditTab('workflow')
    setEditFetching(true)
    setShowEditModal(true)

    try {
      // Fetch real values from DB — EligibilityCheckResponse doesn't include
      // workflow fields, patient demographics, or stored policy data
      const [teamRes, patientRes, policyRes] = await Promise.all([
        fetch(`${API_BASE}/ben/eligibility/checks/${currentCheck.id}/team`, { headers: getAuthHeaders() }),
        fetch(`${API_BASE}/ben/patients/${currentCheck.patient_id}`, { headers: getAuthHeaders() }),
        fetch(`${API_BASE}/ben/policies/${currentCheck.policy_id}`, { headers: getAuthHeaders() }),
      ])

      const [team, patient, policy]: [any, any, any] = await Promise.all([
        teamRes.ok ? teamRes.json() : {},
        patientRes.ok ? patientRes.json() : {},
        policyRes.ok ? policyRes.json() : {},
      ])

      setEditWorkflowForm({
        workflow_status: team.workflow_status || 'new',
        priority: team.priority || 'normal',
        internal_notes: team.internal_notes || '',
        due_date: team.due_date ? team.due_date.split('T')[0] : '',
        tags: team.tags || [],
      })
      setEditPatientForm({
        first_name: patient.first_name || '',
        last_name: patient.last_name || '',
        date_of_birth: patient.date_of_birth ? patient.date_of_birth.split('T')[0] : '',
        gender: patient.gender || '',
        phone: patient.phone || '',
      })
      setEditPolicyForm({
        payer_name: policy.payer_name || '',
        member_id: policy.member_id || '',
        group_number: policy.group_number || '',
        plan_type: policy.plan_type || '',
        subscriber_relationship: policy.subscriber_relationship || 'self',
      })
    } catch {
      setEditError('Failed to load current values')
    } finally {
      setEditFetching(false)
    }
  }

  const handleSavePatient = async () => {
    if (!currentCheck?.patient_id) return
    setEditLoading(true)
    setEditError(null)
    try {
      const body: Record<string, string | undefined> = {}
      if (editPatientForm.first_name) body.first_name = editPatientForm.first_name
      if (editPatientForm.last_name) body.last_name = editPatientForm.last_name
      if (editPatientForm.date_of_birth) body.date_of_birth = editPatientForm.date_of_birth
      if (editPatientForm.gender) body.gender = editPatientForm.gender
      if (editPatientForm.phone) body.phone = editPatientForm.phone
      const res = await fetch(`${API_BASE}/ben/patients/${currentCheck.patient_id}`, {
        method: 'PATCH',
        headers: getAuthHeaders(true),
        body: JSON.stringify(body),
      })
      if (!res.ok) {
        const err = await res.json()
        throw new Error(err.detail || 'Failed to update patient')
      }
      setShowEditModal(false)
      const updatedRes = await fetch(`${API_BASE}/ben/eligibility/checks/${currentCheck.id}`, { headers: getAuthHeaders() })
      if (updatedRes.ok) setCurrentCheck(await updatedRes.json())
      loadRecentChecks()
    } catch (err: any) {
      setEditError(err.message || 'Failed to update patient')
    } finally {
      setEditLoading(false)
    }
  }

  const handleSavePolicy = async () => {
    if (!currentCheck?.policy_id) return
    setEditLoading(true)
    setEditError(null)
    try {
      const body: Record<string, string | undefined> = {}
      if (editPolicyForm.payer_name) body.payer_name = editPolicyForm.payer_name
      if (editPolicyForm.member_id) body.member_id = editPolicyForm.member_id
      if (editPolicyForm.group_number) body.group_number = editPolicyForm.group_number
      if (editPolicyForm.plan_type) body.plan_type = editPolicyForm.plan_type
      if (editPolicyForm.subscriber_relationship) body.subscriber_relationship = editPolicyForm.subscriber_relationship
      const res = await fetch(`${API_BASE}/ben/policies/${currentCheck.policy_id}`, {
        method: 'PATCH',
        headers: getAuthHeaders(true),
        body: JSON.stringify(body),
      })
      if (!res.ok) {
        const err = await res.json()
        throw new Error(err.detail || 'Failed to update policy')
      }
      setShowEditModal(false)
      const updatedRes = await fetch(`${API_BASE}/ben/eligibility/checks/${currentCheck.id}`, { headers: getAuthHeaders() })
      if (updatedRes.ok) setCurrentCheck(await updatedRes.json())
      loadRecentChecks()
    } catch (err: any) {
      setEditError(err.message || 'Failed to update policy')
    } finally {
      setEditLoading(false)
    }
  }

  const handleSaveWorkflow = async () => {
    if (!currentCheck?.id) return
    setEditLoading(true)
    setEditError(null)
    try {
      const body: Record<string, any> = {}
      if (editWorkflowForm.workflow_status) body.workflow_status = editWorkflowForm.workflow_status
      if (editWorkflowForm.priority) body.priority = editWorkflowForm.priority
      if (editWorkflowForm.internal_notes !== undefined) body.internal_notes = editWorkflowForm.internal_notes
      if (editWorkflowForm.due_date) body.due_date = editWorkflowForm.due_date
      if (editWorkflowForm.tags.length > 0) body.tags = editWorkflowForm.tags
      const res = await fetch(`${API_BASE}/ben/eligibility/checks/${currentCheck.id}/team`, {
        method: 'PATCH',
        headers: getAuthHeaders(true),
        body: JSON.stringify(body),
      })
      if (!res.ok) {
        const err = await res.json()
        throw new Error(err.detail || 'Failed to update workflow')
      }
      setShowEditModal(false)
      loadRecentChecks()
    } catch (err: any) {
      setEditError(err.message || 'Failed to update workflow')
    } finally {
      setEditLoading(false)
    }
  }

  // ---- RE-VERIFY ----
  const handleReVerify = async () => {
    if (!currentCheck?.patient_id || reVerifyLoading) return
    setReVerifyLoading(true)
    setError(null)
    try {
      const res = await fetch(`${API_BASE}/ben/eligibility/refresh/${currentCheck.patient_id}`, {
        method: 'POST',
        headers: getAuthHeaders(),
      })
      if (!res.ok) {
        const err = await res.json()
        throw new Error(err.detail || 'Re-verification failed')
      }
      const updated = await res.json()
      setCurrentCheck(updated)
      loadRecentChecks()
    } catch (err: any) {
      setError(err.message || 'Re-verification failed')
    } finally {
      setReVerifyLoading(false)
    }
  }

  // ---- DELETE ----
  const handleDeleteCheck = async () => {
    const id = deleteTargetId || currentCheck?.id
    if (!id) return
    setDeleteLoading(true)
    try {
      const res = await fetch(`${API_BASE}/ben/eligibility/checks/${id}`, {
        method: 'DELETE',
        headers: getAuthHeaders(),
      })
      if (!res.ok && res.status !== 204) {
        const err = await res.json()
        throw new Error(err.detail || 'Delete failed')
      }
      setShowDeleteConfirm(false)
      setDeleteTargetId(null)
      setShowMoreOptions(false)
      setRecentChecks(prev => prev.filter(c => c.id !== id))
      setSelectedChecks(prev => { const next = new Set(prev); next.delete(id); return next })
      if (currentCheck?.id === id) {
        setCurrentCheck(null)
        setView('list')
      }
    } catch (err: any) {
      setError(err.message || 'Delete failed')
      setShowDeleteConfirm(false)
    } finally {
      setDeleteLoading(false)
    }
  }

  const handleBulkDelete = async () => {
    if (selectedChecks.size === 0) return
    setDeleteLoading(true)
    const ids = Array.from(selectedChecks)
    try {
      await Promise.all(ids.map(id =>
        fetch(`${API_BASE}/ben/eligibility/checks/${id}`, { method: 'DELETE', headers: getAuthHeaders() })
      ))
      setRecentChecks(prev => prev.filter(c => !ids.includes(c.id)))
      setSelectedChecks(new Set())
      setSelectAll(false)
      setShowDeleteConfirm(false)
    } catch (err: any) {
      setError(err.message || 'Bulk delete failed')
      setShowDeleteConfirm(false)
    } finally {
      setDeleteLoading(false)
    }
  }

  const confirmDelete = () => deleteMode === 'bulk' ? handleBulkDelete() : handleDeleteCheck()

  const handleSubmit = async () => {
    if (!formData.member_id || !formData.first_name || !formData.last_name || !formData.date_of_birth) {
      setError('Please fill in all required fields')
      return
    }

    setLoading(true)
    setError(null)

    try {
      // -----------------------------------------------------------------------
      // PATH A: Payer unknown — use smart-verify (auto-detects + checks in one call)
      // PATH B: Payer known — manual 3-step: create patient → policy → check
      // -----------------------------------------------------------------------

      let check: any
      let resolvedPayerName = formData.payer_name || 'Unknown Payer'

      if (!formData.payer_id) {
        // PATH A: smart-verify handles payer identification + discovery fallback
        setError(null)
        const svRes = await fetch(`${API_BASE}/ben/smart-verify`, {
          method: 'POST',
          headers: getAuthHeaders(true),
          body: JSON.stringify({
            first_name: formData.first_name.trim(),
            last_name: formData.last_name.trim(),
            date_of_birth: formData.date_of_birth,
            member_id: formData.member_id.trim(),
            gender: formData.gender || undefined,
            state: formData.state || undefined,
            date_of_service: formData.as_of_date || undefined,
          }),
        })

        const svData = await svRes.json()
        if (!svRes.ok) throw new Error(svData.detail || 'Verification failed')
        if (svData.status === 'error' || svData.status === 'not_found') {
          // Auto-open the payer picker so the user can select manually without re-filling the form
          setShowPayerDropdown(true)
          setError("Couldn't auto-detect insurance. Select the Insurance Company below and click Verify again.")
          setLoading(false)
          return
        }

        resolvedPayerName = svData.payer_name || 'Unknown Payer'

        // smart-verify saves the check and returns check_id — fetch full check
        if (svData.check_id) {
          const checkRes = await fetch(`${API_BASE}/ben/eligibility/checks/${svData.check_id}`, {
            headers: getAuthHeaders(),
          })
          check = checkRes.ok ? await checkRes.json() : svData
        } else {
          check = svData
        }
      } else {
        // PATH B: payer already known — direct 3-step flow
        // Step 1: Create patient
        const patientRes = await fetch(`${API_BASE}/ben/patients`, {
          method: 'POST',
          headers: getAuthHeaders(true),
          body: JSON.stringify({
            first_name: formData.first_name,
            last_name: formData.last_name,
            date_of_birth: formData.date_of_birth,
            gender: formData.gender || undefined,
            phone: formData.phone || undefined,
            address_line1: formData.address_line1 || undefined,
            city: formData.city || undefined,
            state: formData.state || undefined,
            zip_code: formData.zip_code || undefined,
          }),
        })
        if (!patientRes.ok) {
          const errData = await patientRes.json().catch(() => ({}))
          throw new Error(errData.detail || 'Failed to create patient')
        }
        const patient = await patientRes.json()

        // Step 2: Create policy
        const policyRes = await fetch(`${API_BASE}/ben/policies`, {
          method: 'POST',
          headers: getAuthHeaders(true),
          body: JSON.stringify({
            patient_id: patient.id,
            payer_id: formData.payer_id,
            payer_name: formData.payer_name,
            member_id: formData.member_id,
            group_number: formData.group_number || undefined,
            // When patient is a dependent, identify the insurance holder so Stedi
            // can look up the dependent's coverage rather than returning the
            // subscriber's record (which is what happens if the dependent is
            // sent in the subscriber slot of the 270).
            subscriber_relationship: formData.is_dependent ? (formData.subscriber_relationship || 'Spouse') : 'Self',
            subscriber_first_name: formData.is_dependent ? (formData.subscriber_first_name || undefined) : undefined,
            subscriber_last_name: formData.is_dependent ? (formData.subscriber_last_name || undefined) : undefined,
            subscriber_dob: formData.is_dependent ? (formData.subscriber_dob || undefined) : undefined,
          }),
        })
        if (!policyRes.ok) throw new Error('Failed to create policy')
        const policy = await policyRes.json()

        // Step 3: Run eligibility check
        const checkRes = await fetch(`${API_BASE}/ben/eligibility/check`, {
          method: 'POST',
          headers: getAuthHeaders(true),
          body: JSON.stringify({
            patient_id: patient.id,
            policy_id: policy.id,
            service_type_codes: ['30', 'MH', 'AJ'],
            date_of_service: formData.as_of_date,
          }),
        })
        if (!checkRes.ok) {
          const errData = await checkRes.json()
          throw new Error(errData.detail || 'Eligibility check failed')
        }
        check = await checkRes.json()
      }

      // Extend check with patient/policy info for display
      const extendedCheck: ExtendedCheck = {
        ...check,
        patient_first_name: formData.first_name,
        patient_last_name: formData.last_name,
        patient_dob: formData.date_of_birth,
        patient_gender: formData.gender,
        payer_name: resolvedPayerName,
        member_id: formData.member_id,
        group_number: formData.group_number,
        subscriber_relationship: 'Self',
      }

      setCurrentCheck(extendedCheck)
      setShowModal(false)
      setView('results')
      setActiveTab('details')
      loadRecentChecks()

      // Reset form
      setFormData({
        member_id: '',
        first_name: '',
        last_name: '',
        date_of_birth: '',
        as_of_date: new Date().toISOString().split('T')[0],
        payer_id: '',
        payer_name: '',
        group_number: '',
        gender: '',
        phone: '',
        address_line1: '',
        city: '',
        state: '',
        zip_code: '',
        is_dependent: false,
        subscriber_relationship: 'Self',
        subscriber_first_name: '',
        subscriber_last_name: '',
        subscriber_dob: '',
      })
      setPayerSearch('')
      setPayerAutoMatched(false)
    } catch (err: unknown) {
      const errorMessage = err instanceof Error ? err.message : 'Verification failed'
      setError(errorMessage)
    } finally {
      setLoading(false)
    }
  }

  // Insurance Discovery handler
  const handleDiscoverySubmit = async () => {
    if (!discoveryFormData.first_name || !discoveryFormData.last_name || !discoveryFormData.date_of_birth) {
      setDiscoveryError('Please fill in all required fields')
      return
    }

    setDiscoveryLoading(true)
    setDiscoveryError(null)
    setDiscoveryResults(null)

    try {
      const res = await fetch(`${API_BASE}/ben/insurance/discover`, {
        method: 'POST',
        headers: getAuthHeaders(true),
        body: JSON.stringify({
          first_name: discoveryFormData.first_name,
          last_name: discoveryFormData.last_name,
          date_of_birth: discoveryFormData.date_of_birth,
          address: discoveryFormData.address_line1 ? {
            address1: discoveryFormData.address_line1,
            city: discoveryFormData.city,
            state: discoveryFormData.state,
            postalCode: discoveryFormData.zip_code,
          } : undefined,
        }),
      })

      if (!res.ok) {
        const errData = await res.json()
        throw new Error(errData.detail || 'Discovery search failed')
      }

      const data: InsuranceDiscoveryResponse = await res.json()
      setDiscoveryResults(data.coverages)
    } catch (err: unknown) {
      const errorMessage = err instanceof Error ? err.message : 'Discovery search failed'
      setDiscoveryError(errorMessage)
    } finally {
      setDiscoveryLoading(false)
    }
  }

  // Use discovered coverage for a new verification
  const useDiscoveredCoverage = (coverage: DiscoveredCoverage) => {
    setFormData({
      ...formData,
      payer_id: coverage.payer_id,
      payer_name: coverage.payer_name,
      member_id: coverage.member_id || '',
      group_number: coverage.group_number || '',
      first_name: discoveryFormData.first_name,
      last_name: discoveryFormData.last_name,
      date_of_birth: discoveryFormData.date_of_birth,
    })
    setPayerSearch(coverage.payer_name)
    setShowDiscoveryModal(false)
    setShowModal(true)
  }

  // Batch file upload handler
  const handleBatchUpload = async () => {
    if (!batchFile) {
      return
    }

    setBatchLoading(true)
    setBatchResults(null)

    try {
      // Read file content
      const text = await batchFile.text()
      const lines = text.split('\n').filter(line => line.trim())
      const headers = lines[0].toLowerCase().split(',').map(h => h.trim())

      // Parse CSV to batch items
      const checks = lines.slice(1).map(line => {
        const values = line.split(',').map(v => v.trim().replace(/^"|"$/g, ''))
        const item: Record<string, string> = {}
        headers.forEach((h, i) => {
          item[h] = values[i] || ''
        })
        return {
          patient_first_name: item['first_name'] || item['firstname'] || '',
          patient_last_name: item['last_name'] || item['lastname'] || '',
          patient_dob: item['dob'] || item['date_of_birth'] || '',
          member_id: item['member_id'] || item['memberid'] || '',
          payer_id: item['payer_id'] || item['payerid'] || '',
          payer_name: item['payer_name'] || item['payername'] || item['payer'] || '',
          group_number: item['group_number'] || item['groupnumber'] || item['group'] || undefined,
        }
      }).filter(item => item.patient_first_name && item.patient_last_name && item.member_id)

      if (checks.length === 0) {
        throw new Error('No valid records found in CSV file')
      }

      const res = await fetch(`${API_BASE}/ben/eligibility/batch`, {
        method: 'POST',
        headers: getAuthHeaders(true),
        body: JSON.stringify({
          checks,
          service_type_codes: ['30', 'MH', 'AJ'],
        }),
      })

      if (!res.ok) {
        const errData = await res.json()
        throw new Error(errData.detail || 'Batch submission failed')
      }

      const data = await res.json()
      setBatchResults(data)

      // Reload recent checks after batch
      loadRecentChecks()
    } catch (err: unknown) {
      const errorMessage = err instanceof Error ? err.message : 'Batch upload failed'
      setError(errorMessage)
    } finally {
      setBatchLoading(false)
    }
  }

  // Export check to JSON/CSV from server
  const exportCheck = async (checkId: string, format: 'json' | 'csv') => {
    try {
      const res = await fetch(`${API_BASE}/ben/eligibility/checks/${checkId}/export/${format}`, {
        headers: getAuthHeaders(),
      })

      if (!res.ok) {
        throw new Error('Export failed')
      }

      if (format === 'json') {
        const data = await res.json()
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `vob-${checkId}.json`
        a.click()
        URL.revokeObjectURL(url)
      } else {
        const text = await res.text()
        const blob = new Blob([text], { type: 'text/csv' })
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `vob-${checkId}.csv`
        a.click()
        URL.revokeObjectURL(url)
      }
    } catch (err) {
      console.error('Export failed:', err)
    }
  }

  const viewCheck = async (checkId: string) => {
    setLoading(true)
    try {
      const res = await fetch(`${API_BASE}/ben/eligibility/checks/${checkId}`, {
        headers: getAuthHeaders(),
      })
      const check = await res.json()

      // Try to get patient and policy info
      const listItem = recentChecks.find(c => c.id === checkId)

      // Fetch the patient record so we display the user-entered DOB rather than
      // whatever the payer echoed back in the 271 — some payers shift DOBs by a
      // day (local-midnight-UTC truncation), so the patient record is the
      // source of truth.
      let patientDob: string | undefined
      let patientGender: string | undefined
      if (check.patient_id) {
        try {
          const pRes = await fetch(`${API_BASE}/ben/patients/${check.patient_id}`, {
            headers: getAuthHeaders(),
          })
          if (pRes.ok) {
            const p = await pRes.json()
            patientDob = p.date_of_birth ? String(p.date_of_birth).split('T')[0] : undefined
            patientGender = p.gender
          }
        } catch {
          // non-fatal — fall back to subscriber_dob_from_response
        }
      }

      const extendedCheck: ExtendedCheck = {
        ...check,
        payer_name: listItem?.payer_name,
        member_id: listItem?.member_id,
        patient_first_name: listItem?.patient_name?.split(', ')[1],
        patient_last_name: listItem?.patient_name?.split(', ')[0],
        patient_dob: patientDob,
        patient_gender: patientGender,
      }

      setCurrentCheck(extendedCheck)
      setView('results')
      setActiveTab('details')
    } catch (err) {
      setError('Failed to load check details')
    } finally {
      setLoading(false)
    }
  }

  const formatDate = (dateStr: string) => {
    if (!dateStr) return '-'
    // Plain YYYY-MM-DD (e.g. date_of_birth) is parsed as UTC midnight by Date(),
    // which renders as the previous day for users west of UTC. Treat it as a
    // calendar date by constructing in local time.
    const dateOnly = /^\d{4}-\d{2}-\d{2}$/.exec(dateStr)
    const d = dateOnly
      ? new Date(Number(dateOnly[0].slice(0, 4)), Number(dateOnly[0].slice(5, 7)) - 1, Number(dateOnly[0].slice(8, 10)))
      : new Date(dateStr)
    if (isNaN(d.getTime())) return '-'
    return d.toLocaleDateString('en-US', { month: 'short', day: '2-digit', year: 'numeric' })
  }

  const formatCurrency = (amount?: number) => {
    if (amount === undefined || amount === null) return '-'
    return `$${amount.toLocaleString('en-US', { minimumFractionDigits: 2 })}`
  }

  const calculateAge = (dob?: string) => {
    if (!dob) return '-'
    const today = new Date()
    // Same UTC-vs-local issue as formatDate — parse plain YYYY-MM-DD as a
    // calendar date so age doesn't shift around midnight UTC.
    const dateOnly = /^\d{4}-\d{2}-\d{2}$/.exec(dob)
    const birthDate = dateOnly
      ? new Date(Number(dateOnly[0].slice(0, 4)), Number(dateOnly[0].slice(5, 7)) - 1, Number(dateOnly[0].slice(8, 10)))
      : new Date(dob)
    if (isNaN(birthDate.getTime())) return '-'
    let age = today.getFullYear() - birthDate.getFullYear()
    const m = today.getMonth() - birthDate.getMonth()
    if (m < 0 || (m === 0 && today.getDate() < birthDate.getDate())) {
      age--
    }
    return age
  }

  // Service type codes for filtering
  const REHAB_SERVICE_CODES = ['AJ', 'BH', 'A4', 'A7', 'A8', '83', '84', '85', 'AI'] // Alcoholism, Chemical Dependency, Psychiatric, Detox
  const MENTAL_HEALTH_CODES = ['MH', 'A4', 'A7', 'A8', 'AI'] // Mental Health, Psychiatric
  const REHAB_KEYWORDS = ['alcohol', 'substance', 'detox', 'rehab', 'addiction', 'chemical dependency', 'drug', 'inpatient', 'residential', 'iop', 'php', 'outpatient']
  const MH_KEYWORDS = ['mental', 'psychiatric', 'behavioral', 'counseling', 'therapy', 'psycholog']

  // Check if benefit is rehab-related
  const isRehabBenefit = (benefit: Benefit) => {
    const codes = benefit.service_type_codes || []
    const name = (benefit.name || '').toLowerCase()
    const services = (benefit.service_types || []).join(' ').toLowerCase()

    const hasRehabCode = codes.some(c => REHAB_SERVICE_CODES.includes(c))
    const hasRehabKeyword = REHAB_KEYWORDS.some(kw => name.includes(kw) || services.includes(kw))

    return hasRehabCode || hasRehabKeyword
  }

  // Check if benefit is mental health related
  const isMentalHealthBenefit = (benefit: Benefit) => {
    const codes = benefit.service_type_codes || []
    const name = (benefit.name || '').toLowerCase()
    const services = (benefit.service_types || []).join(' ').toLowerCase()

    const hasMHCode = codes.some(c => MENTAL_HEALTH_CODES.includes(c))
    const hasMHKeyword = MH_KEYWORDS.some(kw => name.includes(kw) || services.includes(kw))

    return hasMHCode || hasMHKeyword
  }

  // Filter benefits by network status and service type
  const filterBenefitsByService = (benefits: Benefit[]) => {
    if (serviceFilter === 'all') return benefits
    if (serviceFilter === 'rehab') return benefits.filter(isRehabBenefit)
    if (serviceFilter === 'mental_health') return benefits.filter(isMentalHealthBenefit)
    if (serviceFilter === 'medical') return benefits.filter(b => !isRehabBenefit(b) && !isMentalHealthBenefit(b))
    return benefits
  }

  // Sort benefits to prioritize rehab/MH
  const sortBenefitsByPriority = (benefits: Benefit[]) => {
    return [...benefits].sort((a, b) => {
      const aIsRehab = isRehabBenefit(a)
      const bIsRehab = isRehabBenefit(b)
      const aIsMH = isMentalHealthBenefit(a)
      const bIsMH = isMentalHealthBenefit(b)

      // Rehab first, then MH, then others
      if (aIsRehab && !bIsRehab) return -1
      if (!aIsRehab && bIsRehab) return 1
      if (aIsMH && !bIsMH) return -1
      if (!aIsMH && bIsMH) return 1
      return 0
    })
  }

  const getInNetworkBenefits = () => {
    const benefits = currentCheck?.benefits?.filter(b => b.is_in_network === true) || []
    // Show ALL benefits - no consolidation, user wants to see everything
    const filtered = filterBenefitsByService(benefits)
    return serviceFilter === 'all' ? sortBenefitsByPriority(filtered) : filtered
  }

  const getOutOfNetworkBenefits = () => {
    const benefits = currentCheck?.benefits?.filter(b => b.is_in_network === false) || []
    // Show ALL benefits - no consolidation, user wants to see everything
    const filtered = filterBenefitsByService(benefits)
    return serviceFilter === 'all' ? sortBenefitsByPriority(filtered) : filtered
  }

  // Count benefits by type
  const countRehabBenefits = (isInNetwork: boolean) => {
    const benefits = currentCheck?.benefits?.filter(b => b.is_in_network === isInNetwork) || []
    return benefits.filter(isRehabBenefit).length
  }

  const countMHBenefits = (isInNetwork: boolean) => {
    const benefits = currentCheck?.benefits?.filter(b => b.is_in_network === isInNetwork) || []
    return benefits.filter(isMentalHealthBenefit).length
  }

  // Get benefit type display name
  const getBenefitTypeName = (code?: string) => {
    const types: Record<string, string> = {
      '1': 'Active Coverage',
      '6': 'Inactive',
      'A': 'Co-Insurance',
      'B': 'Co-Payment',
      'C': 'Deductible',
      'G': 'Out of Pocket Max',
      'F': 'Limitations',
      'I': 'Non-Covered',
      'P': 'Disclaimer',
      'CB': 'Coverage Basis',
    }
    return types[code || ''] || code || 'Other'
  }

  // New Verification Modal
  const renderModal = () => (
    <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4 backdrop-blur-sm">
      <div className="bg-(--canvas) rounded-xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto border border-(--hairline)">
        <div className="flex items-center justify-between p-6 border-b border-(--hairline)">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-gradient-to-br from-green-500 to-emerald-600 rounded-lg flex items-center justify-center">
              <Shield className="w-5 h-5 text-white" />
            </div>
            <h2 className="text-xl font-semibold text-white">New Verification Search</h2>
          </div>
          <button
            onClick={() => setShowModal(false)}
            className="p-2 hover:bg-(--surface-2) rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-(--ink-soft) hover:text-white" />
          </button>
        </div>

        <div className="p-6">
          {error && (
            <div className="mb-4 p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-red-400 text-sm">
              {error}
            </div>
          )}

          <div className="space-y-5">
            <div style={{ position: 'relative', zIndex: showPayerDropdown ? 1000 : 1 }}>
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                Insurance Company
                <span className="ml-2 text-xs text-(--ink-mute) font-normal">— leave blank to auto-detect</span>
              </label>
              {payerAutoMatched && formData.payer_id ? (
                <div className="flex items-center justify-between w-full px-4 py-3 bg-(--surface) border border-emerald-600/50 rounded-lg">
                  <div className="flex items-center gap-2 text-emerald-400">
                    <svg className="w-4 h-4 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                    </svg>
                    <span className="text-sm text-white">Identified from Member ID</span>
                  </div>
                  <button type="button" className="text-xs text-emerald-400 underline hover:text-emerald-300" onClick={() => { setPayerAutoMatched(false); setFormData({ ...formData, payer_id: '', payer_name: '' }); setPayerSearch(''); setShowPayerDropdown(true) }}>change</button>
                </div>
              ) : (
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 text-(--ink-mute)" />
                <input
                  type="text"
                  placeholder="Search insurance company..."
                  value={payerSearch}
                  onChange={(e) => {
                    setPayerSearch(e.target.value)
                    setShowPayerDropdown(true)
                    // Clear selection if user is typing a different value
                    if (formData.payer_id && e.target.value !== formData.payer_name) {
                      setFormData({ ...formData, payer_id: '', payer_name: '' })
                      setPayerAutoMatched(false)
                    }
                  }}
                  onFocus={() => setShowPayerDropdown(true)}
                  className="w-full pl-10 pr-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                />
                {formData.payer_id && (
                  <button
                    type="button"
                    onClick={() => {
                      setFormData({ ...formData, payer_id: '', payer_name: '' })
                      setPayerSearch('')
                      setPayerAutoMatched(false)
                    }}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-(--ink-soft) hover:text-white"
                  >
                    <X className="w-4 h-4" />
                  </button>
                )}
              </div>
              )}
              {/* Dropdown overlay and list */}
              {showPayerDropdown && (
                <>
                  {/* Click outside to close */}
                  <div
                    className="fixed inset-0"
                    style={{ zIndex: 999, background: 'transparent' }}
                    onClick={() => setShowPayerDropdown(false)}
                  />
                  {/* Dropdown list */}
                  <div
                    className="absolute left-0 right-0 mt-1 border border-(--hairline) rounded-lg shadow-2xl max-h-60 overflow-y-auto"
                    style={{ zIndex: 1000, backgroundColor: '#0f172a', top: '100%' }}
                  >
                    {payers
                      .slice(0, 20)
                      .map((payer: any) => (
                        <button
                          key={payer.id}
                          type="button"
                          onClick={() => {
                            setFormData({
                              ...formData,
                              payer_id: payer.id,
                              payer_name: payer.name,
                            })
                            setPayerSearch(payer.name)
                            setShowPayerDropdown(false)
                          }}
                          className="w-full px-4 py-2.5 text-left text-sm transition-colors border-b border-(--hairline) last:border-b-0"
                          style={{
                            backgroundColor: formData.payer_id === payer.id ? '#064e3b' : '#0f172a',
                            color: formData.payer_id === payer.id ? '#34d399' : '#ffffff',
                          }}
                          onMouseEnter={(e) => {
                            if (formData.payer_id !== payer.id) {
                              e.currentTarget.style.backgroundColor = '#1e293b'
                            }
                          }}
                          onMouseLeave={(e) => {
                            if (formData.payer_id !== payer.id) {
                              e.currentTarget.style.backgroundColor = '#0f172a'
                            }
                          }}
                        >
                          <div className="flex justify-between items-center">
                            <span>{payer.name}</span>
                            {payer.states && payer.states.length > 0 && payer.states.length <= 5 && (
                              <span className="text-xs text-(--ink-mute) ml-2">
                                {payer.states.join(', ')}
                              </span>
                            )}
                            {payer.states && payer.states.length > 5 && (
                              <span className="text-xs text-(--ink-mute) ml-2">
                                National
                              </span>
                            )}
                          </div>
                        </button>
                      ))}
                    {payers.length === 0 && payerSearch.length >= 2 && (
                      <div className="px-4 py-3 text-(--ink-soft) text-center text-sm" style={{ backgroundColor: '#0f172a' }}>No payers found for "{payerSearch}"</div>
                    )}
                    {payers.length === 0 && payerSearch.length < 2 && (
                      <div className="px-4 py-3 text-(--ink-soft) text-center text-sm" style={{ backgroundColor: '#0f172a' }}>Type at least 2 characters to search</div>
                    )}
                    {payers.length > 20 && (
                      <div className="px-4 py-2 text-(--ink-mute) text-xs text-center border-t border-(--hairline) sticky bottom-0" style={{ backgroundColor: '#0f172a' }}>
                        Showing top 20 results. Type more to narrow down.
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>

            <div>
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                Member Id <span className="text-emerald-400">*</span>
              </label>
              <input
                type="text"
                placeholder="Member Id"
                value={formData.member_id}
                onChange={(e) => setFormData({ ...formData, member_id: e.target.value })}
                className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                First Name <span className="text-emerald-400">*</span>
              </label>
              <input
                type="text"
                placeholder="First Name"
                value={formData.first_name}
                onChange={(e) => setFormData({ ...formData, first_name: e.target.value })}
                className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                Last Name <span className="text-emerald-400">*</span>
              </label>
              <input
                type="text"
                placeholder="Last Name"
                value={formData.last_name}
                onChange={(e) => setFormData({ ...formData, last_name: e.target.value })}
                className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                Date of birth <span className="text-emerald-400">*</span>
              </label>
              <DobInput
                value={formData.date_of_birth}
                onChange={(iso) => setFormData({ ...formData, date_of_birth: iso })}
                className="w-full px-4 py-3 pr-9 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
              />
            </div>

            <div>
              <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                As Of Date <span className="text-emerald-400">*</span>
              </label>
              <input
                type="date"
                value={formData.as_of_date}
                onChange={(e) => setFormData({ ...formData, as_of_date: e.target.value })}
                className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500 [color-scheme:dark]"
              />
            </div>

            {/* Dependent / Insurance Holder block */}
            <div className="border border-(--hairline) rounded-lg p-3 bg-(--canvas)/40">
              <label className="flex items-center gap-2 text-sm text-gray-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={formData.is_dependent}
                  onChange={(e) => setFormData({ ...formData, is_dependent: e.target.checked })}
                  className="w-4 h-4 accent-emerald-500"
                />
                Patient is a dependent (someone else holds the insurance)
              </label>
              {formData.is_dependent && (
                <div className="mt-3 grid grid-cols-2 gap-3">
                  <div className="col-span-2">
                    <label className="block text-xs text-(--ink-soft) mb-1">Relationship to subscriber</label>
                    <select
                      value={formData.subscriber_relationship}
                      onChange={(e) => setFormData({ ...formData, subscriber_relationship: e.target.value })}
                      className="w-full px-3 py-2 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    >
                      <option value="Spouse">Spouse</option>
                      <option value="Child">Child</option>
                      <option value="Other">Other</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Insurance holder first name</label>
                    <input
                      type="text"
                      value={formData.subscriber_first_name}
                      onChange={(e) => setFormData({ ...formData, subscriber_first_name: e.target.value })}
                      className="w-full px-3 py-2 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Insurance holder last name</label>
                    <input
                      type="text"
                      value={formData.subscriber_last_name}
                      onChange={(e) => setFormData({ ...formData, subscriber_last_name: e.target.value })}
                      className="w-full px-3 py-2 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  </div>
                  <div className="col-span-2">
                    <label className="block text-xs text-(--ink-soft) mb-1">Insurance holder date of birth</label>
                    <DobInput
                      value={formData.subscriber_dob}
                      onChange={(iso) => setFormData({ ...formData, subscriber_dob: iso })}
                      className="w-full px-3 py-2 pr-9 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Additional Information Accordion */}
            <div className="border border-(--hairline) rounded-lg">
              <button
                type="button"
                onClick={() => setShowAdditionalInfo(!showAdditionalInfo)}
                className="w-full px-4 py-3 flex items-center justify-between text-(--ink-soft) hover:bg-(--surface) transition-colors rounded-lg"
              >
                <span className="font-medium">Additional Information (optional)</span>
                <ChevronDown className={`w-5 h-5 text-(--ink-mute) transition-transform ${showAdditionalInfo ? 'rotate-180' : ''}`} />
              </button>

              {showAdditionalInfo && (
                <div className="px-4 pb-4 space-y-4 border-t border-(--hairline)">
                  <div className="pt-4">
                    <div className="mb-4">
                      <label className="block text-sm font-medium text-(--ink-soft) mb-1">Insurance Company</label>
                      <Select
                        value={formData.payer_id || '__none__'}
                        onValueChange={(val) => {
                          const payer = payers.find(p => p.id === val)
                          setFormData({
                            ...formData,
                            payer_id: val === '__none__' ? '' : val,
                            payer_name: payer?.name || '',
                          })
                        }}
                      >
                        <SelectTrigger className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500">
                          <SelectValue placeholder="Select Payer" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__none__">Select Payer</SelectItem>
                          {payers.map((payer) => (
                            <SelectItem key={payer.id} value={payer.id}>{payer.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>

                    <div className="mb-4">
                      <label className="block text-sm font-medium text-(--ink-soft) mb-1">Group Number</label>
                      <input
                        type="text"
                        placeholder="Group Number"
                        value={formData.group_number}
                        onChange={(e) => setFormData({ ...formData, group_number: e.target.value })}
                        className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                      />
                    </div>

                    <div className="mb-4">
                      <label className="block text-sm font-medium text-(--ink-soft) mb-1">Gender</label>
                      <Select value={formData.gender || '__none__'} onValueChange={(val) => setFormData({ ...formData, gender: val === '__none__' ? '' : val })}>
                        <SelectTrigger className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500">
                          <SelectValue placeholder="Select Gender" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__none__">Select Gender</SelectItem>
                          <SelectItem value="M">Male</SelectItem>
                          <SelectItem value="F">Female</SelectItem>
                          <SelectItem value="U">Unknown</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>

                    <div>
                      <label className="block text-sm font-medium text-(--ink-soft) mb-1">Phone</label>
                      <input
                        type="tel"
                        placeholder="Phone Number"
                        value={formData.phone}
                        onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
                        className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
                      />
                    </div>

                    {/* Address Section for Dashboard Analytics */}
                    <div className="mt-4 pt-4 border-t border-(--hairline)">
                      <p className="text-xs text-(--ink-mute) mb-3">Address (for analytics)</p>
                      <div className="grid grid-cols-2 gap-3">
                        <div className="col-span-2">
                          <input
                            type="text"
                            placeholder="Street Address"
                            value={formData.address_line1}
                            onChange={(e) => setFormData({ ...formData, address_line1: e.target.value })}
                            className="w-full px-4 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500"
                          />
                        </div>
                        <div>
                          <input
                            type="text"
                            placeholder="City"
                            value={formData.city}
                            onChange={(e) => setFormData({ ...formData, city: e.target.value })}
                            className="w-full px-4 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500"
                          />
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                          <Select value={formData.state || '__none__'} onValueChange={(val) => setFormData({ ...formData, state: val === '__none__' ? '' : val })}>
                            <SelectTrigger className="w-full px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500">
                              <SelectValue placeholder="State" />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="__none__">State</SelectItem>
                              <SelectItem value="AL">AL</SelectItem><SelectItem value="AK">AK</SelectItem><SelectItem value="AZ">AZ</SelectItem>
                              <SelectItem value="AR">AR</SelectItem><SelectItem value="CA">CA</SelectItem><SelectItem value="CO">CO</SelectItem>
                              <SelectItem value="CT">CT</SelectItem><SelectItem value="DE">DE</SelectItem><SelectItem value="FL">FL</SelectItem>
                              <SelectItem value="GA">GA</SelectItem><SelectItem value="HI">HI</SelectItem><SelectItem value="ID">ID</SelectItem>
                              <SelectItem value="IL">IL</SelectItem><SelectItem value="IN">IN</SelectItem><SelectItem value="IA">IA</SelectItem>
                              <SelectItem value="KS">KS</SelectItem><SelectItem value="KY">KY</SelectItem><SelectItem value="LA">LA</SelectItem>
                              <SelectItem value="ME">ME</SelectItem><SelectItem value="MD">MD</SelectItem><SelectItem value="MA">MA</SelectItem>
                              <SelectItem value="MI">MI</SelectItem><SelectItem value="MN">MN</SelectItem><SelectItem value="MS">MS</SelectItem>
                              <SelectItem value="MO">MO</SelectItem><SelectItem value="MT">MT</SelectItem><SelectItem value="NE">NE</SelectItem>
                              <SelectItem value="NV">NV</SelectItem><SelectItem value="NH">NH</SelectItem><SelectItem value="NJ">NJ</SelectItem>
                              <SelectItem value="NM">NM</SelectItem><SelectItem value="NY">NY</SelectItem><SelectItem value="NC">NC</SelectItem>
                              <SelectItem value="ND">ND</SelectItem><SelectItem value="OH">OH</SelectItem><SelectItem value="OK">OK</SelectItem>
                              <SelectItem value="OR">OR</SelectItem><SelectItem value="PA">PA</SelectItem><SelectItem value="RI">RI</SelectItem>
                              <SelectItem value="SC">SC</SelectItem><SelectItem value="SD">SD</SelectItem><SelectItem value="TN">TN</SelectItem>
                              <SelectItem value="TX">TX</SelectItem><SelectItem value="UT">UT</SelectItem><SelectItem value="VT">VT</SelectItem>
                              <SelectItem value="VA">VA</SelectItem><SelectItem value="WA">WA</SelectItem><SelectItem value="WV">WV</SelectItem>
                              <SelectItem value="WI">WI</SelectItem><SelectItem value="WY">WY</SelectItem><SelectItem value="DC">DC</SelectItem>
                            </SelectContent>
                          </Select>
                          <input
                            type="text"
                            placeholder="ZIP"
                            value={formData.zip_code}
                            onChange={(e) => setFormData({ ...formData, zip_code: e.target.value })}
                            className="w-full px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500"
                            maxLength={10}
                          />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="p-6 border-t border-(--hairline)">
          <button
            onClick={handleSubmit}
            disabled={loading}
            className="w-full py-4 bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-400 hover:to-emerald-500 text-white font-semibold rounded-lg transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 shadow-lg shadow-emerald-500/20"
          >
            {loading ? (
              <>
                <RefreshCw className="w-5 h-5 animate-spin" />
                {!formData.payer_id ? 'Detecting insurance...' : 'Verifying...'}
              </>
            ) : (
              <>
                <Shield className="w-5 h-5" />
                Save & Verify
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  )

  // Insurance Discovery Modal
  const renderDiscoveryModal = () => (
    <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4 backdrop-blur-sm">
      <div className="bg-(--canvas) rounded-xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto border border-(--hairline)">
        <div className="flex items-center justify-between p-6 border-b border-(--hairline)">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-gradient-to-br from-blue-500 to-cyan-600 rounded-lg flex items-center justify-center">
              <Search className="w-5 h-5 text-white" />
            </div>
            <h2 className="text-xl font-semibold text-white">Insurance Discovery</h2>
          </div>
          <button
            onClick={() => { setShowDiscoveryModal(false); setDiscoveryResults(null); setDiscoveryError(null); }}
            className="p-2 hover:bg-(--surface-2) rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-(--ink-soft) hover:text-white" />
          </button>
        </div>

        <div className="p-6">
          <p className="text-(--ink-soft) text-sm mb-4">
            Find insurance coverage for a patient without knowing their Member ID. Provide patient demographics and we'll search for their active coverage.
          </p>

          {discoveryError && (
            <div className="mb-4 p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-red-400 text-sm">
              {discoveryError}
            </div>
          )}

          {!discoveryResults ? (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    First Name <span className="text-cyan-400">*</span>
                  </label>
                  <input
                    type="text"
                    placeholder="First Name"
                    value={discoveryFormData.first_name}
                    onChange={(e) => setDiscoveryFormData({ ...discoveryFormData, first_name: e.target.value })}
                    className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-cyan-500"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                    Last Name <span className="text-cyan-400">*</span>
                  </label>
                  <input
                    type="text"
                    placeholder="Last Name"
                    value={discoveryFormData.last_name}
                    onChange={(e) => setDiscoveryFormData({ ...discoveryFormData, last_name: e.target.value })}
                    className="w-full px-4 py-3 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-cyan-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-sm font-medium text-(--ink-soft) mb-1">
                  Date of Birth <span className="text-cyan-400">*</span>
                </label>
                <DobInput
                  value={discoveryFormData.date_of_birth}
                  onChange={(iso) => setDiscoveryFormData({ ...discoveryFormData, date_of_birth: iso })}
                  className="w-full px-4 py-3 pr-9 bg-(--surface) border border-(--hairline) rounded-lg text-white focus:outline-none focus:ring-2 focus:ring-cyan-500"
                />
              </div>

              <div className="pt-2 border-t border-(--hairline)">
                <p className="text-xs text-(--ink-mute) mb-3">Address (optional, improves match accuracy)</p>
                <div className="space-y-3">
                  <input
                    type="text"
                    placeholder="Address Line 1"
                    value={discoveryFormData.address_line1}
                    onChange={(e) => setDiscoveryFormData({ ...discoveryFormData, address_line1: e.target.value })}
                    className="w-full px-4 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-cyan-500 text-sm"
                  />
                  <div className="grid grid-cols-5 gap-2">
                    <input
                      type="text"
                      placeholder="City"
                      value={discoveryFormData.city}
                      onChange={(e) => setDiscoveryFormData({ ...discoveryFormData, city: e.target.value })}
                      className="col-span-2 px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-cyan-500 text-sm"
                    />
                    <input
                      type="text"
                      placeholder="State"
                      maxLength={2}
                      value={discoveryFormData.state}
                      onChange={(e) => setDiscoveryFormData({ ...discoveryFormData, state: e.target.value.toUpperCase() })}
                      className="px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-cyan-500 text-sm"
                    />
                    <input
                      type="text"
                      placeholder="ZIP"
                      maxLength={5}
                      value={discoveryFormData.zip_code}
                      onChange={(e) => setDiscoveryFormData({ ...discoveryFormData, zip_code: e.target.value })}
                      className="col-span-2 px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-white placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-cyan-500 text-sm"
                    />
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              {discoveryResults.length === 0 ? (
                <div className="text-center py-8">
                  <AlertCircle className="w-12 h-12 mx-auto mb-3 text-gray-600" />
                  <p className="text-(--ink-soft)">No insurance coverage found</p>
                  <p className="text-(--ink-mute) text-sm mt-1">Try checking the patient demographics</p>
                </div>
              ) : (
                <>
                  <p className="text-sm text-(--ink-soft) mb-3">Found {discoveryResults.length} coverage(s):</p>
                  {discoveryResults.map((coverage, idx) => (
                    <div
                      key={idx}
                      className="p-4 bg-(--surface) rounded-lg border border-(--hairline) hover:border-cyan-500/50 transition-colors"
                    >
                      <div className="flex items-start justify-between">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-medium text-white">{coverage.payer_name}</span>
                            {coverage.coverage_active ? (
                              <span className="px-2 py-0.5 bg-green-500/20 text-green-400 text-xs rounded-full">Active</span>
                            ) : (
                              <span className="px-2 py-0.5 bg-red-500/20 text-red-400 text-xs rounded-full">Inactive</span>
                            )}
                          </div>
                          {coverage.plan_name && <p className="text-sm text-(--ink-soft) mt-1">{coverage.plan_name}</p>}
                          <div className="mt-2 text-xs text-(--ink-mute) space-y-0.5">
                            {coverage.member_id && <p>Member ID: {coverage.member_id}</p>}
                            {coverage.group_number && <p>Group: {coverage.group_number}</p>}
                            {coverage.coverage_start_date && <p>Effective: {formatDate(coverage.coverage_start_date)}</p>}
                          </div>
                        </div>
                        <button
                          onClick={() => useDiscoveredCoverage(coverage)}
                          className="px-3 py-1.5 bg-cyan-500/20 text-cyan-400 rounded-lg text-sm hover:bg-cyan-500/30 transition-colors"
                        >
                          Use
                        </button>
                      </div>
                    </div>
                  ))}
                </>
              )}
              <button
                onClick={() => setDiscoveryResults(null)}
                className="w-full mt-4 py-2 text-(--ink-soft) hover:text-white text-sm transition-colors"
              >
                ← Back to Search
              </button>
            </div>
          )}
        </div>

        {!discoveryResults && (
          <div className="p-6 border-t border-(--hairline)">
            <button
              onClick={handleDiscoverySubmit}
              disabled={discoveryLoading}
              className="w-full py-4 bg-gradient-to-r from-blue-500 to-cyan-600 hover:from-blue-400 hover:to-cyan-500 text-white font-semibold rounded-lg transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 shadow-lg shadow-cyan-500/20"
            >
              {discoveryLoading ? (
                <>
                  <RefreshCw className="w-5 h-5 animate-spin" />
                  Searching...
                </>
              ) : (
                <>
                  <Search className="w-5 h-5" />
                  Find Insurance
                </>
              )}
            </button>
          </div>
        )}
      </div>
    </div>
  )

  // Batch Upload Modal
  const renderBatchModal = () => (
    <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4 backdrop-blur-sm">
      <div className="bg-(--canvas) rounded-xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto border border-(--hairline)">
        <div className="flex items-center justify-between p-6 border-b border-(--hairline)">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-gradient-to-br from-purple-500 to-pink-600 rounded-lg flex items-center justify-center">
              <Layers className="w-5 h-5 text-white" />
            </div>
            <h2 className="text-xl font-semibold text-white">Batch Eligibility Check</h2>
          </div>
          <button
            onClick={() => { setShowBatchModal(false); setBatchFile(null); setBatchResults(null); }}
            className="p-2 hover:bg-(--surface-2) rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-(--ink-soft) hover:text-white" />
          </button>
        </div>

        <div className="p-6">
          {!batchResults ? (
            <>
              <p className="text-(--ink-soft) text-sm mb-4">
                Upload a CSV file with patient information to check eligibility for multiple patients at once (up to 10,000 records).
              </p>

              <div className="mb-4 p-4 bg-(--surface) rounded-lg border border-dashed border-(--hairline)">
                <p className="text-sm text-(--ink-soft) mb-2">Required CSV columns:</p>
                <code className="text-xs text-cyan-400 font-mono">
                  first_name, last_name, dob, member_id, payer_id
                </code>
                <p className="text-xs text-(--ink-mute) mt-2">Optional: payer_name, group_number</p>
              </div>

              <div className="border-2 border-dashed border-(--hairline) rounded-lg p-8 text-center hover:border-purple-500/50 transition-colors">
                <input
                  type="file"
                  accept=".csv"
                  onChange={(e) => setBatchFile(e.target.files?.[0] || null)}
                  className="hidden"
                  id="batch-file-input"
                />
                <label htmlFor="batch-file-input" className="cursor-pointer">
                  <FileText className="w-12 h-12 mx-auto mb-3 text-gray-600" />
                  {batchFile ? (
                    <p className="text-white font-medium">{batchFile.name}</p>
                  ) : (
                    <>
                      <p className="text-(--ink-soft)">Click to select CSV file</p>
                      <p className="text-(--ink-mute) text-sm mt-1">or drag and drop</p>
                    </>
                  )}
                </label>
              </div>
            </>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center gap-3 p-4 bg-(--surface) rounded-lg">
                {batchResults.status === 'completed' ? (
                  <CheckCircle className="w-8 h-8 text-green-400" />
                ) : batchResults.status === 'processing' ? (
                  <RefreshCw className="w-8 h-8 text-yellow-400 animate-spin" />
                ) : (
                  <AlertCircle className="w-8 h-8 text-red-400" />
                )}
                <div>
                  <p className="text-white font-medium capitalize">{batchResults.status}</p>
                  <p className="text-sm text-(--ink-soft)">
                    {batchResults.completed_checks} of {batchResults.total_checks} completed
                    {batchResults.failed_checks > 0 && ` (${batchResults.failed_checks} failed)`}
                  </p>
                </div>
              </div>

              {batchResults.status === 'completed' && batchResults.results && (
                <div className="max-h-60 overflow-y-auto space-y-2">
                  {batchResults.results.map((result, idx) => (
                    <div
                      key={idx}
                      className={`p-3 rounded-lg border ${
                        result.is_active
                          ? 'bg-green-500/10 border-green-500/30'
                          : result.status === 'error'
                          ? 'bg-red-500/10 border-red-500/30'
                          : 'bg-(--surface) border-(--hairline)'
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-white text-sm">
                          {result.patient_first_name} {result.patient_last_name}
                        </span>
                        {result.is_active ? (
                          <CheckCircle className="w-4 h-4 text-green-400" />
                        ) : result.status === 'error' ? (
                          <XCircle className="w-4 h-4 text-red-400" />
                        ) : (
                          <Clock className="w-4 h-4 text-(--ink-soft)" />
                        )}
                      </div>
                      {result.error_message && (
                        <p className="text-xs text-red-400 mt-1">{result.error_message}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}

              <button
                onClick={() => { setBatchFile(null); setBatchResults(null); }}
                className="w-full py-2 text-(--ink-soft) hover:text-white text-sm transition-colors"
              >
                Upload Another File
              </button>
            </div>
          )}
        </div>

        {!batchResults && (
          <div className="p-6 border-t border-(--hairline)">
            <button
              onClick={handleBatchUpload}
              disabled={batchLoading || !batchFile}
              className="w-full py-4 bg-gradient-to-r from-purple-500 to-pink-600 hover:from-purple-400 hover:to-pink-500 text-white font-semibold rounded-lg transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 shadow-lg shadow-purple-500/20"
            >
              {batchLoading ? (
                <>
                  <RefreshCw className="w-5 h-5 animate-spin" />
                  Processing...
                </>
              ) : (
                <>
                  <Layers className="w-5 h-5" />
                  Process Batch
                </>
              )}
            </button>
          </div>
        )}
      </div>
    </div>
  )

  // Edit check modal (workflow, patient demographics, policy info)
  const renderEditModal = () => {
    if (!currentCheck) return null
    const saveHandler = editTab === 'workflow' ? handleSaveWorkflow : editTab === 'patient' ? handleSavePatient : handleSavePolicy
    return (
      <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4 backdrop-blur-sm">
        <div className="bg-(--canvas) border border-(--hairline) rounded-2xl w-full max-w-lg shadow-2xl">
          <div className="flex items-center justify-between p-6 border-b border-(--hairline)">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-emerald-500/20 rounded-lg"><Edit3 className="w-5 h-5 text-emerald-400" /></div>
              <div>
                <h2 className="text-lg font-semibold text-white">Edit Check</h2>
                {(() => {
                  const patientName = `${currentCheck.patient_first_name || ''} ${currentCheck.patient_last_name || ''}`.trim()
                  const subscriberName = (currentCheck.subscriber_name || '').trim()
                  const showSubscriber = subscriberName && subscriberName.toLowerCase() !== patientName.toLowerCase()
                  return (
                    <p className="text-xs text-(--ink-soft)">
                      {patientName || subscriberName || '—'}
                      {showSubscriber && (
                        <span className="ml-2 text-(--ink-mute)">· subscriber: {subscriberName}</span>
                      )}
                    </p>
                  )
                })()}
              </div>
            </div>
            <button onClick={() => setShowEditModal(false)} className="text-(--ink-soft) hover:text-white p-1 rounded">✕</button>
          </div>

          {/* Tabs */}
          <div className="flex border-b border-(--hairline)">
            {(['workflow', 'patient', 'policy'] as const).map(tab => (
              <button
                key={tab}
                onClick={() => { setEditTab(tab); setEditError(null) }}
                className={`flex-1 py-3 text-sm font-medium transition-colors ${editTab === tab ? 'text-emerald-400 border-b-2 border-emerald-500' : 'text-(--ink-soft) hover:text-white'}`}
              >
                {tab === 'workflow' ? 'Workflow' : tab === 'patient' ? 'Patient' : 'Policy'}
              </button>
            ))}
          </div>

          <div className="p-6 space-y-4">
            {editFetching && (
              <div className="flex items-center justify-center py-8 gap-3">
                <div className="w-5 h-5 border-2 border-emerald-500/30 border-t-emerald-500 rounded-full animate-spin" />
                <span className="text-sm text-(--ink-soft)">Loading current values...</span>
              </div>
            )}
            {!editFetching && editTab === 'workflow' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Workflow Status</label>
                    <select value={editWorkflowForm.workflow_status} onChange={e => setEditWorkflowForm(p => ({ ...p, workflow_status: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500">
                      <option value="new">New</option>
                      <option value="in_review">In Review</option>
                      <option value="pending_auth">Pending Auth</option>
                      <option value="approved">Approved</option>
                      <option value="denied">Denied</option>
                      <option value="completed">Completed</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Priority</label>
                    <select value={editWorkflowForm.priority} onChange={e => setEditWorkflowForm(p => ({ ...p, priority: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500">
                      <option value="urgent">Urgent</option>
                      <option value="high">High</option>
                      <option value="normal">Normal</option>
                      <option value="low">Low</option>
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block text-xs text-(--ink-soft) mb-1">Due Date <span className="text-gray-600">(optional)</span></label>
                  <input type="date" value={editWorkflowForm.due_date} onChange={e => setEditWorkflowForm(p => ({ ...p, due_date: e.target.value }))}
                    className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500" />
                </div>
                <div>
                  <label className="block text-xs text-(--ink-soft) mb-1">Internal Notes <span className="text-gray-600">(not shared with payer)</span></label>
                  <textarea value={editWorkflowForm.internal_notes} onChange={e => setEditWorkflowForm(p => ({ ...p, internal_notes: e.target.value }))} rows={3}
                    className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500 resize-none"
                    placeholder="Add internal notes..." />
                </div>
                <div>
                  <label className="block text-xs text-(--ink-soft) mb-1">Tags <span className="text-gray-600">(comma-separated)</span></label>
                  <input
                    value={editWorkflowForm.tags.join(', ')}
                    onChange={e => setEditWorkflowForm(p => ({ ...p, tags: e.target.value.split(',').map(t => t.trim()).filter(Boolean) }))}
                    className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500"
                    placeholder="e.g. rush, medicaid, prior-auth" />
                </div>
              </>
            )}

            {!editFetching && editTab === 'patient' && (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">First Name</label>
                    <input value={editPatientForm.first_name} onChange={e => setEditPatientForm(p => ({ ...p, first_name: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500" />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Last Name</label>
                    <input value={editPatientForm.last_name} onChange={e => setEditPatientForm(p => ({ ...p, last_name: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500" />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Date of Birth</label>
                    <DobInput
                      value={editPatientForm.date_of_birth}
                      onChange={(iso) => setEditPatientForm(p => ({ ...p, date_of_birth: iso }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 pr-9 text-white text-sm focus:outline-none focus:border-emerald-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Gender</label>
                    <select value={editPatientForm.gender} onChange={e => setEditPatientForm(p => ({ ...p, gender: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500">
                      <option value="">Unknown</option>
                      <option value="M">Male</option>
                      <option value="F">Female</option>
                    </select>
                  </div>
                </div>
                <div>
                  <label className="block text-xs text-(--ink-soft) mb-1">Phone</label>
                  <input value={editPatientForm.phone} onChange={e => setEditPatientForm(p => ({ ...p, phone: e.target.value }))}
                    className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500"
                    placeholder="555-555-5555" />
                </div>
              </>
            )}

            {!editFetching && editTab === 'policy' && (
              <>
                <div>
                  <label className="block text-xs text-(--ink-soft) mb-1">Insurance Company</label>
                  <input value={editPolicyForm.payer_name} onChange={e => setEditPolicyForm(p => ({ ...p, payer_name: e.target.value }))}
                    className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500" />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Member ID</label>
                    <input value={editPolicyForm.member_id} onChange={e => setEditPolicyForm(p => ({ ...p, member_id: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500 font-mono" />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Group Number</label>
                    <input value={editPolicyForm.group_number} onChange={e => setEditPolicyForm(p => ({ ...p, group_number: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500 font-mono" />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Plan Type</label>
                    <select value={editPolicyForm.plan_type} onChange={e => setEditPolicyForm(p => ({ ...p, plan_type: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500">
                      <option value="">Unknown</option>
                      <option value="PPO">PPO</option>
                      <option value="HMO">HMO</option>
                      <option value="EPO">EPO</option>
                      <option value="POS">POS</option>
                      <option value="HDHP">HDHP</option>
                      <option value="Medicare">Medicare</option>
                      <option value="Medicaid">Medicaid</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Relationship</label>
                    <select value={editPolicyForm.subscriber_relationship} onChange={e => setEditPolicyForm(p => ({ ...p, subscriber_relationship: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-emerald-500">
                      <option value="self">Self</option>
                      <option value="spouse">Spouse</option>
                      <option value="child">Child</option>
                      <option value="other">Other</option>
                    </select>
                  </div>
                </div>
              </>
            )}

            {editError && (
              <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3 text-sm text-red-400">{editError}</div>
            )}
            {!editFetching && (
              <div className="flex gap-2 pt-2">
                <button onClick={() => setShowEditModal(false)}
                  className="flex-1 py-2.5 bg-(--surface) border border-(--hairline) hover:border-gray-500 text-(--ink-soft) text-sm rounded-lg transition-all">
                  Cancel
                </button>
                <button onClick={saveHandler} disabled={editLoading}
                  className="flex-1 py-2.5 bg-gradient-to-r from-emerald-600 to-green-700 hover:from-emerald-500 hover:to-green-600 disabled:opacity-50 text-white text-sm font-medium rounded-lg flex items-center justify-center gap-2 transition-all">
                  {editLoading ? <><div className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />Saving...</> : 'Save Changes'}
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    )
  }

  // Dashboard analytics view
  const renderDashboard = () => {
    // Convert VOBs by state data to StatePerformance format for USMapChart
    const mapData: StatePerformance[] = dashboardData?.vobs_by_state.map(s => ({
      state_code: s.state,
      state_name: s.state_name,
      leads: s.count,
      spend: 0,
      cpl: 0,
      impressions: 0,
      percentage: dashboardData.summary.total_vobs_period > 0
        ? (s.count / dashboardData.summary.total_vobs_period) * 100
        : 0
    })) || []

    return (
      <div className="min-h-screen bg-(--canvas)">
        {/* Header */}
        <div className="bg-(--surface)/80 border-b border-(--hairline) backdrop-blur-sm">
          <div className="max-w-7xl mx-auto px-6 py-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-4">
                <button onClick={() => navigate('/home')} className="relative group">
                  <div className="absolute -inset-1 bg-clarion-rose-soft rounded-xl opacity-40 group-hover:opacity-70 blur transition duration-300" />
                  <span className="relative inline-flex"><ClarionMark size={44} /></span>
                </button>
                <div className="flex items-center gap-3">
                  <div className="w-10 h-10 bg-gradient-to-br from-green-500 to-emerald-600 rounded-lg flex items-center justify-center shadow-lg shadow-emerald-500/20">
                    <Shield className="w-6 h-6 text-white" />
                  </div>
                  <div>
                    <h1 className="text-xl font-bold text-white">B.E.N.</h1>
                    <p className="text-sm text-(--ink-soft)">Benefits Eligibility Navigator</p>
                  </div>
                </div>
              </div>

              {/* Tab Navigation */}
              <div className="flex items-center gap-2">
                <div className="flex bg-(--surface) rounded-lg p-1 border border-(--hairline)">
                  <button
                    onClick={() => setView('list')}
                    className={`px-4 py-2 rounded-md text-sm font-medium transition-all ${
                      view === 'list'
                        ? 'bg-emerald-500 text-white'
                        : 'text-(--ink-soft) hover:text-white'
                    }`}
                  >
                    Verifications
                  </button>
                  <button
                    onClick={() => setView('dashboard')}
                    className={`px-4 py-2 rounded-md text-sm font-medium transition-all flex items-center gap-2 ${
                      view === 'dashboard'
                        ? 'bg-emerald-500 text-white'
                        : 'text-(--ink-soft) hover:text-white'
                    }`}
                  >
                    <BarChart3 className="w-4 h-4" />
                    Dashboard
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Dashboard Content */}
        <div className="max-w-7xl mx-auto px-6 py-8">
          {/* Date Range Filter */}
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-2xl font-bold text-white">VOB Analytics</h2>
            <div className="flex items-center gap-3">
              <div className="flex bg-(--surface) rounded-lg p-1 border border-(--hairline)">
                <button
                  onClick={() => setDashboardDateRange('7d')}
                  className={`px-3 py-1.5 rounded-md text-sm font-medium transition-all ${
                    dashboardDateRange === '7d'
                      ? 'bg-cyan-500 text-white'
                      : 'text-(--ink-soft) hover:text-white'
                  }`}
                >
                  7 Days
                </button>
                <button
                  onClick={() => setDashboardDateRange('30d')}
                  className={`px-3 py-1.5 rounded-md text-sm font-medium transition-all ${
                    dashboardDateRange === '30d'
                      ? 'bg-cyan-500 text-white'
                      : 'text-(--ink-soft) hover:text-white'
                  }`}
                >
                  30 Days
                </button>
                <button
                  onClick={() => setDashboardDateRange('custom')}
                  className={`px-3 py-1.5 rounded-md text-sm font-medium transition-all ${
                    dashboardDateRange === 'custom'
                      ? 'bg-cyan-500 text-white'
                      : 'text-(--ink-soft) hover:text-white'
                  }`}
                >
                  Custom
                </button>
              </div>
              {dashboardDateRange === 'custom' && (
                <div className="flex items-center gap-2">
                  <input
                    type="date"
                    value={dashboardStartDate}
                    onChange={(e) => setDashboardStartDate(e.target.value)}
                    className="px-3 py-1.5 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm"
                  />
                  <span className="text-(--ink-mute)">to</span>
                  <input
                    type="date"
                    value={dashboardEndDate}
                    onChange={(e) => setDashboardEndDate(e.target.value)}
                    className="px-3 py-1.5 bg-(--surface) border border-(--hairline) rounded-lg text-white text-sm"
                  />
                </div>
              )}
              {/* Auto-refresh toggle */}
              <button
                onClick={() => setAutoRefresh(!autoRefresh)}
                className={`p-2 border rounded-lg transition-colors ${
                  autoRefresh
                    ? 'bg-cyan-500/20 border-cyan-500/50 text-cyan-400'
                    : 'bg-(--surface) border-(--hairline) text-(--ink-soft) hover:text-cyan-400'
                }`}
                title={autoRefresh ? 'Auto-refresh ON (5 min)' : 'Auto-refresh OFF'}
              >
                {autoRefresh ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
              </button>
              <button
                onClick={loadDashboardData}
                className="p-2 bg-(--surface) border border-(--hairline) rounded-lg text-(--ink-soft) hover:text-cyan-400 transition-colors"
                title="Refresh"
              >
                <RefreshCw className={`w-4 h-4 ${dashboardLoading ? 'animate-spin' : ''}`} />
              </button>
              {/* Export to CSV */}
              <button
                onClick={() => exportDashboardToCSV()}
                className="p-2 bg-(--surface) border border-(--hairline) rounded-lg text-(--ink-soft) hover:text-emerald-400 transition-colors"
                title="Export to CSV"
              >
                <Download className="w-4 h-4" />
              </button>
            </div>
          </div>

          {dashboardLoading ? (
            <div className="flex items-center justify-center py-20">
              <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-cyan-500" />
            </div>
          ) : dashboardError ? (
            <div className="bg-red-500/10 border border-red-500/30 rounded-xl p-6 text-center">
              <AlertCircle className="w-8 h-8 text-red-400 mx-auto mb-2" />
              <p className="text-red-400">{dashboardError}</p>
              <button
                onClick={loadDashboardData}
                className="mt-4 px-4 py-2 bg-red-500/20 text-red-400 rounded-lg hover:bg-red-500/30 transition-colors"
              >
                Retry
              </button>
            </div>
          ) : dashboardData ? (
            <div className="space-y-6">
              {/* KPI Cards Row 1 - Core Metrics with Trend Indicators */}
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                {/* Total Patients */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-5 hover:border-cyan-500/30 transition-colors">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-cyan-500/20 rounded-lg flex items-center justify-center">
                        <Users className="w-5 h-5 text-cyan-400" />
                      </div>
                      <span className="text-(--ink-soft) text-sm">Total Patients</span>
                    </div>
                    {dashboardData.summary.patients_change_percent !== null && (
                      <div className={`flex items-center gap-1 text-xs font-medium px-2 py-1 rounded ${
                        dashboardData.summary.patients_change_percent >= 0
                          ? 'bg-emerald-500/20 text-emerald-400'
                          : 'bg-red-500/20 text-red-400'
                      }`}>
                        {dashboardData.summary.patients_change_percent >= 0 ? (
                          <TrendingUp className="w-3 h-3" />
                        ) : (
                          <TrendingDown className="w-3 h-3" />
                        )}
                        {Math.abs(dashboardData.summary.patients_change_percent)}%
                      </div>
                    )}
                  </div>
                  <p className="text-3xl font-bold text-white">{dashboardData.summary.total_patients.toLocaleString()}</p>
                  <p className="text-xs text-(--ink-mute) mt-2 flex items-center gap-1">
                    <span className="text-cyan-400">→</span>
                    {dashboardData.summary.patients_previous_period > 0
                      ? `${dashboardData.summary.patients_previous_period} new last period`
                      : `${dashboardData.summary.total_vobs_period > 0 ? Math.round(dashboardData.summary.total_vobs_period / Math.max(dashboardData.summary.total_patients, 1) * 10) / 10 : 0} VOBs/patient avg`}
                  </p>
                </div>

                {/* Total VOBs with Trend */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-5 hover:border-emerald-500/30 transition-colors">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 bg-emerald-500/20 rounded-lg flex items-center justify-center">
                        <FileText className="w-5 h-5 text-emerald-400" />
                      </div>
                      <span className="text-(--ink-soft) text-sm">VOBs This Period</span>
                    </div>
                    {dashboardData.summary.vobs_change_percent !== null && (
                      <div className={`flex items-center gap-1 text-xs font-medium px-2 py-1 rounded ${
                        dashboardData.summary.vobs_change_percent >= 0
                          ? 'bg-emerald-500/20 text-emerald-400'
                          : 'bg-red-500/20 text-red-400'
                      }`}>
                        {dashboardData.summary.vobs_change_percent >= 0 ? (
                          <TrendingUp className="w-3 h-3" />
                        ) : (
                          <TrendingDown className="w-3 h-3" />
                        )}
                        {Math.abs(dashboardData.summary.vobs_change_percent)}%
                      </div>
                    )}
                  </div>
                  <p className="text-3xl font-bold text-white">{dashboardData.summary.total_vobs_period.toLocaleString()}</p>
                  <p className="text-xs text-(--ink-mute) mt-2 flex items-center gap-1">
                    <span className="text-emerald-400">→</span>
                    vs {dashboardData.summary.vobs_previous_period} last period • {dashboardData.summary.total_vobs} all time
                  </p>
                </div>

                {/* Success Rate */}
                <div className={`bg-(--surface-2) rounded-xl border p-5 transition-colors ${
                  dashboardData.summary.success_rate >= 95
                    ? 'border-emerald-500/30 hover:border-emerald-500/50'
                    : dashboardData.summary.success_rate >= 80
                      ? 'border-(--hairline) hover:border-yellow-500/30'
                      : 'border-red-500/30 hover:border-red-500/50'
                }`}>
                  <div className="flex items-center gap-3 mb-3">
                    <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
                      dashboardData.summary.success_rate >= 95
                        ? 'bg-emerald-500/20'
                        : dashboardData.summary.success_rate >= 80
                          ? 'bg-yellow-500/20'
                          : 'bg-red-500/20'
                    }`}>
                      <Zap className={`w-5 h-5 ${
                        dashboardData.summary.success_rate >= 95
                          ? 'text-emerald-400'
                          : dashboardData.summary.success_rate >= 80
                            ? 'text-yellow-400'
                            : 'text-red-400'
                      }`} />
                    </div>
                    <span className="text-(--ink-soft) text-sm">Success Rate</span>
                  </div>
                  <p className={`text-3xl font-bold ${
                    dashboardData.summary.success_rate >= 95
                      ? 'text-emerald-400'
                      : dashboardData.summary.success_rate >= 80
                        ? 'text-yellow-400'
                        : 'text-red-400'
                  }`}>{dashboardData.summary.success_rate}%</p>
                  <p className="text-xs text-(--ink-mute) mt-2 flex items-center gap-1">
                    <span className={dashboardData.summary.error_count > 0 ? 'text-red-400' : 'text-emerald-400'}>
                      {dashboardData.summary.error_count > 0 ? '⚠' : '✓'}
                    </span>
                    {dashboardData.summary.success_count} success, {dashboardData.summary.error_count} errors
                  </p>
                </div>

                {/* Active Coverage Rate */}
                <div className={`bg-(--surface-2) rounded-xl border p-5 transition-colors ${
                  dashboardData.summary.active_coverage_rate >= 90
                    ? 'border-emerald-500/30 hover:border-emerald-500/50'
                    : dashboardData.summary.active_coverage_rate >= 70
                      ? 'border-(--hairline) hover:border-yellow-500/30'
                      : 'border-red-500/30 hover:border-red-500/50'
                }`}>
                  <div className="flex items-center gap-3 mb-3">
                    <div className={`w-10 h-10 rounded-lg flex items-center justify-center ${
                      dashboardData.summary.active_coverage_rate >= 90
                        ? 'bg-emerald-500/20'
                        : dashboardData.summary.active_coverage_rate >= 70
                          ? 'bg-yellow-500/20'
                          : 'bg-red-500/20'
                    }`}>
                      <Shield className={`w-5 h-5 ${
                        dashboardData.summary.active_coverage_rate >= 90
                          ? 'text-emerald-400'
                          : dashboardData.summary.active_coverage_rate >= 70
                            ? 'text-yellow-400'
                            : 'text-red-400'
                      }`} />
                    </div>
                    <span className="text-(--ink-soft) text-sm">Active Coverage</span>
                  </div>
                  <p className={`text-3xl font-bold ${
                    dashboardData.summary.active_coverage_rate >= 90
                      ? 'text-emerald-400'
                      : dashboardData.summary.active_coverage_rate >= 70
                        ? 'text-yellow-400'
                        : 'text-red-400'
                  }`}>{dashboardData.summary.active_coverage_rate}%</p>
                  <p className="text-xs text-(--ink-mute) mt-2 flex items-center gap-1">
                    {dashboardData.summary.active_coverage_rate < 100 ? (
                      <>
                        <span className="text-amber-400">⚠</span>
                        {Math.round((100 - dashboardData.summary.active_coverage_rate) / 100 * dashboardData.summary.total_vobs)} inactive
                      </>
                    ) : (
                      <>
                        <span className="text-emerald-400">✓</span>
                        All coverages active
                      </>
                    )}
                  </p>
                </div>
              </div>

              {/* KPI Cards Row 2 - Secondary Metrics */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {/* Facilities */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-5 hover:border-purple-500/30 transition-colors">
                  <div className="flex items-center gap-3 mb-3">
                    <div className="w-10 h-10 bg-purple-500/20 rounded-lg flex items-center justify-center">
                      <Building2 className="w-5 h-5 text-purple-400" />
                    </div>
                    <span className="text-(--ink-soft) text-sm">Facilities</span>
                  </div>
                  <p className="text-3xl font-bold text-white">{dashboardData.summary.total_facilities}</p>
                  <p className="text-xs text-(--ink-mute) mt-2 flex items-center gap-1">
                    <span className="text-purple-400">→</span>
                    {dashboardData.summary.total_facilities === 1 ? 'Single-site volume' : 'Multi-site operations'}
                  </p>
                </div>

                {/* Avg Processing Time */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-5 hover:border-blue-500/30 transition-colors">
                  <div className="flex items-center gap-3 mb-3">
                    <div className="w-10 h-10 bg-blue-500/20 rounded-lg flex items-center justify-center">
                      <Timer className="w-5 h-5 text-blue-400" />
                    </div>
                    <span className="text-(--ink-soft) text-sm">Avg Processing Time</span>
                  </div>
                  <p className="text-3xl font-bold text-white">
                    {dashboardData.summary.avg_processing_time_seconds !== null
                      ? dashboardData.summary.avg_processing_time_seconds < 60
                        ? `${dashboardData.summary.avg_processing_time_seconds.toFixed(1)}s`
                        : `${Math.round(dashboardData.summary.avg_processing_time_seconds / 60)}m`
                      : 'N/A'}
                  </p>
                  <p className="text-xs text-(--ink-mute) mt-2 flex items-center gap-1">
                    <span className="text-blue-400">→</span>
                    {dashboardData.summary.avg_processing_time_seconds !== null
                      ? dashboardData.summary.avg_processing_time_seconds < 10
                        ? 'Excellent response time'
                        : dashboardData.summary.avg_processing_time_seconds < 30
                          ? 'Good response time'
                          : 'Consider payer connectivity'
                      : 'No data yet'}
                  </p>
                </div>

                {/* Daily Average */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-5 hover:border-amber-500/30 transition-colors">
                  <div className="flex items-center gap-3 mb-3">
                    <div className="w-10 h-10 bg-amber-500/20 rounded-lg flex items-center justify-center">
                      <Activity className="w-5 h-5 text-amber-400" />
                    </div>
                    <span className="text-(--ink-soft) text-sm">Daily Average</span>
                  </div>
                  <p className="text-3xl font-bold text-white">
                    {dashboardData.vobs_by_day.length > 0
                      ? (dashboardData.summary.total_vobs_period / dashboardData.vobs_by_day.length).toFixed(1)
                      : '0'}
                  </p>
                  <p className="text-xs text-(--ink-mute) mt-2 flex items-center gap-1">
                    <span className="text-amber-400">→</span>
                    VOBs per day this period
                  </p>
                </div>
              </div>

              {/* VOBs Over Time Chart - Improved contrast */}
              <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-6">
                <h3 className="text-lg font-semibold text-white mb-4">VOBs Over Time</h3>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={dashboardData.vobs_by_day}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#475569" />
                      <XAxis
                        dataKey="date"
                        stroke="#cbd5e1"
                        tick={{ fill: '#cbd5e1', fontSize: 12, fontWeight: 500 }}
                        tickFormatter={(value) => new Date(value).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })}
                      />
                      <YAxis stroke="#cbd5e1" tick={{ fill: '#cbd5e1', fontSize: 12 }} />
                      <Tooltip
                        contentStyle={{ backgroundColor: '#1e3a5f', border: '1px solid #475569', borderRadius: '8px' }}
                        labelStyle={{ color: '#e2e8f0' }}
                        labelFormatter={(value) => new Date(value).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })}
                      />
                      <Bar dataKey="count" fill="#06b6d4" radius={[4, 4, 0, 0]} name="VOBs" />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* US Map */}
              <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-6 overflow-hidden">
                <h3 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
                  <MapPin className="w-5 h-5 text-cyan-400" />
                  VOBs by State
                  {mapData.length === 0 && (
                    <span className="text-xs text-(--ink-mute) font-normal ml-2">(No state data yet - add patient addresses)</span>
                  )}
                </h3>
                <div className="overflow-hidden" style={{ height: '350px' }}>
                  <USMapChart data={mapData} metric="leads" />
                </div>
              </div>

              {/* Charts Grid */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Top Payers - with percentages */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-6">
                  <h3 className="text-lg font-semibold text-white mb-4">Top Payers</h3>
                  {dashboardData.top_payers.length > 0 ? (
                    <div className="space-y-3">
                      {(() => {
                        const totalVOBs = dashboardData.top_payers.reduce((sum, p) => sum + p.count, 0)
                        return dashboardData.top_payers.slice(0, 6).map((payer, index) => {
                          const percentage = Math.round((payer.count / totalVOBs) * 100)
                          const isTopPayer = index === 0
                          return (
                            <div key={payer.payer_name} className="relative">
                              <div className="flex items-center justify-between mb-1">
                                <span className="text-sm text-(--ink-soft) truncate max-w-[180px]" title={payer.payer_name}>
                                  {payer.payer_name}
                                  {isTopPayer && <span className="ml-2 text-xs text-cyan-400 font-medium">Primary</span>}
                                </span>
                                <span className="text-sm font-medium text-white">
                                  {payer.count} <span className="text-(--ink-mute)">({percentage}%)</span>
                                </span>
                              </div>
                              <div className="h-2 bg-(--canvas) rounded-full overflow-hidden">
                                <div
                                  className="h-full rounded-full transition-all duration-500"
                                  style={{
                                    width: `${percentage}%`,
                                    backgroundColor: CHART_COLORS[index % CHART_COLORS.length]
                                  }}
                                />
                              </div>
                            </div>
                          )
                        })
                      })()}
                    </div>
                  ) : (
                    <div className="h-64 flex items-center justify-center text-(--ink-mute)">
                      <div className="text-center">
                        <Building2 className="w-12 h-12 mx-auto mb-2 opacity-30" />
                        <p>No payer data</p>
                        <p className="text-sm">VOBs not linked to insurance policies</p>
                      </div>
                    </div>
                  )}
                </div>

                {/* Plan Types */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-6">
                  <h3 className="text-lg font-semibold text-white mb-4">Plan Types</h3>
                  {dashboardData.plan_types.length > 0 ? (
                    <div className="h-64">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={dashboardData.plan_types}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
                          <XAxis dataKey="plan_type" stroke="#9ca3af" tick={{ fill: '#9ca3af', fontSize: 12 }} />
                          <YAxis stroke="#9ca3af" tick={{ fill: '#9ca3af', fontSize: 12 }} />
                          <Tooltip
                            contentStyle={{ backgroundColor: '#1e3a5f', border: '1px solid #374151', borderRadius: '8px' }}
                            labelStyle={{ color: '#9ca3af' }}
                          />
                          <Bar dataKey="count" fill="#8b5cf6" radius={[4, 4, 0, 0]} name="VOBs">
                            {dashboardData.plan_types.map((_, index) => (
                              <Cell key={`cell-${index}`} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                            ))}
                          </Bar>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <div className="h-64 flex items-center justify-center">
                      <div className="text-center max-w-xs">
                        <div className="w-16 h-16 bg-purple-500/10 rounded-full flex items-center justify-center mx-auto mb-4">
                          <Layers className="w-8 h-8 text-purple-400/50" />
                        </div>
                        <p className="text-(--ink-soft) font-medium mb-1">Plan Types Not Captured</p>
                        <p className="text-sm text-(--ink-mute) mb-4">
                          Plan type data (PPO, HMO, EPO, etc.) is returned by some payers in the eligibility response.
                        </p>
                        <div className="bg-(--canvas)/50 rounded-lg p-3 border border-(--hairline)">
                          <p className="text-xs text-(--ink-soft)">
                            <span className="text-purple-400 font-medium">Tip:</span> Plan types are automatically extracted when available in the 271 response from the payer.
                          </p>
                        </div>
                      </div>
                    </div>
                  )}
                </div>

                {/* Insurance Types - Summary card when single type, chart when multiple */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-6">
                  <h3 className="text-lg font-semibold text-white mb-4">Insurance Types</h3>
                  {dashboardData.insurance_types.length > 1 ? (
                    // Multiple types - show chart
                    <div className="space-y-3">
                      {(() => {
                        const total = dashboardData.insurance_types.reduce((sum, t) => sum + t.count, 0)
                        const typeColors: Record<string, string> = {
                          'commercial': '#06b6d4', 'medicare': '#3b82f6', 'medicaid': '#8b5cf6',
                          'tricare': '#10b981', 'workers comp': '#f59e0b', 'self-pay': '#6b7280',
                        }
                        return dashboardData.insurance_types.map((type, index) => {
                          const percentage = Math.round((type.count / total) * 100)
                          return (
                            <div key={type.insurance_type}>
                              <div className="flex items-center justify-between mb-1">
                                <span className="text-sm text-(--ink-soft)">{type.insurance_type}</span>
                                <span className="text-sm font-medium text-white">{type.count} ({percentage}%)</span>
                              </div>
                              <div className="h-2 bg-(--canvas) rounded-full overflow-hidden">
                                <div
                                  className="h-full rounded-full"
                                  style={{
                                    width: `${percentage}%`,
                                    backgroundColor: typeColors[type.insurance_type.toLowerCase()] || CHART_COLORS[index]
                                  }}
                                />
                              </div>
                            </div>
                          )
                        })
                      })()}
                    </div>
                  ) : dashboardData.insurance_types.length === 1 ? (
                    // Single type - show summary card
                    <div className="flex flex-col items-center justify-center h-48">
                      <div className="w-20 h-20 bg-cyan-500/20 rounded-full flex items-center justify-center mb-4">
                        <Shield className="w-10 h-10 text-cyan-400" />
                      </div>
                      <p className="text-3xl font-bold text-white mb-1">100%</p>
                      <p className="text-lg text-cyan-400 font-medium">{dashboardData.insurance_types[0].insurance_type}</p>
                      <p className="text-sm text-(--ink-mute) mt-2">
                        All {dashboardData.insurance_types[0].count} VOBs are {dashboardData.insurance_types[0].insurance_type.toLowerCase()}
                      </p>
                    </div>
                  ) : (
                    <div className="h-48 flex items-center justify-center text-(--ink-mute)">
                      <div className="text-center">
                        <Shield className="w-12 h-12 mx-auto mb-2 opacity-30" />
                        <p>No insurance type data</p>
                      </div>
                    </div>
                  )}
                </div>

                {/* Workflow Status - Summary card when single status, breakdown when multiple */}
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-6">
                  <h3 className="text-lg font-semibold text-white mb-4">Workflow Status</h3>
                  {dashboardData.workflow_status.length > 1 ? (
                    // Multiple statuses - show breakdown
                    <div className="space-y-3">
                      {(() => {
                        const total = dashboardData.workflow_status.reduce((sum, s) => sum + s.count, 0)
                        const statusColors: Record<string, string> = {
                          'new': '#3b82f6', 'in_progress': '#f59e0b', 'in_review': '#8b5cf6',
                          'pending': '#f59e0b', 'approved': '#10b981', 'completed': '#10b981',
                          'denied': '#ef4444', 'cancelled': '#6b7280',
                        }
                        const statusLabels: Record<string, string> = {
                          'new': 'New', 'in_progress': 'In Progress', 'in_review': 'In Review',
                          'pending': 'Pending', 'approved': 'Approved', 'completed': 'Completed',
                          'denied': 'Denied', 'cancelled': 'Cancelled',
                        }
                        return dashboardData.workflow_status.map((status, index) => {
                          const percentage = Math.round((status.count / total) * 100)
                          const color = statusColors[status.status.toLowerCase()] || CHART_COLORS[index]
                          return (
                            <div key={status.status}>
                              <div className="flex items-center justify-between mb-1">
                                <div className="flex items-center gap-2">
                                  <div className="w-2 h-2 rounded-full" style={{ backgroundColor: color }} />
                                  <span className="text-sm text-(--ink-soft)">
                                    {statusLabels[status.status.toLowerCase()] || status.status}
                                  </span>
                                </div>
                                <span className="text-sm font-medium text-white">{status.count}</span>
                              </div>
                              <div className="h-2 bg-(--canvas) rounded-full overflow-hidden">
                                <div
                                  className="h-full rounded-full"
                                  style={{ width: `${percentage}%`, backgroundColor: color }}
                                />
                              </div>
                            </div>
                          )
                        })
                      })()}
                    </div>
                  ) : dashboardData.workflow_status.length === 1 ? (
                    // Single status - show actionable summary
                    <div className="flex flex-col items-center justify-center h-48">
                      {(() => {
                        const status = dashboardData.workflow_status[0]
                        const isNew = status.status.toLowerCase() === 'new'
                        const isCompleted = ['completed', 'approved'].includes(status.status.toLowerCase())
                        const color = isNew ? '#3b82f6' : isCompleted ? '#10b981' : '#f59e0b'
                        const icon = isNew ? (
                          <AlertCircle className="w-10 h-10" style={{ color }} />
                        ) : isCompleted ? (
                          <CheckCircle className="w-10 h-10" style={{ color }} />
                        ) : (
                          <Clock className="w-10 h-10" style={{ color }} />
                        )
                        return (
                          <>
                            <div className="w-20 h-20 rounded-full flex items-center justify-center mb-4"
                              style={{ backgroundColor: `${color}20` }}>
                              {icon}
                            </div>
                            <p className="text-3xl font-bold text-white mb-1">{status.count}</p>
                            <p className="text-lg font-medium" style={{ color }}>
                              {status.status.replace('_', ' ').replace(/\b\w/g, (l: string) => l.toUpperCase())}
                            </p>
                            {isNew && (
                              <p className="text-sm text-(--ink-soft) mt-2 text-center">
                                {status.count === 1 ? 'VOB needs' : 'VOBs need'} processing
                              </p>
                            )}
                            {isCompleted && (
                              <p className="text-sm text-(--ink-soft) mt-2 text-center">
                                All VOBs processed
                              </p>
                            )}
                          </>
                        )
                      })()}
                    </div>
                  ) : (
                    <div className="h-48 flex items-center justify-center text-(--ink-mute)">
                      <div className="text-center">
                        <Activity className="w-12 h-12 mx-auto mb-2 opacity-30" />
                        <p>No workflow data</p>
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* Payer Denial Rates - Full Width */}
              {dashboardData.payer_denial_rates && dashboardData.payer_denial_rates.length > 0 && (
                <div className="bg-(--surface-2) rounded-xl border border-(--hairline) p-6">
                  <h3 className="text-lg font-semibold text-white mb-4 flex items-center gap-2">
                    <AlertCircle className="w-5 h-5 text-red-400" />
                    Payer Denial Rates
                    <span className="text-xs text-(--ink-mute) font-normal ml-2">(Inactive coverage by payer)</span>
                  </h3>
                  <div className="space-y-3">
                    {dashboardData.payer_denial_rates.map((payer) => (
                      <div key={payer.payer_name} className="relative">
                        <div className="flex items-center justify-between mb-1">
                          <span className="text-sm text-(--ink-soft) truncate max-w-[200px]" title={payer.payer_name}>
                            {payer.payer_name}
                          </span>
                          <div className="flex items-center gap-4 text-sm">
                            <span className="text-(--ink-mute)">
                              {payer.active_count} active / {payer.inactive_count} inactive
                            </span>
                            <span className={`font-medium ${
                              payer.denial_rate >= 20
                                ? 'text-red-400'
                                : payer.denial_rate >= 10
                                  ? 'text-amber-400'
                                  : 'text-emerald-400'
                            }`}>
                              {payer.denial_rate}% denial
                            </span>
                          </div>
                        </div>
                        <div className="h-2 bg-(--canvas) rounded-full overflow-hidden flex">
                          <div
                            className="h-full bg-emerald-500 transition-all duration-500"
                            style={{ width: `${100 - payer.denial_rate}%` }}
                          />
                          <div
                            className="h-full bg-red-500 transition-all duration-500"
                            style={{ width: `${payer.denial_rate}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                  {dashboardData.payer_denial_rates.some(p => p.denial_rate >= 20) && (
                    <div className="mt-4 p-3 bg-red-500/10 border border-red-500/30 rounded-lg">
                      <p className="text-sm text-red-400 flex items-center gap-2">
                        <AlertCircle className="w-4 h-4" />
                        High denial rates detected. Consider verifying eligibility earlier in the intake process for these payers.
                      </p>
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : null}
        </div>
      </div>
    )
  }

  // Recent checks list view
  const renderList = () => (
    <div className="min-h-screen bg-(--canvas)">
      <div className="bg-(--surface)/80 border-b border-(--hairline) backdrop-blur-sm">
        <div className="max-w-7xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <button onClick={() => navigate('/home')} className="relative group">
                <div className="absolute -inset-1 bg-clarion-rose-soft rounded-xl opacity-40 group-hover:opacity-70 blur transition duration-300" />
                <span className="relative inline-flex"><ClarionMark size={44} /></span>
              </button>
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 bg-gradient-to-br from-green-500 to-emerald-600 rounded-lg flex items-center justify-center shadow-lg shadow-emerald-500/20">
                  <Shield className="w-6 h-6 text-white" />
                </div>
                <div>
                  <h1 className="text-xl font-bold text-white">B.E.N.</h1>
                  <p className="text-sm text-(--ink-soft)">Benefits Eligibility Navigator</p>
                </div>
              </div>
            </div>

            {/* Tab Navigation + Actions */}
            <div className="flex items-center gap-4">
              <div className="flex bg-(--surface) rounded-lg p-1 border border-(--hairline)">
                <button
                  onClick={() => setView('list')}
                  className={`px-4 py-2 rounded-md text-sm font-medium transition-all ${
                    view === 'list'
                      ? 'bg-emerald-500 text-white'
                      : 'text-(--ink-soft) hover:text-white'
                  }`}
                >
                  Verifications
                </button>
                <button
                  onClick={() => setView('dashboard')}
                  className={`px-4 py-2 rounded-md text-sm font-medium transition-all flex items-center gap-2 ${
                    view === 'dashboard'
                      ? 'bg-emerald-500 text-white'
                      : 'text-(--ink-soft) hover:text-white'
                  }`}
                >
                  <BarChart3 className="w-4 h-4" />
                  Dashboard
                </button>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={() => setShowBatchModal(true)}
                  className="px-4 py-2.5 bg-(--surface) border border-(--hairline) hover:border-purple-500/50 text-(--ink-soft) hover:text-white font-medium rounded-lg flex items-center gap-2 transition-all"
                  title="Batch Check"
                >
                  <Layers className="w-4 h-4" />
                  <span className="hidden sm:inline">Batch</span>
                </button>
                <button
                  onClick={() => {
                    setSmartVerifyForm({ first_name: '', last_name: '', date_of_birth: '', member_id: '', gender: '', state: '', payer_stedi_id: '', payer_name: '' })
                    setSmartVerifyResult(null)
                    setSmartVerifyError(null)
                    setShowSmartVerifyModal(true)
                  }}
                  className="px-4 py-2.5 bg-gradient-to-r from-violet-600 to-purple-700 hover:from-violet-500 hover:to-purple-600 text-white font-medium rounded-lg flex items-center gap-2 transition-all shadow-lg shadow-purple-500/20"
                  title="Quick Verify — enter name, DOB, member ID and we'll find & verify automatically"
                >
                  <Zap className="w-4 h-4" />
                  <span className="hidden sm:inline">Quick Verify</span>
                </button>
                <button
                  onClick={() => setShowDiscoveryModal(true)}
                  className="px-4 py-2.5 bg-(--surface) border border-(--hairline) hover:border-cyan-500/50 text-(--ink-soft) hover:text-white font-medium rounded-lg flex items-center gap-2 transition-all"
                  title="Find Insurance"
                >
                  <Search className="w-4 h-4" />
                  <span className="hidden sm:inline">Discover</span>
                </button>
                <button
                  onClick={() => setShowModal(true)}
                  className="px-5 py-2.5 bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-400 hover:to-emerald-500 text-white font-medium rounded-lg flex items-center gap-2 transition-all shadow-lg shadow-emerald-500/20"
                >
                  <Plus className="w-5 h-5" />
                  New Search
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-6 py-8">
        <div className="bg-(--surface-2) rounded-xl border border-(--hairline)">
          {/* Header with Search and Actions */}
          <div className="px-6 py-4 border-b border-(--hairline)">
            <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
              <div className="flex items-center gap-4">
                <h2 className="text-lg font-semibold text-white">Recent Verifications</h2>
                <span className="text-sm text-(--ink-mute)">({filteredChecks.length} results)</span>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                {/* Search */}
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-(--ink-mute)" />
                  <input
                    type="text"
                    placeholder="Search patient, payer, ID..."
                    value={listSearch}
                    onChange={(e) => { setListSearch(e.target.value); setCurrentPage(1) }}
                    className="pl-9 pr-4 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-white text-sm placeholder:text-(--ink-mute) focus:outline-none focus:ring-2 focus:ring-emerald-500 w-64"
                  />
                </div>
                {/* Filter Toggle */}
                <button
                  onClick={() => setShowFilters(!showFilters)}
                  className={`px-3 py-2 rounded-lg border text-sm flex items-center gap-2 transition-colors ${
                    showFilters || statusFilter !== 'all' || dateFrom || dateTo || payerFilter || facilityFilter || planTypeFilter || userFilter
                      ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-400'
                      : 'bg-(--canvas) border-(--hairline) text-(--ink-soft) hover:text-white'
                  }`}
                >
                  <Filter className="w-4 h-4" />
                  Filters
                  {(() => {
                    const activeCount = [statusFilter !== 'all', dateFrom, dateTo, payerFilter, facilityFilter, planTypeFilter, userFilter].filter(Boolean).length
                    return activeCount > 0 ? (
                      <span className="px-1.5 py-0.5 bg-emerald-500 text-white text-xs rounded-full">{activeCount}</span>
                    ) : null
                  })()}
                </button>
                {/* Sort */}
                <Select
                  value={`${sortBy}-${sortOrder}`}
                  onValueChange={(val) => {
                    const [by, order] = val.split('-')
                    setSortBy(by as 'date' | 'name' | 'status' | 'payer' | 'facility')
                    setSortOrder(order as 'asc' | 'desc')
                  }}
                >
                  <SelectTrigger className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500">
                    <SelectValue placeholder="Sort by" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="date-desc">Newest First</SelectItem>
                    <SelectItem value="date-asc">Oldest First</SelectItem>
                    <SelectItem value="name-asc">Name A-Z</SelectItem>
                    <SelectItem value="name-desc">Name Z-A</SelectItem>
                    <SelectItem value="payer-asc">Payer A-Z</SelectItem>
                    <SelectItem value="payer-desc">Payer Z-A</SelectItem>
                    <SelectItem value="facility-asc">Facility A-Z</SelectItem>
                    <SelectItem value="status-asc">Status</SelectItem>
                  </SelectContent>
                </Select>
                {/* Export */}
                <button
                  onClick={exportToCSV}
                  className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) hover:text-white text-sm flex items-center gap-2 transition-colors"
                >
                  <Download className="w-4 h-4" />
                  Export
                </button>
              </div>
            </div>

            {/* Expanded Filters */}
            {showFilters && (
              <div className="mt-4 pt-4 border-t border-(--hairline)">
                <div className="flex flex-wrap items-end gap-4">
                  {/* Status Filter */}
                  <div>
                    <label className="block text-xs text-(--ink-mute) mb-1">Coverage Status</label>
                    <Select value={statusFilter} onValueChange={(val) => { setStatusFilter(val as typeof statusFilter); setCurrentPage(1) }}>
                      <SelectTrigger className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500">
                        <SelectValue placeholder="All Statuses" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All Statuses</SelectItem>
                        <SelectItem value="active">Active Coverage</SelectItem>
                        <SelectItem value="inactive">Inactive Coverage</SelectItem>
                        <SelectItem value="error">Errors</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  {/* Insurance Company Filter */}
                  <div>
                    <label className="block text-xs text-(--ink-mute) mb-1">Insurance Company</label>
                    <Select value={payerFilter || '__all__'} onValueChange={(val) => { setPayerFilter(val === '__all__' ? '' : val); setCurrentPage(1) }}>
                      <SelectTrigger className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500 max-w-[200px]">
                        <SelectValue placeholder="All Payers" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__all__">All Payers</SelectItem>
                        {filterOptions?.payers.map(payer => (
                          <SelectItem key={payer} value={payer}>{payer}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  {/* Plan Type Filter */}
                  <div>
                    <label className="block text-xs text-(--ink-mute) mb-1">Plan Type</label>
                    <Select value={planTypeFilter || '__all__'} onValueChange={(val) => { setPlanTypeFilter(val === '__all__' ? '' : val); setCurrentPage(1) }}>
                      <SelectTrigger className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500">
                        <SelectValue placeholder="All Types" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__all__">All Types</SelectItem>
                        {filterOptions?.plan_types.map(type => (
                          <SelectItem key={type} value={type}>{type}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  {/* Facility Filter */}
                  <div>
                    <label className="block text-xs text-(--ink-mute) mb-1">Facility</label>
                    <Select value={facilityFilter || '__all__'} onValueChange={(val) => { setFacilityFilter(val === '__all__' ? '' : val); setCurrentPage(1) }}>
                      <SelectTrigger className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500 max-w-[200px]">
                        <SelectValue placeholder="All Facilities" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__all__">All Facilities</SelectItem>
                        {filterOptions?.facilities.map(facility => (
                          <SelectItem key={facility} value={facility}>{facility}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  {/* User Filter */}
                  <div>
                    <label className="block text-xs text-(--ink-mute) mb-1">Verified By</label>
                    <Select value={userFilter || '__all__'} onValueChange={(val) => { setUserFilter(val === '__all__' ? '' : val); setCurrentPage(1) }}>
                      <SelectTrigger className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500">
                        <SelectValue placeholder="All Users" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__all__">All Users</SelectItem>
                        {filterOptions?.users.map(user => (
                          <SelectItem key={user.id} value={user.id}>{user.name}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
                <div className="flex flex-wrap items-end gap-4 mt-3">
                  {/* Date From */}
                  <div>
                    <label className="block text-xs text-(--ink-mute) mb-1">From Date</label>
                    <input
                      type="date"
                      value={dateFrom}
                      onChange={(e) => { setDateFrom(e.target.value); setCurrentPage(1) }}
                      className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  </div>
                  {/* Date To */}
                  <div>
                    <label className="block text-xs text-(--ink-mute) mb-1">To Date</label>
                    <input
                      type="date"
                      value={dateTo}
                      onChange={(e) => { setDateTo(e.target.value); setCurrentPage(1) }}
                      className="px-3 py-2 bg-(--canvas) border border-(--hairline) rounded-lg text-(--ink-soft) text-sm focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  </div>
                  {/* Reset */}
                  <button
                    onClick={resetFilters}
                    className="px-3 py-2 text-(--ink-soft) hover:text-white text-sm flex items-center gap-2 transition-colors"
                  >
                    <RotateCcw className="w-4 h-4" />
                    Reset All
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* List Content */}
          {recentChecks.length === 0 ? (
            <div className="p-12 text-center">
              <Shield className="w-16 h-16 mx-auto mb-4 text-(--ink-mute)" />
              <p className="text-(--ink-soft) text-lg">No verification searches yet</p>
              <p className="text-(--ink-mute) text-sm mt-1">Click "New Search" to run your first VOB check</p>
            </div>
          ) : filteredChecks.length === 0 ? (
            <div className="p-12 text-center">
              <Search className="w-16 h-16 mx-auto mb-4 text-(--ink-mute)" />
              <p className="text-(--ink-soft) text-lg">No matching results</p>
              <p className="text-(--ink-mute) text-sm mt-1">Try adjusting your search or filters</p>
              <button onClick={resetFilters} className="mt-4 text-emerald-400 hover:text-emerald-300 text-sm">
                Clear all filters
              </button>
            </div>
          ) : (
            <>
              {/* Bulk Selection Header */}
              {selectedChecks.size > 0 && (
                <div className="px-6 py-3 bg-emerald-500/10 border-b border-emerald-500/30 flex items-center justify-between">
                  <span className="text-sm text-emerald-400">
                    {selectedChecks.size} verification{selectedChecks.size !== 1 ? 's' : ''} selected
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => { setSelectedChecks(new Set()); setSelectAll(false) }}
                      className="px-3 py-1.5 text-(--ink-soft) hover:text-white text-sm"
                    >
                      Clear selection
                    </button>
                    <button
                      onClick={() => { setDeleteMode('bulk'); setShowDeleteConfirm(true) }}
                      disabled={deleteLoading}
                      className="px-3 py-1.5 bg-red-500/20 border border-red-500/50 rounded-lg text-red-400 text-sm flex items-center gap-2 hover:bg-red-500/30 disabled:opacity-50 transition-colors"
                    >
                      <X className="w-4 h-4" />
                      Delete Selected
                    </button>
                    <button
                      onClick={() => {
                        // Export selected checks
                        const selectedItems = filteredChecks.filter(c => selectedChecks.has(c.id))
                        const headers = ['Patient Name', 'Payer', 'Member ID', 'Plan Type', 'Facility', 'Status', 'Coverage', 'Verified By', 'Date']
                        const rows = selectedItems.map(c => [
                          c.patient_name, c.payer_name, c.member_id, c.plan_type || '', c.facility_name || '',
                          c.status, getCoverageStatusUI(c).label, c.verified_by_name || '', formatDate(c.created_at)
                        ])
                        const csvContent = [headers, ...rows].map(row => row.map(cell => `"${cell || ''}"`).join(',')).join('\n')
                        const blob = new Blob([csvContent], { type: 'text/csv' })
                        const url = URL.createObjectURL(blob)
                        const a = document.createElement('a')
                        a.href = url
                        a.download = `selected-vobs-${new Date().toISOString().split('T')[0]}.csv`
                        a.click()
                        URL.revokeObjectURL(url)
                      }}
                      className="px-3 py-1.5 bg-emerald-500/20 border border-emerald-500/50 rounded-lg text-emerald-400 text-sm flex items-center gap-2 hover:bg-emerald-500/30"
                    >
                      <Download className="w-4 h-4" />
                      Export Selected
                    </button>
                  </div>
                </div>
              )}

              {/* Table Header with checkboxes */}
              <div className="px-6 py-3 bg-(--canvas)/50 border-b border-(--hairline) flex items-center gap-4 text-xs font-medium text-(--ink-mute) uppercase tracking-wider">
                <div className="w-6">
                  <input
                    type="checkbox"
                    checked={selectAll}
                    onChange={handleSelectAll}
                    className="w-4 h-4 rounded border-(--hairline) bg-(--canvas) text-emerald-500 focus:ring-emerald-500 focus:ring-offset-0"
                  />
                </div>
                <div className="flex-1 min-w-[200px]">Patient / Payer</div>
                <div className="w-20 text-center">Type</div>
                <div className="w-40 hidden lg:block">Facility</div>
                <div className="w-24 text-center">Coverage</div>
                <div className="w-36 hidden md:block">Verified By</div>
                <div className="w-24 text-right">Date</div>
                <div className="w-5"></div>
              </div>

              <div className="divide-y divide-(--hairline)">
                {paginatedChecks.map((check) => (
                  <div
                    key={check.id}
                    className={`px-6 py-4 hover:bg-(--surface-2)/50 cursor-pointer transition-colors flex items-center gap-4 group ${
                      selectedChecks.has(check.id) ? 'bg-emerald-500/5' : ''
                    }`}
                  >
                    {/* Checkbox */}
                    <div className="w-6">
                      <input
                        type="checkbox"
                        checked={selectedChecks.has(check.id)}
                        onChange={(e) => {
                          e.stopPropagation()
                          handleSelectCheck(check.id)
                        }}
                        onClick={(e) => e.stopPropagation()}
                        className="w-4 h-4 rounded border-(--hairline) bg-(--canvas) text-emerald-500 focus:ring-emerald-500 focus:ring-offset-0"
                      />
                    </div>

                    {/* Patient / Payer */}
                    <div className="flex-1 min-w-[200px] flex items-center gap-3" onClick={() => viewCheck(check.id)}>
                      <div className={`w-9 h-9 rounded-full flex items-center justify-center shrink-0 ${
                        check.status === 'success' && check.is_active
                          ? 'bg-emerald-500/20 text-emerald-400'
                          : check.status === 'success' && !check.is_active
                          ? 'bg-red-500/20 text-red-400'
                          : check.status === 'error'
                          ? 'bg-amber-500/20 text-amber-400'
                          : 'bg-gray-500/20 text-(--ink-soft)'
                      }`}>
                        {check.status === 'success' && check.is_active ? (
                          <CheckCircle className="w-4 h-4" />
                        ) : check.status === 'success' && !check.is_active ? (
                          <XCircle className="w-4 h-4" />
                        ) : check.status === 'error' ? (
                          <AlertCircle className="w-4 h-4" />
                        ) : (
                          <Clock className="w-4 h-4" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <p className="font-medium text-white truncate">{check.patient_name}</p>
                        <p className="text-sm text-(--ink-soft) truncate">{check.payer_name} • {check.member_id}</p>
                      </div>
                    </div>

                    {/* Type Badge */}
                    <div className="w-20 flex justify-center" onClick={() => viewCheck(check.id)}>
                      {check.plan_type ? (
                        <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-blue-500/20 text-blue-400 border border-blue-500/30">
                          {check.plan_type}
                        </span>
                      ) : (
                        <span className="text-gray-600 text-xs">-</span>
                      )}
                    </div>

                    {/* Facility */}
                    <div className="w-40 hidden lg:block" onClick={() => viewCheck(check.id)}>
                      <p className="text-sm text-(--ink-soft) truncate" title={check.facility_name || ''}>
                        {check.facility_name || <span className="text-gray-600">-</span>}
                      </p>
                    </div>

                    {/* Coverage Status. Use the shared getCoverageStatusUI helper so
                        Mixed/Unknown render as amber NEEDS FOLLOW-UP and Payer Rejected
                        renders as red PAYER REJECTED — instead of being collapsed into
                        the binary Active/Inactive that the inline ternary would produce. */}
                    <div className="w-24 flex justify-center" onClick={() => viewCheck(check.id)}>
                      {(() => {
                        if (check.status === 'error') {
                          return (
                            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-500/20 text-(--ink-soft)">
                              Error
                            </span>
                          )
                        }
                        if (check.status !== 'success') {
                          return (
                            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-500/20 text-(--ink-soft)">
                              Pending
                            </span>
                          )
                        }
                        const { label, textColor } = getCoverageStatusUI(check)
                        const bgFor: Record<string, string> = {
                          'text-emerald-400': 'bg-emerald-500/20',
                          'text-red-400': 'bg-red-500/20',
                          'text-amber-400': 'bg-amber-500/20',
                        }
                        const bg = bgFor[textColor] || 'bg-gray-500/20'
                        return (
                          <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${bg} ${textColor}`}>
                            {label}
                          </span>
                        )
                      })()}
                    </div>

                    {/* Verified By */}
                    <div className="w-36 hidden md:block" onClick={() => viewCheck(check.id)}>
                      {check.verified_by_name ? (
                        <div className="flex items-center gap-2">
                          <div className="w-6 h-6 rounded-full bg-purple-500/20 flex items-center justify-center shrink-0">
                            <UserCheck className="w-3 h-3 text-purple-400" />
                          </div>
                          <span className="text-sm text-(--ink-soft) truncate" title={check.verified_by_name}>
                            {check.verified_by_name}
                          </span>
                        </div>
                      ) : (
                        <span className="text-gray-600 text-sm">-</span>
                      )}
                    </div>

                    {/* Date */}
                    <div className="w-24 text-right" onClick={() => viewCheck(check.id)}>
                      <p className="text-xs text-(--ink-mute)">{timeAgo(check.created_at)}</p>
                    </div>

                    {/* Arrow */}
                    <div className="w-5" onClick={() => viewCheck(check.id)}>
                      <ChevronRight className="w-5 h-5 text-(--ink-mute) group-hover:text-(--ink-soft) transition-colors" />
                    </div>
                  </div>
                ))}
              </div>

              {/* Pagination */}
              {totalPages > 1 && (
                <div className="px-6 py-4 border-t border-(--hairline) flex items-center justify-between">
                  <p className="text-sm text-(--ink-mute)">
                    Showing {((currentPage - 1) * itemsPerPage) + 1} to {Math.min(currentPage * itemsPerPage, filteredChecks.length)} of {filteredChecks.length}
                  </p>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                      disabled={currentPage === 1}
                      className="p-2 rounded-lg border border-(--hairline) text-(--ink-soft) hover:text-white hover:bg-(--surface-2) disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                    >
                      <ChevronLeft className="w-4 h-4" />
                    </button>
                    {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                      let pageNum: number
                      if (totalPages <= 5) {
                        pageNum = i + 1
                      } else if (currentPage <= 3) {
                        pageNum = i + 1
                      } else if (currentPage >= totalPages - 2) {
                        pageNum = totalPages - 4 + i
                      } else {
                        pageNum = currentPage - 2 + i
                      }
                      return (
                        <button
                          key={pageNum}
                          onClick={() => setCurrentPage(pageNum)}
                          className={`w-8 h-8 rounded-lg text-sm font-medium transition-colors ${
                            currentPage === pageNum
                              ? 'bg-emerald-500 text-white'
                              : 'text-(--ink-soft) hover:text-white hover:bg-(--surface-2)'
                          }`}
                        >
                          {pageNum}
                        </button>
                      )
                    })}
                    <button
                      onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                      disabled={currentPage === totalPages}
                      className="p-2 rounded-lg border border-(--hairline) text-(--ink-soft) hover:text-white hover:bg-(--surface-2) disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                    >
                      <ChevronRight className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )

  // Your Coverage Tab - Summary of what insurance covers for YOUR facility
  // Service code label mapping for display
  const SERVICE_CODE_LABELS: Record<string, string> = {
    'BJ': 'Residential Substance Abuse',
    'BH': 'Residential Psychiatric',
    '54': 'Long Term Care',
    'AI': 'Detox / Substance Abuse Facility',
    'A5': 'Psychiatric Inpatient',
    '47': 'Hospital Inpatient',
    'AJ': 'Substance Abuse Outpatient',
    'A7': 'Psychiatric Outpatient',
    'A6': 'Psychotherapy',
    '48': 'Hospital Outpatient',
    '83': 'PHP - Substance Abuse',
    '82': 'PHP - Psychiatric',
    'A8': 'Psychiatric Partial Hospitalization',
    'MH': 'Mental Health (General)',
    'AK': 'Substance Abuse (General)',
    '88': 'Pharmacy / MAT',
    '84': 'Rehabilitation',
    '30': 'Health Benefit Plan Coverage',
  }

  // ClickUp 86e12jq67 follow-up: when the matcher can't confidently attribute the
  // 271's benefits to the entered policy (Inactive, Mixed, or Unknown), quoting
  // those benefits on the entered-policy view misleads agents into thinking they
  // apply. Tabs that show benefit detail render this state instead. Copy varies
  // by status so agents understand *why* the data is hidden.
  const renderInactivePolicyState = () => {
    const status = currentCheck?.matched_plan_status
    const hasOther = (currentCheck?.other_active_plans?.length || 0) > 0
    const isInactive = status === 'Inactive'
    const isMixed = status === 'Mixed'

    const palette = isInactive
      ? { border: 'border-red-500/30', bg: 'bg-red-500/10', icon: 'text-red-400', iconBg: 'bg-red-500/20', heading: 'text-red-400', Icon: XCircle }
      : { border: 'border-amber-500/30', bg: 'bg-amber-500/10', icon: 'text-amber-400', iconBg: 'bg-amber-500/20', heading: 'text-amber-400', Icon: AlertCircle }

    const heading = isInactive
      ? 'Entered Policy is Inactive'
      : isMixed
        ? 'Could Not Match Entered Policy'
        : 'Coverage Status Unknown'

    const body = isInactive
      ? 'The payer returned this policy as inactive. No benefits were returned for the policy that was verified, so no copay, deductible, or network details are shown.'
      : isMixed
        ? 'The payer returned multiple plans for this member, but we could not confidently match any of them to the policy you entered (group number did not match, and plan name was too generic to fuzzy-match). Benefits in the response may belong to a different plan — they are hidden to avoid quoting non-applicable coverage.'
        : 'The payer did not return usable plan-status data, so we cannot confirm whether the benefits in this response apply to the policy you entered.'

    return (
      <div className="p-6">
        <div className={`${palette.bg} border-2 ${palette.border} rounded-xl p-6 flex items-start gap-4`}>
          <div className={`p-3 ${palette.iconBg} rounded-full flex-shrink-0`}>
            <palette.Icon className={`w-8 h-8 ${palette.icon}`} />
          </div>
          <div className="flex-1">
            <h3 className={`text-xl font-bold ${palette.heading}`}>{heading}</h3>
            <p className="text-sm text-(--ink-soft) mt-2">{body}</p>
            <p className="text-sm text-(--ink-soft) mt-2">
              {hasOther
                ? 'See the Coverage tab — the payer returned other active plans for this member that may be usable. Re-verify with the new policy details to pull benefits for that plan.'
                : 'Re-verify with the patient\'s current policy details if they have alternate coverage.'}
            </p>
          </div>
        </div>
      </div>
    )
  }

  const renderYourCoverageTab = () => {
    if (!currentCheck) return null

    const serviceCodesUsed = currentCheck.service_codes_used || []
    const rehabBenefits = filterBehavioralHealthBenefits(currentCheck.benefits, serviceCodesUsed)

    const inNetworkRehabBenefits = rehabBenefits.filter(b => b.is_in_network === true)

    // Determine network status
    const hasInNetworkCoverage = inNetworkRehabBenefits.length > 0
    const noCoverageFound = rehabBenefits.length === 0

    // Get the relevant financial info based on network status
    const relevantDeductible = hasInNetworkCoverage ? currentCheck.ind_deductible_remaining : currentCheck.ind_deductible_oon_remaining
    const relevantDeductibleTotal = hasInNetworkCoverage ? currentCheck.ind_deductible_total : currentCheck.ind_deductible_oon_total
    const relevantOOP = hasInNetworkCoverage ? currentCheck.ind_oop_remaining : currentCheck.ind_oop_oon_remaining
    const relevantOOPTotal = hasInNetworkCoverage ? currentCheck.ind_oop_max : currentCheck.ind_oop_oon_max
    const relevantCoinsurance = hasInNetworkCoverage ? currentCheck.coinsurance_percent : currentCheck.coinsurance_oon_percent
    const relevantCopay = hasInNetworkCoverage ? currentCheck.copay_amount : currentCheck.copay_oon_amount

    // Get SA-specific info
    const saCopay = hasInNetworkCoverage ? currentCheck.sa_copay : currentCheck.sa_copay_oon
    const saCoinsurance = hasInNetworkCoverage ? currentCheck.sa_coinsurance_percent : currentCheck.sa_coinsurance_oon_percent
    const saInpatientDays = hasInNetworkCoverage ? currentCheck.sa_inpatient_days_remaining : currentCheck.sa_inpatient_days_oon_remaining
    const saInpatientDaysTotal = hasInNetworkCoverage ? currentCheck.sa_inpatient_days_allowed : currentCheck.sa_inpatient_days_oon_allowed
    const saDetoxDays = hasInNetworkCoverage ? currentCheck.sa_detox_days_remaining : currentCheck.sa_detox_days_oon_remaining

    // Calculate estimated patient responsibility (for future use)
    // const estimatedDailyRate = 1500 // Placeholder - could come from facility settings
    // const estimatedStay = 30 // days
    // const estimatedTotalCost = estimatedDailyRate * estimatedStay

    return (
      <div className="p-6 space-y-6">
        {/* Main Coverage Status Banner.
            When the matcher couldn't confidently attribute benefits to the entered
            policy (Inactive/Mixed/Unknown), the network-status headline is gated
            off — those benefits belong to a different plan and labeling them as
            this patient's coverage misleads agents (ClickUp 86e12jq67 follow-up).
            Four end-states drive the banner: Active (matched + valid → show the
            in/out-of-network message), Inactive (red + no benefits), Needs
            Follow-Up (amber, covers Mixed and Unknown), Payer Rejected (red, AAA
            error — agent must re-check entered details). */}
        {(() => {
          const status = currentCheck.matched_plan_status
          const isPayerRejected = (currentCheck.coverage_status || '').toLowerCase() === 'payer rejected'
          const isInactive = status === 'Inactive'
          const isNeedsFollowUp = status === 'Mixed' || status === 'Unknown'
          const isMatchedActive = !isInactive && !isNeedsFollowUp && !isPayerRejected

          // Default (Active path) keeps existing in/out-of-network logic.
          let bg = 'bg-emerald-500/10 border-emerald-500/30'
          let iconBg = 'bg-emerald-500/20'
          let textColor = 'text-emerald-400'
          let Icon: typeof AlertCircle = CheckCircle
          let heading = 'YES - Insurance Covers Your Services'
          let body = 'This patient has IN-NETWORK benefits for substance abuse and residential treatment at your facility.'

          if (isPayerRejected) {
            // AAA payer rejection — surface the user message + raw description so the
            // agent knows exactly what to fix (member ID, name, DOB, provider NPI, etc.)
            bg = 'bg-red-500/10 border-red-500/30'
            iconBg = 'bg-red-500/20'
            textColor = 'text-red-400'
            Icon = XCircle
            heading = 'Payer Rejected the Lookup'
            body = currentCheck.payer_error_user_message
              || currentCheck.payer_error_description
              || 'The payer rejected the eligibility lookup. Verify the entered patient and policy details, then re-run.'
          } else if (isInactive) {
            bg = 'bg-red-500/10 border-red-500/30'
            iconBg = 'bg-red-500/20'
            textColor = 'text-red-400'
            Icon = XCircle
            heading = 'Entered Policy is Inactive'
            body = 'The payer returned the verified policy as inactive. No benefits are shown for this policy.'
          } else if (isNeedsFollowUp) {
            bg = 'bg-amber-500/10 border-amber-500/30'
            iconBg = 'bg-amber-500/20'
            textColor = 'text-amber-400'
            Icon = AlertCircle
            heading = 'Coverage Needs Follow-Up'
            body = status === 'Mixed'
              ? 'The payer returned multiple plans for this member, but we could not match any of them to the policy you entered. Verify the patient\'s policy details and re-run, or call the payer directly.'
              : 'The payer did not return usable plan-status data. Verify with the payer directly.'
          } else if (isMatchedActive && noCoverageFound) {
            bg = 'bg-gray-500/10 border-gray-500/30'
            iconBg = 'bg-gray-500/20'
            textColor = 'text-(--ink-soft)'
            Icon = AlertCircle
            heading = 'Coverage Status Unknown'
            body = 'Unable to determine coverage for substance abuse/rehab services. Contact the payer directly.'
          } else if (isMatchedActive && !hasInNetworkCoverage) {
            bg = 'bg-amber-500/10 border-amber-500/30'
            iconBg = 'bg-amber-500/20'
            textColor = 'text-amber-400'
            Icon = AlertCircle
            heading = 'OUT-OF-NETWORK Coverage Only'
            body = 'This patient only has OUT-OF-NETWORK coverage. Higher patient costs will apply.'
          }

          return (
            <div className={`p-6 rounded-xl border-2 ${bg}`}>
              <div className="flex items-center gap-4">
                <div className={`p-4 rounded-full ${iconBg}`}>
                  <Icon className={`w-10 h-10 ${textColor}`} />
                </div>
                <div className="flex-1">
                  <h2 className={`text-2xl font-bold ${textColor}`}>{heading}</h2>
                  <p className="text-(--ink-soft) mt-1">{body}</p>
                </div>
                <div className="text-right">
                  {(() => {
                    const { label, textColor: lblColor } = getCoverageStatusUI(currentCheck)
                    return <div className={`text-3xl font-bold ${lblColor}`}>{label}</div>
                  })()}
                  <div className="text-sm text-(--ink-soft)">Coverage Status</div>
                </div>
              </div>
            </div>
          )
        })()}

        {/* Payer Rejected — supplementary details card. Shows the raw AAA code,
            description, and Stedi's possibleResolutions hint so the agent has the
            full context for what to fix before re-running. */}
        {(currentCheck.coverage_status || '').toLowerCase() === 'payer rejected' && (
          <div className="p-4 bg-red-500/5 border border-red-500/20 rounded-xl">
            <div className="flex items-start gap-3">
              <div className="p-1.5 bg-red-500/15 rounded">
                <AlertCircle className="w-4 h-4 text-red-300" />
              </div>
              <div className="flex-1 space-y-2 text-sm">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="text-xs font-mono px-2 py-0.5 rounded bg-red-500/20 text-red-300">
                    AAA {currentCheck.payer_error_code}
                  </span>
                  {currentCheck.payer_error_location && (
                    <span className="text-xs px-2 py-0.5 rounded bg-navy-700 text-gray-400">
                      Location: {currentCheck.payer_error_location}
                    </span>
                  )}
                  {currentCheck.payer_error_description && (
                    <span className="text-gray-300">{currentCheck.payer_error_description}</span>
                  )}
                </div>
                {currentCheck.payer_error_resolution && (
                  <details className="text-xs text-gray-400">
                    <summary className="cursor-pointer text-gray-300 hover:text-white">
                      Resolution hint from Stedi
                    </summary>
                    <p className="mt-2 whitespace-pre-line pl-2 border-l border-navy-600">
                      {currentCheck.payer_error_resolution}
                    </p>
                  </details>
                )}
              </div>
            </div>
          </div>
        )}

        {/* NPI Warning/Indicator */}
        {!currentCheck.provider_npi_used ? (
          <div className="p-4 bg-amber-500/10 border border-amber-500/30 rounded-xl flex items-start gap-3">
            <AlertCircle className="w-5 h-5 text-amber-400 flex-shrink-0 mt-0.5" />
            <div>
              <p className="font-medium text-amber-400">Network Status May Not Be Accurate</p>
              <p className="text-sm text-(--ink-soft) mt-1">
                This eligibility check was run <strong className="text-white">without your facility's NPI</strong>.
                The in-network/out-of-network determination is based on general benefits, not your specific facility.
              </p>
              <p className="text-sm text-amber-400 mt-2">
                Configure your facility NPI in Settings → Facility / B.E.N. for accurate network status.
              </p>
            </div>
          </div>
        ) : (
          <div className="p-3 bg-emerald-500/10 border border-emerald-500/30 rounded-xl flex items-center gap-3">
            <CheckCircle className="w-5 h-5 text-emerald-400 flex-shrink-0" />
            <div className="flex-1">
              <p className="text-sm text-emerald-400">
                <strong>Verified for your facility</strong> - This check used your NPI ({currentCheck.provider_npi_used})
                {currentCheck.provider_name_used && ` for ${currentCheck.provider_name_used}`}
              </p>
            </div>
          </div>
        )}

        {/* Other Active Coverage on File (ClickUp 86e12jq67) — surfaces Active
            planStatus[] entries from the 271 that weren't the entered plan, so an
            agent can follow up with the patient about potential alternative
            coverage. Renders only when the matcher found other actives. */}
        {currentCheck.other_active_plans && currentCheck.other_active_plans.length > 0 && (
          <div className="p-4 bg-emerald-500/10 border border-emerald-500/30 rounded-xl flex items-start gap-3">
            <Info className="w-5 h-5 text-emerald-400 flex-shrink-0 mt-0.5" />
            <div className="flex-1">
              <p className="font-medium text-emerald-400">Other Active Coverage on File</p>
              <p className="text-sm text-(--ink-soft) mt-1">
                The payer returned additional active plans for this member that were not the plan entered for this check. Contact the patient about potentially using these for treatment.
              </p>
              <ul className="mt-2 space-y-1">
                {currentCheck.other_active_plans.map((plan, idx) => (
                  <li key={idx} className="text-sm text-white">
                    <span className="font-medium">{plan.plan_details || 'Unnamed plan'}</span>
                    {plan.status && (
                      <span className="text-(--ink-soft)"> — {plan.status}</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {/* Services Checked Indicator */}
        {serviceCodesUsed.length > 0 && (
          <div className="p-3 bg-(--surface-2) border border-(--hairline) rounded-xl">
            <p className="text-sm text-(--ink-soft) mb-2">
              <strong className="text-white">Services checked in this eligibility request:</strong>
            </p>
            <div className="flex flex-wrap gap-2">
              {serviceCodesUsed.map(code => (
                <span
                  key={code}
                  className="px-2 py-1 text-xs bg-primary-500/20 border border-primary-500/30 text-primary-300 rounded-lg"
                >
                  {SERVICE_CODE_LABELS[code] || code} ({code})
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Patient & Insurance Quick Info */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline)">
            <h3 className="text-sm font-medium text-(--ink-soft) mb-3">Patient</h3>
            <p className="text-xl font-bold text-white">
              {currentCheck.dependent_name
                || `${currentCheck.patient_first_name || ''} ${currentCheck.patient_last_name || ''}`.trim()
                || currentCheck.subscriber_name
                || '—'}
            </p>
            {currentCheck.subscriber_name &&
              currentCheck.subscriber_name.toUpperCase() !==
                `${currentCheck.patient_first_name || ''} ${currentCheck.patient_last_name || ''}`.trim().toUpperCase() && (
              <p className="text-xs text-(--ink-mute) mt-0.5">Policy held by {currentCheck.subscriber_name}</p>
            )}
            <p className="text-sm text-(--ink-soft)">
              DOB: {formatDate(currentCheck.patient_dob || currentCheck.subscriber_dob_from_response || '')} |
              Member ID: {currentCheck.subscriber_member_id || currentCheck.member_id || '-'}
            </p>
          </div>
          <div className="bg-(--surface-2) rounded-xl p-4 border border-(--hairline)">
            <h3 className="text-sm font-medium text-(--ink-soft) mb-3">Insurance</h3>
            <p className="text-xl font-bold text-white">
              {currentCheck.administered_by_name || currentCheck.payer_name_from_response || currentCheck.payer_name}
            </p>
            <p className="text-sm text-(--ink-soft)">
              Plan: {currentCheck.plan_name || '-'} |
              Group: {currentCheck.group_number_from_response || currentCheck.subscriber_group_number || '-'}
            </p>
          </div>
        </div>

        {/* When the matcher can't confidently attribute benefits to the entered
            policy (Inactive / Mixed / Unknown), skip the financial rollup, cost
            calculator, and rehab-benefit list below — they belong to a different
            plan or can't be attributed. The Other Active Coverage alert above
            still points agents at any alternative plans on file.
            See ClickUp 86e12jq67 follow-up. */}
        {shouldSuppressBenefitDetails(currentCheck) && (() => {
          const status = currentCheck.matched_plan_status
          const isInactive = status === 'Inactive'
          const isMixed = status === 'Mixed'
          const palette = isInactive
            ? { border: 'border-red-500/30', bg: 'bg-red-500/10', icon: 'text-red-400', iconBg: 'bg-red-500/20', heading: 'text-red-400', Icon: XCircle }
            : { border: 'border-amber-500/30', bg: 'bg-amber-500/10', icon: 'text-amber-400', iconBg: 'bg-amber-500/20', heading: 'text-amber-400', Icon: AlertCircle }
          const heading = isInactive
            ? 'No Benefits — Entered Policy is Inactive'
            : isMixed
              ? 'Benefits Hidden — Could Not Match Entered Policy'
              : 'Benefits Hidden — Coverage Status Unknown'
          const body = isInactive
            ? 'The payer returned the verified policy as inactive. Any benefits, deductibles, or copays in the 271 belong to a different plan on file, not the policy that was verified, so they are hidden here to avoid quoting non-applicable coverage.'
            : isMixed
              ? 'The payer returned multiple plans for this member, but we could not match any of them to the policy you entered (group number did not match, and plan name was too generic to fuzzy-match). Benefits in the response may belong to a different plan, so they are hidden to avoid quoting non-applicable coverage.'
              : 'The payer did not return usable plan-status data, so we cannot confirm the benefits in this response apply to the policy you entered.'
          return (
            <div className={`${palette.bg} border-2 ${palette.border} rounded-xl p-6 flex items-start gap-4`}>
              <div className={`p-3 ${palette.iconBg} rounded-full flex-shrink-0`}>
                <palette.Icon className={`w-8 h-8 ${palette.icon}`} />
              </div>
              <div className="flex-1">
                <h3 className={`text-xl font-bold ${palette.heading}`}>{heading}</h3>
                <p className="text-sm text-(--ink-soft) mt-2">{body}</p>
                {(currentCheck.other_active_plans?.length || 0) > 0 ? (
                  <p className="text-sm text-(--ink-soft) mt-2">
                    See the <strong className="text-emerald-400">Other Active Coverage on File</strong> alert
                    above. Re-verify with the new policy details to pull benefits for that plan.
                  </p>
                ) : (
                  <p className="text-sm text-(--ink-soft) mt-2">
                    Re-verify with the patient's current policy details if they have alternate coverage.
                  </p>
                )}
              </div>
            </div>
          )
        })()}

        {/* Financial Summary for YOUR Facility */}
        {!shouldSuppressBenefitDetails(currentCheck) && !noCoverageFound && (
          <>
            <div className="bg-(--surface)/30 rounded-xl border border-(--hairline) p-6">
              <div className="flex items-center gap-3 mb-6">
                <div className="p-2 bg-primary-500/20 rounded-lg">
                  <DollarSign className="w-6 h-6 text-primary-400" />
                </div>
                <div>
                  <h3 className="text-lg font-semibold text-white">Patient's Financial Responsibility</h3>
                  <p className="text-sm text-(--ink-soft)">
                    Based on {hasInNetworkCoverage ? 'IN-NETWORK' : 'OUT-OF-NETWORK'} benefits for rehab services
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
                <div className="bg-(--canvas)/50 rounded-xl p-4 text-center">
                  <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-2">Deductible Remaining</p>
                  <p className="text-2xl font-bold text-white">{formatCurrency(relevantDeductible)}</p>
                  <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(relevantDeductibleTotal)}</p>
                </div>
                <div className="bg-(--canvas)/50 rounded-xl p-4 text-center">
                  <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-2">Out-of-Pocket Max</p>
                  <p className="text-2xl font-bold text-white">{formatCurrency(relevantOOP)}</p>
                  <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(relevantOOPTotal)}</p>
                </div>
                <div className="bg-(--canvas)/50 rounded-xl p-4 text-center">
                  <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-2">Coinsurance</p>
                  <p className="text-2xl font-bold text-primary-400">
                    {saCoinsurance != null ? `${saCoinsurance}%` : relevantCoinsurance != null ? `${relevantCoinsurance}%` : '-'}
                  </p>
                  <p className="text-xs text-(--ink-mute) mt-1">patient pays</p>
                </div>
                <div className="bg-(--canvas)/50 rounded-xl p-4 text-center">
                  <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-2">Copay</p>
                  <p className="text-2xl font-bold text-white">
                    {formatCurrency(saCopay ?? relevantCopay)}
                  </p>
                  <p className="text-xs text-(--ink-mute) mt-1">per visit/day</p>
                </div>
              </div>

              {/* Days/Visits Allowed */}
              {(saInpatientDays != null || saDetoxDays != null || currentCheck.residential_days_remaining != null) && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-4 border-t border-(--hairline)">
                  {saInpatientDays != null && (
                    <div className="flex items-center gap-3 p-3 bg-(--canvas)/30 rounded-lg">
                      <Home className="w-5 h-5 text-emerald-400" />
                      <div>
                        <p className="text-sm text-(--ink-soft)">Inpatient/Residential Days</p>
                        <p className="text-lg font-bold text-white">
                          {saInpatientDays} <span className="text-sm font-normal text-(--ink-soft)">remaining</span>
                          {saInpatientDaysTotal != null && (
                            <span className="text-sm font-normal text-(--ink-mute)"> / {saInpatientDaysTotal} total</span>
                          )}
                        </p>
                      </div>
                    </div>
                  )}
                  {saDetoxDays != null && (
                    <div className="flex items-center gap-3 p-3 bg-(--canvas)/30 rounded-lg">
                      <Pill className="w-5 h-5 text-amber-400" />
                      <div>
                        <p className="text-sm text-(--ink-soft)">Detox Days</p>
                        <p className="text-lg font-bold text-white">
                          {saDetoxDays} <span className="text-sm font-normal text-(--ink-soft)">remaining</span>
                        </p>
                      </div>
                    </div>
                  )}
                  {currentCheck.residential_days_remaining != null && (
                    <div className="flex items-center gap-3 p-3 bg-(--canvas)/30 rounded-lg">
                      <Building2 className="w-5 h-5 text-cyan-400" />
                      <div>
                        <p className="text-sm text-(--ink-soft)">Residential Days</p>
                        <p className="text-lg font-bold text-white">
                          {currentCheck.residential_days_remaining} <span className="text-sm font-normal text-(--ink-soft)">remaining</span>
                        </p>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Prior Authorization */}
            {currentCheck.prior_auth_required && (
              <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-4 flex items-center gap-4">
                <AlertCircle className="w-8 h-8 text-amber-400 flex-shrink-0" />
                <div className="flex-1">
                  <h4 className="font-semibold text-amber-400">Prior Authorization Required</h4>
                  <p className="text-sm text-(--ink-soft)">
                    Contact the insurance company before admission to obtain pre-authorization.
                  </p>
                </div>
                {currentCheck.prior_auth_phone && (
                  <div className="text-right">
                    <p className="text-xs text-(--ink-soft)">Auth Phone</p>
                    <p className="font-medium text-white">{currentCheck.prior_auth_phone}</p>
                  </div>
                )}
              </div>
            )}

            {/* Carve-out Info */}
            {(currentCheck.sa_carveout_name || currentCheck.mh_carveout_name) && (
              <div className="bg-cyan-500/10 border border-cyan-500/30 rounded-xl p-4">
                <div className="flex items-center gap-3 mb-3">
                  <Info className="w-5 h-5 text-cyan-400" />
                  <h4 className="font-semibold text-cyan-400">Behavioral Health Carve-Out</h4>
                </div>
                <p className="text-sm text-(--ink-soft) mb-3">
                  Mental health and substance abuse benefits are managed by a separate company:
                </p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {currentCheck.sa_carveout_name && (
                    <div className="bg-(--canvas)/50 p-3 rounded-lg">
                      <p className="text-xs text-(--ink-mute)">Substance Abuse Administrator</p>
                      <p className="font-medium text-white">{currentCheck.sa_carveout_name}</p>
                      {currentCheck.sa_carveout_phone && (
                        <p className="text-sm text-primary-400">{currentCheck.sa_carveout_phone}</p>
                      )}
                    </div>
                  )}
                  {currentCheck.mh_carveout_name && (
                    <div className="bg-(--canvas)/50 p-3 rounded-lg">
                      <p className="text-xs text-(--ink-mute)">Mental Health Administrator</p>
                      <p className="font-medium text-white">{currentCheck.mh_carveout_name}</p>
                      {currentCheck.mh_carveout_phone && (
                        <p className="text-sm text-primary-400">{currentCheck.mh_carveout_phone}</p>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Cost Estimation Calculator */}
            {facilityServices.length > 0 && (
              <div className="bg-gradient-to-br from-green-500/10 to-emerald-500/5 rounded-xl border-2 border-green-500/30 p-6">
                <div className="flex items-center gap-3 mb-6">
                  <div className="p-3 bg-green-500/20 rounded-xl">
                    <DollarSign className="w-7 h-7 text-green-400" />
                  </div>
                  <div>
                    <h3 className="text-xl font-bold text-white">Estimated Patient Cost</h3>
                    <p className="text-sm text-(--ink-soft)">
                      Based on your facility rates and patient's {hasInNetworkCoverage ? 'in-network' : 'out-of-network'} benefits
                    </p>
                  </div>
                </div>

                <div className="space-y-4">
                  {facilityServices.map((service) => {
                    const stayDays = service.typical_stay_days || 30
                    const totalCost = service.daily_rate * stayDays

                    // Calculate patient responsibility
                    const deductibleRemaining = relevantDeductible || 0
                    const coinsurancePercent = (saCoinsurance ?? relevantCoinsurance ?? 20) / 100
                    const oopMax = relevantOOP || 999999

                    // Patient pays deductible first
                    const deductiblePortion = Math.min(deductibleRemaining, totalCost)
                    const afterDeductible = totalCost - deductiblePortion

                    // Then coinsurance on the rest
                    const coinsurancePortion = afterDeductible * coinsurancePercent

                    // Total patient responsibility (capped at OOP max)
                    let patientTotal = deductiblePortion + coinsurancePortion
                    const oopCapApplied = patientTotal > oopMax
                    if (oopCapApplied) patientTotal = oopMax

                    const insurancePays = totalCost - patientTotal

                    return (
                      <div key={service.id} className="bg-(--canvas)/50 rounded-xl p-4 border border-(--hairline)">
                        <div className="flex items-center justify-between mb-4">
                          <div>
                            <h4 className="font-semibold text-white">{service.service_name}</h4>
                            <p className="text-sm text-(--ink-soft)">
                              {stayDays} days @ ${service.daily_rate.toLocaleString()}/day
                            </p>
                          </div>
                          <div className="text-right">
                            <p className="text-sm text-(--ink-soft)">Total Treatment Cost</p>
                            <p className="text-2xl font-bold text-white">${totalCost.toLocaleString()}</p>
                          </div>
                        </div>

                        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
                          <div className="bg-(--surface-2) rounded-lg p-3 text-center">
                            <p className="text-xs text-(--ink-mute) mb-1">Deductible</p>
                            <p className="text-lg font-semibold text-amber-400">${deductiblePortion.toLocaleString()}</p>
                          </div>
                          <div className="bg-(--surface-2) rounded-lg p-3 text-center">
                            <p className="text-xs text-(--ink-mute) mb-1">Coinsurance ({Math.round(coinsurancePercent * 100)}%)</p>
                            <p className="text-lg font-semibold text-amber-400">${Math.round(coinsurancePortion).toLocaleString()}</p>
                          </div>
                          <div className="bg-(--surface-2) rounded-lg p-3 text-center">
                            <p className="text-xs text-(--ink-mute) mb-1">Insurance Pays</p>
                            <p className="text-lg font-semibold text-emerald-400">${Math.round(insurancePays).toLocaleString()}</p>
                          </div>
                          <div className="bg-green-500/20 rounded-lg p-3 text-center border border-green-500/30">
                            <p className="text-xs text-green-300 mb-1">Patient Pays</p>
                            <p className="text-2xl font-bold text-green-400">${Math.round(patientTotal).toLocaleString()}</p>
                          </div>
                        </div>

                        {oopCapApplied && (
                          <div className="flex items-center gap-2 text-sm text-emerald-400 bg-emerald-500/10 rounded-lg px-3 py-2">
                            <CheckCircle className="w-4 h-4" />
                            <span>Out-of-pocket maximum applied - patient costs capped at ${oopMax.toLocaleString()}</span>
                          </div>
                        )}

                        {/* Visual breakdown bar */}
                        <div className="mt-4">
                          <div className="flex h-3 rounded-full overflow-hidden bg-(--surface-2)">
                            <div
                              className="bg-emerald-500"
                              style={{ width: `${(insurancePays / totalCost) * 100}%` }}
                              title={`Insurance: $${Math.round(insurancePays).toLocaleString()}`}
                            />
                            <div
                              className="bg-amber-500"
                              style={{ width: `${(patientTotal / totalCost) * 100}%` }}
                              title={`Patient: $${Math.round(patientTotal).toLocaleString()}`}
                            />
                          </div>
                          <div className="flex justify-between mt-1 text-xs">
                            <span className="text-emerald-400">Insurance: {Math.round((insurancePays / totalCost) * 100)}%</span>
                            <span className="text-amber-400">Patient: {Math.round((patientTotal / totalCost) * 100)}%</span>
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>

                <p className="text-xs text-(--ink-mute) mt-4 text-center">
                  * Estimates based on current benefit information. Actual costs may vary based on authorization, medical necessity, and final billing.
                </p>
              </div>
            )}

            {/* No rates configured prompt */}
            {facilityServices.length === 0 && (
              <div className="bg-(--surface)/30 rounded-xl border border-(--hairline) p-6 text-center">
                <DollarSign className="w-12 h-12 text-(--ink-mute) mx-auto mb-3" />
                <h4 className="font-medium text-white mb-2">Cost Estimation Available</h4>
                <p className="text-sm text-(--ink-soft) mb-4">
                  Configure your facility's daily service rates in Settings to see estimated patient costs based on their insurance benefits.
                </p>
                <button
                  onClick={() => navigate('/settings')}
                  className="px-4 py-2 bg-primary-500/20 text-primary-400 rounded-lg hover:bg-primary-500/30 transition-colors text-sm"
                >
                  Configure Service Rates
                </button>
              </div>
            )}
          </>
        )}

        {/* Rehab-Specific Benefits Found — suppressed when entered policy is
            inactive; those benefits belong to a different plan. */}
        {!shouldSuppressBenefitDetails(currentCheck) && (
        <div className="bg-(--surface)/30 rounded-xl border border-(--hairline) overflow-hidden">
          <div className="px-4 py-3 border-b border-(--hairline) bg-(--surface-2) flex items-center justify-between">
            <h4 className="text-sm font-medium text-(--ink-soft)">
              Substance Abuse & Rehab Benefits ({rehabBenefits.length} found)
            </h4>
            {hasInNetworkCoverage && (
              <span className="text-xs px-2 py-1 bg-emerald-500/20 text-emerald-400 rounded">
                {inNetworkRehabBenefits.length} In-Network
              </span>
            )}
          </div>
          {rehabBenefits.length > 0 ? (
            <div className="divide-y divide-(--hairline)">
              {rehabBenefits.slice(0, 10).map((benefit, idx) => (
                <div key={idx} className="p-4 hover:bg-(--surface-2)/30 transition-colors">
                  <div className="flex items-start justify-between">
                    <div className="flex-1">
                      <div className="flex items-center gap-2">
                        <span className={`w-2 h-2 rounded-full ${benefit.is_in_network ? 'bg-emerald-400' : 'bg-amber-400'}`} />
                        <span className="font-medium text-white">{benefit.name || 'Benefit'}</span>
                        <span className={`text-xs px-2 py-0.5 rounded ${
                          benefit.is_in_network ? 'bg-emerald-500/20 text-emerald-400' : 'bg-amber-500/20 text-amber-400'
                        }`}>
                          {benefit.is_in_network ? 'In-Network' : 'Out-of-Network'}
                        </span>
                      </div>
                      {benefit.service_types && (
                        <p className="text-xs text-(--ink-mute) mt-1">
                          {benefit.service_types.slice(0, 3).join(', ')}
                        </p>
                      )}
                    </div>
                    <div className="text-right">
                      {benefit.benefit_amount != null && (
                        <p className="font-bold text-white">{formatCurrency(benefit.benefit_amount)}</p>
                      )}
                      {benefit.benefit_percent != null && (
                        <p className="font-bold text-primary-400">{benefit.benefit_percent}%</p>
                      )}
                      {benefit.benefit_quantity != null && (
                        <p className="text-sm text-(--ink-soft)">
                          {benefit.benefit_quantity} {benefit.benefit_quantity_qualifier_name || benefit.time_qualifier || ''}
                        </p>
                      )}
                      {benefit.coverage_level && (
                        <p className="text-xs text-(--ink-mute)">{benefit.coverage_level}</p>
                      )}
                    </div>
                  </div>
                </div>
              ))}
              {rehabBenefits.length > 10 && (
                <div className="p-3 text-center text-sm text-(--ink-soft)">
                  + {rehabBenefits.length - 10} more benefits. See In-Network/Out-of-Network tabs for full details.
                </div>
              )}
            </div>
          ) : (
            <div className="p-8 text-center">
              <AlertCircle className="w-12 h-12 text-(--ink-mute) mx-auto mb-3" />
              <p className="text-(--ink-soft)">No substance abuse or rehab-specific benefits found in this response.</p>
              <p className="text-sm text-(--ink-mute) mt-1">Check the In-Network or Out-of-Network tabs for all benefits.</p>
            </div>
          )}
        </div>
        )}

        {/* Quick Actions — also suppressed when entered policy is inactive,
            since the destinations show benefit detail that doesn't apply. */}
        {!shouldSuppressBenefitDetails(currentCheck) && (
        <div className="flex flex-wrap gap-3">
          <button
            onClick={() => setActiveTab('in_network')}
            className="px-4 py-2 bg-emerald-500/20 text-emerald-400 rounded-lg hover:bg-emerald-500/30 transition-colors text-sm"
          >
            View All In-Network Benefits
          </button>
          <button
            onClick={() => setActiveTab('out_network')}
            className="px-4 py-2 bg-amber-500/20 text-amber-400 rounded-lg hover:bg-amber-500/30 transition-colors text-sm"
          >
            View All Out-of-Network Benefits
          </button>
          <button
            onClick={() => setActiveTab('details')}
            className="px-4 py-2 bg-(--surface-2) text-(--ink-soft) rounded-lg hover:bg-(--surface-3) transition-colors text-sm"
          >
            View Full VOB Details
          </button>
        </div>
        )}
      </div>
    )
  }

  // VOB Details Tab Content
  const renderVOBDetailsTab = () => {
    if (!currentCheck) return null

    // Entered policy matched as Inactive — see ClickUp 86e12jq67 follow-up.
    // The benefits in the 271 belong to a different plan; don't show them here.
    if (shouldSuppressBenefitDetails(currentCheck)) return renderInactivePolicyState()

    // Determine facility network status from benefits. Use the same filter as the
    // Summary tab so a BCBS BlueCard response with MH-tagged OON benefits is counted.
    const behavioralHealthBenefits = filterBehavioralHealthBenefits(
      currentCheck.benefits,
      currentCheck.service_codes_used || [],
    )

    const inNetworkBenefits = behavioralHealthBenefits.filter(b => b.is_in_network === true)
    const outOfNetworkBenefits = behavioralHealthBenefits.filter(b => b.is_in_network === false)

    const hasInNetworkCoverage = inNetworkBenefits.length > 0
    const hasOutOfNetworkOnly = outOfNetworkBenefits.length > 0 && inNetworkBenefits.length === 0
    const networkStatusUnknown = behavioralHealthBenefits.length === 0

    return (
      <div className="p-6 space-y-6">
        {/* Facility Network Status Banner */}
        {currentCheck.status === 'completed' && (
          <div className={`p-4 rounded-lg border-2 ${
            networkStatusUnknown
              ? 'bg-gray-500/10 border-gray-500/30'
              : hasInNetworkCoverage
                ? 'bg-emerald-500/10 border-emerald-500/30'
                : 'bg-amber-500/10 border-amber-500/30'
          }`}>
            <div className="flex items-center gap-4">
              <div className={`p-3 rounded-full ${
                networkStatusUnknown
                  ? 'bg-gray-500/20'
                  : hasInNetworkCoverage
                    ? 'bg-emerald-500/20'
                    : 'bg-amber-500/20'
              }`}>
                {networkStatusUnknown ? (
                  <AlertCircle className="w-8 h-8 text-(--ink-soft)" />
                ) : hasInNetworkCoverage ? (
                  <CheckCircle className="w-8 h-8 text-emerald-400" />
                ) : (
                  <AlertCircle className="w-8 h-8 text-amber-400" />
                )}
              </div>
              <div className="flex-1">
                <h3 className={`text-xl font-bold ${
                  networkStatusUnknown
                    ? 'text-(--ink-soft)'
                    : hasInNetworkCoverage
                      ? 'text-emerald-400'
                      : 'text-amber-400'
                }`}>
                  {networkStatusUnknown
                    ? 'Network Status Unknown'
                    : hasInNetworkCoverage
                      ? 'IN-NETWORK Coverage Available'
                      : 'OUT-OF-NETWORK Only'}
                </h3>
                <p className="text-sm text-(--ink-soft) mt-1">
                  {networkStatusUnknown
                    ? 'Unable to determine network status for substance abuse services. Check detailed benefits below.'
                    : hasInNetworkCoverage
                      ? `This patient has ${inNetworkBenefits.length} in-network benefit(s) for substance abuse/rehab services at your facility.`
                      : hasOutOfNetworkOnly
                        ? `This patient only has out-of-network coverage for substance abuse services. Higher out-of-pocket costs may apply.`
                        : 'Review the detailed benefits below for coverage information.'}
                </p>
              </div>
              <div className="text-right">
                <div className="text-sm text-(--ink-soft)">Coverage Status</div>
                {(() => {
                  const { label, textColor } = getCoverageStatusUI(currentCheck)
                  return <div className={`text-lg font-bold ${textColor}`}>{label}</div>
                })()}
              </div>
            </div>
            {hasInNetworkCoverage && outOfNetworkBenefits.length > 0 && (
              <div className="mt-3 pt-3 border-t border-emerald-500/20 text-sm text-(--ink-soft)">
                <span className="text-emerald-400 font-medium">{inNetworkBenefits.length}</span> in-network benefits + <span className="text-amber-400 font-medium">{outOfNetworkBenefits.length}</span> out-of-network benefits found
              </div>
            )}
          </div>
        )}

        {/* Two Column Layout */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Left Column - Patient Info */}
          <div className="space-y-4">
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Name</span>
              <div className="flex items-center gap-2">
                <span className="text-white font-medium uppercase">
                  {currentCheck.dependent_name
                    || `${currentCheck.patient_first_name || ''} ${currentCheck.patient_last_name || ''}`.trim()
                    || currentCheck.subscriber_name
                    || '—'}
                </span>
                <button onClick={() => copyField('name', currentCheck.dependent_name
                  || `${currentCheck.patient_first_name || ''} ${currentCheck.patient_last_name || ''}`.trim()
                  || currentCheck.subscriber_name
                  || '')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'name' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Date of Birth</span>
              <div className="flex items-center gap-2">
                <span className="text-white">
                  {(currentCheck.patient_dob || currentCheck.subscriber_dob_from_response)
                    ? formatDate(currentCheck.patient_dob || currentCheck.subscriber_dob_from_response || '')
                    : '-'}
                </span>
                <button onClick={() => copyField('dob', (currentCheck.patient_dob || currentCheck.subscriber_dob_from_response) ? formatDate(currentCheck.patient_dob || currentCheck.subscriber_dob_from_response || '') : '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'dob' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Age</span>
              <div className="flex items-center gap-2">
                <span className="text-white">{calculateAge(currentCheck.patient_dob || currentCheck.subscriber_dob_from_response)}</span>
                <button onClick={() => copyField('age', String(calculateAge(currentCheck.patient_dob || currentCheck.subscriber_dob_from_response)))} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'age' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Gender</span>
              <div className="flex items-center gap-2">
                <span className="text-white">
                  {(currentCheck.subscriber_gender_from_response || currentCheck.patient_gender) === 'M' ? 'Male' :
                   (currentCheck.subscriber_gender_from_response || currentCheck.patient_gender) === 'F' ? 'Female' : '-'}
                </span>
                <button onClick={() => copyField('gender', (currentCheck.subscriber_gender_from_response || currentCheck.patient_gender) === 'M' ? 'Male' : (currentCheck.subscriber_gender_from_response || currentCheck.patient_gender) === 'F' ? 'Female' : '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'gender' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            {currentCheck.subscriber_address && (
              <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                <span className="text-(--ink-soft)">Address</span>
                <div className="flex items-center gap-2">
                  <span className="text-white text-right text-sm">
                    {currentCheck.subscriber_address.line1 && <div>{currentCheck.subscriber_address.line1}</div>}
                    {currentCheck.subscriber_address.city && (
                      <div>{currentCheck.subscriber_address.city}, {currentCheck.subscriber_address.state} {currentCheck.subscriber_address.zip}</div>
                    )}
                  </span>
                  <button onClick={() => copyField('address', [currentCheck.subscriber_address?.line1, currentCheck.subscriber_address?.city ? `${currentCheck.subscriber_address.city}, ${currentCheck.subscriber_address.state} ${currentCheck.subscriber_address.zip}` : ''].filter(Boolean).join('\n'))} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                    {copiedField === 'address' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Right Column - Insurance Info */}
          <div className="space-y-4">
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Insurance Company</span>
              <div className="flex items-center gap-2">
                <span className="text-white">{currentCheck.administered_by_name || currentCheck.payer_name_from_response || currentCheck.payer_name || '-'}</span>
                <button onClick={() => copyField('insurance', currentCheck.administered_by_name || currentCheck.payer_name_from_response || currentCheck.payer_name || '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'insurance' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Member ID</span>
              <div className="flex items-center gap-2">
                <span className="text-white">{currentCheck.subscriber_member_id || currentCheck.member_id || '-'}</span>
                <button onClick={() => copyField('memberId', currentCheck.subscriber_member_id || currentCheck.member_id || '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'memberId' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Group Number</span>
              <div className="flex items-center gap-2">
                <span className="text-white">{currentCheck.group_number_from_response || currentCheck.subscriber_group_number || currentCheck.group_number || '-'}</span>
                <button onClick={() => copyField('groupNumber', currentCheck.group_number_from_response || currentCheck.subscriber_group_number || currentCheck.group_number || '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'groupNumber' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            {currentCheck.group_name && (
              <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                <span className="text-(--ink-soft)">Group Name</span>
                <div className="flex items-center gap-2">
                  <span className="text-white">{currentCheck.group_name}</span>
                  <button onClick={() => copyField('groupName', currentCheck.group_name || '')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                    {copiedField === 'groupName' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>
            )}
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">Subscriber Relation</span>
              <div className="flex items-center gap-2">
                <span className="text-white">{currentCheck.dependent_relationship || currentCheck.subscriber_relationship || 'Self'}</span>
                <button onClick={() => copyField('subRelation', currentCheck.dependent_relationship || currentCheck.subscriber_relationship || 'Self')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'subRelation' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
            {currentCheck.payer_contact_info?.phone && (
              <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                <span className="text-(--ink-soft)">Payer Phone</span>
                <div className="flex items-center gap-2">
                  <span className="text-white">{currentCheck.payer_contact_info.phone}</span>
                  <button onClick={() => copyField('payerPhone', currentCheck.payer_contact_info?.phone || '')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                    {copiedField === 'payerPhone' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                  </button>
                </div>
              </div>
            )}
            <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
              <span className="text-(--ink-soft)">As of Date</span>
              <div className="flex items-center gap-2">
                <span className="text-white">{formatDate(currentCheck.created_at)}</span>
                <button onClick={() => copyField('asOfDate', formatDate(currentCheck.created_at))} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                  {copiedField === 'asOfDate' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Coverage Information Section */}
        <div className="mt-8">
          <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-emerald-500 flex items-center gap-2">
            <Shield className="w-5 h-5 text-emerald-400" />
            Coverage Information
          </h3>
          <div className="bg-(--surface)/30 p-4 rounded-b-lg">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="space-y-4">
                <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Coverage</span>
                  <div className="flex items-center gap-2">
                    {(() => {
                      const { label, textColor } = getCoverageStatusUI(currentCheck)
                      return (
                        <>
                          <span className={`font-medium ${textColor}`}>{label}</span>
                          <button onClick={() => copyField('coverage', label)} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                            {copiedField === 'coverage' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                          </button>
                        </>
                      )
                    })()}
                  </div>
                </div>
                <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Plan Name</span>
                  <div className="flex items-center gap-2">
                    <span className="text-white">{currentCheck.plan_name || '-'}</span>
                    <button onClick={() => copyField('planName', currentCheck.plan_name || '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                      {copiedField === 'planName' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
                <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Plan Type</span>
                  <div className="flex items-center gap-2">
                    <span className="text-white">{currentCheck.plan_type || '-'}</span>
                    <button onClick={() => copyField('planType', currentCheck.plan_type || '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                      {copiedField === 'planType' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
                {currentCheck.plan_network_description && (
                  <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Network</span>
                    <div className="flex items-center gap-2">
                      <span className="text-white">{currentCheck.plan_network_description}</span>
                      <button onClick={() => copyField('network', currentCheck.plan_network_description || '')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                        {copiedField === 'network' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
                <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Plan Start</span>
                  <div className="flex items-center gap-2">
                    <span className="text-white">
                      {currentCheck.plan_begin_date ? formatDate(currentCheck.plan_begin_date) : '-'}
                    </span>
                    <button onClick={() => copyField('planStart', currentCheck.plan_begin_date ? formatDate(currentCheck.plan_begin_date) : '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                      {copiedField === 'planStart' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
                {currentCheck.plan_end_date && (
                  <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Plan End</span>
                    <div className="flex items-center gap-2">
                      <span className="text-white">{formatDate(currentCheck.plan_end_date)}</span>
                      <button onClick={() => copyField('planEnd', formatDate(currentCheck.plan_end_date || ''))} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                        {copiedField === 'planEnd' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
              </div>

              <div className="space-y-4">
                <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Prior Auth Required</span>
                  <div className="flex items-center gap-2">
                    <span className={`font-medium ${currentCheck.prior_auth_required ? 'text-amber-400' : 'text-emerald-400'}`}>
                      {currentCheck.prior_auth_required ? 'Yes' : 'No'}
                    </span>
                    <button onClick={() => copyField('priorAuth', currentCheck.prior_auth_required ? 'Yes' : 'No')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                      {copiedField === 'priorAuth' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
                {currentCheck.prior_auth_phone && (
                  <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Prior Auth Phone</span>
                    <div className="flex items-center gap-2">
                      <span className="text-white">{currentCheck.prior_auth_phone}</span>
                      <button onClick={() => copyField('priorAuthPhone', currentCheck.prior_auth_phone || '')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                        {copiedField === 'priorAuthPhone' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
                <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Referral Required</span>
                  <div className="flex items-center gap-2">
                    <span className={`font-medium ${currentCheck.referral_required ? 'text-amber-400' : 'text-emerald-400'}`}>
                      {currentCheck.referral_required ? 'Yes' : 'No'}
                    </span>
                    <button onClick={() => copyField('referral', currentCheck.referral_required ? 'Yes' : 'No')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                      {copiedField === 'referral' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
                <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Reference Number</span>
                  <div className="flex items-center gap-2">
                    <span className="text-white text-sm">{currentCheck.stedi_eligibility_search_id || '-'}</span>
                    <button onClick={() => copyField('refNumber', currentCheck.stedi_eligibility_search_id || '-')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                      {copiedField === 'refNumber' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>
                {(currentCheck.is_medicare || currentCheck.is_medicaid) && (
                  <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Coverage Type</span>
                    <div className="flex items-center gap-2">
                      <span className="text-cyan-400 font-medium">
                        {currentCheck.is_medicare ? `Medicare ${currentCheck.medicare_part || ''}` : 'Medicaid'}
                      </span>
                      <button onClick={() => copyField('coverageType', currentCheck.is_medicare ? `Medicare ${currentCheck.medicare_part || ''}` : 'Medicaid')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                        {copiedField === 'coverageType' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
                {currentCheck.medicare_mbi && (
                  <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Medicare MBI</span>
                    <div className="flex items-center gap-2">
                      <span className="text-white">{currentCheck.medicare_mbi}</span>
                      <button onClick={() => copyField('medicareMbi', currentCheck.medicare_mbi || '')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                        {copiedField === 'medicareMbi' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
                {currentCheck.medicaid_recipient_id && (
                  <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Medicaid Recipient ID</span>
                    <div className="flex items-center gap-2">
                      <span className="text-white">{currentCheck.medicaid_recipient_id}</span>
                      <button onClick={() => copyField('medicaidId', currentCheck.medicaid_recipient_id || '')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                        {copiedField === 'medicaidId' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
                {currentCheck.is_managed_care && (
                  <div className="flex justify-between items-center py-3 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Managed Care</span>
                    <div className="flex items-center gap-2">
                      <span className="text-cyan-400 font-medium">Yes</span>
                      <button onClick={() => copyField('managedCare', 'Yes')} className="text-(--ink-mute) hover:text-(--ink-soft) transition-colors shrink-0">
                        {copiedField === 'managedCare' ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Carve-outs / Behavioral Health Manager Section */}
        {(currentCheck.mh_carveout_name || currentCheck.sa_carveout_name || currentCheck.pbm_name) && (
          <div className="mt-6">
            <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-purple-500 flex items-center gap-2">
              <Users className="w-5 h-5 text-purple-400" />
              Carve-Out Information
            </h3>
            <div className="bg-(--surface)/30 p-4 rounded-b-lg">
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
                {currentCheck.mh_carveout_name && (
                  <div className="bg-purple-500/10 rounded-lg p-4 border border-purple-500/30">
                    <h4 className="text-purple-400 font-medium mb-2">Mental Health Carve-Out</h4>
                    <p className="text-white font-medium">{currentCheck.mh_carveout_name}</p>
                    {currentCheck.mh_carveout_phone && <p className="text-(--ink-soft) text-sm">{currentCheck.mh_carveout_phone}</p>}
                    {currentCheck.mh_carveout_member_id && <p className="text-(--ink-soft) text-sm">ID: {currentCheck.mh_carveout_member_id}</p>}
                  </div>
                )}
                {currentCheck.sa_carveout_name && (
                  <div className="bg-emerald-500/10 rounded-lg p-4 border border-emerald-500/30">
                    <h4 className="text-emerald-400 font-medium mb-2">Substance Abuse Carve-Out</h4>
                    <p className="text-white font-medium">{currentCheck.sa_carveout_name}</p>
                    {currentCheck.sa_carveout_phone && <p className="text-(--ink-soft) text-sm">{currentCheck.sa_carveout_phone}</p>}
                    {currentCheck.sa_carveout_member_id && <p className="text-(--ink-soft) text-sm">ID: {currentCheck.sa_carveout_member_id}</p>}
                  </div>
                )}
                {currentCheck.pbm_name && (
                  <div className="bg-blue-500/10 rounded-lg p-4 border border-blue-500/30">
                    <h4 className="text-blue-400 font-medium mb-2">Pharmacy Benefit Manager</h4>
                    <p className="text-white font-medium">{currentCheck.pbm_name}</p>
                    {currentCheck.pbm_phone && <p className="text-(--ink-soft) text-sm">{currentCheck.pbm_phone}</p>}
                    {currentCheck.pbm_member_id && <p className="text-(--ink-soft) text-sm">Rx ID: {currentCheck.pbm_member_id}</p>}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Hospital & Facility Copays */}
        {(currentCheck.hospital_inpatient_copay || currentCheck.hospital_outpatient_copay || currentCheck.urgent_care_copay || currentCheck.er_copay) && (
          <div className="mt-6">
            <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-amber-500 flex items-center gap-2">
              <Building2 className="w-5 h-5 text-amber-400" />
              Hospital & Facility Copays
            </h3>
            <div className="bg-(--surface)/30 p-4 rounded-b-lg">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                {currentCheck.hospital_inpatient_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Hospital Inpatient</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.hospital_inpatient_copay)}</p>
                    {currentCheck.hospital_inpatient_coinsurance && <p className="text-xs text-(--ink-mute)">+ {currentCheck.hospital_inpatient_coinsurance}%</p>}
                  </div>
                )}
                {currentCheck.hospital_outpatient_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Hospital Outpatient</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.hospital_outpatient_copay)}</p>
                    {currentCheck.hospital_outpatient_coinsurance && <p className="text-xs text-(--ink-mute)">+ {currentCheck.hospital_outpatient_coinsurance}%</p>}
                  </div>
                )}
                {currentCheck.urgent_care_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Urgent Care</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.urgent_care_copay)}</p>
                  </div>
                )}
                {currentCheck.er_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Emergency Room</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.er_copay)}</p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Pharmacy Benefits */}
        {(currentCheck.rx_generic_copay || currentCheck.rx_brand_copay || currentCheck.pharmacy_deductible) && (
          <div className="mt-6">
            <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-blue-500 flex items-center gap-2">
              <Pill className="w-5 h-5 text-blue-400" />
              Pharmacy Benefits
            </h3>
            <div className="bg-(--surface)/30 p-4 rounded-b-lg">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                {currentCheck.pharmacy_deductible != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Rx Deductible</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.pharmacy_deductible)}</p>
                    {currentCheck.pharmacy_deductible_remaining != null && (
                      <p className="text-xs text-(--ink-mute)">{formatCurrency(currentCheck.pharmacy_deductible_remaining)} remaining</p>
                    )}
                  </div>
                )}
                {currentCheck.rx_generic_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Generic Copay</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.rx_generic_copay)}</p>
                  </div>
                )}
                {currentCheck.rx_brand_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Brand Copay</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.rx_brand_copay)}</p>
                  </div>
                )}
                {currentCheck.rx_specialty_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Specialty Copay</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.rx_specialty_copay)}</p>
                  </div>
                )}
                {currentCheck.rx_mail_order_copay != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Mail Order Copay</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.rx_mail_order_copay)}</p>
                  </div>
                )}
              </div>
              {currentCheck.drug_formulary_number && (
                <div className="mt-4 pt-4 border-t border-(--hairline)">
                  <p className="text-sm text-(--ink-soft)">Drug Formulary Number: <span className="text-white font-medium">{currentCheck.drug_formulary_number}</span></p>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Residential/PHP/IOP Treatment Benefits */}
        {(currentCheck.residential_days_allowed != null || currentCheck.php_days_allowed != null || currentCheck.iop_days_allowed != null) && (
          <div className="mt-6">
            <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-teal-500 flex items-center gap-2">
              <Home className="w-5 h-5 text-teal-400" />
              Treatment Level Benefits
            </h3>
            <div className="bg-(--surface)/30 p-4 rounded-b-lg">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {/* Residential */}
                {(currentCheck.residential_days_allowed != null || currentCheck.residential_days_remaining != null) && (
                  <div className="bg-teal-500/10 rounded-lg p-4 border border-teal-500/30">
                    <h4 className="text-teal-400 font-medium mb-3">Residential Treatment</h4>
                    <div className="space-y-2">
                      <div className="flex justify-between">
                        <span className="text-(--ink-soft) text-sm">Days Remaining</span>
                        <span className="text-white font-medium">{currentCheck.residential_days_remaining ?? '-'}</span>
                      </div>
                      {currentCheck.residential_days_allowed != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Days Allowed</span>
                          <span className="text-white">{currentCheck.residential_days_allowed}</span>
                        </div>
                      )}
                      {currentCheck.residential_days_used != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Days Used</span>
                          <span className="text-teal-400">{currentCheck.residential_days_used}</span>
                        </div>
                      )}
                      {currentCheck.residential_copay != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Copay</span>
                          <span className="text-white">{formatCurrency(currentCheck.residential_copay)}</span>
                        </div>
                      )}
                      {currentCheck.residential_coinsurance != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Coinsurance</span>
                          <span className="text-white">{currentCheck.residential_coinsurance}%</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}
                {/* PHP */}
                {(currentCheck.php_days_allowed != null || currentCheck.php_days_remaining != null) && (
                  <div className="bg-cyan-500/10 rounded-lg p-4 border border-cyan-500/30">
                    <h4 className="text-cyan-400 font-medium mb-3">Partial Hospitalization (PHP)</h4>
                    <div className="space-y-2">
                      <div className="flex justify-between">
                        <span className="text-(--ink-soft) text-sm">Days Remaining</span>
                        <span className="text-white font-medium">{currentCheck.php_days_remaining ?? '-'}</span>
                      </div>
                      {currentCheck.php_days_allowed != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Days Allowed</span>
                          <span className="text-white">{currentCheck.php_days_allowed}</span>
                        </div>
                      )}
                      {currentCheck.php_copay != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Copay</span>
                          <span className="text-white">{formatCurrency(currentCheck.php_copay)}</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}
                {/* IOP */}
                {(currentCheck.iop_days_allowed != null || currentCheck.iop_days_remaining != null) && (
                  <div className="bg-indigo-500/10 rounded-lg p-4 border border-indigo-500/30">
                    <h4 className="text-indigo-400 font-medium mb-3">Intensive Outpatient (IOP)</h4>
                    <div className="space-y-2">
                      <div className="flex justify-between">
                        <span className="text-(--ink-soft) text-sm">Days Remaining</span>
                        <span className="text-white font-medium">{currentCheck.iop_days_remaining ?? '-'}</span>
                      </div>
                      {currentCheck.iop_days_allowed != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Days Allowed</span>
                          <span className="text-white">{currentCheck.iop_days_allowed}</span>
                        </div>
                      )}
                      {currentCheck.iop_copay != null && (
                        <div className="flex justify-between">
                          <span className="text-(--ink-soft) text-sm">Copay</span>
                          <span className="text-white">{formatCurrency(currentCheck.iop_copay)}</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Lifetime & Annual Limits */}
        {(currentCheck.lifetime_max != null || currentCheck.annual_benefit_max != null) && (
          <div className="mt-6">
            <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-rose-500 flex items-center gap-2">
              <DollarSign className="w-5 h-5 text-rose-400" />
              Benefit Limits
            </h3>
            <div className="bg-(--surface)/30 p-4 rounded-b-lg">
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                {currentCheck.lifetime_max != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Lifetime Maximum</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.lifetime_max)}</p>
                    {currentCheck.lifetime_remaining != null && (
                      <p className="text-xs text-rose-400 mt-1">{formatCurrency(currentCheck.lifetime_remaining)} remaining</p>
                    )}
                  </div>
                )}
                {currentCheck.annual_benefit_max != null && (
                  <div className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline)">
                    <p className="text-sm text-(--ink-soft) mb-1">Annual Maximum</p>
                    <p className="text-xl font-bold text-white">{formatCurrency(currentCheck.annual_benefit_max)}</p>
                    {currentCheck.annual_benefit_remaining != null && (
                      <p className="text-xs text-rose-400 mt-1">{formatCurrency(currentCheck.annual_benefit_remaining)} remaining</p>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Coordination of Benefits / Other Insurance */}
        {(currentCheck.cob_indicator || currentCheck.other_insurance_info) && (
          <div className="mt-6">
            <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-orange-500 flex items-center gap-2">
              <Layers className="w-5 h-5 text-orange-400" />
              Coordination of Benefits
            </h3>
            <div className="bg-(--surface)/30 p-4 rounded-b-lg">
              <div className="space-y-4">
                {currentCheck.cob_indicator && (
                  <div className="flex items-center gap-3 p-3 bg-orange-500/10 rounded-lg border border-orange-500/30">
                    <Info className="w-5 h-5 text-orange-400 flex-shrink-0" />
                    <div>
                      <p className="text-sm text-(--ink-soft)">COB Indicator: <span className="text-white font-medium">{currentCheck.cob_indicator}</span></p>
                    </div>
                  </div>
                )}
                {currentCheck.other_insurance_info && (
                  <div className="bg-(--canvas)/50 rounded-lg p-4">
                    <h4 className="text-orange-400 font-medium mb-2">Other Insurance Information</h4>
                    <pre className="text-sm text-(--ink-soft) whitespace-pre-wrap">
                      {typeof currentCheck.other_insurance_info === 'string'
                        ? currentCheck.other_insurance_info
                        : JSON.stringify(currentCheck.other_insurance_info, null, 2)}
                    </pre>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Dependent Information */}
        {currentCheck.dependent_name && (
          <div className="mt-6">
            <h3 className="text-lg font-semibold text-white bg-(--surface) px-4 py-3 rounded-t-lg border-b-2 border-pink-500 flex items-center gap-2">
              <UserCheck className="w-5 h-5 text-pink-400" />
              Dependent Information
            </h3>
            <div className="bg-(--surface)/30 p-4 rounded-b-lg">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div className="flex justify-between py-2 border-b border-(--hairline)">
                  <span className="text-(--ink-soft)">Dependent Name</span>
                  <span className="text-white">{currentCheck.dependent_name}</span>
                </div>
                {currentCheck.dependent_relationship && (
                  <div className="flex justify-between py-2 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Relationship</span>
                    <span className="text-white">{currentCheck.dependent_relationship}</span>
                  </div>
                )}
                {currentCheck.dependent_dob_from_response && (
                  <div className="flex justify-between py-2 border-b border-(--hairline)">
                    <span className="text-(--ink-soft)">Date of Birth</span>
                    <span className="text-white">{formatDate(currentCheck.dependent_dob_from_response)}</span>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Payer Notes */}
        {currentCheck.payer_notes && (
          <div className="mt-6">
            {/* Header */}
            <div className="bg-gradient-to-r from-amber-600/20 to-amber-500/10 rounded-t-xl px-5 py-4 border border-amber-500/20 border-b-0">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="p-2.5 bg-amber-500/20 rounded-lg">
                    <FileText className="w-5 h-5 text-amber-400" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-white">Payer Notes</h3>
                    <p className="text-sm text-(--ink-soft)">Important information from the insurance payer</p>
                  </div>
                </div>
                <div className="flex items-center gap-2 text-sm text-amber-400/80 bg-amber-500/10 px-3 py-1.5 rounded-full">
                  <AlertCircle className="w-4 h-4" />
                  <span>{currentCheck.payer_notes.split('\n').filter(n => n.trim()).length} notes</span>
                </div>
              </div>
            </div>

            {/* Notes Content */}
            <div className="bg-(--surface)/40 rounded-b-xl border border-amber-500/20 border-t-0 p-5">
              <div className="space-y-3 max-h-96 overflow-y-auto pr-2 custom-scrollbar">
                {currentCheck.payer_notes.split('\n').filter(n => n.trim()).map((note, idx) => (
                  <div
                    key={idx}
                    className="flex items-start gap-3 p-3 bg-(--canvas)/50 rounded-lg border border-(--hairline)/50 hover:border-amber-500/30 transition-colors group"
                  >
                    <div className="flex-shrink-0 w-6 h-6 bg-amber-500/10 rounded-full flex items-center justify-center mt-0.5">
                      <span className="text-xs font-medium text-amber-400">{idx + 1}</span>
                    </div>
                    <p className="text-sm text-(--ink-soft) leading-relaxed group-hover:text-gray-200 transition-colors">
                      {note}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    )
  }

  // Benefits Table Component
  const renderBenefitsTable = (benefits: Benefit[], title: string, isOutOfNetwork: boolean = false) => {
    if (benefits.length === 0) {
      return (
        <div className="p-12 text-center">
          <div className={`w-16 h-16 mx-auto mb-4 rounded-full flex items-center justify-center ${
            isOutOfNetwork ? 'bg-red-500/10' : 'bg-emerald-500/10'
          }`}>
            <Shield className={`w-8 h-8 ${isOutOfNetwork ? 'text-red-400/50' : 'text-emerald-400/50'}`} />
          </div>
          <p className="text-(--ink-soft) font-medium">No {title.toLowerCase()} benefits found</p>
          <p className="text-(--ink-mute) text-sm mt-1">Benefits data was not returned by the payer</p>
        </div>
      )
    }

    const accentColor = isOutOfNetwork ? 'red' : 'emerald'

    return (
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr className={`bg-gradient-to-r ${isOutOfNetwork ? 'from-red-500/10 to-transparent' : 'from-emerald-500/10 to-transparent'} border-b border-(--hairline)`}>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Type</th>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Service</th>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Level</th>
              <th className="text-right px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Amount</th>
              <th className="text-right px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">%</th>
              <th className="text-right px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Qty</th>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Period</th>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Setting</th>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Plan/Type</th>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Description</th>
              <th className="text-left px-3 py-3 text-xs font-semibold text-(--ink-soft) uppercase tracking-wider">Contact Info</th>
            </tr>
          </thead>
          <tbody>
            {benefits.map((benefit, idx) => {
              const isRehab = isRehabBenefit(benefit)
              const isMH = isMentalHealthBenefit(benefit)

              return (
              <tr
                key={benefit.id}
                className={`border-b border-(--hairline) hover:bg-(--surface-2)/20 transition-colors ${
                  idx % 2 === 0 ? 'bg-(--canvas)/20' : ''
                } ${isRehab ? 'border-l-2 border-l-amber-500' : isMH ? 'border-l-2 border-l-purple-500' : ''}`}
              >
                <td className="px-3 py-3">
                  <div className="flex items-center gap-2">
                    {isRehab && (
                      <span className="w-2 h-2 rounded-full bg-amber-500" title="Drug/Alcohol Rehab" />
                    )}
                    {isMH && !isRehab && (
                      <span className="w-2 h-2 rounded-full bg-purple-500" title="Mental Health" />
                    )}
                    <span className={`inline-flex items-center px-2 py-1 rounded-md text-xs font-medium border ${
                      benefit.code === '1' ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30' :
                      benefit.code === 'C' ? 'bg-blue-500/15 text-blue-400 border-blue-500/30' :
                      benefit.code === 'G' ? 'bg-purple-500/15 text-purple-400 border-purple-500/30' :
                      benefit.code === 'B' ? 'bg-amber-500/15 text-amber-400 border-amber-500/30' :
                      benefit.code === 'A' ? 'bg-cyan-500/15 text-cyan-400 border-cyan-500/30' :
                      benefit.code === '6' ? 'bg-red-500/15 text-red-400 border-red-500/30' :
                      'bg-gray-500/15 text-(--ink-soft) border-gray-500/30'
                    }`}>
                      {getBenefitTypeName(benefit.code)}
                    </span>
                  </div>
                </td>
                <td className="px-3 py-3">
                  <div className="flex items-center gap-2">
                    <div className="text-sm text-white font-medium">{benefit.name || '-'}</div>
                    {isRehab && (
                      <span className="px-1.5 py-0.5 bg-amber-500/10 text-amber-400 text-[10px] font-medium rounded border border-amber-500/30">
                        REHAB
                      </span>
                    )}
                    {isMH && !isRehab && (
                      <span className="px-1.5 py-0.5 bg-purple-500/10 text-purple-400 text-[10px] font-medium rounded border border-purple-500/30">
                        MH
                      </span>
                    )}
                    {benefit.auth_or_cert_indicator === 'Y' && (
                      <span className="px-1.5 py-0.5 bg-orange-500/10 text-orange-400 text-[10px] font-medium rounded border border-orange-500/30" title="Prior Authorization Required">
                        AUTH
                      </span>
                    )}
                  </div>
                  {benefit.service_types && benefit.service_types.length > 0 && (
                    <div className="text-xs text-(--ink-mute) mt-0.5 max-w-[250px] truncate" title={benefit.service_types.join(', ')}>
                      {benefit.service_types.join(', ')}
                    </div>
                  )}
                  {benefit.additional_info && benefit.additional_info.length > 0 && (
                    <div className="text-xs text-gray-600 mt-1 max-w-[250px] line-clamp-2" title={benefit.additional_info.join(' | ')}>
                      {benefit.additional_info[0]}
                    </div>
                  )}
                </td>
                <td className="px-3 py-3">
                  <span className="text-sm text-(--ink-soft)">{benefit.coverage_level || '-'}</span>
                </td>
                <td className="px-3 py-3 text-right">
                  {benefit.benefit_amount != null ? (
                    <span className="text-sm font-semibold text-white">
                      {formatCurrency(benefit.benefit_amount)}
                    </span>
                  ) : (
                    <span className="text-gray-600">-</span>
                  )}
                </td>
                <td className="px-3 py-3 text-right">
                  {benefit.benefit_percent != null ? (
                    <span className={`text-sm font-semibold text-${accentColor}-400`}>
                      {benefit.benefit_percent}%
                    </span>
                  ) : (
                    <span className="text-gray-600">-</span>
                  )}
                </td>
                <td className="px-3 py-3 text-right">
                  {benefit.benefit_quantity != null ? (
                    <div className="text-right">
                      <span className="text-sm font-semibold text-white">
                        {benefit.benefit_quantity}
                      </span>
                      {benefit.benefit_quantity_qualifier_name && (
                        <span className="text-xs text-(--ink-mute) ml-1">
                          {benefit.benefit_quantity_qualifier_name}
                        </span>
                      )}
                    </div>
                  ) : (
                    <span className="text-gray-600">-</span>
                  )}
                </td>
                <td className="px-3 py-3">
                  <span className="text-sm text-(--ink-soft)">{benefit.time_qualifier || '-'}</span>
                </td>
                <td className="px-3 py-3">
                  {benefit.place_of_service ? (
                    <span className="text-xs text-(--ink-soft)" title={`POS Code: ${benefit.place_of_service_code || '-'}`}>
                      {benefit.place_of_service}
                    </span>
                  ) : (
                    <span className="text-gray-600">-</span>
                  )}
                </td>
                <td className="px-3 py-3">
                  <div className="text-xs">
                    {benefit.plan_coverage && (
                      <div className="text-(--ink-soft)">{benefit.plan_coverage}</div>
                    )}
                    {benefit.insurance_type && (
                      <div className="text-(--ink-mute)">{benefit.insurance_type}</div>
                    )}
                    {!benefit.plan_coverage && !benefit.insurance_type && (
                      <span className="text-gray-600">-</span>
                    )}
                  </div>
                </td>
                <td className="px-3 py-3">
                  <div className="text-xs max-w-[200px]">
                    {benefit.description && (
                      <div className="text-(--ink-soft)" title={benefit.description}>{benefit.description}</div>
                    )}
                    {benefit.message_text && (
                      <div className="text-(--ink-mute) mt-0.5" title={benefit.message_text}>{benefit.message_text}</div>
                    )}
                    {!benefit.description && !benefit.message_text && (
                      <span className="text-gray-600">-</span>
                    )}
                  </div>
                </td>
                <td className="px-3 py-3">
                  <div className="text-xs space-y-0.5">
                    {benefit.entity_name && (
                      <div className="text-(--ink-soft) font-medium">{benefit.entity_name}</div>
                    )}
                    {benefit.entity_contact_name && (
                      <div className="text-(--ink-mute)">{benefit.entity_contact_name}</div>
                    )}
                    {benefit.entity_phone && (
                      <div className="text-emerald-400">
                        <a href={`tel:${benefit.entity_phone}`} className="hover:underline">{benefit.entity_phone}</a>
                      </div>
                    )}
                    {benefit.entity_fax && (
                      <div className="text-(--ink-mute)">Fax: {benefit.entity_fax}</div>
                    )}
                    {benefit.entity_url && (
                      <div className="text-blue-400">
                        <a href={benefit.entity_url.startsWith('http') ? benefit.entity_url : `https://${benefit.entity_url}`} target="_blank" rel="noopener noreferrer" className="hover:underline truncate max-w-[150px] inline-block">{benefit.entity_url}</a>
                      </div>
                    )}
                    {benefit.entity_address && (
                      <div className="text-(--ink-mute)">
                        {benefit.entity_address.address1}
                        {benefit.entity_address.city && `, ${benefit.entity_address.city}`}
                        {benefit.entity_address.state && `, ${benefit.entity_address.state}`}
                        {benefit.entity_address.postalCode && ` ${benefit.entity_address.postalCode}`}
                      </div>
                    )}
                    {benefit.entity_npi && (
                      <div className="text-(--ink-mute)">NPI: {benefit.entity_npi}</div>
                    )}
                    {benefit.entity_taxonomy && (
                      <div className="text-(--ink-mute)">Tax: {benefit.entity_taxonomy}</div>
                    )}
                    {!benefit.entity_name && !benefit.entity_phone && !benefit.entity_fax && !benefit.entity_contact_name && !benefit.entity_address && !benefit.entity_url && !benefit.entity_npi && !benefit.entity_taxonomy && (
                      <span className="text-gray-600">-</span>
                    )}
                  </div>
                </td>
              </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    )
  }

  // Service filter component
  const renderServiceFilter = (isInNetwork: boolean) => {
    const rehabCount = countRehabBenefits(isInNetwork)
    const mhCount = countMHBenefits(isInNetwork)
    const totalBenefits = currentCheck?.benefits?.filter(b => b.is_in_network === isInNetwork).length || 0

    return (
      <div className="mb-6 p-4 bg-(--surface-2) rounded-xl border border-(--hairline)">
        <div className="flex items-center justify-between mb-3">
          <span className="text-sm font-medium text-(--ink-soft)">Filter by Service Type</span>
          {serviceFilter !== 'all' && (
            <button
              onClick={() => setServiceFilter('all')}
              className="text-xs text-emerald-400 hover:text-emerald-300"
            >
              Clear filter
            </button>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            onClick={() => setServiceFilter('all')}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-all ${
              serviceFilter === 'all'
                ? 'bg-emerald-500 text-white shadow-lg shadow-emerald-500/20'
                : 'bg-(--canvas) text-(--ink-soft) hover:text-white border border-(--hairline)'
            }`}
          >
            All Services ({totalBenefits})
          </button>
          <button
            onClick={() => setServiceFilter('rehab')}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-all flex items-center gap-2 ${
              serviceFilter === 'rehab'
                ? 'bg-amber-500 text-white shadow-lg shadow-amber-500/20'
                : 'bg-(--canvas) text-(--ink-soft) hover:text-white border border-(--hairline)'
            }`}
          >
            <Pill className="w-4 h-4" />
            Drug/Alcohol Rehab ({rehabCount})
          </button>
          <button
            onClick={() => setServiceFilter('mental_health')}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-all flex items-center gap-2 ${
              serviceFilter === 'mental_health'
                ? 'bg-purple-500 text-white shadow-lg shadow-purple-500/20'
                : 'bg-(--canvas) text-(--ink-soft) hover:text-white border border-(--hairline)'
            }`}
          >
            <Users className="w-4 h-4" />
            Mental Health ({mhCount})
          </button>
          <button
            onClick={() => setServiceFilter('medical')}
            className={`px-4 py-2 rounded-lg text-sm font-medium transition-all flex items-center gap-2 ${
              serviceFilter === 'medical'
                ? 'bg-blue-500 text-white shadow-lg shadow-blue-500/20'
                : 'bg-(--canvas) text-(--ink-soft) hover:text-white border border-(--hairline)'
            }`}
          >
            <Building2 className="w-4 h-4" />
            Medical/Other
          </button>
        </div>
      </div>
    )
  }

  // In Network Tab Content
  const renderInNetworkTab = () => {
    if (currentCheck && shouldSuppressBenefitDetails(currentCheck)) return renderInactivePolicyState()
    const benefits = getInNetworkBenefits()

    return (
      <div className="p-6">
        {/* Header */}
        <div className="mb-6 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-emerald-500/20 flex items-center justify-center">
              <CheckCircle className="w-5 h-5 text-emerald-400" />
            </div>
            <div>
              <h3 className="text-lg font-semibold text-white">In-Network Benefits</h3>
              <p className="text-sm text-(--ink-mute)">Coverage when using network providers</p>
            </div>
          </div>
          <span className="px-3 py-1 bg-emerald-500/10 text-emerald-400 text-sm font-medium rounded-full border border-emerald-500/30">
            {benefits.length} benefits
          </span>
        </div>

        {/* Service Type Filter */}
        {renderServiceFilter(true)}

        {/* Info note about missing data */}
        {(currentCheck?.coinsurance_percent == null || currentCheck?.copay_amount == null) && (
          <div className="mb-4 p-3 bg-(--surface-2) border border-(--hairline) rounded-lg flex items-start gap-2">
            <Info className="w-4 h-4 text-(--ink-soft) mt-0.5 flex-shrink-0" />
            <p className="text-xs text-(--ink-soft)">
              Fields showing "-" indicate the insurance payer did not return this data in their eligibility response.
              Some payers don't include specific copay/coinsurance in the 271 response.
            </p>
          </div>
        )}

        {/* Individual Summary Cards */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-4">
          <div className="bg-(--surface) rounded-xl p-4 border border-(--hairline) relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-emerald-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Ind. Deductible</p>
            <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.ind_deductible_remaining)}</p>
            <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.ind_deductible_total)} total</p>
            {currentCheck?.ind_deductible_met != null && (
              <p className="text-xs text-emerald-400 mt-0.5">{formatCurrency(currentCheck.ind_deductible_met)} met</p>
            )}
          </div>
          <div className="bg-(--surface) rounded-xl p-4 border border-(--hairline) relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-emerald-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Ind. OOP Max</p>
            <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.ind_oop_remaining)}</p>
            <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.ind_oop_max)} total</p>
            {currentCheck?.ind_oop_met != null && (
              <p className="text-xs text-emerald-400 mt-0.5">{formatCurrency(currentCheck.ind_oop_met)} met</p>
            )}
          </div>
          <div className="bg-(--surface) rounded-xl p-4 border border-(--hairline) relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-cyan-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Coinsurance</p>
            <p className="text-2xl font-bold text-emerald-400">
              {currentCheck?.coinsurance_percent != null ? `${currentCheck.coinsurance_percent}%` : '-'}
            </p>
          </div>
          <div className="bg-(--surface) rounded-xl p-4 border border-(--hairline) relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-cyan-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Copay</p>
            <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.copay_amount)}</p>
          </div>
        </div>

        {/* Family Summary Cards */}
        {(currentCheck?.fam_deductible_total || currentCheck?.fam_oop_max) && (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
            <div className="bg-gradient-to-br from-cyan-500/10 to-transparent rounded-xl p-4 border border-cyan-500/20 relative overflow-hidden">
              <div className="absolute top-0 right-0 w-16 h-16 bg-cyan-500/5 rounded-full -mr-8 -mt-8" />
              <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Fam. Deductible</p>
              <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.fam_deductible_remaining)}</p>
              <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.fam_deductible_total)} total</p>
              {currentCheck?.fam_deductible_met != null && (
                <p className="text-xs text-cyan-400 mt-0.5">{formatCurrency(currentCheck.fam_deductible_met)} met</p>
              )}
            </div>
            <div className="bg-gradient-to-br from-cyan-500/10 to-transparent rounded-xl p-4 border border-cyan-500/20 relative overflow-hidden">
              <div className="absolute top-0 right-0 w-16 h-16 bg-cyan-500/5 rounded-full -mr-8 -mt-8" />
              <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Fam. OOP Max</p>
              <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.fam_oop_remaining)}</p>
              <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.fam_oop_max)} total</p>
              {currentCheck?.fam_oop_met != null && (
                <p className="text-xs text-cyan-400 mt-0.5">{formatCurrency(currentCheck.fam_oop_met)} met</p>
              )}
            </div>
          </div>
        )}

        {/* MH/SA Summary */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
          <div className="bg-gradient-to-br from-purple-500/10 to-transparent rounded-xl p-4 border border-purple-500/20">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-purple-500/20 flex items-center justify-center">
                <Users className="w-4 h-4 text-purple-400" />
              </div>
              <h4 className="text-purple-400 font-semibold">Mental Health</h4>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Copay</span>
                <span className="text-white font-medium">{formatCurrency(currentCheck?.mh_copay)}</span>
              </div>
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Coinsurance</span>
                <span className="text-white font-medium">
                  {currentCheck?.mh_coinsurance_percent != null ? `${currentCheck.mh_coinsurance_percent}%` : '-'}
                </span>
              </div>
              {(currentCheck?.mh_inpatient_days_allowed != null || currentCheck?.mh_inpatient_days_remaining != null) && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Inpatient Days</span>
                  <span className="text-white font-medium">
                    {currentCheck?.mh_inpatient_days_remaining ?? '-'} left
                    {currentCheck?.mh_inpatient_days_allowed != null && (
                      <span className="text-(--ink-mute)"> / {currentCheck.mh_inpatient_days_allowed}</span>
                    )}
                  </span>
                  {currentCheck?.mh_inpatient_days_used != null && (
                    <span className="text-xs text-purple-400 block">{currentCheck.mh_inpatient_days_used} used</span>
                  )}
                </div>
              )}
              {(currentCheck?.mh_outpatient_visits_allowed != null || currentCheck?.mh_outpatient_visits_remaining != null) && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Outpatient Visits</span>
                  <span className="text-white font-medium">
                    {currentCheck?.mh_outpatient_visits_remaining ?? '-'} left
                    {currentCheck?.mh_outpatient_visits_allowed != null && (
                      <span className="text-(--ink-mute)"> / {currentCheck.mh_outpatient_visits_allowed}</span>
                    )}
                  </span>
                  {currentCheck?.mh_outpatient_visits_used != null && (
                    <span className="text-xs text-purple-400 block">{currentCheck.mh_outpatient_visits_used} used</span>
                  )}
                </div>
              )}
            </div>
          </div>
          <div className="bg-gradient-to-br from-emerald-500/10 to-transparent rounded-xl p-4 border border-emerald-500/20">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-emerald-500/20 flex items-center justify-center">
                <Shield className="w-4 h-4 text-emerald-400" />
              </div>
              <h4 className="text-emerald-400 font-semibold">Substance Abuse</h4>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Copay</span>
                <span className="text-white font-medium">{formatCurrency(currentCheck?.sa_copay)}</span>
              </div>
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Coinsurance</span>
                <span className="text-white font-medium">
                  {currentCheck?.sa_coinsurance_percent != null ? `${currentCheck.sa_coinsurance_percent}%` : '-'}
                </span>
              </div>
              {(currentCheck?.sa_inpatient_days_allowed != null || currentCheck?.sa_inpatient_days_remaining != null) && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Inpatient Days</span>
                  <span className="text-white font-medium">
                    {currentCheck?.sa_inpatient_days_remaining ?? '-'} left
                    {currentCheck?.sa_inpatient_days_allowed != null && (
                      <span className="text-(--ink-mute)"> / {currentCheck.sa_inpatient_days_allowed}</span>
                    )}
                  </span>
                  {currentCheck?.sa_inpatient_days_used != null && (
                    <span className="text-xs text-emerald-400 block">{currentCheck.sa_inpatient_days_used} used</span>
                  )}
                </div>
              )}
              {(currentCheck?.sa_detox_days_allowed != null || currentCheck?.sa_detox_days_remaining != null) && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Detox Days</span>
                  <span className="text-white font-medium">
                    {currentCheck?.sa_detox_days_remaining ?? '-'} left
                    {currentCheck?.sa_detox_days_allowed != null && (
                      <span className="text-(--ink-mute)"> / {currentCheck.sa_detox_days_allowed}</span>
                    )}
                  </span>
                  {currentCheck?.sa_detox_days_used != null && (
                    <span className="text-xs text-emerald-400 block">{currentCheck.sa_detox_days_used} used</span>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Benefits Table */}
        <div className="bg-(--surface)/30 rounded-xl border border-(--hairline) overflow-hidden">
          <div className="px-4 py-3 border-b border-(--hairline) bg-(--surface-2)">
            <h4 className="text-sm font-medium text-(--ink-soft)">Detailed Benefits Breakdown</h4>
          </div>
          {renderBenefitsTable(benefits, 'In-Network', false)}
        </div>
      </div>
    )
  }

  // Out of Network Tab Content
  const renderOutOfNetworkTab = () => {
    if (currentCheck && shouldSuppressBenefitDetails(currentCheck)) return renderInactivePolicyState()
    const benefits = getOutOfNetworkBenefits()

    return (
      <div className="p-6">
        {/* Header */}
        <div className="mb-6 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-red-500/20 flex items-center justify-center">
              <AlertCircle className="w-5 h-5 text-red-400" />
            </div>
            <div>
              <h3 className="text-lg font-semibold text-white">Out-of-Network Benefits</h3>
              <p className="text-sm text-(--ink-mute)">Coverage when using non-network providers</p>
            </div>
          </div>
          <span className="px-3 py-1 bg-red-500/10 text-red-400 text-sm font-medium rounded-full border border-red-500/30">
            {benefits.length} benefits
          </span>
        </div>

        {/* Service Type Filter */}
        {renderServiceFilter(false)}

        {/* Info note about missing data */}
        {(currentCheck?.coinsurance_oon_percent == null || currentCheck?.copay_oon_amount == null) && (
          <div className="mb-4 p-3 bg-(--surface-2) border border-(--hairline) rounded-lg flex items-start gap-2">
            <Info className="w-4 h-4 text-(--ink-soft) mt-0.5 flex-shrink-0" />
            <p className="text-xs text-(--ink-soft)">
              Fields showing "-" indicate the insurance payer did not return this data in their response.
              OON copay/coinsurance details may need to be obtained by calling the payer directly or reviewing plan documents.
            </p>
          </div>
        )}

        {/* Individual OON Summary */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
          <div className="bg-gradient-to-br from-red-500/10 to-transparent rounded-xl p-4 border border-red-500/20 relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-red-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Ind. Deductible</p>
            <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.ind_deductible_oon_remaining)}</p>
            <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.ind_deductible_oon_total)} total</p>
            {currentCheck?.ind_deductible_oon_met != null && (
              <p className="text-xs text-emerald-400 mt-0.5">{formatCurrency(currentCheck.ind_deductible_oon_met)} met</p>
            )}
          </div>
          <div className="bg-gradient-to-br from-red-500/10 to-transparent rounded-xl p-4 border border-red-500/20 relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-red-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Ind. OOP Max</p>
            <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.ind_oop_oon_remaining)}</p>
            <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.ind_oop_oon_max)} total</p>
            {currentCheck?.ind_oop_oon_met != null && (
              <p className="text-xs text-emerald-400 mt-0.5">{formatCurrency(currentCheck.ind_oop_oon_met)} met</p>
            )}
          </div>
          <div className="bg-gradient-to-br from-red-500/10 to-transparent rounded-xl p-4 border border-red-500/20 relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-red-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Coinsurance</p>
            <p className="text-2xl font-bold text-red-400">
              {currentCheck?.coinsurance_oon_percent != null ? `${currentCheck.coinsurance_oon_percent}%` : '-'}
            </p>
          </div>
          <div className="bg-gradient-to-br from-red-500/10 to-transparent rounded-xl p-4 border border-red-500/20 relative overflow-hidden">
            <div className="absolute top-0 right-0 w-16 h-16 bg-red-500/5 rounded-full -mr-8 -mt-8" />
            <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Copay</p>
            <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.copay_oon_amount)}</p>
          </div>
        </div>

        {/* Family OON Summary */}
        {(currentCheck?.fam_deductible_oon_total || currentCheck?.fam_oop_oon_max) && (
          <div className="grid grid-cols-2 gap-4 mb-6">
            <div className="bg-gradient-to-br from-orange-500/10 to-transparent rounded-xl p-4 border border-orange-500/20 relative overflow-hidden">
              <div className="absolute top-0 right-0 w-16 h-16 bg-orange-500/5 rounded-full -mr-8 -mt-8" />
              <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Family Deductible</p>
              <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.fam_deductible_oon_remaining)}</p>
              <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.fam_deductible_oon_total)} total</p>
              {currentCheck?.fam_deductible_oon_met != null && (
                <p className="text-xs text-cyan-400 mt-0.5">{formatCurrency(currentCheck.fam_deductible_oon_met)} met</p>
              )}
            </div>
            <div className="bg-gradient-to-br from-orange-500/10 to-transparent rounded-xl p-4 border border-orange-500/20 relative overflow-hidden">
              <div className="absolute top-0 right-0 w-16 h-16 bg-orange-500/5 rounded-full -mr-8 -mt-8" />
              <p className="text-xs text-(--ink-mute) uppercase tracking-wide mb-1">Family OOP Max</p>
              <p className="text-2xl font-bold text-white">{formatCurrency(currentCheck?.fam_oop_oon_remaining)}</p>
              <p className="text-xs text-(--ink-mute) mt-1">of {formatCurrency(currentCheck?.fam_oop_oon_max)} total</p>
              {currentCheck?.fam_oop_oon_met != null && (
                <p className="text-xs text-cyan-400 mt-0.5">{formatCurrency(currentCheck.fam_oop_oon_met)} met</p>
              )}
            </div>
          </div>
        )}

        {/* MH/SA OON Summary */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
          <div className="bg-gradient-to-br from-purple-500/10 to-transparent rounded-xl p-4 border border-purple-500/20">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-purple-500/20 flex items-center justify-center">
                <Users className="w-4 h-4 text-purple-400" />
              </div>
              <h4 className="text-purple-400 font-semibold">Mental Health (OON)</h4>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Copay</span>
                <span className="text-white font-medium">{formatCurrency(currentCheck?.mh_copay_oon)}</span>
              </div>
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Coinsurance</span>
                <span className="text-white font-medium">
                  {currentCheck?.mh_coinsurance_oon_percent != null ? `${currentCheck.mh_coinsurance_oon_percent}%` : '-'}
                </span>
              </div>
              {(currentCheck?.mh_inpatient_days_oon_allowed || currentCheck?.mh_inpatient_days_oon_remaining) && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Inpatient Days</span>
                  <span className="text-white font-medium">{currentCheck?.mh_inpatient_days_oon_remaining ?? '-'} left</span>
                </div>
              )}
              {currentCheck?.mh_outpatient_visits_oon_remaining && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Outpatient Visits</span>
                  <span className="text-white font-medium">{currentCheck?.mh_outpatient_visits_oon_remaining} left</span>
                </div>
              )}
            </div>
          </div>
          <div className="bg-gradient-to-br from-emerald-500/10 to-transparent rounded-xl p-4 border border-emerald-500/20">
            <div className="flex items-center gap-2 mb-3">
              <div className="w-8 h-8 rounded-lg bg-emerald-500/20 flex items-center justify-center">
                <Shield className="w-4 h-4 text-emerald-400" />
              </div>
              <h4 className="text-emerald-400 font-semibold">Substance Abuse (OON)</h4>
            </div>
            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Copay</span>
                <span className="text-white font-medium">{formatCurrency(currentCheck?.sa_copay_oon)}</span>
              </div>
              <div className="bg-(--canvas)/50 rounded-lg p-3">
                <span className="text-xs text-(--ink-mute) block mb-1">Coinsurance</span>
                <span className="text-white font-medium">
                  {currentCheck?.sa_coinsurance_oon_percent != null ? `${currentCheck.sa_coinsurance_oon_percent}%` : '-'}
                </span>
              </div>
              {(currentCheck?.sa_inpatient_days_oon_allowed || currentCheck?.sa_inpatient_days_oon_remaining) && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Inpatient Days</span>
                  <span className="text-white font-medium">
                    {currentCheck?.sa_inpatient_days_oon_remaining ?? '-'} left
                    {currentCheck?.sa_inpatient_days_oon_allowed != null && (
                      <span className="text-(--ink-mute)"> / {currentCheck.sa_inpatient_days_oon_allowed}</span>
                    )}
                  </span>
                </div>
              )}
              {(currentCheck?.sa_detox_days_oon_allowed || currentCheck?.sa_detox_days_oon_remaining) && (
                <div className="bg-(--canvas)/50 rounded-lg p-3">
                  <span className="text-xs text-(--ink-mute) block mb-1">Detox Days</span>
                  <span className="text-white font-medium">
                    {currentCheck?.sa_detox_days_oon_remaining ?? '-'} left
                    {currentCheck?.sa_detox_days_oon_allowed != null && (
                      <span className="text-(--ink-mute)"> / {currentCheck.sa_detox_days_oon_allowed}</span>
                    )}
                  </span>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Benefits Table */}
        <div className="bg-(--surface)/30 rounded-xl border border-(--hairline) overflow-hidden">
          <div className="px-4 py-3 border-b border-(--hairline) bg-(--surface-2)">
            <h4 className="text-sm font-medium text-(--ink-soft)">Detailed Benefits Breakdown</h4>
          </div>
          {renderBenefitsTable(benefits, 'Out-of-Network', true)}
        </div>
      </div>
    )
  }

  // VOB History Tab Content
  const renderHistoryTab = () => {
    const patientChecks = recentChecks.filter(c =>
      c.patient_name === `${currentCheck?.patient_last_name}, ${currentCheck?.patient_first_name}`
    )

    return (
      <div className="p-6">
        <h3 className="text-lg font-semibold text-white mb-4">Verification History</h3>

        {patientChecks.length === 0 ? (
          <div className="text-center text-(--ink-mute) py-8">
            No previous verifications found
          </div>
        ) : (
          <div className="space-y-3">
            {patientChecks.map((check) => (
              <div
                key={check.id}
                onClick={() => viewCheck(check.id)}
                className="bg-(--surface-2) rounded-lg p-4 border border-(--hairline) hover:border-(--hairline) cursor-pointer transition-colors"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    {(() => {
                      const cs = (check.coverage_status || '').toLowerCase()
                      const isMixed = cs.startsWith('mixed') || cs === 'unknown'
                      const wrapperClass = isMixed
                        ? 'bg-amber-500/20 text-amber-400'
                        : check.is_active ? 'bg-emerald-500/20 text-emerald-400' : 'bg-red-500/20 text-red-400'
                      const Icon = isMixed ? AlertCircle : check.is_active ? CheckCircle : XCircle
                      return (
                        <div className={`w-8 h-8 rounded-full flex items-center justify-center ${wrapperClass}`}>
                          <Icon className="w-4 h-4" />
                        </div>
                      )
                    })()}
                    <div>
                      <p className="text-white font-medium">{check.payer_name}</p>
                      <p className="text-sm text-(--ink-soft)">{check.member_id}</p>
                    </div>
                  </div>
                  <div className="text-right">
                    {(() => {
                      const { label, textColor } = getCoverageStatusUI(check)
                      return <p className={`text-sm font-medium ${textColor}`}>{label}</p>
                    })()}
                    <p className="text-xs text-(--ink-mute)">{formatDate(check.created_at)}</p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    )
  }

  // Results view with tabs
  const renderResults = () => {
    if (!currentCheck) return null

    return (
      <div className="min-h-screen bg-(--canvas)">
        {/* Header */}
        <div className="bg-(--surface)/80 border-b border-(--hairline) backdrop-blur-sm">
          <div className="max-w-7xl mx-auto px-6">
            {/* Top Bar - Navigation and Actions */}
            <div className="flex items-center justify-between py-3 border-b border-(--hairline)">
              <div className="flex items-center gap-3">
                <button onClick={() => navigate('/home')} className="relative group">
                  <div className="absolute -inset-1 bg-clarion-rose-soft rounded-xl opacity-40 group-hover:opacity-70 blur transition duration-300" />
                  <span className="relative inline-flex"><ClarionMark size={40} /></span>
                </button>
                <button
                  onClick={() => {
                    setView('list')
                    setCurrentCheck(null)
                  }}
                  className="p-2 hover:bg-(--surface-2) rounded-lg transition-colors"
                >
                  <ArrowLeft className="w-5 h-5 text-(--ink-soft)" />
                </button>
                <div className="w-9 h-9 bg-gradient-to-br from-green-500 to-emerald-600 rounded-lg flex items-center justify-center">
                  <Shield className="w-4 h-4 text-white" />
                </div>
                <span className="text-sm font-medium text-(--ink-soft)">B.E.N.</span>
              </div>

              {/* Action Buttons */}
              <div className="flex items-center gap-2">
                <div className="relative">
                  <button
                    onClick={() => setShowMoreOptions(p => !p)}
                    className="p-2 text-(--ink-soft) hover:text-white hover:bg-(--surface-2) rounded-lg transition-colors"
                    title="More options"
                  >
                    <MoreHorizontal className="w-5 h-5" />
                  </button>
                  {showMoreOptions && (
                    <div className="absolute right-0 top-full mt-1 w-44 bg-(--surface) border border-(--hairline) rounded-lg shadow-xl z-20">
                      <button
                        onClick={() => { setDeleteMode('single'); setDeleteTargetId(currentCheck?.id || null); setShowDeleteConfirm(true); setShowMoreOptions(false) }}
                        className="w-full px-4 py-2.5 text-left text-sm text-red-400 hover:bg-(--surface-2) rounded-lg flex items-center gap-2 transition-colors"
                      >
                        <X className="w-4 h-4" />
                        Delete Check
                      </button>
                    </div>
                  )}
                </div>
                <button
                  onClick={openEditModal}
                  className="p-2 text-(--ink-soft) hover:text-white hover:bg-(--surface-2) rounded-lg transition-colors"
                  title="Edit"
                >
                  <Edit3 className="w-5 h-5" />
                </button>
                <div className="relative group">
                  <button className="p-2 text-(--ink-soft) hover:text-white hover:bg-(--surface-2) rounded-lg transition-colors" title="Export VOB">
                    <Download className="w-5 h-5" />
                  </button>
                  <div className="absolute right-0 top-full mt-1 w-32 bg-(--surface) border border-(--hairline) rounded-lg shadow-xl opacity-0 invisible group-hover:opacity-100 group-hover:visible transition-all z-10">
                    <button
                      onClick={() => exportCheck(currentCheck.id, 'json')}
                      className="w-full px-4 py-2 text-left text-sm text-(--ink-soft) hover:bg-(--surface-2) hover:text-white rounded-t-lg transition-colors"
                    >
                      Export JSON
                    </button>
                    <button
                      onClick={() => exportCheck(currentCheck.id, 'csv')}
                      className="w-full px-4 py-2 text-left text-sm text-(--ink-soft) hover:bg-(--surface-2) hover:text-white rounded-b-lg transition-colors"
                    >
                      Export CSV
                    </button>
                  </div>
                </div>
                <button
                  onClick={handleReVerify}
                  disabled={reVerifyLoading}
                  className="ml-2 px-4 py-2 bg-gradient-to-r from-green-500 to-emerald-600 hover:from-green-400 hover:to-emerald-500 disabled:opacity-60 disabled:cursor-not-allowed text-white text-sm font-medium rounded-lg transition-colors flex items-center gap-2 shadow-lg shadow-emerald-500/20"
                >
                  <RefreshCw className={`w-4 h-4 ${reVerifyLoading ? 'animate-spin' : ''}`} />
                  {reVerifyLoading ? 'Verifying...' : 'Re-Verify'}
                </button>
              </div>
            </div>

            {/* Patient Info Row */}
            <div className="py-4">
              <div className="flex items-center justify-between">
                {/* Patient Name & Status */}
                <div className="flex items-center gap-4">
                  <div>
                    <h1 className="text-2xl font-bold text-white">
                      {currentCheck.dependent_name
                        || `${currentCheck.patient_first_name || ''} ${currentCheck.patient_last_name || ''}`.trim()
                        || currentCheck.subscriber_name
                        || '—'}
                    </h1>
                    {currentCheck.subscriber_name &&
                      currentCheck.subscriber_name.toUpperCase() !==
                        `${currentCheck.patient_first_name || ''} ${currentCheck.patient_last_name || ''}`.trim().toUpperCase() && (
                      <p className="text-xs text-(--ink-mute) mt-0.5">Policy held by {currentCheck.subscriber_name}</p>
                    )}
                    <div className="flex items-center gap-3 mt-1">
                      {(() => {
                        const cs = (currentCheck.coverage_status || '').toLowerCase()
                        const isFollowUp = cs.startsWith('mixed') || cs === 'unknown'
                        const pillClass = isFollowUp
                          ? 'bg-amber-500/20 text-amber-400 border border-amber-500/30'
                          : currentCheck.is_active
                            ? 'bg-emerald-500/20 text-emerald-400 border border-emerald-500/30'
                            : 'bg-red-500/20 text-red-400 border border-red-500/30'
                        const Icon = isFollowUp ? AlertCircle : currentCheck.is_active ? CheckCircle : XCircle
                        const { label } = getCoverageStatusUI(currentCheck)
                        return (
                          <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium ${pillClass}`}>
                            <Icon className="w-3 h-3" />
                            {label}
                          </span>
                        )
                      })()}
                      <span className="text-(--ink-soft) text-sm">{currentCheck.subscriber_relationship || 'Self'}</span>
                    </div>
                  </div>
                </div>

                {/* Key Info Pills */}
                <div className="flex items-center gap-6">
                  <div className="text-right">
                    <p className="text-xs text-(--ink-mute) uppercase tracking-wide">Payer</p>
                    <p className="text-sm text-white font-medium">{currentCheck.administered_by_name || currentCheck.payer_name_from_response || currentCheck.payer_name || '-'}</p>
                  </div>
                  <div className="h-8 w-px bg-(--surface-2)" />
                  <div className="text-right">
                    <p className="text-xs text-(--ink-mute) uppercase tracking-wide">Member ID</p>
                    <p className="text-sm text-white font-medium">{currentCheck.subscriber_member_id || currentCheck.member_id || '-'}</p>
                  </div>
                  <div className="h-8 w-px bg-(--surface-2)" />
                  <div className="text-right">
                    <p className="text-xs text-(--ink-mute) uppercase tracking-wide">Verified</p>
                    <p className="text-sm text-white font-medium">{formatDate(currentCheck.created_at)}</p>
                  </div>
                </div>
              </div>
            </div>

            {/* Tab Navigation */}
            <div className="flex gap-1 -mb-px">
              <button
                onClick={() => setActiveTab('coverage')}
                className={`px-5 py-2.5 text-sm font-medium rounded-t-lg transition-colors ${
                  activeTab === 'coverage'
                    ? 'text-primary-400 bg-(--surface)/80 border border-(--hairline) border-b-transparent'
                    : 'text-(--ink-soft) hover:text-(--ink-soft) hover:bg-(--surface)/30'
                }`}
              >
                Your Coverage
              </button>
              <button
                onClick={() => setActiveTab('details')}
                className={`px-5 py-2.5 text-sm font-medium rounded-t-lg transition-colors ${
                  activeTab === 'details'
                    ? 'text-emerald-400 bg-(--surface)/80 border border-(--hairline) border-b-transparent'
                    : 'text-(--ink-soft) hover:text-(--ink-soft) hover:bg-(--surface)/30'
                }`}
              >
                VOB Details
              </button>
              <button
                onClick={() => setActiveTab('in_network')}
                className={`px-5 py-2.5 text-sm font-medium rounded-t-lg transition-colors ${
                  activeTab === 'in_network'
                    ? 'text-emerald-400 bg-(--surface)/80 border border-(--hairline) border-b-transparent'
                    : 'text-(--ink-soft) hover:text-(--ink-soft) hover:bg-(--surface)/30'
                }`}
              >
                In-Network
              </button>
              <button
                onClick={() => setActiveTab('out_network')}
                className={`px-5 py-2.5 text-sm font-medium rounded-t-lg transition-colors ${
                  activeTab === 'out_network'
                    ? 'text-emerald-400 bg-(--surface)/80 border border-(--hairline) border-b-transparent'
                    : 'text-(--ink-soft) hover:text-(--ink-soft) hover:bg-(--surface)/30'
                }`}
              >
                Out-of-Network
              </button>
              <button
                onClick={() => setActiveTab('history')}
                className={`px-5 py-2.5 text-sm font-medium rounded-t-lg transition-colors ${
                  activeTab === 'history'
                    ? 'text-emerald-400 bg-(--surface)/80 border border-(--hairline) border-b-transparent'
                    : 'text-(--ink-soft) hover:text-(--ink-soft) hover:bg-(--surface)/30'
                }`}
              >
                VOB History
              </button>
            </div>
          </div>
        </div>

        {/* Tab Content */}
        <div className="max-w-7xl mx-auto">
          <div className="bg-(--surface)/30 min-h-[600px]">
            {activeTab === 'coverage' && renderYourCoverageTab()}
            {activeTab === 'details' && renderVOBDetailsTab()}
            {activeTab === 'in_network' && renderInNetworkTab()}
            {activeTab === 'out_network' && renderOutOfNetworkTab()}
            {activeTab === 'history' && renderHistoryTab()}
          </div>
        </div>
      </div>
    )
  }

  return (
    <>
      {view === 'list' && renderList()}
      {view === 'results' && renderResults()}
      {view === 'dashboard' && renderDashboard()}
      {showModal && renderModal()}
      {showDiscoveryModal && renderDiscoveryModal()}
      {showSmartVerifyModal && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4 backdrop-blur-sm">
          <div className="bg-(--canvas) border border-(--hairline) rounded-2xl w-full max-w-lg shadow-2xl">
            {/* Header */}
            <div className="flex items-center justify-between p-6 border-b border-(--hairline)">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-violet-500/20 rounded-lg"><Zap className="w-5 h-5 text-violet-400" /></div>
                <div>
                  <h2 className="text-lg font-semibold text-white">Quick Verify</h2>
                  <p className="text-xs text-(--ink-soft)">We'll find & verify insurance automatically</p>
                </div>
              </div>
              <button onClick={() => setShowSmartVerifyModal(false)} className="text-(--ink-soft) hover:text-white p-1 rounded">✕</button>
            </div>

            {/* Form */}
            {!smartVerifyResult && (
              <div className="p-6 space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">First Name *</label>
                    <input value={smartVerifyForm.first_name} onChange={e => setSmartVerifyForm(p => ({ ...p, first_name: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-violet-500" placeholder="First" />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Last Name *</label>
                    <input value={smartVerifyForm.last_name} onChange={e => setSmartVerifyForm(p => ({ ...p, last_name: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-violet-500" placeholder="Last" />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Date of Birth *</label>
                    <DobInput
                      value={smartVerifyForm.date_of_birth}
                      onChange={(iso) => setSmartVerifyForm(p => ({ ...p, date_of_birth: iso }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 pr-9 text-white text-sm focus:outline-none focus:border-violet-500"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Gender</label>
                    <select value={smartVerifyForm.gender} onChange={e => setSmartVerifyForm(p => ({ ...p, gender: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-violet-500">
                      <option value="">Unknown</option>
                      <option value="M">Male</option>
                      <option value="F">Female</option>
                    </select>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">Member ID *</label>
                    <input value={smartVerifyForm.member_id} onChange={e => setSmartVerifyForm(p => ({ ...p, member_id: e.target.value }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-violet-500 font-mono" placeholder="e.g. VMYH75857160" />
                  </div>
                  <div>
                    <label className="block text-xs text-(--ink-soft) mb-1">State <span className="text-gray-600">(optional)</span></label>
                    <input value={smartVerifyForm.state} onChange={e => setSmartVerifyForm(p => ({ ...p, state: e.target.value.toUpperCase().slice(0, 2) }))}
                      className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-violet-500 uppercase" placeholder="FL" maxLength={2} />
                  </div>
                </div>
                <div>
                  <label className="block text-xs text-(--ink-soft) mb-1">
                    Payer <span className="text-gray-600">(optional — leave blank to auto-identify)</span>
                  </label>
                  <input value={smartVerifyForm.payer_name} onChange={e => setSmartVerifyForm(p => ({ ...p, payer_name: e.target.value, payer_stedi_id: '' }))}
                    className="w-full bg-(--surface) border border-(--hairline) rounded-lg px-3 py-2 text-white text-sm focus:outline-none focus:border-violet-500" placeholder="e.g. Florida Blue — only if known" />
                  <p className="text-xs text-(--ink-mute) mt-1">Payer is identified automatically from member ID. State helps when prefix is unknown.</p>
                </div>
                {smartVerifyError && (
                  <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-3 text-sm text-red-400">{smartVerifyError}</div>
                )}
                <button
                  onClick={runSmartVerify}
                  disabled={smartVerifyLoading || !smartVerifyForm.first_name || !smartVerifyForm.last_name || !smartVerifyForm.date_of_birth || !smartVerifyForm.member_id}
                  className="w-full py-3 bg-gradient-to-r from-violet-600 to-purple-700 hover:from-violet-500 hover:to-purple-600 disabled:opacity-50 disabled:cursor-not-allowed text-white font-semibold rounded-lg flex items-center justify-center gap-2 transition-all"
                >
                  {smartVerifyLoading ? (
                    <><div className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />Identifying payer & verifying...</>
                  ) : (
                    <><Zap className="w-4 h-4" />Verify Insurance</>
                  )}
                </button>
              </div>
            )}

            {/* Results */}
            {smartVerifyResult && (
              <div className="p-6 space-y-4">
                {smartVerifyResult.status === 'verified' ? (
                  <>
                    <div className="flex items-center gap-3 p-3 bg-green-500/10 border border-green-500/30 rounded-lg">
                      <div className="w-2 h-2 bg-green-400 rounded-full" />
                      <div>
                        <p className="text-sm font-medium text-green-400">Coverage Verified — {getCoverageStatusUI(smartVerifyResult).label}</p>
                        <p className="text-xs text-(--ink-soft)">
                          Identified via {smartVerifyResult.identification_method === 'alpha_prefix' ? 'member ID prefix' : smartVerifyResult.identification_method === 'member_id_pattern' ? 'member ID pattern' : 'insurance discovery'}
                          {' '}· Confidence {smartVerifyResult.confidence}%
                        </p>
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
                      <div><p className="text-(--ink-soft) text-xs">Payer</p><p className="text-white font-medium">{smartVerifyResult.administered_by_name || smartVerifyResult.payer_name}</p></div>
                      <div><p className="text-(--ink-soft) text-xs">Plan</p><p className="text-white">{smartVerifyResult.plan_name || '—'}</p></div>
                      <div><p className="text-(--ink-soft) text-xs">Plan Type</p><p className="text-white">{smartVerifyResult.plan_type || '—'}</p></div>
                      <div><p className="text-(--ink-soft) text-xs">Group #</p><p className="text-white font-mono text-xs">{smartVerifyResult.group_number || '—'}</p></div>
                      {smartVerifyResult.ind_deductible_remaining != null && (
                        <div><p className="text-(--ink-soft) text-xs">Deductible Remaining</p><p className="text-white">${smartVerifyResult.ind_deductible_remaining?.toLocaleString()}</p></div>
                      )}
                      {smartVerifyResult.ind_oop_remaining != null && (
                        <div><p className="text-(--ink-soft) text-xs">OOP Remaining</p><p className="text-white">${smartVerifyResult.ind_oop_remaining?.toLocaleString()}</p></div>
                      )}
                      {smartVerifyResult.mh_inpatient_days_remaining != null && (
                        <div><p className="text-(--ink-soft) text-xs">MH Inpatient Days Left</p><p className="text-white">{smartVerifyResult.mh_inpatient_days_remaining}</p></div>
                      )}
                      {smartVerifyResult.sa_detox_days_remaining != null && (
                        <div><p className="text-(--ink-soft) text-xs">Detox Days Left</p><p className="text-white">{smartVerifyResult.sa_detox_days_remaining}</p></div>
                      )}
                    </div>
                    {smartVerifyResult.prior_auth_required && (
                      <div className="flex items-center gap-2 p-2 bg-yellow-500/10 border border-yellow-500/30 rounded text-xs text-yellow-400">
                        Prior authorization required
                      </div>
                    )}
                  </>
                ) : (
                  <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-lg">
                    <p className="text-sm font-medium text-red-400 mb-1">
                      {smartVerifyResult.status === 'not_found' ? 'Payer Not Identified' : 'Verification Failed'}
                    </p>
                    <p className="text-xs text-(--ink-soft)">{smartVerifyResult.error_message}</p>
                    <p className="text-xs text-(--ink-mute) mt-2">Try using New Search to select the payer manually.</p>
                  </div>
                )}
                <div className="flex gap-2 pt-2">
                  <button onClick={() => { setSmartVerifyResult(null); setSmartVerifyError(null) }}
                    className="flex-1 py-2 bg-(--surface) border border-(--hairline) hover:border-violet-500 text-(--ink-soft) text-sm rounded-lg transition-all">
                    Verify Another
                  </button>
                  <button onClick={() => setShowSmartVerifyModal(false)}
                    className="flex-1 py-2 bg-(--surface-2) text-(--ink-soft) hover:text-white text-sm rounded-lg transition-all">
                    Close
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
      {showBatchModal && renderBatchModal()}
      {showEditModal && renderEditModal()}
      {showDeleteConfirm && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-[60] p-4 backdrop-blur-sm">
          <div className="bg-(--canvas) border border-red-500/40 rounded-2xl w-full max-w-sm shadow-2xl p-6">
            <div className="flex items-center gap-3 mb-3">
              <div className="p-2 bg-red-500/20 rounded-lg">
                <AlertCircle className="w-5 h-5 text-red-400" />
              </div>
              <h3 className="text-lg font-semibold text-white">
                {deleteMode === 'bulk' ? `Delete ${selectedChecks.size} Check${selectedChecks.size !== 1 ? 's' : ''}?` : 'Delete Check?'}
              </h3>
            </div>
            <p className="text-sm text-(--ink-soft) mb-6">
              This action cannot be undone. The eligibility check{deleteMode === 'bulk' ? 's' : ''} and all associated notes will be permanently deleted.
            </p>
            <div className="flex gap-3">
              <button
                onClick={() => { setShowDeleteConfirm(false); setDeleteTargetId(null) }}
                className="flex-1 py-2.5 bg-(--surface) border border-(--hairline) text-(--ink-soft) hover:text-white text-sm rounded-lg transition-all"
              >
                Cancel
              </button>
              <button
                onClick={confirmDelete}
                disabled={deleteLoading}
                className="flex-1 py-2.5 bg-red-600 hover:bg-red-500 disabled:opacity-50 text-white text-sm font-medium rounded-lg flex items-center justify-center gap-2 transition-all"
              >
                {deleteLoading
                  ? <><div className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />Deleting...</>
                  : 'Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}

export default BEN
