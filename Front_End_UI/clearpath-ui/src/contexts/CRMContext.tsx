/**
 * CRM Context — shared state across all CRM pages.
 *
 * Prevents stale data between tabs (e.g. updating a lead on OpportunityDetail
 * then navigating back to Opportunities list still showing old status).
 *
 * Provides:
 * - Shared leads, contacts, tasks, analytics caches
 * - Optimistic update helpers
 * - Invalidation on mutations
 * - Team members + picklist data (fetched once, shared everywhere)
 */
import React, { createContext, useContext, useState, useCallback, useRef, useEffect } from 'react'
import { crmApi, contactApi } from '../services/crmApi'
import type {
  LeadListItem, LeadDetail, CRMAnalytics, TaskStats,
  ContactStats, TeamMember, CrmOrgConfig,
} from '../services/crmApi'

// ---------------------------------------------------------------------------
// Cache entry with TTL
// ---------------------------------------------------------------------------
interface CacheEntry<T> {
  data: T
  fetchedAt: number
}

const CACHE_TTL = 60_000 // 1 minute

function isStale<T>(entry: CacheEntry<T> | null): boolean {
  if (!entry) return true
  return Date.now() - entry.fetchedAt > CACHE_TTL
}

// ---------------------------------------------------------------------------
// Context shape
// ---------------------------------------------------------------------------
interface CRMContextValue {
  // --- Leads / Opportunities ---
  leads: LeadListItem[]
  leadsTotal: number
  leadsLoading: boolean
  fetchLeads: (force?: boolean) => Promise<void>
  updateLeadOptimistic: (id: number, patch: Partial<LeadListItem>) => void
  invalidateLeads: () => void

  // --- Single lead detail cache ---
  getLeadDetail: (id: number) => LeadDetail | null
  setLeadDetail: (id: number, detail: LeadDetail) => void
  invalidateLeadDetail: (id: number) => void

  // --- Contacts ---
  contactStats: ContactStats | null
  fetchContactStats: (force?: boolean) => Promise<void>
  invalidateContacts: () => void

  // --- Tasks ---
  taskStats: TaskStats | null
  fetchTaskStats: (force?: boolean) => Promise<void>

  // --- Analytics ---
  analytics: CRMAnalytics | null
  fetchAnalytics: (dateFrom?: string, dateTo?: string, force?: boolean) => Promise<void>

  // --- Team members (shared across pages) ---
  teamMembers: TeamMember[]
  fetchTeamMembers: () => Promise<void>

  // --- Org CRM config (fetched once on mount) ---
  orgCrmConfig: CrmOrgConfig

  // --- Global invalidate (after mutations) ---
  invalidateAll: () => void
}

const CRMContext = createContext<CRMContextValue | null>(null)

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------
export const CRMProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  // --- Leads ---
  const [leads, setLeads] = useState<LeadListItem[]>([])
  const [leadsTotal, setLeadsTotal] = useState(0)
  const [leadsLoading, setLeadsLoading] = useState(false)
  const leadsCache = useRef<CacheEntry<{ leads: LeadListItem[]; total: number }> | null>(null)

  const fetchLeads = useCallback(async (force = false) => {
    if (!force && !isStale(leadsCache.current)) return
    setLeadsLoading(true)
    try {
      const res = await crmApi.getLeads({ page: 1, page_size: 200, sort_by: 'lead_created_at', sort_order: 'desc' })
      setLeads(res.leads)
      setLeadsTotal(res.total)
      leadsCache.current = { data: { leads: res.leads, total: res.total }, fetchedAt: Date.now() }
    } finally {
      setLeadsLoading(false)
    }
  }, [])

  const updateLeadOptimistic = useCallback((id: number, patch: Partial<LeadListItem>) => {
    setLeads(prev => prev.map(l => l.id === id ? { ...l, ...patch } : l))
  }, [])

  const invalidateLeads = useCallback(() => {
    leadsCache.current = null
  }, [])

  // --- Lead detail cache (keyed by id) ---
  const leadDetailCache = useRef<Map<number, CacheEntry<LeadDetail>>>(new Map())

  const getLeadDetail = useCallback((id: number): LeadDetail | null => {
    const entry = leadDetailCache.current.get(id)
    if (!entry || isStale(entry)) return null
    return entry.data
  }, [])

  const setLeadDetail = useCallback((id: number, detail: LeadDetail) => {
    leadDetailCache.current.set(id, { data: detail, fetchedAt: Date.now() })
    // Also update in leads list if present
    setLeads(prev => prev.map(l => l.id === id ? { ...l, status: detail.status, contact_name: detail.contact_name, facility_name: detail.facility_name, vob_verified: detail.vob_verified, admitted: detail.admitted } : l))
  }, [])

  const invalidateLeadDetail = useCallback((id: number) => {
    leadDetailCache.current.delete(id)
  }, [])

  // --- Contacts ---
  const [contactStats, setContactStats] = useState<ContactStats | null>(null)
  const contactStatsCache = useRef<CacheEntry<ContactStats> | null>(null)

  const fetchContactStats = useCallback(async (force = false) => {
    if (!force && !isStale(contactStatsCache.current)) return
    try {
      const stats = await contactApi.getStats()
      setContactStats(stats)
      contactStatsCache.current = { data: stats, fetchedAt: Date.now() }
    } catch {
      // ignore
    }
  }, [])

  const invalidateContacts = useCallback(() => {
    contactStatsCache.current = null
  }, [])

  // --- Tasks ---
  const [taskStats, setTaskStats] = useState<TaskStats | null>(null)
  const taskStatsCache = useRef<CacheEntry<TaskStats> | null>(null)

  const fetchTaskStats = useCallback(async (force = false) => {
    if (!force && !isStale(taskStatsCache.current)) return
    try {
      const stats = await crmApi.getTaskStats()
      setTaskStats(stats)
      taskStatsCache.current = { data: stats, fetchedAt: Date.now() }
    } catch {
      // ignore
    }
  }, [])

  // --- Analytics ---
  const [analytics, setAnalytics] = useState<CRMAnalytics | null>(null)
  const analyticsCache = useRef<CacheEntry<CRMAnalytics> | null>(null)

  const fetchAnalytics = useCallback(async (dateFrom?: string, dateTo?: string, force = false) => {
    if (!force && !isStale(analyticsCache.current)) return
    try {
      const a = await crmApi.getAnalytics(dateFrom, dateTo)
      setAnalytics(a)
      analyticsCache.current = { data: a, fetchedAt: Date.now() }
    } catch {
      // ignore
    }
  }, [])

  // --- Team members ---
  const [teamMembers, setTeamMembers] = useState<TeamMember[]>([])
  const teamFetched = useRef(false)

  const fetchTeamMembers = useCallback(async () => {
    if (teamFetched.current && teamMembers.length > 0) return
    try {
      const team = await crmApi.getTeamMembers()
      setTeamMembers(team)
      teamFetched.current = true
    } catch {
      // ignore
    }
  }, [teamMembers.length])

  // --- Org CRM config (fetched once) ---
  const defaultConfig: CrmOrgConfig = { skip_prospect_stage: false, disable_lead_delete: false, user_role: 'member', quarterly_admit_target: 18 }
  const [orgCrmConfig, setOrgCrmConfig] = useState<CrmOrgConfig>(defaultConfig)
  const configFetched = useRef(false)

  // --- Global invalidate ---
  const invalidateAll = useCallback(() => {
    leadsCache.current = null
    leadDetailCache.current.clear()
    contactStatsCache.current = null
    taskStatsCache.current = null
    analyticsCache.current = null
    teamFetched.current = false
  }, [])

  // Fetch team members + org config once on mount
  useEffect(() => {
    fetchTeamMembers()
    if (!configFetched.current) {
      configFetched.current = true
      crmApi.getCrmConfig().then(setOrgCrmConfig).catch(() => {})
    }
  }, [])

  const value: CRMContextValue = {
    leads, leadsTotal, leadsLoading, fetchLeads, updateLeadOptimistic, invalidateLeads,
    getLeadDetail, setLeadDetail, invalidateLeadDetail,
    contactStats, fetchContactStats, invalidateContacts,
    taskStats, fetchTaskStats,
    analytics, fetchAnalytics,
    teamMembers, fetchTeamMembers,
    orgCrmConfig,
    invalidateAll,
  }

  return <CRMContext.Provider value={value}>{children}</CRMContext.Provider>
}

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------
export function useCRM(): CRMContextValue {
  const ctx = useContext(CRMContext)
  if (!ctx) throw new Error('useCRM must be used within <CRMProvider>')
  return ctx
}
