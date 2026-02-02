/**
 * WebsitePreview - Full-page preview that renders exactly like the builder canvas
 *
 * This uses the same SectionPreview components as the builder, ensuring 100% visual match.
 * Opens in a new tab with the website data from the API.
 */
import { useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { SectionPreview } from '../components/WebsiteBuilder/SectionPreview'
import { websiteBuilderApi } from '../services/websiteBuilderApi'
import { authApi } from '../services/authApi'
import type { Website, WebsitePage, DaisyUITheme } from '../types/websiteBuilder'

export const WebsitePreview = () => {
  const { websiteId } = useParams<{ websiteId: string }>()
  const [searchParams] = useSearchParams()
  const [website, setWebsite] = useState<Website | null>(null)
  const [currentPage, setCurrentPage] = useState<WebsitePage | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  // Get token from URL if provided (for new tab authentication)
  // Note: In same-origin new tab, localStorage is shared, so token should already be available
  useEffect(() => {
    const token = searchParams.get('token')
    if (token && !authApi.getToken()) {
      // Set the token for API calls only if not already set
      authApi.setToken(token)
    }
  }, [searchParams])

  // Fetch website data
  useEffect(() => {
    const fetchWebsite = async () => {
      if (!websiteId) {
        setError('No website ID provided')
        setLoading(false)
        return
      }

      try {
        setLoading(true)
        // Add cache-busting timestamp
        const data = await websiteBuilderApi.getWebsite(parseInt(websiteId))
        setWebsite(data)

        // Set the first page as current (usually Home)
        if (data.pages && data.pages.length > 0) {
          setCurrentPage(data.pages[0])
        }
        setError(null)
      } catch (err) {
        console.error('Failed to fetch website:', err)
        setError(err instanceof Error ? err.message : 'Failed to load website')
      } finally {
        setLoading(false)
      }
    }

    fetchWebsite()
  }, [websiteId])

  // Get DaisyUI theme from website config
  const daisyTheme: DaisyUITheme = (website?.theme_config?.daisyTheme as DaisyUITheme) || 'light'

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-base-200" data-theme={daisyTheme}>
        <div className="text-center">
          <span className="loading loading-spinner loading-lg text-primary"></span>
          <p className="mt-4 text-base-content">Loading preview...</p>
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-base-200" data-theme={daisyTheme}>
        <div className="text-center">
          <div className="text-error text-xl mb-2">Error</div>
          <p className="text-base-content/70">{error}</p>
        </div>
      </div>
    )
  }

  if (!website || !currentPage) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-base-200" data-theme={daisyTheme}>
        <div className="text-center">
          <p className="text-base-content/70">No content to preview</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen" data-theme={daisyTheme}>
      {/* Preview mode banner */}
      <div className="bg-primary text-primary-content text-center py-2 text-sm sticky top-0 z-50">
        Preview Mode - {website.name}
        {website.pages && website.pages.length > 1 && (
          <Select
            value={currentPage.id.toString()}
            onValueChange={(val: string) => {
              const page = website.pages?.find(p => p.id === parseInt(val))
              if (page) setCurrentPage(page)
            }}
          >
            <SelectTrigger className="ml-4 select select-xs bg-primary-focus text-primary-content">
              <SelectValue placeholder="Select page" />
            </SelectTrigger>
            <SelectContent>
              {website.pages.map(page => (
                <SelectItem key={page.id} value={page.id.toString()}>{page.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>

      {/* Render sections using the same components as the builder */}
      <div className="bg-base-100">
        {currentPage.sections.map((section) => (
          <SectionPreview
            key={section.id}
            section={section}
            isSelected={false}
            onClick={() => {}}
          />
        ))}
      </div>
    </div>
  )
}

export default WebsitePreview
