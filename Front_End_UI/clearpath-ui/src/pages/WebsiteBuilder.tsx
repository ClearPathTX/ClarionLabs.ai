/**
 * Website Builder Page
 *
 * Visual website builder with drag-and-drop sections, live preview, and deployment.
 */
import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Plus,
  Globe,
  Layout,
  Trash2,
  Edit3,
  ExternalLink,
  Loader2,
  AlertCircle,
  FileText,
  Rocket,
  Eye,
  Settings,
  Monitor,
  Tablet,
  Smartphone,
  ArrowLeft,
  Save,
  Undo,
  Redo,
  X,
  Check,
  Palette,
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { ProfileButton } from '../components/ProfileButton'
import { websiteBuilderApi } from '../services/websiteBuilderApi'
import {
  SectionToolbox,
  PageNavigator,
  BuilderCanvas,
  PropertiesPanel,
  ImagePicker,
  DeployModal,
  ThemeSelector,
  GlobalStylesPanel,
} from '../components/WebsiteBuilder'
import { getDefaultContent } from '../config/sectionRegistry'
import type {
  Website,
  WebsiteSummary,
  WebsitePage,
  WebsiteDeployment,
  Template,
  SectionTypeInfo,
  WebsiteStats,
  Section,
  SectionType,
  DaisyUITheme,
} from '../types/websiteBuilder'

type ViewMode = 'list' | 'builder' | 'create'
type PreviewDevice = 'desktop' | 'tablet' | 'mobile'

const statusColors: Record<string, string> = {
  draft: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30',
  published: 'bg-green-500/20 text-green-400 border-green-500/30',
  archived: 'bg-gray-500/20 text-gray-400 border-gray-500/30',
}

const statusLabels: Record<string, string> = {
  draft: 'Draft',
  published: 'Published',
  archived: 'Archived',
}

export const WebsiteBuilder = () => {
  const navigate = useNavigate()

  // View state
  const [viewMode, setViewMode] = useState<ViewMode>('list')
  const [isLoading, setIsLoading] = useState(false)
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isDirty, setIsDirty] = useState(false)
  const [saveStatus, setSaveStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')

  // Data state
  const [websites, setWebsites] = useState<WebsiteSummary[]>([])
  const [templates, setTemplates] = useState<Template[]>([])
  const [_sectionTypes, setSectionTypes] = useState<SectionTypeInfo[]>([])
  const [stats, setStats] = useState<WebsiteStats | null>(null)

  // Current website being edited
  const [currentWebsite, setCurrentWebsite] = useState<Website | null>(null)
  const [selectedPageId, setSelectedPageId] = useState<number | null>(null)
  const [selectedSectionId, setSelectedSectionId] = useState<string | null>(null)
  const [previewDevice, setPreviewDevice] = useState<PreviewDevice>('desktop')

  // Undo/Redo stacks
  const [undoStack, setUndoStack] = useState<Section[][]>([])
  const [redoStack, setRedoStack] = useState<Section[][]>([])

  // Create form state
  const [newWebsiteName, setNewWebsiteName] = useState('')
  const [newWebsiteDescription, setNewWebsiteDescription] = useState('')
  const [selectedTemplateId, setSelectedTemplateId] = useState<string>('blank')

  // Dragging state (for toolbox)
  const [_draggingSection, setDraggingSection] = useState<SectionType | null>(null)

  // Image picker state
  const [isImagePickerOpen, setIsImagePickerOpen] = useState(false)
  const [imagePickerField, setImagePickerField] = useState<string | null>(null)

  // Deploy modal state
  const [isDeployModalOpen, setIsDeployModalOpen] = useState(false)

  // Theme selector state
  const [isThemeSelectorOpen, setIsThemeSelectorOpen] = useState(false)

  // Global styles panel state
  const [isGlobalStylesOpen, setIsGlobalStylesOpen] = useState(false)

  // Get selected page
  const selectedPage = currentWebsite?.pages.find((p) => p.id === selectedPageId) || null
  const selectedSection = selectedPage?.sections.find((s) => s.id === selectedSectionId) || null

  // Load initial data
  useEffect(() => {
    loadInitialData()
  }, [])

  const loadInitialData = async () => {
    setIsLoading(true)
    setError(null)
    try {
      const [websitesData, templatesData, sectionTypesData, statsData] = await Promise.all([
        websiteBuilderApi.getWebsites(),
        websiteBuilderApi.getTemplates(),
        websiteBuilderApi.getSectionTypes(),
        websiteBuilderApi.getStats(),
      ])
      setWebsites(websitesData)
      setTemplates(templatesData)
      setSectionTypes(sectionTypesData)
      setStats(statsData)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load data')
    } finally {
      setIsLoading(false)
    }
  }

  // Save current page state for undo
  const saveUndoState = useCallback(() => {
    if (selectedPage) {
      setUndoStack((prev) => [...prev.slice(-19), [...selectedPage.sections]])
      setRedoStack([])
    }
  }, [selectedPage])

  // Update page sections locally
  const updatePageSections = useCallback((newSections: Section[]) => {
    console.log('[Update] updatePageSections called', {
      hasWebsite: !!currentWebsite,
      pageId: selectedPageId,
      newSectionsCount: newSections?.length
    })

    if (!currentWebsite || !selectedPageId) {
      console.log('[Update] Aborted: missing website or pageId')
      return
    }

    setCurrentWebsite((prev) => {
      if (!prev) return prev
      return {
        ...prev,
        pages: prev.pages.map((p) =>
          p.id === selectedPageId ? { ...p, sections: newSections } : p
        ),
      }
    })
    console.log('[Update] Setting isDirty = true')
    setIsDirty(true)
  }, [currentWebsite, selectedPageId])

  // Handle undo
  const handleUndo = () => {
    if (undoStack.length === 0 || !selectedPage) return

    setRedoStack((prev) => [...prev, [...selectedPage.sections]])
    const previousState = undoStack[undoStack.length - 1]
    setUndoStack((prev) => prev.slice(0, -1))
    updatePageSections(previousState)
  }

  // Handle redo
  const handleRedo = () => {
    if (redoStack.length === 0 || !selectedPage) return

    setUndoStack((prev) => [...prev, [...selectedPage.sections]])
    const nextState = redoStack[redoStack.length - 1]
    setRedoStack((prev) => prev.slice(0, -1))
    updatePageSections(nextState)
  }

  // Save page to server - force option bypasses isDirty check
  const handleSavePage = useCallback(async (force = false) => {
    console.log('[Save] handleSavePage called', {
      hasWebsite: !!currentWebsite,
      hasPage: !!selectedPage,
      isDirty,
      force,
      pageId: selectedPage?.id,
      sectionsCount: selectedPage?.sections?.length
    })

    if (!currentWebsite || !selectedPage) {
      console.log('[Save] Aborted: missing website or page')
      return
    }

    // Skip if not dirty and not forced
    if (!isDirty && !force) {
      console.log('[Save] Aborted: no changes to save (isDirty=false)')
      return
    }

    setIsSaving(true)
    setSaveStatus('saving')
    try {
      console.log('[Save] Sending sections to API:')
      selectedPage.sections.forEach((s, i) => {
        const contentPreview = {
          headline: s.content?.headline,
          title: s.content?.title,
          buttonText: s.content?.buttonText,
          logoText: s.content?.logoText
        }
        console.log(`[Save]   Section ${i}: type=${s.type}, content=`, contentPreview)
      })
      const result = await websiteBuilderApi.updatePage(currentWebsite.id, selectedPage.id, {
        sections: selectedPage.sections,
      })
      console.log('[Save] Success! Response sections:', result.sections?.length)
      setIsDirty(false)
      setSaveStatus('saved')
      // Reset to idle after 2 seconds
      setTimeout(() => setSaveStatus('idle'), 2000)
    } catch (err) {
      console.error('[Save] FAILED:', err)
      setSaveStatus('error')
      setError(err instanceof Error ? err.message : 'Failed to save')
      // Reset to idle after 3 seconds
      setTimeout(() => setSaveStatus('idle'), 3000)
    } finally {
      setIsSaving(false)
    }
  }, [currentWebsite, selectedPage, isDirty])

  // Auto-save after 3 seconds of inactivity
  useEffect(() => {
    if (!isDirty) return

    const timer = setTimeout(() => {
      handleSavePage()
    }, 3000)

    return () => clearTimeout(timer)
  }, [isDirty, selectedPage?.sections, handleSavePage])

  // Website CRUD handlers
  const handleCreateWebsite = async () => {
    if (!newWebsiteName.trim()) {
      setError('Please enter a website name')
      return
    }

    setIsLoading(true)
    setError(null)
    try {
      const website = await websiteBuilderApi.createWebsite({
        name: newWebsiteName.trim(),
        description: newWebsiteDescription.trim() || undefined,
        template_id: selectedTemplateId,
      })
      setCurrentWebsite(website)
      if (website.pages.length > 0) {
        setSelectedPageId(website.pages[0].id)
      }
      setViewMode('builder')
      setNewWebsiteName('')
      setNewWebsiteDescription('')
      setSelectedTemplateId('blank')
      const updatedWebsites = await websiteBuilderApi.getWebsites()
      setWebsites(updatedWebsites)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create website')
    } finally {
      setIsLoading(false)
    }
  }

  const handleOpenWebsite = async (websiteId: number) => {
    setIsLoading(true)
    setError(null)
    try {
      const website = await websiteBuilderApi.getWebsite(websiteId)
      setCurrentWebsite(website)
      if (website.pages.length > 0) {
        setSelectedPageId(website.pages[0].id)
      }
      setViewMode('builder')
      setUndoStack([])
      setRedoStack([])
      setIsDirty(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load website')
    } finally {
      setIsLoading(false)
    }
  }

  const handleDeleteWebsite = async (websiteId: number) => {
    if (!confirm('Are you sure you want to delete this website?')) return

    setIsLoading(true)
    setError(null)
    try {
      await websiteBuilderApi.deleteWebsite(websiteId)
      setWebsites(websites.filter((w) => w.id !== websiteId))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete website')
    } finally {
      setIsLoading(false)
    }
  }

  const handleBackToList = async () => {
    if (isDirty) {
      await handleSavePage()
    }
    setCurrentWebsite(null)
    setSelectedPageId(null)
    setSelectedSectionId(null)
    setViewMode('list')
    setUndoStack([])
    setRedoStack([])
    setIsDirty(false)
    loadInitialData()
  }

  // Page handlers
  const handleAddPage = async () => {
    if (!currentWebsite) return

    const pageName = prompt('Enter page name:', 'New Page')
    if (!pageName) return

    const pagePath = '/' + pageName.toLowerCase().replace(/\s+/g, '-')

    try {
      const newPage = await websiteBuilderApi.createPage(currentWebsite.id, {
        name: pageName,
        path: pagePath,
        sections: [],
        show_in_nav: true,
      })

      setCurrentWebsite((prev) => {
        if (!prev) return prev
        return { ...prev, pages: [...prev.pages, newPage] }
      })
      setSelectedPageId(newPage.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create page')
    }
  }

  const handleDeletePage = async (pageId: number) => {
    if (!currentWebsite) return

    try {
      await websiteBuilderApi.deletePage(currentWebsite.id, pageId)
      setCurrentWebsite((prev) => {
        if (!prev) return prev
        const newPages = prev.pages.filter((p) => p.id !== pageId)
        if (selectedPageId === pageId && newPages.length > 0) {
          setSelectedPageId(newPages[0].id)
        }
        return { ...prev, pages: newPages }
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete page')
    }
  }

  const handleRenamePage = async (pageId: number, newName: string) => {
    if (!currentWebsite) return

    try {
      const updatedPage = await websiteBuilderApi.updatePage(currentWebsite.id, pageId, {
        name: newName,
      })

      setCurrentWebsite((prev) => {
        if (!prev) return prev
        return {
          ...prev,
          pages: prev.pages.map((p) => (p.id === pageId ? updatedPage : p)),
        }
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to rename page')
    }
  }

  const handleReorderPages = async (pageIds: number[]) => {
    if (!currentWebsite) return

    try {
      await websiteBuilderApi.reorderPages(currentWebsite.id, pageIds)

      setCurrentWebsite((prev) => {
        if (!prev) return prev
        const reorderedPages = pageIds
          .map((id) => prev.pages.find((p) => p.id === id))
          .filter(Boolean) as WebsitePage[]
        return { ...prev, pages: reorderedPages }
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reorder pages')
    }
  }

  // Generate a unique ID for new sections
  const generateSectionId = () => {
    return `section-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`
  }

  // Section handlers
  const handleAddSection = (section: Section, position?: number) => {
    if (!selectedPage) return

    saveUndoState()
    const newSections = [...selectedPage.sections]
    if (position !== undefined) {
      newSections.splice(position, 0, section)
    } else {
      newSections.push(section)
    }
    updatePageSections(newSections)
    setSelectedSectionId(section.id)
  }

  // Handle adding a section by type (from toolbox click)
  const handleAddSectionByType = (type: SectionType) => {
    if (!selectedPage) return

    const newSection: Section = {
      id: generateSectionId(),
      type,
      content: getDefaultContent(type),
      settings: {},
    }
    handleAddSection(newSection)
  }

  const handleDeleteSection = (sectionId: string) => {
    if (!selectedPage) return

    saveUndoState()
    const newSections = selectedPage.sections.filter((s) => s.id !== sectionId)
    updatePageSections(newSections)
    if (selectedSectionId === sectionId) {
      setSelectedSectionId(null)
    }
  }

  const handleDuplicateSection = (sectionId: string) => {
    if (!selectedPage) return

    const section = selectedPage.sections.find((s) => s.id === sectionId)
    if (!section) return

    saveUndoState()
    const duplicatedSection: Section = {
      ...section,
      id: `section-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`,
      content: { ...section.content },
      settings: { ...section.settings },
    }

    const index = selectedPage.sections.findIndex((s) => s.id === sectionId)
    const newSections = [...selectedPage.sections]
    newSections.splice(index + 1, 0, duplicatedSection)
    updatePageSections(newSections)
    setSelectedSectionId(duplicatedSection.id)
  }

  const handleMoveSection = (sectionId: string, direction: 'up' | 'down') => {
    if (!selectedPage) return

    const index = selectedPage.sections.findIndex((s) => s.id === sectionId)
    if (index === -1) return
    if (direction === 'up' && index === 0) return
    if (direction === 'down' && index === selectedPage.sections.length - 1) return

    saveUndoState()
    const newSections = [...selectedPage.sections]
    const newIndex = direction === 'up' ? index - 1 : index + 1
    ;[newSections[index], newSections[newIndex]] = [newSections[newIndex], newSections[index]]
    updatePageSections(newSections)
  }

  const handleReorderSections = (sectionIds: string[]) => {
    if (!selectedPage) return

    saveUndoState()
    const reorderedSections = sectionIds
      .map((id) => selectedPage.sections.find((s) => s.id === id))
      .filter(Boolean) as Section[]
    updatePageSections(reorderedSections)
  }

  const handleUpdateSection = (sectionId: string, updates: Partial<Section>) => {
    if (!selectedPage) return

    saveUndoState()
    const newSections = selectedPage.sections.map((s) =>
      s.id === sectionId ? { ...s, ...updates } : s
    )
    updatePageSections(newSections)
  }

  const handleUpdatePage = async (updates: Partial<WebsitePage>) => {
    if (!currentWebsite || !selectedPage) return

    try {
      const updatedPage = await websiteBuilderApi.updatePage(
        currentWebsite.id,
        selectedPage.id,
        updates
      )

      setCurrentWebsite((prev) => {
        if (!prev) return prev
        return {
          ...prev,
          pages: prev.pages.map((p) => (p.id === selectedPage.id ? updatedPage : p)),
        }
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update page')
    }
  }

  const handleOpenImagePicker = (field: string) => {
    setImagePickerField(field)
    setIsImagePickerOpen(true)
  }

  const handleImageSelect = (imageUrl: string, asset?: { id: number; attribution?: string }) => {
    if (!selectedSection || !imagePickerField) return

    saveUndoState()

    // Update the section content with the selected image
    const updatedContent = { ...selectedSection.content }

    // Handle nested field paths (e.g., "items.0.image")
    const fieldParts = imagePickerField.split('.')
    if (fieldParts.length === 1) {
      // Simple field like "image" or "backgroundImage"
      updatedContent[imagePickerField] = imageUrl
      if (asset?.attribution) {
        updatedContent[`${imagePickerField}Attribution`] = asset.attribution
      }
    } else if (fieldParts.length === 3 && fieldParts[0] === 'items') {
      // Array field like "items.0.image"
      const arrayIndex = parseInt(fieldParts[1])
      const fieldName = fieldParts[2]
      if (Array.isArray(updatedContent.items) && updatedContent.items[arrayIndex]) {
        updatedContent.items = [...updatedContent.items]
        updatedContent.items[arrayIndex] = {
          ...updatedContent.items[arrayIndex],
          [fieldName]: imageUrl,
        }
        if (asset?.attribution) {
          updatedContent.items[arrayIndex][`${fieldName}Attribution`] = asset.attribution
        }
      }
    }

    handleUpdateSection(selectedSection.id, { content: updatedContent })
    setIsImagePickerOpen(false)
    setImagePickerField(null)
  }

  // ==========================================================================
  // RENDER: Website List View
  // ==========================================================================
  const renderListView = () => (
    <div className="space-y-6">
      {/* Stats Cards */}
      {stats && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
          <Card>
            <CardContent className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-blue-500/20 rounded-lg">
                  <Globe className="w-5 h-5 text-blue-400" />
                </div>
                <div>
                  <div className="text-2xl font-bold">{stats.total_websites}</div>
                  <div className="text-sm text-gray-400">Total Websites</div>
                </div>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-yellow-500/20 rounded-lg">
                  <Edit3 className="w-5 h-5 text-yellow-400" />
                </div>
                <div>
                  <div className="text-2xl font-bold">{stats.draft_websites}</div>
                  <div className="text-sm text-gray-400">Drafts</div>
                </div>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-green-500/20 rounded-lg">
                  <Rocket className="w-5 h-5 text-green-400" />
                </div>
                <div>
                  <div className="text-2xl font-bold">{stats.total_deployments}</div>
                  <div className="text-sm text-gray-400">Deployed</div>
                </div>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <div className="flex items-center gap-3">
                <div className="p-2 bg-purple-500/20 rounded-lg">
                  <FileText className="w-5 h-5 text-purple-400" />
                </div>
                <div>
                  <div className="text-2xl font-bold">{stats.total_pages}</div>
                  <div className="text-sm text-gray-400">Total Pages</div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Create New Website Button */}
      <div className="flex justify-between items-center">
        <h2 className="text-xl font-semibold">Your Websites</h2>
        <Button onClick={() => setViewMode('create')} className="gap-2">
          <Plus className="w-4 h-4" />
          Create Website
        </Button>
      </div>

      {/* Websites Grid */}
      {websites.length === 0 ? (
        <Card>
          <CardContent className="p-12 text-center">
            <Globe className="w-12 h-12 text-gray-500 mx-auto mb-4" />
            <h3 className="text-lg font-medium mb-2">No websites yet</h3>
            <p className="text-gray-400 mb-4">Create your first website to get started</p>
            <Button onClick={() => setViewMode('create')} className="gap-2">
              <Plus className="w-4 h-4" />
              Create Website
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {websites.map((website) => (
            <Card
              key={website.id}
              className="hover:border-lime-500/50 transition-colors cursor-pointer"
              onClick={() => handleOpenWebsite(website.id)}
            >
              <CardContent className="p-4">
                <div className="flex items-start justify-between mb-3">
                  <div className="flex items-center gap-3">
                    <div className="p-2 bg-gradient-to-br from-lime-500/20 to-amber-500/20 rounded-lg">
                      <Globe className="w-5 h-5 text-lime-400" />
                    </div>
                    <div>
                      <h3 className="font-medium">{website.name}</h3>
                      <p className="text-sm text-gray-400">
                        {website.page_count} page{website.page_count !== 1 ? 's' : ''}
                      </p>
                    </div>
                  </div>
                  <span
                    className={`px-2 py-1 text-xs rounded-full border ${statusColors[website.status]}`}
                  >
                    {statusLabels[website.status]}
                  </span>
                </div>

                {website.description && (
                  <p className="text-sm text-gray-400 mb-3 line-clamp-2">{website.description}</p>
                )}

                {website.latest_deployment_url && (
                  <a
                    href={website.latest_deployment_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-1 text-sm text-lime-400 hover:text-lime-300"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <ExternalLink className="w-3 h-3" />
                    View live site
                  </a>
                )}

                <div className="flex items-center justify-between mt-4 pt-3 border-t border-gray-700">
                  <span className="text-xs text-gray-500">
                    Updated {new Date(website.updated_at || website.created_at).toLocaleDateString()}
                  </span>
                  <div className="flex gap-2" onClick={(e) => e.stopPropagation()}>
                    <button
                      className="p-1.5 hover:bg-gray-700 rounded-lg transition-colors"
                      onClick={() => handleOpenWebsite(website.id)}
                      title="Edit"
                    >
                      <Edit3 className="w-4 h-4 text-gray-400" />
                    </button>
                    <button
                      className="p-1.5 hover:bg-red-500/20 rounded-lg transition-colors"
                      onClick={() => handleDeleteWebsite(website.id)}
                      title="Delete"
                    >
                      <Trash2 className="w-4 h-4 text-red-400" />
                    </button>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )

  // ==========================================================================
  // RENDER: Create Website View
  // ==========================================================================
  const renderCreateView = () => (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="flex items-center gap-4 mb-6">
        <button
          onClick={() => setViewMode('list')}
          className="p-2 hover:bg-gray-700 rounded-lg transition-colors"
        >
          <ArrowLeft className="w-5 h-5" />
        </button>
        <h2 className="text-xl font-semibold">Create New Website</h2>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Website Details</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">
              Website Name <span className="text-red-400">*</span>
            </label>
            <input
              type="text"
              value={newWebsiteName}
              onChange={(e) => setNewWebsiteName(e.target.value)}
              placeholder="My Awesome Website"
              className="w-full px-4 py-2 bg-gray-800 border border-gray-700 rounded-lg focus:border-lime-500 focus:ring-1 focus:ring-lime-500 outline-none"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-300 mb-1">Description</label>
            <textarea
              value={newWebsiteDescription}
              onChange={(e) => setNewWebsiteDescription(e.target.value)}
              placeholder="A brief description of your website..."
              rows={3}
              className="w-full px-4 py-2 bg-gray-800 border border-gray-700 rounded-lg focus:border-lime-500 focus:ring-1 focus:ring-lime-500 outline-none resize-none"
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Choose a Template</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {templates.map((template) => (
              <div
                key={template.id}
                onClick={() => setSelectedTemplateId(template.id)}
                className={`p-4 border rounded-lg cursor-pointer transition-all ${
                  selectedTemplateId === template.id
                    ? 'border-lime-500 bg-lime-500/10'
                    : 'border-gray-700 hover:border-gray-600'
                }`}
              >
                <div className="flex items-center gap-2 mb-2">
                  {selectedTemplateId === template.id ? (
                    <Check className="w-5 h-5 text-lime-400" />
                  ) : (
                    <Layout className="w-5 h-5 text-gray-400" />
                  )}
                  <h4 className="font-medium">{template.name}</h4>
                </div>
                <p className="text-sm text-gray-400 mb-2">{template.description}</p>
                <p className="text-xs text-gray-500">
                  {template.page_count} page{template.page_count !== 1 ? 's' : ''}
                </p>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      <div className="flex justify-end gap-3">
        <Button variant="secondary" onClick={() => setViewMode('list')}>
          Cancel
        </Button>
        <Button onClick={handleCreateWebsite} disabled={isLoading} className="gap-2">
          {isLoading ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              Creating...
            </>
          ) : (
            <>
              <Plus className="w-4 h-4" />
              Create Website
            </>
          )}
        </Button>
      </div>
    </div>
  )

  // ==========================================================================
  // RENDER: Builder View
  // ==========================================================================
  const renderBuilderView = () => {
    if (!currentWebsite) return null

    return (
      <div className="flex h-[calc(100vh-56px)]">
        {/* Left Sidebar - Pages & Section Toolbox */}
        <div className="w-56 border-r border-gray-800 bg-gray-900/50 flex flex-col">
          {/* Header with back button */}
          <div className="px-3 py-2.5 border-b border-gray-800 bg-gray-900">
            <div className="flex items-center gap-2">
              <button
                onClick={handleBackToList}
                className="p-1 hover:bg-gray-800 rounded transition-colors text-gray-400 hover:text-white"
                title="Back to list"
              >
                <ArrowLeft className="w-4 h-4" />
              </button>
              <h3 className="font-medium truncate text-sm flex-1">{currentWebsite.name}</h3>
              {isDirty && (
                <div className="w-1.5 h-1.5 bg-amber-500 rounded-full flex-shrink-0" title="Unsaved changes" />
              )}
            </div>
          </div>

          {/* Pages List */}
          <div className="border-b border-gray-800">
            <div className="px-3 py-2 text-[10px] font-semibold text-gray-500 uppercase tracking-wider">
              Pages
            </div>
            <div className="px-2 pb-2">
              <PageNavigator
                pages={currentWebsite.pages}
                selectedPageId={selectedPageId}
                onSelectPage={(id) => {
                  setSelectedPageId(id)
                  setSelectedSectionId(null)
                }}
                onAddPage={handleAddPage}
                onDeletePage={handleDeletePage}
                onRenamePage={handleRenamePage}
                onReorderPages={handleReorderPages}
              />
            </div>
          </div>

          {/* Section Toolbox */}
          <div className="flex-1 overflow-y-auto">
            <div className="px-3 py-2 text-[10px] font-semibold text-gray-500 uppercase tracking-wider sticky top-0 bg-gray-900/95 backdrop-blur-sm z-10">
              Add Section
            </div>
            <div className="px-2 pb-4">
              <SectionToolbox
                onDragStart={(type) => setDraggingSection(type)}
                onAddSection={handleAddSectionByType}
              />
            </div>
          </div>
        </div>

        {/* Main Content - Canvas */}
        <div className="flex-1 flex flex-col bg-gray-950 min-w-0">
          {/* Toolbar */}
          <div className="h-11 border-b border-gray-800 flex items-center justify-between px-3 bg-gray-900/80 backdrop-blur-sm">
            <div className="flex items-center gap-1">
              <button
                onClick={handleUndo}
                disabled={undoStack.length === 0}
                className="p-1.5 hover:bg-gray-800 rounded transition-colors disabled:opacity-30 disabled:cursor-not-allowed text-gray-400 hover:text-white"
                title="Undo (Ctrl+Z)"
              >
                <Undo className="w-4 h-4" />
              </button>
              <button
                onClick={handleRedo}
                disabled={redoStack.length === 0}
                className="p-1.5 hover:bg-gray-800 rounded transition-colors disabled:opacity-30 disabled:cursor-not-allowed text-gray-400 hover:text-white"
                title="Redo (Ctrl+Y)"
              >
                <Redo className="w-4 h-4" />
              </button>

              <div className="w-px h-5 bg-gray-700 mx-2" />

              {isSaving && (
                <span className="text-xs text-gray-500 flex items-center gap-1">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Saving...
                </span>
              )}
              {!isSaving && isDirty && (
                <span className="text-xs text-amber-500/80">Unsaved</span>
              )}
            </div>

            <div className="flex items-center gap-0.5 bg-gray-800/50 rounded-lg p-0.5">
              <button
                onClick={() => setPreviewDevice('desktop')}
                className={`p-1.5 rounded transition-colors ${
                  previewDevice === 'desktop' ? 'bg-gray-700 text-white' : 'text-gray-500 hover:text-gray-300'
                }`}
                title="Desktop"
              >
                <Monitor className="w-4 h-4" />
              </button>
              <button
                onClick={() => setPreviewDevice('tablet')}
                className={`p-1.5 rounded transition-colors ${
                  previewDevice === 'tablet' ? 'bg-gray-700 text-white' : 'text-gray-500 hover:text-gray-300'
                }`}
                title="Tablet"
              >
                <Tablet className="w-4 h-4" />
              </button>
              <button
                onClick={() => setPreviewDevice('mobile')}
                className={`p-1.5 rounded transition-colors ${
                  previewDevice === 'mobile' ? 'bg-gray-700 text-white' : 'text-gray-500 hover:text-gray-300'
                }`}
                title="Mobile"
              >
                <Smartphone className="w-4 h-4" />
              </button>
            </div>

            <div className="flex items-center gap-1.5">
              {/* Save status indicator */}
              {saveStatus === 'saved' && (
                <span className="text-xs text-green-400 flex items-center gap-1">
                  <Check className="w-3 h-3" />
                  Saved
                </span>
              )}
              {saveStatus === 'error' && (
                <span className="text-xs text-red-400 flex items-center gap-1">
                  <AlertCircle className="w-3 h-3" />
                  Error
                </span>
              )}
              <Button
                variant="secondary"
                size="sm"
                className="gap-1.5 h-8 px-3 text-xs"
                onClick={() => handleSavePage(true)}
                disabled={isSaving}
              >
                {isSaving ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Save className="w-3.5 h-3.5" />
                )}
                {isSaving ? 'Saving...' : 'Save'}
              </Button>
              <Button
                variant="secondary"
                size="sm"
                className="gap-1.5 h-8 px-3 text-xs"
                onClick={() => setIsThemeSelectorOpen(true)}
              >
                <Palette className="w-3.5 h-3.5" />
                Theme
              </Button>
              <Button
                variant="secondary"
                size="sm"
                className="gap-1.5 h-8 px-3 text-xs"
                onClick={() => setIsGlobalStylesOpen(true)}
              >
                <Settings className="w-3.5 h-3.5" />
                Styles
              </Button>
              <Button
                variant="secondary"
                size="sm"
                className="gap-1.5 h-8 px-3 text-xs"
                onClick={async () => {
                  if (currentWebsite && selectedPage) {
                    // Always save before preview to ensure latest changes are shown
                    setIsSaving(true)
                    setSaveStatus('saving')
                    try {
                      await websiteBuilderApi.updatePage(currentWebsite.id, selectedPage.id, {
                        sections: selectedPage.sections,
                      })
                      setIsDirty(false)
                      setSaveStatus('saved')
                      // Open React-based preview (uses same SectionPreview components as builder)
                      const token = localStorage.getItem('auth_token')
                      const previewUrl = `/website-preview/${currentWebsite.id}${token ? `?token=${token}` : ''}&t=${Date.now()}`
                      window.open(previewUrl, '_blank')
                    } catch (err) {
                      console.error('Failed to save before preview:', err)
                      setSaveStatus('error')
                      setError(err instanceof Error ? err.message : 'Failed to save before preview')
                    } finally {
                      setIsSaving(false)
                      setTimeout(() => setSaveStatus('idle'), 2000)
                    }
                  }
                }}
                disabled={isSaving}
              >
                <Eye className="w-3.5 h-3.5" />
                Preview
              </Button>
              <Button size="sm" className="gap-1.5 h-8 px-3 text-xs" onClick={() => setIsDeployModalOpen(true)}>
                <Rocket className="w-3.5 h-3.5" />
                Deploy
              </Button>
            </div>
          </div>

          {/* Error banner in builder view */}
          {error && (
            <div className="px-4 py-2 bg-red-500/20 border-b border-red-500/30 flex items-center gap-3">
              <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0" />
              <span className="text-sm text-red-400 flex-1">{error}</span>
              <button onClick={() => setError(null)} className="text-red-400 hover:text-red-300">
                <X className="w-4 h-4" />
              </button>
            </div>
          )}

          {/* Canvas */}
          <BuilderCanvas
            page={selectedPage}
            selectedSectionId={selectedSectionId}
            previewDevice={previewDevice}
            daisyTheme={currentWebsite?.theme_config?.daisyTheme || 'light'}
            onSelectSection={setSelectedSectionId}
            onAddSection={handleAddSection}
            onDeleteSection={handleDeleteSection}
            onDuplicateSection={handleDuplicateSection}
            onMoveSection={handleMoveSection}
            onReorderSections={handleReorderSections}
          />
        </div>

        {/* Right Sidebar - Properties */}
        <div className="w-72 border-l border-gray-800 bg-gray-900/50 overflow-hidden flex flex-col">
          <div className="px-3 py-2.5 border-b border-gray-800 bg-gray-900">
            <h3 className="text-sm font-medium flex items-center gap-2 text-gray-300">
              <Settings className="w-4 h-4 text-gray-500" />
              Properties
            </h3>
          </div>

          <div className="flex-1 overflow-y-auto">
            <PropertiesPanel
              page={selectedPage}
              selectedSection={selectedSection}
              onUpdateSection={handleUpdateSection}
              onUpdatePage={handleUpdatePage}
              onOpenImagePicker={handleOpenImagePicker}
            />
          </div>
        </div>
      </div>
    )
  }

  // ==========================================================================
  // MAIN RENDER
  // ==========================================================================
  return (
    <div className="min-h-screen bg-gray-950">
      {/* Header */}
      <header className="sticky top-0 z-10 border-b border-gray-800 bg-gray-900/95 backdrop-blur">
        <div className="max-w-[1920px] mx-auto px-4 h-14 flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate('/home')}
              className="flex items-center gap-2 text-gray-400 hover:text-white transition-colors"
            >
              <ArrowLeft className="w-5 h-5" />
            </button>
            <div className="flex items-center gap-2">
              <div className="p-2 bg-gradient-to-br from-lime-500/20 to-amber-500/20 rounded-lg">
                <Globe className="w-5 h-5 text-lime-400" />
              </div>
              <h1 className="text-lg font-semibold">Website Builder</h1>
            </div>
          </div>
          <ProfileButton />
        </div>
      </header>

      {/* Main Content */}
      <main className={viewMode === 'builder' ? '' : 'max-w-7xl mx-auto p-6'}>
        {/* Error Message */}
        {error && (
          <div className="mb-4 p-4 bg-red-500/20 border border-red-500/30 rounded-lg flex items-center gap-3">
            <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
            <span className="text-red-400">{error}</span>
            <button onClick={() => setError(null)} className="ml-auto">
              <X className="w-4 h-4 text-red-400" />
            </button>
          </div>
        )}

        {/* Loading State */}
        {isLoading && viewMode === 'list' && (
          <div className="flex items-center justify-center py-12">
            <Loader2 className="w-8 h-8 animate-spin text-lime-400" />
          </div>
        )}

        {/* Content Based on View Mode */}
        {!isLoading && viewMode === 'list' && renderListView()}
        {viewMode === 'create' && renderCreateView()}
        {viewMode === 'builder' && renderBuilderView()}
      </main>

      {/* Image Picker Modal */}
      {currentWebsite && (
        <ImagePicker
          isOpen={isImagePickerOpen}
          websiteId={currentWebsite.id}
          onClose={() => {
            setIsImagePickerOpen(false)
            setImagePickerField(null)
          }}
          onSelect={handleImageSelect}
        />
      )}

      {/* Deploy Modal */}
      {currentWebsite && (
        <DeployModal
          isOpen={isDeployModalOpen}
          websiteId={currentWebsite.id}
          websiteName={currentWebsite.name}
          onClose={() => setIsDeployModalOpen(false)}
          onDeployComplete={(_deployment: WebsiteDeployment) => {
            // Update website status
            setCurrentWebsite((prev) => {
              if (!prev) return prev
              return { ...prev, status: 'published' }
            })
          }}
        />
      )}

      {/* Theme Selector Modal */}
      {isThemeSelectorOpen && currentWebsite && (
        <ThemeSelector
          currentTheme={currentWebsite.theme_config?.daisyTheme || 'light'}
          onSelectTheme={async (theme: DaisyUITheme) => {
            try {
              await websiteBuilderApi.updateWebsite(currentWebsite.id, {
                theme_config: {
                  ...currentWebsite.theme_config,
                  daisyTheme: theme,
                  fontFamily: currentWebsite.theme_config?.fontFamily || 'Inter',
                },
              })
              setCurrentWebsite((prev) => {
                if (!prev) return prev
                return {
                  ...prev,
                  theme_config: {
                    ...prev.theme_config,
                    daisyTheme: theme,
                    fontFamily: prev.theme_config?.fontFamily || 'Inter',
                  },
                }
              })
            } catch (err) {
              console.error('Failed to save theme:', err)
            }
          }}
          onClose={() => setIsThemeSelectorOpen(false)}
        />
      )}

      {/* Global Styles Panel */}
      {currentWebsite && (
        <GlobalStylesPanel
          isOpen={isGlobalStylesOpen}
          themeConfig={currentWebsite.theme_config || { fontFamily: 'Inter' }}
          onUpdateTheme={async (updates) => {
            try {
              const newThemeConfig = {
                ...currentWebsite.theme_config,
                ...updates,
                fontFamily: updates.fontFamily || currentWebsite.theme_config?.fontFamily || 'Inter',
              }
              await websiteBuilderApi.updateWebsite(currentWebsite.id, {
                theme_config: newThemeConfig,
              })
              setCurrentWebsite((prev) => {
                if (!prev) return prev
                return {
                  ...prev,
                  theme_config: newThemeConfig,
                }
              })
            } catch (err) {
              console.error('Failed to save global styles:', err)
            }
          }}
          onClose={() => setIsGlobalStylesOpen(false)}
        />
      )}
    </div>
  )
}

export default WebsiteBuilder
