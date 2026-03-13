/**
 * Lead Prospector API service
 * Find businesses without websites using Google Places API
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import { apiFetch } from './apiFetch'

const API_BASE_URL = `${API_URL}/prospector`

// Types
export interface SearchRequest {
  location: string
  business_type?: string  // Optional - leave empty for all businesses
  radius_km?: number
  keyword?: string
  search_name?: string
  max_results?: number
}

export interface EnhancedSearchRequest {
  location: string
  business_type?: string
  radius_km?: number
  keyword?: string
  search_name?: string
  // Enhanced options
  use_grid_search?: boolean
  grid_cell_km?: number
  use_keyword_variations?: boolean
  custom_keywords?: string[]
}

export interface Prospect {
  id: number
  place_id: string
  name: string
  formatted_address: string | null
  phone: string | null
  website: string | null
  has_website: boolean
  latitude: number | null
  longitude: number | null
  business_status: string | null
  rating: number | null
  user_ratings_total: number | null
  types: string[] | null
  lead_status: string
  notes: string | null
  is_saved: boolean
  saved_at: string | null
  created_at: string
}

export interface SearchResult {
  id: number
  search_name: string | null
  location: string
  latitude: number | null
  longitude: number | null
  radius_meters: number
  business_type: string
  keyword: string | null
  total_found: number
  no_website_count: number
  created_at: string
  prospects: Prospect[]
}

export interface EnhancedSearchResult extends SearchResult {
  grid_cells_searched: number
  keywords_searched: string[]
  duplicates_removed: number
  api_calls_made: number
}

export interface KeywordVariations {
  business_type: string
  variations: string[]
  supported_types: string[]
}

export interface SearchSummary {
  id: number
  search_name: string | null
  location: string
  business_type: string
  total_found: number
  no_website_count: number
  created_at: string
}

export interface ProspectorStats {
  total_searches: number
  total_prospects: number
  no_website_prospects: number
  converted_prospects: number
  contacted_prospects: number
}

export interface UpdateProspectRequest {
  lead_status?: string
  notes?: string
}

export interface SaveToCRMRequest {
  prospect_ids: number[]
}

export interface SavedLead {
  id: number
  lead_id: string
  business_name: string
  phone: string | null
  address: string | null
  lead_source: string
  status: string
  prospect_id: number
}

export interface SaveToCRMResponse {
  success: boolean
  saved_count: number
  skipped_count: number
  message: string
  saved_leads: SavedLead[]
}

export interface ToggleSavedRequest {
  prospect_ids: number[]
  is_saved: boolean
}

export interface ToggleSavedResponse {
  success: boolean
  updated_count: number
  message: string
}

// Website Leads Types
export interface WebsiteContact {
  id: number
  name: string
  email: string
  phone: string | null
  message: string | null
  created_at: string
}

export interface WebsiteAssessment {
  id: number
  service_type: string
  answers: Record<string, unknown>
  contact_name: string
  contact_email: string
  contact_phone: string | null
  contact_company: string | null
  notes: string | null
  created_at: string
}

export interface WebsiteLeadsStats {
  total_contacts: number
  total_assessments: number
  contacts_today: number
  assessments_today: number
  contacts_this_week: number
  assessments_this_week: number
  service_type_breakdown: Record<string, number>
}

class ProspectorApiService {
  private getHeaders(): HeadersInit {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
    }
  }

  /**
   * Run a new prospector search
   */
  async search(request: SearchRequest): Promise<SearchResult> {
    const response = await apiFetch(`${API_BASE_URL}/search`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        location: request.location,
        business_type: request.business_type || null,  // null = search all businesses
        radius_km: request.radius_km || 10,
        keyword: request.keyword || null,
        search_name: request.search_name || null,
        max_results: request.max_results || 60,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Search failed' }))
      throw new Error(error.detail || 'Failed to run prospector search')
    }

    return response.json()
  }

  /**
   * Run an enhanced prospector search with grid coverage and keyword variations
   */
  async enhancedSearch(request: EnhancedSearchRequest): Promise<EnhancedSearchResult> {
    const response = await apiFetch(`${API_BASE_URL}/enhanced-search`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        location: request.location,
        business_type: request.business_type || null,
        radius_km: request.radius_km || 10,
        keyword: request.keyword || null,
        search_name: request.search_name || null,
        use_grid_search: request.use_grid_search ?? true,
        grid_cell_km: request.grid_cell_km || 5,
        use_keyword_variations: request.use_keyword_variations ?? true,
        custom_keywords: request.custom_keywords || null,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Enhanced search failed' }))
      throw new Error(error.detail || 'Failed to run enhanced prospector search')
    }

    return response.json()
  }

  /**
   * Get keyword variations for a business type
   */
  async getKeywordVariations(businessType: string): Promise<KeywordVariations> {
    const response = await apiFetch(
      `${API_BASE_URL}/keyword-variations/${encodeURIComponent(businessType)}`,
      { headers: this.getHeaders() }
    )

    if (!response.ok) {
      throw new Error('Failed to fetch keyword variations')
    }

    return response.json()
  }

  /**
   * Get list of all searches
   */
  async getSearches(limit = 20, offset = 0): Promise<SearchSummary[]> {
    const response = await apiFetch(
      `${API_BASE_URL}/searches?limit=${limit}&offset=${offset}`,
      { headers: this.getHeaders() }
    )

    if (!response.ok) {
      throw new Error('Failed to fetch searches')
    }

    return response.json()
  }

  /**
   * Get a specific search with all prospects
   */
  async getSearch(searchId: number, filterNoWebsite = false): Promise<SearchResult> {
    const response = await apiFetch(
      `${API_BASE_URL}/searches/${searchId}?filter_no_website=${filterNoWebsite}`,
      { headers: this.getHeaders() }
    )

    if (!response.ok) {
      throw new Error('Failed to fetch search')
    }

    return response.json()
  }

  /**
   * Delete a search
   */
  async deleteSearch(searchId: number): Promise<void> {
    const response = await apiFetch(`${API_BASE_URL}/searches/${searchId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to delete search')
    }
  }

  /**
   * Update a prospect's status or notes
   */
  async updateProspect(prospectId: number, data: UpdateProspectRequest): Promise<Prospect> {
    const response = await apiFetch(`${API_BASE_URL}/prospects/${prospectId}`, {
      method: 'PATCH',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Update failed' }))
      throw new Error(error.detail || 'Failed to update prospect')
    }

    return response.json()
  }

  /**
   * Get overall statistics
   */
  async getStats(): Promise<ProspectorStats> {
    const response = await apiFetch(`${API_BASE_URL}/stats`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch stats')
    }

    return response.json()
  }

  /**
   * Export search results as CSV
   */
  async exportCsv(searchId: number, filterNoWebsite = true): Promise<Blob> {
    const response = await apiFetch(
      `${API_BASE_URL}/searches/${searchId}/export?filter_no_website=${filterNoWebsite}`,
      { headers: this.getHeaders() }
    )

    if (!response.ok) {
      throw new Error('Failed to export CSV')
    }

    return response.blob()
  }

  /**
   * Download CSV file
   */
  async downloadCsv(searchId: number, filterNoWebsite = true): Promise<void> {
    const blob = await this.exportCsv(searchId, filterNoWebsite)
    const url = window.URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `prospects_${searchId}.csv`
    document.body.appendChild(a)
    a.click()
    window.URL.revokeObjectURL(url)
    document.body.removeChild(a)
  }

  /**
   * Get all prospects without websites across all searches
   */
  async getAllNoWebsiteProspects(
    limit = 100,
    offset = 0,
    leadStatus?: string
  ): Promise<Prospect[]> {
    let url = `${API_BASE_URL}/all-prospects?limit=${limit}&offset=${offset}`
    if (leadStatus) {
      url += `&lead_status=${leadStatus}`
    }

    const response = await apiFetch(url, { headers: this.getHeaders() })

    if (!response.ok) {
      throw new Error('Failed to fetch prospects')
    }

    return response.json()
  }

  /**
   * Save selected prospects to CRM as leads
   */
  async saveToCRM(prospectIds: number[]): Promise<SaveToCRMResponse> {
    const response = await apiFetch(`${API_BASE_URL}/save-to-crm`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ prospect_ids: prospectIds }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Save to CRM failed' }))
      throw new Error(error.detail || 'Failed to save prospects to CRM')
    }

    return response.json()
  }

  /**
   * Toggle saved/bookmarked status for prospects
   */
  async toggleSaved(prospectIds: number[], isSaved: boolean): Promise<ToggleSavedResponse> {
    const response = await apiFetch(`${API_BASE_URL}/toggle-saved`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ prospect_ids: prospectIds, is_saved: isSaved }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Toggle saved failed' }))
      throw new Error(error.detail || 'Failed to toggle saved status')
    }

    return response.json()
  }

  /**
   * Get all saved/bookmarked prospects
   */
  async getSavedProspects(limit = 100, offset = 0): Promise<Prospect[]> {
    const response = await apiFetch(
      `${API_BASE_URL}/saved-prospects?limit=${limit}&offset=${offset}`,
      { headers: this.getHeaders() }
    )

    if (!response.ok) {
      throw new Error('Failed to fetch saved prospects')
    }

    return response.json()
  }

  /**
   * Clear all saved/bookmarked prospects
   */
  async clearSavedProspects(): Promise<{ message: string; cleared_count: number }> {
    const response = await apiFetch(`${API_BASE_URL}/saved-prospects/clear`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to clear saved prospects')
    }

    return response.json()
  }

  // =============================================================================
  // WEBSITE LEADS - Contact & Assessment Submissions
  // =============================================================================

  /**
   * Get website leads statistics
   */
  async getWebsiteLeadsStats(): Promise<WebsiteLeadsStats> {
    const response = await apiFetch(`${API_BASE_URL}/website-leads/stats`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch website leads stats')
    }

    return response.json()
  }

  /**
   * Get website contact submissions
   */
  async getWebsiteContacts(
    limit = 50,
    offset = 0,
    search?: string
  ): Promise<WebsiteContact[]> {
    let url = `${API_BASE_URL}/website-leads/contacts?limit=${limit}&offset=${offset}`
    if (search) {
      url += `&search=${encodeURIComponent(search)}`
    }

    const response = await apiFetch(url, { headers: this.getHeaders() })

    if (!response.ok) {
      throw new Error('Failed to fetch website contacts')
    }

    return response.json()
  }

  /**
   * Get website assessment submissions
   */
  async getWebsiteAssessments(
    limit = 50,
    offset = 0,
    serviceType?: string,
    search?: string
  ): Promise<WebsiteAssessment[]> {
    let url = `${API_BASE_URL}/website-leads/assessments?limit=${limit}&offset=${offset}`
    if (serviceType) {
      url += `&service_type=${encodeURIComponent(serviceType)}`
    }
    if (search) {
      url += `&search=${encodeURIComponent(search)}`
    }

    const response = await apiFetch(url, { headers: this.getHeaders() })

    if (!response.ok) {
      throw new Error('Failed to fetch website assessments')
    }

    return response.json()
  }

  /**
   * Get a specific website contact
   */
  async getWebsiteContact(contactId: number): Promise<WebsiteContact> {
    const response = await apiFetch(`${API_BASE_URL}/website-leads/contacts/${contactId}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch website contact')
    }

    return response.json()
  }

  /**
   * Get a specific website assessment
   */
  async getWebsiteAssessment(assessmentId: number): Promise<WebsiteAssessment> {
    const response = await apiFetch(`${API_BASE_URL}/website-leads/assessments/${assessmentId}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch website assessment')
    }

    return response.json()
  }

  /**
   * Import a website contact or assessment into My Leads
   */
  async importWebsiteLead(contactId?: number, assessmentId?: number): Promise<ImportWebsiteLeadResponse> {
    const response = await apiFetch(`${API_BASE_URL}/website-leads/import`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        contact_id: contactId || null,
        assessment_id: assessmentId || null,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to import lead' }))
      throw new Error(error.detail || 'Failed to import website lead')
    }

    return response.json()
  }

  /**
   * Create a custom lead manually
   */
  async createCustomLead(data: CreateCustomLeadRequest): Promise<CreateCustomLeadResponse> {
    const response = await apiFetch(`${API_BASE_URL}/leads/create`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create lead' }))
      throw new Error(error.detail || 'Failed to create custom lead')
    }

    return response.json()
  }

  // =============================================================================
  // ENHANCED MY LEADS API - Server-Side Pagination, Filtering, Bulk Actions
  // =============================================================================

  /**
   * Get My Leads with server-side pagination and filtering
   */
  async getMyLeads(request: MyLeadsRequest = {}): Promise<MyLeadsResponse> {
    const response = await apiFetch(`${API_BASE_URL}/my-leads`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        page: request.page || 1,
        page_size: request.page_size || 50,
        search: request.search || null,
        status_filter: request.status_filter || null,
        website_filter: request.website_filter || null,
        rating_filter: request.rating_filter || null,
        folder_id: request.folder_id || null,
        sort_field: request.sort_field || 'saved_at',
        sort_order: request.sort_order || 'desc',
      }),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch leads')
    }

    return response.json()
  }

  /**
   * Bulk update lead status for multiple prospects
   */
  async bulkUpdateStatus(prospectIds: number[], newStatus: string): Promise<BulkStatusUpdateResponse> {
    const response = await apiFetch(`${API_BASE_URL}/leads/bulk-status`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        prospect_ids: prospectIds,
        new_status: newStatus,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update status' }))
      throw new Error(error.detail || 'Failed to update lead status')
    }

    return response.json()
  }

  /**
   * Bulk delete (unsave) leads
   */
  async bulkDeleteLeads(prospectIds: number[]): Promise<BulkDeleteResponse> {
    const response = await apiFetch(`${API_BASE_URL}/leads/bulk-delete`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        prospect_ids: prospectIds,
      }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to delete leads' }))
      throw new Error(error.detail || 'Failed to delete leads')
    }

    return response.json()
  }

  /**
   * Export leads to CSV
   */
  async exportLeads(prospectIds?: number[]): Promise<Blob> {
    const response = await apiFetch(`${API_BASE_URL}/leads/bulk-export`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        prospect_ids: prospectIds || null,
      }),
    })

    if (!response.ok) {
      throw new Error('Failed to export leads')
    }

    return response.blob()
  }

  /**
   * Check for duplicate leads
   */
  async checkDuplicates(data: DuplicateCheckRequest): Promise<DuplicateCheckResponse> {
    const response = await apiFetch(`${API_BASE_URL}/leads/check-duplicates`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      throw new Error('Failed to check duplicates')
    }

    return response.json()
  }

  // =============================================================================
  // CUSTOM COLUMNS - Per-User Custom Fields for My Leads
  // =============================================================================

  /**
   * Get all custom columns and their values for the current user
   */
  async getCustomColumns(): Promise<CustomColumnsWithValues> {
    const response = await apiFetch(`${API_BASE_URL}/custom-columns`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch custom columns')
    }

    return response.json()
  }

  /**
   * Create a new custom column
   */
  async createCustomColumn(name: string): Promise<CustomColumn> {
    const response = await apiFetch(`${API_BASE_URL}/custom-columns`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ name }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create column' }))
      throw new Error(error.detail || 'Failed to create custom column')
    }

    return response.json()
  }

  /**
   * Delete a custom column
   */
  async deleteCustomColumn(columnId: number): Promise<{ success: boolean; message: string }> {
    const response = await apiFetch(`${API_BASE_URL}/custom-columns/${columnId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to delete custom column')
    }

    return response.json()
  }

  /**
   * Update a value in a custom column for a specific prospect
   */
  async updateCustomColumnValue(
    columnId: number,
    prospectId: number,
    value: string
  ): Promise<CustomColumnValue> {
    const response = await apiFetch(`${API_BASE_URL}/custom-columns/${columnId}/value`, {
      method: 'PUT',
      headers: this.getHeaders(),
      body: JSON.stringify({ prospect_id: prospectId, value }),
    })

    if (!response.ok) {
      throw new Error('Failed to update custom column value')
    }

    return response.json()
  }

  // =============================================================================
  // FOLDERS - Per-User Lead Organization
  // =============================================================================

  /**
   * Get all folders for the current user
   */
  async getFolders(): Promise<FoldersListResponse> {
    const response = await apiFetch(`${API_BASE_URL}/folders`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch folders')
    }

    return response.json()
  }

  /**
   * Get a specific folder with prospect IDs
   */
  async getFolder(folderId: number): Promise<FolderWithProspects> {
    const response = await apiFetch(`${API_BASE_URL}/folders/${folderId}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch folder')
    }

    return response.json()
  }

  /**
   * Create a new folder
   */
  async createFolder(name: string, color: string = 'gray'): Promise<Folder> {
    const response = await apiFetch(`${API_BASE_URL}/folders`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ name, color }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create folder' }))
      throw new Error(error.detail || 'Failed to create folder')
    }

    return response.json()
  }

  /**
   * Update a folder
   */
  async updateFolder(folderId: number, data: { name?: string; color?: string }): Promise<Folder> {
    const response = await apiFetch(`${API_BASE_URL}/folders/${folderId}`, {
      method: 'PUT',
      headers: this.getHeaders(),
      body: JSON.stringify(data),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update folder' }))
      throw new Error(error.detail || 'Failed to update folder')
    }

    return response.json()
  }

  /**
   * Delete a folder
   */
  async deleteFolder(folderId: number): Promise<{ success: boolean; message: string }> {
    const response = await apiFetch(`${API_BASE_URL}/folders/${folderId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to delete folder')
    }

    return response.json()
  }

  /**
   * Assign prospects to a folder
   */
  async assignToFolder(prospectIds: number[], folderId: number): Promise<AssignToFolderResponse> {
    const response = await apiFetch(`${API_BASE_URL}/folders/assign`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ prospect_ids: prospectIds, folder_id: folderId }),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to assign to folder' }))
      throw new Error(error.detail || 'Failed to assign to folder')
    }

    return response.json()
  }

  /**
   * Remove prospects from a folder
   */
  async removeFromFolder(prospectIds: number[], folderId: number): Promise<RemoveFromFolderResponse> {
    const response = await apiFetch(`${API_BASE_URL}/folders/remove`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({ prospect_ids: prospectIds, folder_id: folderId }),
    })

    if (!response.ok) {
      throw new Error('Failed to remove from folder')
    }

    return response.json()
  }

  /**
   * Get all prospects in a folder
   */
  async getFolderProspects(folderId: number, limit = 100, offset = 0): Promise<Prospect[]> {
    const response = await apiFetch(
      `${API_BASE_URL}/folders/${folderId}/prospects?limit=${limit}&offset=${offset}`,
      { headers: this.getHeaders() }
    )

    if (!response.ok) {
      throw new Error('Failed to fetch folder prospects')
    }

    return response.json()
  }
}

// Custom columns types
export interface CustomColumn {
  id: number
  name: string
  column_order: number
  created_at: string
}

export interface CustomColumnValue {
  column_id: number
  prospect_id: number
  value: string
}

export interface CustomColumnsWithValues {
  columns: CustomColumn[]
  values: Record<string, Record<string, string>> // { prospectId: { columnId: value } }
}

// Folder types
export interface Folder {
  id: number
  name: string
  color: string
  folder_order: number
  prospect_count: number
  created_at: string
}

export interface FolderWithProspects {
  id: number
  name: string
  color: string
  folder_order: number
  created_at: string
  prospect_ids: number[]
}

export interface FoldersListResponse {
  folders: Folder[]
}

export interface AssignToFolderResponse {
  success: boolean
  added_count: number
  skipped_count: number
  message: string
}

export interface RemoveFromFolderResponse {
  success: boolean
  removed_count: number
  message: string
}

export interface ImportWebsiteLeadResponse {
  success: boolean
  message: string
  prospect_id: number | null
}

export interface CreateCustomLeadRequest {
  name: string
  phone?: string
  email?: string
  company?: string
  address?: string
  website?: string
  notes?: string
  lead_status?: string
}

export interface CreateCustomLeadResponse {
  success: boolean
  message: string
  prospect_id: number | null
}

// Enhanced My Leads API types
export interface MyLeadsRequest {
  page?: number
  page_size?: number
  search?: string
  status_filter?: string
  website_filter?: string
  rating_filter?: string
  folder_id?: number | null
  sort_field?: string
  sort_order?: string
}

export interface MyLeadsResponse {
  prospects: Prospect[]
  total_count: number
  page: number
  page_size: number
  total_pages: number
  has_next: boolean
  has_prev: boolean
}

// Bulk actions types
export interface BulkStatusUpdateRequest {
  prospect_ids: number[]
  new_status: string
}

export interface BulkStatusUpdateResponse {
  success: boolean
  updated_count: number
  message: string
}

export interface BulkDeleteRequest {
  prospect_ids: number[]
}

export interface BulkDeleteResponse {
  success: boolean
  deleted_count: number
  message: string
}

export interface BulkExportRequest {
  prospect_ids?: number[]
  include_columns?: string[]
}

// Deduplication types
export interface DuplicateCheckRequest {
  name?: string
  phone?: string
  email?: string
}

export interface DuplicateMatch {
  id: number
  name: string
  phone: string | null
  email: string | null
  match_reason: string
  confidence: 'high' | 'medium' | 'low'
}

export interface DuplicateCheckResponse {
  has_duplicates: boolean
  duplicates: DuplicateMatch[]
  message: string
}

export const FOLDER_COLORS = ['gray', 'red', 'orange', 'yellow', 'green', 'cyan', 'blue', 'purple', 'pink'] as const
export type FolderColor = typeof FOLDER_COLORS[number]

export const prospectorApi = new ProspectorApiService()
