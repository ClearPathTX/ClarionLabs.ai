import { useCallback, useEffect, useState } from 'react'
import {
  saasApi,
  type AcceptNewProposalInput,
  type AcceptNewProposalResult,
  type DismissExistingMatchInput,
  type DismissNewProposalInput,
  type FacilityCampaignOverride,
  type FacilityCampaignOverrideCreate,
  type FacilityInventory,
  type FacilityRecommendations,
  type LeadSourceOverride,
  type LeadSourceOverrideCreate,
  type LeadSourceOverrideUpdate,
  type TenantFacility,
  type TenantFacilityCreate,
  type TenantFacilityUpdate,
  type UserFacilityAssignment,
  type UserFacilityAssignmentCreate,
  type UserFacilityAssignmentUpdate,
} from '../../../services/saasApi'

/**
 * Lean data hook for Settings → Facilities mapping workbench.
 *
 * One initial parallel load. Mutations commit immediately and refresh only
 * the affected slice. No section-level dirty tracking — every action is a
 * direct API call.
 */
export interface UseFacilitiesMappingDataResult {
  // Loaded data
  facilities: TenantFacility[]
  inventory: FacilityInventory | null
  recommendations: FacilityRecommendations | null
  campaignOverrides: FacilityCampaignOverride[]
  leadSourceOverrides: LeadSourceOverride[]
  // TODO(epic-12-phase-8b): expose org members for Section 07 user picker.
  // `saasApi.getMembers()` returns `any[]`; add a typed wrapper before wiring
  // the UserAccessBody assignment dropdown.
  orgMembers: unknown[]

  // Loading state
  loading: boolean
  error: string | null
  refresh: () => Promise<void>

  // Facility CRUD
  createFacility: (input: TenantFacilityCreate) => Promise<TenantFacility>
  updateFacility: (facilityId: string, input: TenantFacilityUpdate) => Promise<TenantFacility>
  archiveFacility: (
    facilityId: string,
    options?: { reassignTo?: string },
  ) => Promise<{ moved_counts: Record<string, number>; reassigned_to: string | null }>

  // Ad-account / inventory assignment (covers google/meta/meta_page/ga4 —
  // CTM uses setCtmSourceFacility below since its mapping is keyed by
  // tracking_source string, not by a sync-table row id)
  assignAdAccount: (
    platform: 'google' | 'meta' | 'meta_page' | 'ga4' | 'ctm',
    accountId: string,
    facilityId: string | null,
  ) => Promise<void>

  // CTM source mapping (Epic 12 Phase 8a follow-up)
  setCtmSourceFacility: (trackingSource: string, facilityId: string | null) => Promise<void>

  // Campaign-level overrides (shared-account splits)
  createCampaignOverride: (input: FacilityCampaignOverrideCreate) => Promise<void>
  deleteCampaignOverride: (overrideId: string) => Promise<void>

  // Salesforce lead-source overrides
  createLeadSourceOverride: (input: LeadSourceOverrideCreate) => Promise<void>
  updateLeadSourceOverride: (overrideId: string, input: LeadSourceOverrideUpdate) => Promise<void>
  deleteLeadSourceOverride: (overrideId: string) => Promise<void>

  // Recommendations: accept / dismiss
  acceptFacilityProposal: (input: AcceptNewProposalInput) => Promise<AcceptNewProposalResult>
  dismissExistingMatch: (input: DismissExistingMatchInput) => Promise<void>
  dismissNewProposal: (input: DismissNewProposalInput) => Promise<void>

  // Per-facility user assignments — lazy (Section 07 manages its own state)
  loadFacilityUsers: (facilityId: string) => Promise<UserFacilityAssignment[]>
  assignUserToFacility: (
    facilityId: string,
    input: UserFacilityAssignmentCreate,
  ) => Promise<UserFacilityAssignment>
  updateUserAssignment: (
    facilityId: string,
    assignmentId: string,
    input: UserFacilityAssignmentUpdate,
  ) => Promise<UserFacilityAssignment>
  removeUserAssignment: (facilityId: string, assignmentId: string) => Promise<void>
}

export function useFacilitiesMappingData(): UseFacilitiesMappingDataResult {
  const [facilities, setFacilities] = useState<TenantFacility[]>([])
  const [inventory, setInventory] = useState<FacilityInventory | null>(null)
  const [recommendations, setRecommendations] = useState<FacilityRecommendations | null>(null)
  const [campaignOverrides, setCampaignOverrides] = useState<FacilityCampaignOverride[]>([])
  const [leadSourceOverrides, setLeadSourceOverrides] = useState<LeadSourceOverride[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // --- Slice refreshers (kept lean so mutations only re-fetch what they touch)

  const refreshFacilities = useCallback(async () => {
    const rows = await saasApi.listTenantFacilities()
    setFacilities(rows)
  }, [])

  const refreshInventory = useCallback(async () => {
    const inv = await saasApi.getFacilityInventory()
    setInventory(inv)
  }, [])

  const refreshRecommendations = useCallback(async () => {
    const rec = await saasApi.getFacilityRecommendations()
    setRecommendations(rec)
  }, [])

  const refreshLeadSourceOverrides = useCallback(async () => {
    const rows = await saasApi.listLeadSourceOverrides()
    setLeadSourceOverrides(rows)
  }, [])

  const refresh = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [facs, inv, rec, lso] = await Promise.all([
        saasApi.listTenantFacilities(),
        saasApi.getFacilityInventory().catch(() => null),
        saasApi.getFacilityRecommendations().catch(() => null),
        saasApi.listLeadSourceOverrides().catch(() => [] as LeadSourceOverride[]),
      ])
      setFacilities(facs)
      setInventory(inv)
      setRecommendations(rec)
      setLeadSourceOverrides(lso)
      // campaignOverrides has no dedicated list endpoint yet — left empty.
      // Section 02/03 will surface them via inventory.google_accounts /
      // inventory.meta_accounts plus a future GET endpoint.
      setCampaignOverrides([])
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load facilities data')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // ---------------------------------------------------------------------------
  // Mutations
  // ---------------------------------------------------------------------------

  const createFacility = useCallback(
    async (input: TenantFacilityCreate): Promise<TenantFacility> => {
      try {
        const created = await saasApi.createTenantFacility(input)
        // New facility may consume a recommendation; refresh both.
        await Promise.all([refreshFacilities(), refreshRecommendations()])
        return created
      } catch (e) {
        console.error('createFacility failed', e)
        throw e
      }
    },
    [refreshFacilities, refreshRecommendations],
  )

  const updateFacility = useCallback(
    async (facilityId: string, input: TenantFacilityUpdate): Promise<TenantFacility> => {
      try {
        const updated = await saasApi.updateTenantFacility(facilityId, input)
        await refreshFacilities()
        return updated
      } catch (e) {
        console.error('updateFacility failed', e)
        throw e
      }
    },
    [refreshFacilities],
  )

  const archiveFacility = useCallback(
    async (
      facilityId: string,
      options?: { reassignTo?: string },
    ): Promise<{ moved_counts: Record<string, number>; reassigned_to: string | null }> => {
      try {
        const result = await saasApi.archiveTenantFacility(facilityId, options)
        // Reassignment may have touched ad accounts + overrides; also
        // refresh recommendations because the candidate pool changed.
        await Promise.all([
          refreshFacilities(),
          refreshInventory(),
          refreshRecommendations(),
        ])
        return {
          moved_counts: result.moved_counts ?? {},
          reassigned_to: result.reassigned_to ?? null,
        }
      } catch (e) {
        console.error('archiveFacility failed', e)
        throw e
      }
    },
    [refreshFacilities, refreshInventory, refreshRecommendations],
  )

  const setCtmSourceFacility = useCallback(
    async (trackingSource: string, facilityId: string | null): Promise<void> => {
      try {
        await saasApi.setCtmSourceFacility(trackingSource, facilityId)
        // Mapping changes affect inventory (the CTM slice) and per-facility
        // counts; refresh both. Recommendations don't currently consider
        // CTM but refresh anyway for consistency.
        await Promise.all([refreshInventory(), refreshFacilities()])
      } catch (e) {
        console.error('setCtmSourceFacility failed', e)
        throw e
      }
    },
    [refreshInventory, refreshFacilities],
  )

  const assignAdAccount = useCallback(
    async (
      platform: 'google' | 'meta' | 'meta_page' | 'ga4' | 'ctm',
      accountId: string,
      facilityId: string | null,
    ): Promise<void> => {
      try {
        await saasApi.reassignAdAccountFacility(platform, accountId, facilityId)
        // Inventory drives "mapped?" status; recommendations may shift because
        // a now-mapped account no longer qualifies as evidence.
        await Promise.all([refreshInventory(), refreshRecommendations(), refreshFacilities()])
      } catch (e) {
        console.error('assignAdAccount failed', e)
        throw e
      }
    },
    [refreshInventory, refreshRecommendations, refreshFacilities],
  )

  const createCampaignOverride = useCallback(
    async (input: FacilityCampaignOverrideCreate): Promise<void> => {
      try {
        await saasApi.createFacilityCampaignOverride(input)
        // No list endpoint yet; just refresh inventory in case mapping shifted.
        await refreshInventory()
      } catch (e) {
        console.error('createCampaignOverride failed', e)
        throw e
      }
    },
    [refreshInventory],
  )

  const deleteCampaignOverride = useCallback(
    async (overrideId: string): Promise<void> => {
      try {
        await saasApi.deleteFacilityCampaignOverride(overrideId)
        await refreshInventory()
      } catch (e) {
        console.error('deleteCampaignOverride failed', e)
        throw e
      }
    },
    [refreshInventory],
  )

  const createLeadSourceOverride = useCallback(
    async (input: LeadSourceOverrideCreate): Promise<void> => {
      try {
        await saasApi.createLeadSourceOverride(input)
        await Promise.all([refreshLeadSourceOverrides(), refreshInventory()])
      } catch (e) {
        console.error('createLeadSourceOverride failed', e)
        throw e
      }
    },
    [refreshLeadSourceOverrides, refreshInventory],
  )

  const updateLeadSourceOverride = useCallback(
    async (overrideId: string, input: LeadSourceOverrideUpdate): Promise<void> => {
      try {
        await saasApi.updateLeadSourceOverride(overrideId, input)
        await Promise.all([refreshLeadSourceOverrides(), refreshInventory()])
      } catch (e) {
        console.error('updateLeadSourceOverride failed', e)
        throw e
      }
    },
    [refreshLeadSourceOverrides, refreshInventory],
  )

  const deleteLeadSourceOverride = useCallback(
    async (overrideId: string): Promise<void> => {
      try {
        await saasApi.deleteLeadSourceOverride(overrideId)
        await Promise.all([refreshLeadSourceOverrides(), refreshInventory()])
      } catch (e) {
        console.error('deleteLeadSourceOverride failed', e)
        throw e
      }
    },
    [refreshLeadSourceOverrides, refreshInventory],
  )

  // --- Recommendations (accept / dismiss)

  const acceptFacilityProposal = useCallback(
    async (input: AcceptNewProposalInput): Promise<AcceptNewProposalResult> => {
      try {
        const result = await saasApi.acceptNewFacilityProposal(input)
        // Created a facility + may have stamped accounts → refresh both.
        await Promise.all([
          refreshFacilities(),
          refreshInventory(),
          refreshRecommendations(),
        ])
        return result
      } catch (e) {
        console.error('acceptFacilityProposal failed', e)
        throw e
      }
    },
    [refreshFacilities, refreshInventory, refreshRecommendations],
  )

  const dismissExistingMatch = useCallback(
    async (input: DismissExistingMatchInput): Promise<void> => {
      try {
        await saasApi.dismissExistingMatchRecommendation(input)
        await refreshRecommendations()
      } catch (e) {
        console.error('dismissExistingMatch failed', e)
        throw e
      }
    },
    [refreshRecommendations],
  )

  const dismissNewProposal = useCallback(
    async (input: DismissNewProposalInput): Promise<void> => {
      try {
        await saasApi.dismissNewProposalRecommendation(input)
        await refreshRecommendations()
      } catch (e) {
        console.error('dismissNewProposal failed', e)
        throw e
      }
    },
    [refreshRecommendations],
  )

  // --- Per-facility user assignments (lazy)

  const loadFacilityUsers = useCallback(
    async (facilityId: string): Promise<UserFacilityAssignment[]> => {
      return saasApi.listFacilityUserAssignments(facilityId)
    },
    [],
  )

  const assignUserToFacility = useCallback(
    async (
      facilityId: string,
      input: UserFacilityAssignmentCreate,
    ): Promise<UserFacilityAssignment> => {
      try {
        const created = await saasApi.createFacilityUserAssignment(facilityId, input)
        await refreshFacilities()
        return created
      } catch (e) {
        console.error('assignUserToFacility failed', e)
        throw e
      }
    },
    [refreshFacilities],
  )

  const updateUserAssignment = useCallback(
    async (
      facilityId: string,
      assignmentId: string,
      input: UserFacilityAssignmentUpdate,
    ): Promise<UserFacilityAssignment> => {
      try {
        return await saasApi.updateFacilityUserAssignment(facilityId, assignmentId, input)
      } catch (e) {
        console.error('updateUserAssignment failed', e)
        throw e
      }
    },
    [],
  )

  const removeUserAssignment = useCallback(
    async (facilityId: string, assignmentId: string): Promise<void> => {
      try {
        await saasApi.deleteFacilityUserAssignment(facilityId, assignmentId)
        await refreshFacilities()
      } catch (e) {
        console.error('removeUserAssignment failed', e)
        throw e
      }
    },
    [refreshFacilities],
  )

  return {
    facilities,
    inventory,
    recommendations,
    campaignOverrides,
    leadSourceOverrides,
    orgMembers: [],
    loading,
    error,
    refresh,
    createFacility,
    updateFacility,
    archiveFacility,
    assignAdAccount,
    setCtmSourceFacility,
    createCampaignOverride,
    deleteCampaignOverride,
    createLeadSourceOverride,
    updateLeadSourceOverride,
    deleteLeadSourceOverride,
    acceptFacilityProposal,
    dismissExistingMatch,
    dismissNewProposal,
    loadFacilityUsers,
    assignUserToFacility,
    updateUserAssignment,
    removeUserAssignment,
  }
}
