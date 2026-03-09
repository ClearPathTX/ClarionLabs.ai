/**
 * Website Builder API service
 * Create and deploy Next.js websites
 */
import { API_URL } from '../config'
import { authApi } from './authApi'
import type {
  Website,
  WebsiteSummary,
  WebsitePage,
  WebsiteAsset,
  WebsiteDeployment,
  Template,
  SectionTypeInfo,
  WebsiteStats,
  CreateWebsiteRequest,
  UpdateWebsiteRequest,
  CreatePageRequest,
  UpdatePageRequest,
  Section,
  ImageSearchResult,
  ImageSearchResponse,
} from '../types/websiteBuilder'
import { apiFetch } from './apiFetch'

const API_BASE_URL = `${API_URL}/websites`

class WebsiteBuilderApiService {
  private getHeaders(): HeadersInit {
    const token = authApi.getToken()
    return {
      'Content-Type': 'application/json',
      ...(token && { Authorization: `Bearer ${token}` }),
    }
  }

  // ==========================================================================
  // TEMPLATES & SECTION TYPES
  // ==========================================================================

  /**
   * Get available website templates
   */
  async getTemplates(): Promise<Template[]> {
    const response = await apiFetch(`${API_BASE_URL}/templates`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch templates')
    }

    return response.json()
  }

  /**
   * Get available section types for building pages
   */
  async getSectionTypes(): Promise<SectionTypeInfo[]> {
    const response = await apiFetch(`${API_BASE_URL}/section-types`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch section types')
    }

    return response.json()
  }

  // ==========================================================================
  // WEBSITE CRUD
  // ==========================================================================

  /**
   * Create a new website project
   */
  async createWebsite(request: CreateWebsiteRequest): Promise<Website> {
    const response = await apiFetch(API_BASE_URL, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create website' }))
      throw new Error(error.detail || 'Failed to create website')
    }

    return response.json()
  }

  /**
   * Get list of all websites
   */
  async getWebsites(options?: {
    status?: 'draft' | 'published' | 'archived'
    limit?: number
    offset?: number
  }): Promise<WebsiteSummary[]> {
    const params = new URLSearchParams()
    if (options?.status) params.set('status', options.status)
    if (options?.limit) params.set('limit', options.limit.toString())
    if (options?.offset) params.set('offset', options.offset.toString())

    const url = params.toString() ? `${API_BASE_URL}?${params}` : API_BASE_URL

    const response = await apiFetch(url, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch websites')
    }

    return response.json()
  }

  /**
   * Get a website with all its pages, assets, and deployments
   */
  async getWebsite(websiteId: number): Promise<Website> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      if (response.status === 404) {
        throw new Error('Website not found')
      }
      throw new Error('Failed to fetch website')
    }

    return response.json()
  }

  /**
   * Update a website's settings
   */
  async updateWebsite(websiteId: number, request: UpdateWebsiteRequest): Promise<Website> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}`, {
      method: 'PUT',
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update website' }))
      throw new Error(error.detail || 'Failed to update website')
    }

    return response.json()
  }

  /**
   * Delete a website and all its pages, assets, and deployments
   */
  async deleteWebsite(websiteId: number): Promise<void> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to delete website')
    }
  }

  // ==========================================================================
  // PAGE CRUD
  // ==========================================================================

  /**
   * Add a new page to a website
   */
  async createPage(websiteId: number, request: CreatePageRequest): Promise<WebsitePage> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/pages`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to create page' }))
      throw new Error(error.detail || 'Failed to create page')
    }

    return response.json()
  }

  /**
   * Update a page's content and settings
   */
  async updatePage(
    websiteId: number,
    pageId: number,
    request: UpdatePageRequest
  ): Promise<WebsitePage> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/pages/${pageId}`, {
      method: 'PUT',
      headers: this.getHeaders(),
      body: JSON.stringify(request),
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to update page' }))
      throw new Error(error.detail || 'Failed to update page')
    }

    return response.json()
  }

  /**
   * Delete a page from a website
   */
  async deletePage(websiteId: number, pageId: number): Promise<void> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/pages/${pageId}`, {
      method: 'DELETE',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to delete page')
    }
  }

  /**
   * Reorder pages by providing ordered list of page IDs
   */
  async reorderPages(websiteId: number, pageIds: number[]): Promise<void> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/pages/reorder`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify(pageIds),
    })

    if (!response.ok) {
      throw new Error('Failed to reorder pages')
    }
  }

  // ==========================================================================
  // SECTION HELPERS
  // ==========================================================================

  /**
   * Add a section to a page
   */
  async addSection(
    websiteId: number,
    pageId: number,
    section: Section,
    position?: number
  ): Promise<{ message: string; section_id: string }> {
    const params = position !== undefined ? `?position=${position}` : ''
    const response = await apiFetch(
      `${API_BASE_URL}/${websiteId}/pages/${pageId}/sections${params}`,
      {
        method: 'POST',
        headers: this.getHeaders(),
        body: JSON.stringify(section),
      }
    )

    if (!response.ok) {
      throw new Error('Failed to add section')
    }

    return response.json()
  }

  /**
   * Remove a section from a page
   */
  async removeSection(websiteId: number, pageId: number, sectionId: string): Promise<void> {
    const response = await apiFetch(
      `${API_BASE_URL}/${websiteId}/pages/${pageId}/sections/${sectionId}`,
      {
        method: 'DELETE',
        headers: this.getHeaders(),
      }
    )

    if (!response.ok) {
      throw new Error('Failed to remove section')
    }
  }

  // ==========================================================================
  // STATS
  // ==========================================================================

  /**
   * Get summary statistics for the user's websites
   */
  async getStats(): Promise<WebsiteStats> {
    const response = await apiFetch(`${API_BASE_URL}/stats/summary`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch stats')
    }

    return response.json()
  }

  // ==========================================================================
  // IMAGE SEARCH (to be implemented)
  // ==========================================================================

  /**
   * Search for images from Freepik or Unsplash
   */
  async searchImages(
    query: string,
    source: 'freepik' | 'unsplash' = 'unsplash',
    page: number = 1,
    perPage: number = 20
  ): Promise<ImageSearchResponse> {
    const params = new URLSearchParams({
      query,
      source,
      page: page.toString(),
      per_page: perPage.toString(),
    })

    const response = await apiFetch(`${API_BASE_URL}/images/search?${params}`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to search images')
    }

    return response.json()
  }

  /**
   * Download an image and add it as an asset
   */
  async addImageAsset(
    websiteId: number,
    imageResult: ImageSearchResult
  ): Promise<WebsiteAsset> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/assets/from-url`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: JSON.stringify({
        url: imageResult.url,
        source: imageResult.source,
        source_id: imageResult.id,
        alt_text: imageResult.alt_text,
        attribution: imageResult.attribution,
      }),
    })

    if (!response.ok) {
      throw new Error('Failed to add image asset')
    }

    return response.json()
  }

  /**
   * Upload an image file from the user's computer
   */
  async uploadImage(
    websiteId: number,
    file: File
  ): Promise<WebsiteAsset & { file_url: string }> {
    const token = authApi.getToken()
    const formData = new FormData()
    formData.append('file', file)

    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/assets/upload`, {
      method: 'POST',
      headers: {
        ...(token && { Authorization: `Bearer ${token}` }),
      },
      body: formData,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Failed to upload image' }))
      throw new Error(error.detail || 'Failed to upload image')
    }

    return response.json()
  }

  // ==========================================================================
  // DEPLOYMENT (to be implemented)
  // ==========================================================================

  /**
   * Deploy website to GitHub + Vercel
   */
  async deployWebsite(
    websiteId: number,
    options?: { repo_name?: string; private?: boolean }
  ): Promise<WebsiteDeployment> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/deploy`, {
      method: 'POST',
      headers: this.getHeaders(),
      body: options ? JSON.stringify(options) : undefined,
    })

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: 'Deployment failed' }))
      throw new Error(error.detail || 'Failed to deploy website')
    }

    return response.json()
  }

  /**
   * Get deployment status
   */
  async getDeploymentStatus(deploymentId: number): Promise<WebsiteDeployment> {
    const response = await apiFetch(`${API_BASE_URL}/deployments/${deploymentId}/status`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to get deployment status')
    }

    return response.json()
  }

  /**
   * Get deployment history for a website
   */
  async getDeployments(websiteId: number): Promise<WebsiteDeployment[]> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/deployments`, {
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to fetch deployments')
    }

    return response.json()
  }

  // ==========================================================================
  // CODE GENERATION (to be implemented)
  // ==========================================================================

  /**
   * Generate preview HTML for a page
   */
  async getPreviewHtml(websiteId: number, pageId: number): Promise<string> {
    const response = await apiFetch(
      `${API_BASE_URL}/${websiteId}/pages/${pageId}/preview`,
      {
        headers: this.getHeaders(),
      }
    )

    if (!response.ok) {
      throw new Error('Failed to generate preview')
    }

    return response.text()
  }

  /**
   * Get the URL for full website preview (opens in new tab)
   */
  getPreviewUrl(websiteId: number): string {
    const token = authApi.getToken()
    // Include token as query param for authentication in new tab
    return `${API_BASE_URL}/${websiteId}/preview${token ? `?token=${token}` : ''}`
  }

  /**
   * Generate full Next.js project (streaming)
   */
  async generateProject(websiteId: number): Promise<Response> {
    const response = await apiFetch(`${API_BASE_URL}/${websiteId}/generate`, {
      method: 'POST',
      headers: this.getHeaders(),
    })

    if (!response.ok) {
      throw new Error('Failed to generate project')
    }

    return response
  }
}

export const websiteBuilderApi = new WebsiteBuilderApiService()
