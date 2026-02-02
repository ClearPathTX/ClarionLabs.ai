import { useState, useEffect, useMemo, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  MapPin,
  Building2,
  Phone,
  Globe,
  Star,
  Download,
  Trash2,
  AlertCircle,
  Loader2,
  ExternalLink,
  CheckCircle,
  XCircle,
  Clock,
  Users,
  FileText,
  ChevronLeft,
  ChevronRight,
  ArrowUpDown,
  Filter,
  Map as MapIcon,
  CheckSquare,
  Square,
  Save,
  BookmarkPlus,
  X,
  Folder as FolderIcon,
  MoreVertical,
  Edit2,
  Plus,
  AlertTriangle
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { ProfileButton } from '../components/ProfileButton'
import { useToast } from '../components/ui/Toast'
import { TableSkeleton, StatsSkeleton } from '../components/ui/Skeleton'
import { NoLeadsEmptyState, FolderEmptyState } from '../components/ui/EmptyState'
import { prospectorApi } from '../services/prospectorApi'
import type { SearchResult, SearchSummary, ProspectorStats, Prospect, SaveToCRMResponse, WebsiteContact, WebsiteAssessment, WebsiteLeadsStats, CustomColumn, Folder, DuplicateMatch } from '../services/prospectorApi'
import { FOLDER_COLORS } from '../services/prospectorApi'
import { MapContainer, TileLayer, Marker, Popup } from 'react-leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'

// Fix Leaflet default marker icons
import markerIcon2x from 'leaflet/dist/images/marker-icon-2x.png'
import markerIcon from 'leaflet/dist/images/marker-icon.png'
import markerShadow from 'leaflet/dist/images/marker-shadow.png'

delete (L.Icon.Default.prototype as any)._getIconUrl
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
})

// Custom marker for no-website businesses
const noWebsiteIcon = new L.Icon({
  iconUrl: 'data:image/svg+xml;base64,' + btoa(`
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#f97316" width="32" height="32">
      <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z"/>
    </svg>
  `),
  iconSize: [32, 32],
  iconAnchor: [16, 32],
  popupAnchor: [0, -32],
})

const defaultIcon = new L.Icon({
  iconUrl: 'data:image/svg+xml;base64,' + btoa(`
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="#06b6d4" width="32" height="32">
      <path d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z"/>
    </svg>
  `),
  iconSize: [32, 32],
  iconAnchor: [16, 32],
  popupAnchor: [0, -32],
})

type ViewMode = 'search' | 'results' | 'history' | 'map' | 'saved' | 'website-leads'
type LeadStatus = 'new' | 'contacted' | 'qualified' | 'converted' | 'not_interested'
type SortField = 'name' | 'rating' | 'status' | 'date'
type SortOrder = 'asc' | 'desc'
type RatingFilter = 'all' | 'rated' | 'unrated' | '4+' | '3+'

const statusColors: Record<LeadStatus, string> = {
  new: 'bg-blue-500/20 text-blue-400 border-blue-500/30',
  contacted: 'bg-yellow-500/20 text-yellow-400 border-yellow-500/30',
  qualified: 'bg-purple-500/20 text-purple-400 border-purple-500/30',
  converted: 'bg-green-500/20 text-green-400 border-green-500/30',
  not_interested: 'bg-gray-500/20 text-gray-400 border-gray-500/30',
}

const statusLabels: Record<LeadStatus, string> = {
  new: 'New',
  contacted: 'Contacted',
  qualified: 'Qualified',
  converted: 'Converted',
  not_interested: 'Not Interested',
}

// Folder color hex values
const getFolderColorHex = (color: string): string => {
  const colors: Record<string, string> = {
    gray: '#6b7280',
    red: '#ef4444',
    orange: '#f97316',
    yellow: '#eab308',
    green: '#22c55e',
    cyan: '#06b6d4',
    blue: '#3b82f6',
    purple: '#a855f7',
    pink: '#ec4899',
  }
  return colors[color] || colors.gray
}

// US States list
const US_STATES = [
  { value: 'AL', label: 'Alabama' },
  { value: 'AK', label: 'Alaska' },
  { value: 'AZ', label: 'Arizona' },
  { value: 'AR', label: 'Arkansas' },
  { value: 'CA', label: 'California' },
  { value: 'CO', label: 'Colorado' },
  { value: 'CT', label: 'Connecticut' },
  { value: 'DE', label: 'Delaware' },
  { value: 'FL', label: 'Florida' },
  { value: 'GA', label: 'Georgia' },
  { value: 'HI', label: 'Hawaii' },
  { value: 'ID', label: 'Idaho' },
  { value: 'IL', label: 'Illinois' },
  { value: 'IN', label: 'Indiana' },
  { value: 'IA', label: 'Iowa' },
  { value: 'KS', label: 'Kansas' },
  { value: 'KY', label: 'Kentucky' },
  { value: 'LA', label: 'Louisiana' },
  { value: 'ME', label: 'Maine' },
  { value: 'MD', label: 'Maryland' },
  { value: 'MA', label: 'Massachusetts' },
  { value: 'MI', label: 'Michigan' },
  { value: 'MN', label: 'Minnesota' },
  { value: 'MS', label: 'Mississippi' },
  { value: 'MO', label: 'Missouri' },
  { value: 'MT', label: 'Montana' },
  { value: 'NE', label: 'Nebraska' },
  { value: 'NV', label: 'Nevada' },
  { value: 'NH', label: 'New Hampshire' },
  { value: 'NJ', label: 'New Jersey' },
  { value: 'NM', label: 'New Mexico' },
  { value: 'NY', label: 'New York' },
  { value: 'NC', label: 'North Carolina' },
  { value: 'ND', label: 'North Dakota' },
  { value: 'OH', label: 'Ohio' },
  { value: 'OK', label: 'Oklahoma' },
  { value: 'OR', label: 'Oregon' },
  { value: 'PA', label: 'Pennsylvania' },
  { value: 'RI', label: 'Rhode Island' },
  { value: 'SC', label: 'South Carolina' },
  { value: 'SD', label: 'South Dakota' },
  { value: 'TN', label: 'Tennessee' },
  { value: 'TX', label: 'Texas' },
  { value: 'UT', label: 'Utah' },
  { value: 'VT', label: 'Vermont' },
  { value: 'VA', label: 'Virginia' },
  { value: 'WA', label: 'Washington' },
  { value: 'WV', label: 'West Virginia' },
  { value: 'WI', label: 'Wisconsin' },
  { value: 'WY', label: 'Wyoming' },
  { value: 'DC', label: 'Washington D.C.' },
]

// Popular business types for quick selection
const POPULAR_BUSINESS_TYPES = [
  'Chiropractor',
  'Dentist',
  'Plumber',
  'Electrician',
  'HVAC',
  'Roofing',
  'Landscaping',
  'Auto Repair',
  'Restaurant',
  'Salon',
  'Gym',
  'Lawyer',
]

// Search template type
interface SearchTemplate {
  id: string
  name: string
  city: string
  state: string
  businessType: string
  radius: number
  useMiles: boolean
  keyword: string
  useEnhancedSearch: boolean
}

export const LeadProspector = () => {
  const navigate = useNavigate()
  const toast = useToast()

  // View state
  const [viewMode, setViewMode] = useState<ViewMode>('search')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // Search form
  const [city, setCity] = useState('')
  const [state, setState] = useState('')
  const [businessType, setBusinessType] = useState('')
  const [radius, setRadius] = useState(10)
  const [useMiles, setUseMiles] = useState(true) // Default to miles for US users
  const [keyword, setKeyword] = useState('')
  const [searchName, setSearchName] = useState('')

  // Convert radius to km for API (API expects km)
  const radiusKm = useMiles ? Math.round(radius * 1.60934) : radius
  // Full location string for API
  const location = city && state ? `${city}, ${state}` : city || state

  // Enhanced search options
  const [useEnhancedSearch, setUseEnhancedSearch] = useState(false)
  const [useGridSearch, setUseGridSearch] = useState(true)
  const [gridCellKm, setGridCellKm] = useState(5)
  const [useKeywordVariations, setUseKeywordVariations] = useState(true)
  const [searchMetadata, setSearchMetadata] = useState<{
    gridCells: number
    keywords: string[]
    duplicatesRemoved: number
    apiCalls: number
  } | null>(null)

  // Results
  const [currentSearch, setCurrentSearch] = useState<SearchResult | null>(null)
  const [searchHistory, setSearchHistory] = useState<SearchSummary[]>([])
  const [stats, setStats] = useState<ProspectorStats | null>(null)

  // Filtering
  const [filterNoWebsite, setFilterNoWebsite] = useState(true)
  const [filterStatus, setFilterStatus] = useState<LeadStatus | ''>('')
  const [filterRating, setFilterRating] = useState<RatingFilter>('all')

  // Sorting
  const [sortBy, setSortBy] = useState<SortField>('rating')
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc')

  // Pagination
  const [currentPage, setCurrentPage] = useState(1)
  const pageSize = 20

  // Bulk selection
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())
  const [bulkStatus, setBulkStatus] = useState<LeadStatus>('contacted')
  const [saveToCRMResult, setSaveToCRMResult] = useState<SaveToCRMResponse | null>(null)
  const [isSavingToCRM, setIsSavingToCRM] = useState(false)

  // Saved leads - stored in database
  const [savedLeads, setSavedLeads] = useState<Prospect[]>([])
  const [isLoadingSaved, setIsLoadingSaved] = useState(false)

  // My Leads dashboard state
  const [myLeadsSearch, setMyLeadsSearch] = useState('')
  const [myLeadsStatusFilter, setMyLeadsStatusFilter] = useState('all')
  const [myLeadsWebsiteFilter, setMyLeadsWebsiteFilter] = useState('all')
  const [myLeadsRatingFilter, setMyLeadsRatingFilter] = useState('all')
  const [myLeadsSortField, setMyLeadsSortField] = useState<'name' | 'rating' | 'status' | 'date'>('name')
  const [myLeadsSortOrder, setMyLeadsSortOrder] = useState<'asc' | 'desc'>('asc')

  // Custom columns for My Leads (stored in database per user)
  const [customColumns, setCustomColumns] = useState<CustomColumn[]>([])
  const [customColumnValues, setCustomColumnValues] = useState<Record<string, Record<string, string>>>({})
  const [_isLoadingColumns, setIsLoadingColumns] = useState(false)
  const [showAddColumn, setShowAddColumn] = useState(false)
  const [newColumnName, setNewColumnName] = useState('')
  const [editingCustomCell, setEditingCustomCell] = useState<{ prospectId: number; columnId: number } | null>(null)
  const [editingCustomValue, setEditingCustomValue] = useState('')

  // Prospect editing
  const [editingProspect, setEditingProspect] = useState<number | null>(null)
  const [editNotes, setEditNotes] = useState('')

  // Search templates (stored in localStorage)
  const [searchTemplates, setSearchTemplates] = useState<SearchTemplate[]>(() => {
    const saved = localStorage.getItem('prospector_templates')
    return saved ? JSON.parse(saved) : []
  })
  const [templateName, setTemplateName] = useState('')
  const [showSaveTemplate, setShowSaveTemplate] = useState(false)

  // Website Leads state
  const [websiteLeadsStats, setWebsiteLeadsStats] = useState<WebsiteLeadsStats | null>(null)
  const [websiteContacts, setWebsiteContacts] = useState<WebsiteContact[]>([])
  const [websiteAssessments, setWebsiteAssessments] = useState<WebsiteAssessment[]>([])
  const [isLoadingWebsiteLeads, setIsLoadingWebsiteLeads] = useState(false)
  const [websiteLeadsTab, setWebsiteLeadsTab] = useState<'contacts' | 'assessments'>('contacts')
  const [websiteLeadsSearch, setWebsiteLeadsSearch] = useState('')
  const [selectedAssessment, setSelectedAssessment] = useState<WebsiteAssessment | null>(null)

  // Folders for organizing leads
  const [folders, setFolders] = useState<Folder[]>([])
  const [selectedFolderId, setSelectedFolderId] = useState<number | null>(null)
  const [folderProspectIds, setFolderProspectIds] = useState<Set<number>>(new Set())
  const [_isLoadingFolders, setIsLoadingFolders] = useState(false)
  const [showCreateFolder, setShowCreateFolder] = useState(false)
  const [newFolderName, setNewFolderName] = useState('')
  const [newFolderColor, setNewFolderColor] = useState<string>('gray')
  const [editingFolder, setEditingFolder] = useState<Folder | null>(null)
  const [showFolderMenu, setShowFolderMenu] = useState<number | null>(null)

  // Row action menu state
  const [openRowMenu, setOpenRowMenu] = useState<number | null>(null)
  const [showFolderSubmenu, setShowFolderSubmenu] = useState(false)
  const [showBulkFolderDropdown, setShowBulkFolderDropdown] = useState(false)

  // Create custom lead modal state
  const [showCreateLeadModal, setShowCreateLeadModal] = useState(false)
  const [newLeadName, setNewLeadName] = useState('')
  const [newLeadPhone, setNewLeadPhone] = useState('')
  const [newLeadEmail, setNewLeadEmail] = useState('')
  const [newLeadCompany, setNewLeadCompany] = useState('')
  const [newLeadAddress, setNewLeadAddress] = useState('')
  const [newLeadWebsite, setNewLeadWebsite] = useState('')
  const [newLeadNotes, setNewLeadNotes] = useState('')
  const [isCreatingLead, setIsCreatingLead] = useState(false)

  // Duplicate detection state
  const [duplicateMatches, setDuplicateMatches] = useState<DuplicateMatch[]>([])
  const [_isCheckingDuplicates, setIsCheckingDuplicates] = useState(false)
  const [_showDuplicateWarning, setShowDuplicateWarning] = useState(false)

  // Server-side pagination state for My Leads
  const [myLeadsPage, setMyLeadsPage] = useState(1)
  const [myLeadsPageSize] = useState(50)
  const [myLeadsTotalCount, setMyLeadsTotalCount] = useState(0)
  const [myLeadsTotalPages, setMyLeadsTotalPages] = useState(1)
  const [myLeadsHasNext, setMyLeadsHasNext] = useState(false)
  const [myLeadsHasPrev, setMyLeadsHasPrev] = useState(false)

  // Bulk action states
  const [isBulkDeleting, setIsBulkDeleting] = useState(false)
  const [isBulkExporting, setIsBulkExporting] = useState(false)
  const [showBulkStatusDropdown, setShowBulkStatusDropdown] = useState(false)

  // Load stats, history, saved leads, custom columns, and folders on mount
  useEffect(() => {
    loadStats()
    loadSearchHistory()
    loadSavedLeads()
    loadCustomColumns()
    loadFolders()
  }, [])

  // Load custom columns from API
  const loadCustomColumns = async () => {
    setIsLoadingColumns(true)
    try {
      const data = await prospectorApi.getCustomColumns()
      setCustomColumns(data.columns)
      setCustomColumnValues(data.values)
    } catch (err) {
      console.error('Failed to load custom columns:', err)
    } finally {
      setIsLoadingColumns(false)
    }
  }

  // Load folders from API
  const loadFolders = async () => {
    setIsLoadingFolders(true)
    try {
      const data = await prospectorApi.getFolders()
      setFolders(data.folders)
    } catch (err) {
      console.error('Failed to load folders:', err)
    } finally {
      setIsLoadingFolders(false)
    }
  }

  // Load prospects for selected folder
  const loadFolderProspects = async (folderId: number) => {
    try {
      const folder = await prospectorApi.getFolder(folderId)
      setFolderProspectIds(new Set(folder.prospect_ids))
    } catch (err) {
      console.error('Failed to load folder prospects:', err)
    }
  }

  // When folder selection changes, load its prospects
  useEffect(() => {
    if (selectedFolderId) {
      loadFolderProspects(selectedFolderId)
    } else {
      setFolderProspectIds(new Set())
    }
  }, [selectedFolderId])

  // Create a new folder
  const createFolder = async () => {
    if (!newFolderName.trim()) return
    try {
      const folder = await prospectorApi.createFolder(newFolderName.trim(), newFolderColor)
      setFolders(prev => [...prev, folder])
      setNewFolderName('')
      setNewFolderColor('gray')
      setShowCreateFolder(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create folder')
    }
  }

  // Update a folder
  const updateFolder = async (folderId: number, data: { name?: string; color?: string }) => {
    try {
      const updated = await prospectorApi.updateFolder(folderId, data)
      setFolders(prev => prev.map(f => f.id === folderId ? updated : f))
      setEditingFolder(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update folder')
    }
  }

  // Delete a folder
  const deleteFolder = async (folderId: number) => {
    try {
      await prospectorApi.deleteFolder(folderId)
      setFolders(prev => prev.filter(f => f.id !== folderId))
      if (selectedFolderId === folderId) {
        setSelectedFolderId(null)
      }
      setShowFolderMenu(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete folder')
    }
  }

  // Assign selected leads to a folder
  const assignSelectedToFolder = async (folderId: number) => {
    if (selectedIds.size === 0) return
    try {
      await prospectorApi.assignToFolder(Array.from(selectedIds), folderId)
      // Refresh folders to update counts
      loadFolders()
      // Refresh folder prospects if viewing that folder
      if (selectedFolderId === folderId) {
        loadFolderProspects(folderId)
      }
      setSelectedIds(new Set())
      // Show success message
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to assign to folder')
    }
  }

  // Remove selected leads from current folder
  const removeSelectedFromFolder = async () => {
    if (!selectedFolderId || selectedIds.size === 0) return
    try {
      await prospectorApi.removeFromFolder(Array.from(selectedIds), selectedFolderId)
      // Refresh
      loadFolders()
      loadFolderProspects(selectedFolderId)
      setSelectedIds(new Set())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove from folder')
    }
  }

  // Add single lead to folder (used by per-row menu)
  const addLeadToFolder = async (prospectId: number, folderId: number) => {
    try {
      await prospectorApi.assignToFolder([prospectId], folderId)
      loadFolders()
      if (selectedFolderId === folderId) {
        loadFolderProspects(folderId)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add to folder')
    }
  }

  // Remove single lead from folder
  const removeLeadFromFolder = async (prospectId: number, folderId: number) => {
    try {
      await prospectorApi.removeFromFolder([prospectId], folderId)
      loadFolders()
      if (selectedFolderId === folderId) {
        loadFolderProspects(folderId)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove from folder')
    }
  }

  // Import website contact to My Leads
  const importWebsiteContact = async (contactId: number) => {
    try {
      const result = await prospectorApi.importWebsiteLead(contactId, undefined)
      if (result.success) {
        loadSavedLeads()
        setError(null)
        toast.success(result.message)
      } else {
        toast.error(result.message)
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to import contact')
    }
  }

  // Import website assessment to My Leads
  const importWebsiteAssessment = async (assessmentId: number) => {
    try {
      const result = await prospectorApi.importWebsiteLead(undefined, assessmentId)
      if (result.success) {
        loadSavedLeads()
        setError(null)
        toast.success(result.message)
      } else {
        toast.error(result.message)
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to import assessment')
    }
  }

  // Check for duplicates before creating lead
  const checkDuplicates = async () => {
    if (!newLeadName.trim() && !newLeadPhone.trim() && !newLeadEmail.trim()) {
      return
    }
    setIsCheckingDuplicates(true)
    try {
      const result = await prospectorApi.checkDuplicates({
        name: newLeadName.trim() || undefined,
        phone: newLeadPhone.trim() || undefined,
        email: newLeadEmail.trim() || undefined,
      })
      setDuplicateMatches(result.duplicates)
      if (result.has_duplicates) {
        setShowDuplicateWarning(true)
      }
    } catch (err) {
      console.error('Failed to check duplicates:', err)
    } finally {
      setIsCheckingDuplicates(false)
    }
  }

  // Create a custom lead
  const createCustomLead = async () => {
    if (!newLeadName.trim()) {
      toast.error('Lead name is required')
      return
    }
    setIsCreatingLead(true)
    try {
      const result = await prospectorApi.createCustomLead({
        name: newLeadName.trim(),
        phone: newLeadPhone.trim() || undefined,
        email: newLeadEmail.trim() || undefined,
        company: newLeadCompany.trim() || undefined,
        address: newLeadAddress.trim() || undefined,
        website: newLeadWebsite.trim() || undefined,
        notes: newLeadNotes.trim() || undefined,
      })
      if (result.success) {
        loadSavedLeads()
        setError(null)
        toast.success(`Lead "${newLeadName}" created successfully`)
        // Reset form
        setNewLeadName('')
        setNewLeadPhone('')
        setNewLeadEmail('')
        setNewLeadCompany('')
        setNewLeadAddress('')
        setNewLeadWebsite('')
        setNewLeadNotes('')
        setShowCreateLeadModal(false)
        setDuplicateMatches([])
        setShowDuplicateWarning(false)
      } else {
        toast.error(result.message)
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to create lead')
    } finally {
      setIsCreatingLead(false)
    }
  }

  // Bulk delete selected leads
  const bulkDeleteSelectedLeads = async () => {
    if (selectedIds.size === 0) return

    if (!confirm(`Are you sure you want to remove ${selectedIds.size} lead(s)?`)) return

    setIsBulkDeleting(true)
    try {
      const result = await prospectorApi.bulkDeleteLeads(Array.from(selectedIds))
      if (result.success) {
        toast.success(result.message)
        setSelectedIds(new Set())
        loadSavedLeads()
        loadFolders()
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to delete leads')
    } finally {
      setIsBulkDeleting(false)
    }
  }

  // Bulk update status for selected leads
  const bulkUpdateSelectedStatus = async (newStatus: string) => {
    if (selectedIds.size === 0) return

    setIsLoading(true)
    try {
      const result = await prospectorApi.bulkUpdateStatus(Array.from(selectedIds), newStatus)
      if (result.success) {
        toast.success(result.message)
        setSelectedIds(new Set())
        loadSavedLeads()
        setShowBulkStatusDropdown(false)
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to update status')
    } finally {
      setIsLoading(false)
    }
  }

  // Export leads to CSV
  const exportLeadsToCsv = async (selectedOnly = false) => {
    setIsBulkExporting(true)
    try {
      const prospectIds = selectedOnly ? Array.from(selectedIds) : undefined
      const blob = await prospectorApi.exportLeads(prospectIds)

      // Create download link
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `leads_export_${new Date().toISOString().slice(0, 10)}.csv`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.URL.revokeObjectURL(url)

      toast.success(`Exported ${selectedOnly ? selectedIds.size : myLeadsTotalCount} leads`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Failed to export leads')
    } finally {
      setIsBulkExporting(false)
    }
  }

  // Navigate to next/prev page
  const goToPage = (page: number) => {
    if (page < 1 || page > myLeadsTotalPages) return
    setMyLeadsPage(page)
    loadSavedLeads(page)
  }

  // Reset page when filters change
  useEffect(() => {
    setCurrentPage(1)
  }, [filterNoWebsite, filterStatus, filterRating, sortBy, sortOrder])

  // Debounced search value for server-side filtering
  const [debouncedSearch, setDebouncedSearch] = useState(myLeadsSearch)

  // Debounce search input (300ms delay)
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(myLeadsSearch)
    }, 300)
    return () => clearTimeout(timer)
  }, [myLeadsSearch])

  // Reload My Leads when filters/sort/page changes (server-side)
  useEffect(() => {
    if (viewMode === 'saved') {
      loadSavedLeads(1)
      setMyLeadsPage(1)
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedSearch, myLeadsStatusFilter, myLeadsWebsiteFilter, myLeadsRatingFilter, myLeadsSortField, myLeadsSortOrder, selectedFolderId])

  // Clear selection when changing views or search
  useEffect(() => {
    setSelectedIds(new Set())
  }, [viewMode, currentSearch?.id])

  // Close dropdowns when clicking outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      const target = e.target as HTMLElement
      if (!target.closest('.relative')) {
        if (openRowMenu !== null) {
          setOpenRowMenu(null)
          setShowFolderSubmenu(false)
        }
        if (showBulkFolderDropdown) {
          setShowBulkFolderDropdown(false)
        }
      }
    }
    document.addEventListener('click', handleClickOutside)
    return () => document.removeEventListener('click', handleClickOutside)
  }, [openRowMenu, showBulkFolderDropdown])

  const loadStats = async () => {
    try {
      const data = await prospectorApi.getStats()
      setStats(data)
    } catch (err) {
      console.error('Failed to load stats:', err)
    }
  }

  const loadSearchHistory = async () => {
    try {
      const data = await prospectorApi.getSearches(20, 0)
      setSearchHistory(data)
    } catch (err) {
      console.error('Failed to load search history:', err)
    }
  }

  const loadSavedLeads = useCallback(async (page = myLeadsPage, searchOverride?: string) => {
    setIsLoadingSaved(true)
    try {
      const searchTerm = searchOverride !== undefined ? searchOverride : debouncedSearch
      const response = await prospectorApi.getMyLeads({
        page,
        page_size: myLeadsPageSize,
        search: searchTerm || undefined,
        status_filter: myLeadsStatusFilter !== 'all' ? myLeadsStatusFilter : undefined,
        website_filter: myLeadsWebsiteFilter !== 'all' ? (myLeadsWebsiteFilter === 'no' ? 'no_website' : 'has_website') : undefined,
        rating_filter: myLeadsRatingFilter !== 'all' ? myLeadsRatingFilter : undefined,
        folder_id: selectedFolderId || undefined,
        sort_field: myLeadsSortField === 'date' ? 'saved_at' : myLeadsSortField,
        sort_order: myLeadsSortOrder,
      })
      setSavedLeads(response.prospects)
      setMyLeadsTotalCount(response.total_count)
      setMyLeadsTotalPages(response.total_pages)
      setMyLeadsHasNext(response.has_next)
      setMyLeadsHasPrev(response.has_prev)
      setMyLeadsPage(response.page)
    } catch (err) {
      console.error('Failed to load saved leads:', err)
      toast.error('Failed to load leads')
    } finally {
      setIsLoadingSaved(false)
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [myLeadsPage, myLeadsPageSize, debouncedSearch, myLeadsStatusFilter, myLeadsWebsiteFilter, myLeadsRatingFilter, selectedFolderId, myLeadsSortField, myLeadsSortOrder, toast])

  const loadWebsiteLeads = async () => {
    setIsLoadingWebsiteLeads(true)
    try {
      const [statsData, contactsData, assessmentsData] = await Promise.all([
        prospectorApi.getWebsiteLeadsStats(),
        prospectorApi.getWebsiteContacts(50, 0, websiteLeadsSearch || undefined),
        prospectorApi.getWebsiteAssessments(50, 0, undefined, websiteLeadsSearch || undefined)
      ])
      setWebsiteLeadsStats(statsData)
      setWebsiteContacts(contactsData)
      setWebsiteAssessments(assessmentsData)
    } catch (err) {
      console.error('Failed to load website leads:', err)
    } finally {
      setIsLoadingWebsiteLeads(false)
    }
  }

  // Load website leads when switching to that tab + auto-refresh every 30 seconds
  useEffect(() => {
    if (viewMode === 'website-leads') {
      loadWebsiteLeads()

      // Auto-refresh every 30 seconds while on this tab
      const interval = setInterval(() => {
        loadWebsiteLeads()
      }, 30000)

      return () => clearInterval(interval)
    }
  }, [viewMode, websiteLeadsSearch])

  const runSearch = async () => {
    if (!location) {
      setError('Please enter a location')
      return
    }

    setIsLoading(true)
    setError(null)
    setSearchMetadata(null)

    try {
      let result: SearchResult

      if (useEnhancedSearch) {
        // Run enhanced search with grid and keyword variations
        const enhancedResult = await prospectorApi.enhancedSearch({
          location,
          business_type: businessType || undefined,
          radius_km: radiusKm,
          keyword: keyword || undefined,
          search_name: searchName || undefined,
          use_grid_search: useGridSearch,
          grid_cell_km: gridCellKm,
          use_keyword_variations: useKeywordVariations,
        })

        // Store enhanced metadata
        setSearchMetadata({
          gridCells: enhancedResult.grid_cells_searched,
          keywords: enhancedResult.keywords_searched,
          duplicatesRemoved: enhancedResult.duplicates_removed,
          apiCalls: enhancedResult.api_calls_made,
        })

        result = enhancedResult
      } else {
        // Run standard search
        result = await prospectorApi.search({
          location,
          business_type: businessType || undefined,
          radius_km: radiusKm,
          keyword: keyword || undefined,
          search_name: searchName || undefined,
          max_results: 60,
        })
      }

      setCurrentSearch(result)
      setViewMode('results')
      setCurrentPage(1)
      loadStats()
      loadSearchHistory()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search failed')
    } finally {
      setIsLoading(false)
    }
  }

  const loadSearch = async (searchId: number) => {
    setIsLoading(true)
    setError(null)

    try {
      const result = await prospectorApi.getSearch(searchId, false) // Get all, filter client-side
      setCurrentSearch(result)
      setViewMode('results')
      setCurrentPage(1)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load search')
    } finally {
      setIsLoading(false)
    }
  }

  const deleteSearch = async (searchId: number) => {
    if (!confirm('Are you sure you want to delete this search?')) return

    try {
      await prospectorApi.deleteSearch(searchId)
      loadSearchHistory()
      loadStats()
      if (currentSearch?.id === searchId) {
        setCurrentSearch(null)
        setViewMode('search')
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete search')
    }
  }

  const updateProspectStatus = async (prospectId: number, status: LeadStatus) => {
    try {
      await prospectorApi.updateProspect(prospectId, { lead_status: status })

      if (currentSearch) {
        setCurrentSearch({
          ...currentSearch,
          prospects: currentSearch.prospects.map((p) =>
            p.id === prospectId ? { ...p, lead_status: status } : p
          ),
        })
      }
      // Also update savedLeads if the prospect is in there
      setSavedLeads(prev => prev.map(p =>
        p.id === prospectId ? { ...p, lead_status: status } : p
      ))
      loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update prospect')
    }
  }

  const updateProspectNotes = async (prospectId: number) => {
    try {
      await prospectorApi.updateProspect(prospectId, { notes: editNotes })

      if (currentSearch) {
        setCurrentSearch({
          ...currentSearch,
          prospects: currentSearch.prospects.map((p) =>
            p.id === prospectId ? { ...p, notes: editNotes } : p
          ),
        })
      }
      setEditingProspect(null)
      setEditNotes('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update notes')
    }
  }

  // Bulk update handler
  const handleBulkStatusUpdate = async () => {
    if (selectedIds.size === 0) return
    setIsLoading(true)
    try {
      await Promise.all(
        Array.from(selectedIds).map(id =>
          prospectorApi.updateProspect(id, { lead_status: bulkStatus })
        )
      )
      if (currentSearch) {
        setCurrentSearch({
          ...currentSearch,
          prospects: currentSearch.prospects.map(p =>
            selectedIds.has(p.id) ? { ...p, lead_status: bulkStatus } : p
          ),
        })
      }
      // Also update savedLeads
      setSavedLeads(prev => prev.map(p =>
        selectedIds.has(p.id) ? { ...p, lead_status: bulkStatus } : p
      ))
      setSelectedIds(new Set())
      loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Bulk update failed')
    } finally {
      setIsLoading(false)
    }
  }

  // Save selected prospects to CRM
  const handleSaveToCRM = async () => {
    if (selectedIds.size === 0) return
    setIsSavingToCRM(true)
    setSaveToCRMResult(null)
    try {
      const result = await prospectorApi.saveToCRM(Array.from(selectedIds))
      setSaveToCRMResult(result)
      // Update local state to reflect the status change
      if (currentSearch) {
        const savedIds = new Set(result.saved_leads.map(l => l.prospect_id))
        setCurrentSearch({
          ...currentSearch,
          prospects: currentSearch.prospects.map(p =>
            savedIds.has(p.id) ? { ...p, lead_status: 'contacted' } : p
          ),
        })
      }
      setSelectedIds(new Set())
      loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save to CRM')
    } finally {
      setIsSavingToCRM(false)
    }
  }

  const toggleSelectProspect = (id: number) => {
    const newSelected = new Set(selectedIds)
    if (newSelected.has(id)) {
      newSelected.delete(id)
    } else {
      newSelected.add(id)
    }
    setSelectedIds(newSelected)
  }

  // Add selected prospects to saved leads (API call)
  const addToSavedLeads = async () => {
    if (selectedIds.size === 0) {
      console.log('addToSavedLeads: No prospects selected')
      return
    }
    console.log('addToSavedLeads: Saving prospect IDs:', Array.from(selectedIds))
    setIsLoadingSaved(true)
    try {
      const result = await prospectorApi.toggleSaved(Array.from(selectedIds), true)
      console.log('addToSavedLeads: API response:', result)
      await loadSavedLeads()
      // Update current search prospects to reflect saved status
      if (currentSearch) {
        setCurrentSearch({
          ...currentSearch,
          prospects: currentSearch.prospects.map(p =>
            selectedIds.has(p.id) ? { ...p, is_saved: true } : p
          ),
        })
      }
      setSelectedIds(new Set())
    } catch (err) {
      console.error('addToSavedLeads: Error:', err)
      setError(err instanceof Error ? err.message : 'Failed to save prospects')
    } finally {
      setIsLoadingSaved(false)
    }
  }

  // Remove a prospect from saved leads (API call)
  const removeFromSavedLeads = async (id: number) => {
    setIsLoadingSaved(true)
    try {
      await prospectorApi.toggleSaved([id], false)
      await loadSavedLeads()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to unsave prospect')
    } finally {
      setIsLoadingSaved(false)
    }
  }

  const downloadCsv = async () => {
    if (!currentSearch) return

    try {
      await prospectorApi.downloadCsv(currentSearch.id, filterNoWebsite)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to download CSV')
    }
  }

  // Template functions
  const saveTemplate = () => {
    if (!templateName.trim()) return
    const newTemplate: SearchTemplate = {
      id: Date.now().toString(),
      name: templateName,
      city,
      state,
      businessType,
      radius,
      useMiles,
      keyword,
      useEnhancedSearch,
    }
    const updated = [...searchTemplates, newTemplate]
    setSearchTemplates(updated)
    localStorage.setItem('prospector_templates', JSON.stringify(updated))
    setTemplateName('')
    setShowSaveTemplate(false)
  }

  const loadTemplate = (template: SearchTemplate) => {
    setCity(template.city)
    setState(template.state)
    setBusinessType(template.businessType)
    setRadius(template.radius)
    setUseMiles(template.useMiles)
    setKeyword(template.keyword)
    setUseEnhancedSearch(template.useEnhancedSearch)
  }

  const deleteTemplate = (templateId: string) => {
    const updated = searchTemplates.filter(t => t.id !== templateId)
    setSearchTemplates(updated)
    localStorage.setItem('prospector_templates', JSON.stringify(updated))
  }

  // Memoized filtered, sorted, and paginated prospects
  const { displayedProspects, filteredTotal, totalPages, allFilteredProspects } = useMemo(() => {
    if (!currentSearch) return { displayedProspects: [], filteredTotal: 0, totalPages: 1, allFilteredProspects: [] }

    // 1. Filter
    let filtered = currentSearch.prospects.filter((p: Prospect) => {
      if (filterNoWebsite && p.has_website) return false
      if (filterStatus && p.lead_status !== filterStatus) return false
      if (filterRating === 'rated' && !p.rating) return false
      if (filterRating === 'unrated' && p.rating) return false
      if (filterRating === '4+' && (!p.rating || p.rating < 4)) return false
      if (filterRating === '3+' && (!p.rating || p.rating < 3)) return false
      return true
    })

    // 2. Sort
    filtered.sort((a: Prospect, b: Prospect) => {
      let aVal: any, bVal: any
      switch (sortBy) {
        case 'name':
          aVal = a.name || ''
          bVal = b.name || ''
          break
        case 'rating':
          aVal = a.rating || 0
          bVal = b.rating || 0
          break
        case 'status':
          aVal = a.lead_status || ''
          bVal = b.lead_status || ''
          break
        case 'date':
          aVal = new Date(a.created_at).getTime()
          bVal = new Date(b.created_at).getTime()
          break
        default:
          aVal = 0
          bVal = 0
      }
      const cmp = typeof aVal === 'string' ? aVal.localeCompare(bVal) : aVal - bVal
      return sortOrder === 'asc' ? cmp : -cmp
    })

    // 3. Paginate
    const total = filtered.length
    const pages = Math.ceil(total / pageSize) || 1
    const start = (currentPage - 1) * pageSize
    const prospects = filtered.slice(start, start + pageSize)

    return { displayedProspects: prospects, filteredTotal: total, totalPages: pages, allFilteredProspects: filtered }
  }, [currentSearch, filterNoWebsite, filterStatus, filterRating, sortBy, sortOrder, currentPage, pageSize])

  // Memoized filtered and sorted My Leads
  const filteredMyLeads = useMemo(() => {
    let filtered = [...savedLeads]

    // Folder filter - if a folder is selected, only show leads in that folder
    if (selectedFolderId && folderProspectIds.size > 0) {
      filtered = filtered.filter(p => folderProspectIds.has(p.id))
    }

    // Search filter
    if (myLeadsSearch) {
      const search = myLeadsSearch.toLowerCase()
      filtered = filtered.filter(p =>
        p.name.toLowerCase().includes(search) ||
        (p.formatted_address && p.formatted_address.toLowerCase().includes(search)) ||
        (p.phone && p.phone.includes(search)) ||
        (p.notes && p.notes.toLowerCase().includes(search))
      )
    }

    // Status filter
    if (myLeadsStatusFilter !== 'all') {
      filtered = filtered.filter(p => p.lead_status === myLeadsStatusFilter)
    }

    // Website filter
    if (myLeadsWebsiteFilter === 'no') {
      filtered = filtered.filter(p => !p.has_website)
    } else if (myLeadsWebsiteFilter === 'yes') {
      filtered = filtered.filter(p => p.has_website)
    }

    // Rating filter
    if (myLeadsRatingFilter === 'rated') {
      filtered = filtered.filter(p => p.rating)
    } else if (myLeadsRatingFilter === 'unrated') {
      filtered = filtered.filter(p => !p.rating)
    } else if (myLeadsRatingFilter === '4+') {
      filtered = filtered.filter(p => p.rating && p.rating >= 4)
    } else if (myLeadsRatingFilter === '3+') {
      filtered = filtered.filter(p => p.rating && p.rating >= 3)
    }

    // Sort
    filtered.sort((a, b) => {
      let aVal: any, bVal: any
      switch (myLeadsSortField) {
        case 'name':
          aVal = a.name || ''
          bVal = b.name || ''
          break
        case 'rating':
          aVal = a.rating || 0
          bVal = b.rating || 0
          break
        case 'status':
          aVal = a.lead_status || ''
          bVal = b.lead_status || ''
          break
        case 'date':
          aVal = new Date(a.saved_at || a.created_at).getTime()
          bVal = new Date(b.saved_at || b.created_at).getTime()
          break
        default:
          aVal = 0
          bVal = 0
      }
      const cmp = typeof aVal === 'string' ? aVal.localeCompare(bVal) : aVal - bVal
      return myLeadsSortOrder === 'asc' ? cmp : -cmp
    })

    return filtered
  }, [savedLeads, myLeadsSearch, myLeadsStatusFilter, myLeadsWebsiteFilter, myLeadsRatingFilter, myLeadsSortField, myLeadsSortOrder, selectedFolderId, folderProspectIds])

  // Handle status change for a single lead
  const handleStatusChange = async (prospectId: number, status: LeadStatus) => {
    try {
      await prospectorApi.updateProspect(prospectId, { lead_status: status })
      setSavedLeads(prev => prev.map(p =>
        p.id === prospectId ? { ...p, lead_status: status } : p
      ))
      loadStats()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update status')
    }
  }

  // Handle saving notes
  const handleSaveNotes = async (prospectId: number) => {
    try {
      await prospectorApi.updateProspect(prospectId, { notes: editNotes })
      setSavedLeads(prev => prev.map(p =>
        p.id === prospectId ? { ...p, notes: editNotes } : p
      ))
      setEditingProspect(null)
      setEditNotes('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save notes')
    }
  }

  // Custom column management functions (using database API)
  const addCustomColumn = async () => {
    if (!newColumnName.trim()) return
    try {
      const newColumn = await prospectorApi.createCustomColumn(newColumnName.trim())
      setCustomColumns(prev => [...prev, newColumn])
      setNewColumnName('')
      setShowAddColumn(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add column')
    }
  }

  const deleteCustomColumn = async (columnId: number) => {
    try {
      await prospectorApi.deleteCustomColumn(columnId)
      setCustomColumns(prev => prev.filter(c => c.id !== columnId))
      // Clean up values for this column from local state
      setCustomColumnValues(prev => {
        const updated = { ...prev }
        Object.keys(updated).forEach(prospectId => {
          delete updated[prospectId][String(columnId)]
        })
        return updated
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete column')
    }
  }

  const saveCustomCellValue = async (prospectId: number, columnId: number) => {
    try {
      await prospectorApi.updateCustomColumnValue(columnId, prospectId, editingCustomValue)
      // Update local state
      setCustomColumnValues(prev => ({
        ...prev,
        [prospectId]: {
          ...(prev[prospectId] || {}),
          [columnId]: editingCustomValue
        }
      }))
      setEditingCustomCell(null)
      setEditingCustomValue('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save value')
    }
  }

  const getCustomCellValue = (prospectId: number, columnId: number): string => {
    return customColumnValues[prospectId]?.[String(columnId)] || ''
  }

  // Select all on current page
  const selectAllOnPage = () => {
    const newSelected = new Set(selectedIds)
    displayedProspects.forEach((p: Prospect) => newSelected.add(p.id))
    setSelectedIds(newSelected)
  }

  const deselectAll = () => {
    setSelectedIds(new Set())
  }

  const allOnPageSelected = displayedProspects.length > 0 && displayedProspects.every((p: Prospect) => selectedIds.has(p.id))

  return (
    <div className="min-h-screen hexagon-bg">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50">
        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate('/home')}
              className="flex items-center gap-3 hover:opacity-80 transition-opacity"
            >
              <img src="/clearpath-logo.png" alt="ClarionLabs.AI" className="h-10 w-auto" />
            </button>
            <div className="flex items-center gap-3">
              <div className="p-2 bg-gradient-to-br from-emerald-500 to-teal-600 rounded-xl">
                <Search className="w-6 h-6 text-white" />
              </div>
              <div>
                <h1 className="text-xl font-bold text-white">Lead Prospector</h1>
                <p className="text-xs text-gray-400">Find businesses without websites</p>
              </div>
            </div>
          </div>
          <ProfileButton />
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-6 py-8">
        {/* Stats Cards */}
        {stats && (
          <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-8">
            <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-4">
              <div className="flex items-center gap-3">
                <Search className="w-8 h-8 text-cyan-400" />
                <div>
                  <p className="text-2xl font-bold text-white">{stats.total_searches}</p>
                  <p className="text-xs text-gray-400">Searches</p>
                </div>
              </div>
            </div>
            <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-4">
              <div className="flex items-center gap-3">
                <Building2 className="w-8 h-8 text-blue-400" />
                <div>
                  <p className="text-2xl font-bold text-white">{stats.total_prospects}</p>
                  <p className="text-xs text-gray-400">Total Found</p>
                </div>
              </div>
            </div>
            <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-4">
              <div className="flex items-center gap-3">
                <XCircle className="w-8 h-8 text-orange-400" />
                <div>
                  <p className="text-2xl font-bold text-white">{stats.no_website_prospects}</p>
                  <p className="text-xs text-gray-400">No Website</p>
                </div>
              </div>
            </div>
            <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-4">
              <div className="flex items-center gap-3">
                <Phone className="w-8 h-8 text-yellow-400" />
                <div>
                  <p className="text-2xl font-bold text-white">{stats.contacted_prospects}</p>
                  <p className="text-xs text-gray-400">Contacted</p>
                </div>
              </div>
            </div>
            <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-4">
              <div className="flex items-center gap-3">
                <CheckCircle className="w-8 h-8 text-green-400" />
                <div>
                  <p className="text-2xl font-bold text-white">{stats.converted_prospects}</p>
                  <p className="text-xs text-gray-400">Converted</p>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* View Tabs */}
        <div className="flex flex-wrap gap-2 mb-6">
          <Button
            variant={viewMode === 'search' ? 'primary' : 'secondary'}
            onClick={() => setViewMode('search')}
          >
            <Search className="w-4 h-4 mr-2" />
            New Search
          </Button>
          <Button
            variant={viewMode === 'history' ? 'primary' : 'secondary'}
            onClick={() => setViewMode('history')}
          >
            <Clock className="w-4 h-4 mr-2" />
            Search History
          </Button>
          <Button
            variant={viewMode === 'saved' ? 'primary' : 'secondary'}
            onClick={() => setViewMode('saved')}
            className={savedLeads.length > 0 ? 'ring-2 ring-cyan-500/50' : ''}
          >
            <Users className="w-4 h-4 mr-2" />
            My Leads {savedLeads.length > 0 && `(${savedLeads.length})`}
          </Button>
          <Button
            variant={viewMode === 'website-leads' ? 'primary' : 'secondary'}
            onClick={() => setViewMode('website-leads')}
            className="bg-gradient-to-r from-purple-600/20 to-pink-600/20 border-purple-500/30 hover:border-purple-400/50"
          >
            <Globe className="w-4 h-4 mr-2" />
            Website Leads
          </Button>
          {currentSearch && (
            <>
              <Button
                variant={viewMode === 'results' ? 'primary' : 'secondary'}
                onClick={() => setViewMode('results')}
              >
                <FileText className="w-4 h-4 mr-2" />
                Results ({filteredTotal})
              </Button>
              <Button
                variant={viewMode === 'map' ? 'primary' : 'secondary'}
                onClick={() => setViewMode('map')}
              >
                <MapIcon className="w-4 h-4 mr-2" />
                Map View
              </Button>
            </>
          )}
        </div>

        {/* Error Display */}
        {error && (
          <div className="mb-6 p-4 bg-red-500/20 border border-red-500/30 rounded-xl flex items-center gap-3">
            <AlertCircle className="w-5 h-5 text-red-400" />
            <span className="text-red-300">{error}</span>
            <button onClick={() => setError(null)} className="ml-auto text-red-400 hover:text-red-300">
              ×
            </button>
          </div>
        )}

        {/* Search Form View */}
        {viewMode === 'search' && (
          <Card className="bg-navy-800/50 border-navy-600/50">
            <CardHeader>
              <CardTitle className="text-white flex items-center gap-2">
                <MapPin className="w-5 h-5 text-cyan-400" />
                Find Businesses Without Websites
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-6">
              {/* Saved Templates */}
              {searchTemplates.length > 0 && (
                <div className="p-4 bg-navy-900/30 border border-navy-600/50 rounded-xl">
                  <div className="flex items-center gap-2 mb-3">
                    <BookmarkPlus className="w-4 h-4 text-cyan-400" />
                    <span className="text-sm font-medium text-gray-300">Saved Templates</span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {searchTemplates.map((template) => (
                      <div
                        key={template.id}
                        className="flex items-center gap-1 px-3 py-1.5 bg-navy-800/50 border border-navy-600 rounded-lg group"
                      >
                        <button
                          onClick={() => loadTemplate(template)}
                          className="text-sm text-gray-300 hover:text-cyan-400 transition-colors"
                        >
                          {template.name}
                        </button>
                        <button
                          onClick={() => deleteTemplate(template.id)}
                          className="ml-1 text-gray-500 hover:text-red-400 transition-colors opacity-0 group-hover:opacity-100"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                {/* City */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    City *
                  </label>
                  <input
                    type="text"
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    placeholder="e.g., Boca Raton"
                    className="w-full px-4 py-3 bg-navy-900/50 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                  />
                </div>

                {/* State Dropdown */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    State *
                  </label>
                  <Select value={state || '__none__'} onValueChange={(val: string) => setState(val === '__none__' ? '' : val)}>
                    <SelectTrigger className="w-full px-4 py-3 bg-navy-900/50 border border-navy-600 rounded-xl text-white focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500">
                      <SelectValue placeholder="Select a state..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__none__">Select a state...</SelectItem>
                      {US_STATES.map((s) => (
                        <SelectItem key={s.value} value={s.value}>
                          {s.label}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>

                {/* Business Type with Quick Select */}
                <div className="md:col-span-2">
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Business Type (optional)
                  </label>
                  <input
                    type="text"
                    value={businessType}
                    onChange={(e) => setBusinessType(e.target.value)}
                    placeholder="e.g., chiropractor, dentist, plumber"
                    className="w-full px-4 py-3 bg-navy-900/50 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                  />
                  {/* Popular Business Type Chips */}
                  <div className="flex flex-wrap gap-2 mt-3">
                    {POPULAR_BUSINESS_TYPES.map((type) => (
                      <button
                        key={type}
                        type="button"
                        onClick={() => setBusinessType(type.toLowerCase())}
                        className={`px-3 py-1 text-xs rounded-full border transition-colors ${
                          businessType.toLowerCase() === type.toLowerCase()
                            ? 'bg-cyan-500/20 text-cyan-400 border-cyan-500/50'
                            : 'bg-navy-800/50 text-gray-400 border-navy-600 hover:border-cyan-500/30 hover:text-gray-300'
                        }`}
                      >
                        {type}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Additional Keyword */}
                <div className="md:col-span-2">
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Additional Keyword (optional)
                  </label>
                  <input
                    type="text"
                    value={keyword}
                    onChange={(e) => setKeyword(e.target.value)}
                    placeholder="e.g., family, emergency, 24 hour"
                    className="w-full px-4 py-3 bg-navy-900/50 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                  />
                </div>

                {/* Radius with Unit Toggle */}
                <div className="md:col-span-2">
                  <div className="flex items-center justify-between mb-2">
                    <label className="block text-sm font-medium text-gray-300">
                      Search Radius: {radius} {useMiles ? 'miles' : 'km'}
                      {useEnhancedSearch && radius > (useMiles ? 31 : 50) && (
                        <span className="text-purple-400 ml-2">(Enhanced mode)</span>
                      )}
                    </label>
                    {/* Unit Toggle */}
                    <div className="flex items-center gap-2">
                      <span className={`text-sm ${!useMiles ? 'text-cyan-400 font-medium' : 'text-gray-500'}`}>km</span>
                      <button
                        type="button"
                        onClick={() => setUseMiles(!useMiles)}
                        className={`relative w-12 h-6 rounded-full transition-colors ${useMiles ? 'bg-cyan-500' : 'bg-navy-600'}`}
                      >
                        <div className={`absolute top-0.5 w-5 h-5 bg-white rounded-full transition-transform ${useMiles ? 'left-6' : 'left-0.5'}`} />
                      </button>
                      <span className={`text-sm ${useMiles ? 'text-cyan-400 font-medium' : 'text-gray-500'}`}>miles</span>
                    </div>
                  </div>
                  <input
                    type="range"
                    min="1"
                    max={useEnhancedSearch ? (useMiles ? 62 : 100) : (useMiles ? 31 : 50)}
                    value={radius}
                    onChange={(e) => setRadius(parseInt(e.target.value))}
                    className={`w-full h-2 bg-navy-700 rounded-lg appearance-none cursor-pointer ${useEnhancedSearch ? 'accent-purple-500' : 'accent-cyan-500'}`}
                  />
                  <div className="flex justify-between text-xs text-gray-500 mt-1">
                    <span>1 {useMiles ? 'mi' : 'km'}</span>
                    <span>{useEnhancedSearch ? (useMiles ? '31 mi' : '50 km') : (useMiles ? '15 mi' : '25 km')}</span>
                    <span>{useEnhancedSearch ? (useMiles ? '62 mi' : '100 km') : (useMiles ? '31 mi' : '50 km')}</span>
                  </div>
                </div>

                {/* Search Name */}
                <div className="md:col-span-2">
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Search Name (optional)
                  </label>
                  <input
                    type="text"
                    value={searchName}
                    onChange={(e) => setSearchName(e.target.value)}
                    placeholder="e.g., Boca Chiropractors Q1 2025"
                    className="w-full px-4 py-3 bg-navy-900/50 border border-navy-600 rounded-xl text-white placeholder-gray-500 focus:border-cyan-500 focus:ring-1 focus:ring-cyan-500"
                  />
                </div>
              </div>

              {/* Enhanced Search Toggle */}
              <div className="mt-6 p-4 bg-gradient-to-r from-purple-500/10 to-cyan-500/10 border border-purple-500/30 rounded-xl">
                <label className="flex items-center justify-between cursor-pointer">
                  <div className="flex items-center gap-3">
                    <div className="p-2 bg-purple-500/20 rounded-lg">
                      <Search className="w-5 h-5 text-purple-400" />
                    </div>
                    <div>
                      <span className="text-white font-medium">Enhanced Search</span>
                      <p className="text-xs text-gray-400">Find 3-10x more businesses with grid coverage & keyword variations</p>
                    </div>
                  </div>
                  <div className="relative">
                    <input
                      type="checkbox"
                      checked={useEnhancedSearch}
                      onChange={(e) => setUseEnhancedSearch(e.target.checked)}
                      className="sr-only"
                    />
                    <div className={`w-14 h-7 rounded-full transition-colors ${useEnhancedSearch ? 'bg-purple-500' : 'bg-navy-600'}`}>
                      <div className={`absolute top-0.5 left-0.5 w-6 h-6 bg-white rounded-full transition-transform ${useEnhancedSearch ? 'translate-x-7' : ''}`} />
                    </div>
                  </div>
                </label>

                {/* Enhanced options when enabled */}
                {useEnhancedSearch && (
                  <div className="mt-4 pt-4 border-t border-purple-500/20 space-y-4">
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {/* Grid Search Option */}
                      <label className="flex items-center gap-3 p-3 bg-navy-900/50 rounded-lg cursor-pointer hover:bg-navy-900/70">
                        <input
                          type="checkbox"
                          checked={useGridSearch}
                          onChange={(e) => setUseGridSearch(e.target.checked)}
                          className="rounded border-navy-600 bg-navy-900 text-purple-500 focus:ring-purple-500"
                        />
                        <div>
                          <span className="text-white text-sm font-medium">Grid Search</span>
                          <p className="text-xs text-gray-400">Divide area into smaller zones</p>
                        </div>
                      </label>

                      {/* Keyword Variations Option */}
                      <label className="flex items-center gap-3 p-3 bg-navy-900/50 rounded-lg cursor-pointer hover:bg-navy-900/70">
                        <input
                          type="checkbox"
                          checked={useKeywordVariations}
                          onChange={(e) => setUseKeywordVariations(e.target.checked)}
                          className="rounded border-navy-600 bg-navy-900 text-purple-500 focus:ring-purple-500"
                        />
                        <div>
                          <span className="text-white text-sm font-medium">Keyword Variations</span>
                          <p className="text-xs text-gray-400">Search with related terms</p>
                        </div>
                      </label>
                    </div>

                    {/* Grid Cell Size (only if grid search enabled) */}
                    {useGridSearch && (
                      <div>
                        <label className="block text-sm font-medium text-gray-300 mb-2">
                          Grid Cell Size: {gridCellKm} km <span className="text-gray-500">(smaller = more thorough)</span>
                        </label>
                        <input
                          type="range"
                          min="2"
                          max="15"
                          value={gridCellKm}
                          onChange={(e) => setGridCellKm(parseInt(e.target.value))}
                          className="w-full h-2 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-purple-500"
                        />
                        <div className="flex justify-between text-xs text-gray-500 mt-1">
                          <span>2 km (thorough)</span>
                          <span>15 km (fast)</span>
                        </div>
                      </div>
                    )}

                    <p className="text-xs text-yellow-400/80">
                      ⚡ Enhanced search takes longer but finds significantly more businesses.
                      Uses more API calls.
                    </p>
                  </div>
                )}
              </div>

              {/* Save as Template */}
              {showSaveTemplate ? (
                <div className="flex gap-2 p-4 bg-navy-900/30 border border-cyan-500/30 rounded-xl">
                  <input
                    type="text"
                    value={templateName}
                    onChange={(e) => setTemplateName(e.target.value)}
                    placeholder="Template name (e.g., FL Chiropractors)"
                    className="flex-1 px-4 py-2 bg-navy-900/50 border border-navy-600 rounded-lg text-white placeholder-gray-500 focus:border-cyan-500"
                    onKeyDown={(e) => e.key === 'Enter' && saveTemplate()}
                  />
                  <Button onClick={saveTemplate} disabled={!templateName.trim()}>
                    <Save className="w-4 h-4 mr-2" />
                    Save
                  </Button>
                  <Button variant="secondary" onClick={() => setShowSaveTemplate(false)}>
                    Cancel
                  </Button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setShowSaveTemplate(true)}
                  className="flex items-center gap-2 text-sm text-gray-400 hover:text-cyan-400 transition-colors"
                >
                  <BookmarkPlus className="w-4 h-4" />
                  Save as template
                </button>
              )}

              <Button
                onClick={runSearch}
                disabled={isLoading || !location}
                className={`w-full py-4 text-lg ${useEnhancedSearch ? 'bg-gradient-to-r from-purple-600 to-cyan-600 hover:from-purple-500 hover:to-cyan-500' : ''}`}
              >
                {isLoading ? (
                  <>
                    <Loader2 className="w-5 h-5 mr-2 animate-spin" />
                    {useEnhancedSearch ? 'Running Enhanced Search...' : 'Searching Google Places...'}
                  </>
                ) : (
                  <>
                    <Search className="w-5 h-5 mr-2" />
                    {useEnhancedSearch ? 'Run Enhanced Search' : 'Find Businesses'}
                  </>
                )}
              </Button>

              <p className="text-xs text-gray-500 text-center">
                {useEnhancedSearch
                  ? 'Enhanced search will divide the area into a grid and search with multiple keywords for comprehensive coverage.'
                  : 'This will search Google Places API and identify businesses without websites. Results are saved for future reference.'
                }
              </p>
            </CardContent>
          </Card>
        )}

        {/* Search History View */}
        {viewMode === 'history' && (
          <Card className="bg-navy-800/50 border-navy-600/50">
            <CardHeader>
              <CardTitle className="text-white flex items-center gap-2">
                <Clock className="w-5 h-5 text-cyan-400" />
                Search History
              </CardTitle>
            </CardHeader>
            <CardContent>
              {searchHistory.length === 0 ? (
                <div className="text-center py-12 text-gray-400">
                  <Search className="w-12 h-12 mx-auto mb-4 opacity-50" />
                  <p>No searches yet. Run your first search to find leads!</p>
                </div>
              ) : (
                <div className="space-y-3">
                  {searchHistory.map((search) => (
                    <div
                      key={search.id}
                      className="flex items-center justify-between p-4 bg-navy-900/50 rounded-xl border border-navy-600/50 hover:border-cyan-500/30 transition-colors"
                    >
                      <div className="flex-1">
                        <h3 className="text-white font-medium">
                          {search.search_name || `${search.business_type} in ${search.location}`}
                        </h3>
                        <div className="flex items-center gap-4 mt-1 text-sm text-gray-400">
                          <span className="flex items-center gap-1">
                            <MapPin className="w-3 h-3" />
                            {search.location}
                          </span>
                          <span className="flex items-center gap-1">
                            <Building2 className="w-3 h-3" />
                            {search.business_type}
                          </span>
                          <span className="flex items-center gap-1">
                            <Users className="w-3 h-3" />
                            {search.total_found} found
                          </span>
                          <span className="flex items-center gap-1 text-orange-400">
                            <XCircle className="w-3 h-3" />
                            {search.no_website_count} no website
                          </span>
                        </div>
                        <p className="text-xs text-gray-500 mt-1">
                          {new Date(search.created_at).toLocaleDateString()} at{' '}
                          {new Date(search.created_at).toLocaleTimeString()}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => loadSearch(search.id)}
                        >
                          View
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => deleteSearch(search.id)}
                          className="text-red-400 hover:text-red-300 hover:border-red-500"
                        >
                          <Trash2 className="w-4 h-4" />
                        </Button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        )}

        {/* Results View */}
        {viewMode === 'results' && currentSearch && (
          <div className="space-y-6">
            {/* Results Header */}
            <Card className="bg-navy-800/50 border-navy-600/50">
              <CardContent className="p-4">
                <div className="flex items-center justify-between flex-wrap gap-4">
                  <div>
                    <h2 className="text-xl font-bold text-white">
                      {currentSearch.search_name || `${currentSearch.business_type} in ${currentSearch.location}`}
                    </h2>
                    <p className="text-sm text-gray-400">
                      Showing {displayedProspects.length} of {filteredTotal} filtered results
                      {currentSearch.total_found !== filteredTotal && (
                        <span className="text-gray-500"> ({currentSearch.total_found} total)</span>
                      )}
                    </p>
                  </div>
                  <Button variant="secondary" onClick={downloadCsv}>
                    <Download className="w-4 h-4 mr-2" />
                    Export CSV
                  </Button>
                </div>

                {/* Enhanced Search Metadata */}
                {searchMetadata && (
                  <div className="mt-4 p-3 bg-purple-500/10 border border-purple-500/30 rounded-lg">
                    <div className="flex flex-wrap items-center gap-4 text-sm">
                      <span className="text-purple-300 font-medium">Enhanced Search Results:</span>
                      <span className="text-gray-300">
                        <span className="text-purple-400">{searchMetadata.gridCells}</span> grid cells
                      </span>
                      <span className="text-gray-300">
                        <span className="text-purple-400">{searchMetadata.keywords.length}</span> keywords
                      </span>
                      <span className="text-gray-300">
                        <span className="text-green-400">{searchMetadata.duplicatesRemoved}</span> duplicates removed
                      </span>
                      <span className="text-gray-300">
                        <span className="text-cyan-400">{searchMetadata.apiCalls}</span> API calls
                      </span>
                    </div>
                    {searchMetadata.keywords.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {searchMetadata.keywords.map((kw, i) => (
                          <span key={i} className="px-2 py-0.5 bg-purple-500/20 text-purple-300 text-xs rounded">
                            {kw}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Filter & Sort Controls */}
                <div className="flex flex-wrap items-center gap-4 mt-4 pt-4 border-t border-navy-600/50">
                  {/* Sort */}
                  <div className="flex items-center gap-2">
                    <ArrowUpDown className="w-4 h-4 text-gray-400" />
                    <Select value={sortBy} onValueChange={(val: string) => setSortBy(val as SortField)}>
                      <SelectTrigger className="px-3 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm focus:border-cyan-500">
                        <SelectValue placeholder="Sort by" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="rating">Rating</SelectItem>
                        <SelectItem value="name">Name</SelectItem>
                        <SelectItem value="status">Status</SelectItem>
                        <SelectItem value="date">Date Added</SelectItem>
                      </SelectContent>
                    </Select>
                    <button
                      onClick={() => setSortOrder(o => o === 'asc' ? 'desc' : 'asc')}
                      className="px-2 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white hover:border-cyan-500 transition-colors"
                      title={sortOrder === 'asc' ? 'Ascending' : 'Descending'}
                    >
                      {sortOrder === 'asc' ? '↑' : '↓'}
                    </button>
                  </div>

                  <div className="h-6 w-px bg-navy-600" />

                  {/* Filters */}
                  <Filter className="w-4 h-4 text-gray-400" />

                  {/* Status Filter */}
                  <Select value={filterStatus || '__all__'} onValueChange={(val: string) => setFilterStatus(val === '__all__' ? '' : val as LeadStatus)}>
                    <SelectTrigger className="px-3 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm focus:border-cyan-500">
                      <SelectValue placeholder="All Statuses" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__all__">All Statuses</SelectItem>
                      {Object.entries(statusLabels).map(([v, l]) => (
                        <SelectItem key={v} value={v}>{l}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>

                  {/* Rating Filter */}
                  <Select value={filterRating} onValueChange={(val: string) => setFilterRating(val as RatingFilter)}>
                    <SelectTrigger className="px-3 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm focus:border-cyan-500">
                      <SelectValue placeholder="All Ratings" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">All Ratings</SelectItem>
                      <SelectItem value="4+">4+ Stars</SelectItem>
                      <SelectItem value="3+">3+ Stars</SelectItem>
                      <SelectItem value="rated">Rated Only</SelectItem>
                      <SelectItem value="unrated">Unrated</SelectItem>
                    </SelectContent>
                  </Select>

                  {/* No Website Filter */}
                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={filterNoWebsite}
                      onChange={(e) => setFilterNoWebsite(e.target.checked)}
                      className="rounded border-navy-600 bg-navy-900 text-cyan-500 focus:ring-cyan-500"
                    />
                    No Website Only
                  </label>

                  {/* Save to My Leads Button */}
                  <Button
                    size="sm"
                    onClick={addToSavedLeads}
                    disabled={selectedIds.size === 0}
                    className="bg-cyan-600 hover:bg-cyan-700 disabled:bg-cyan-800 disabled:opacity-50"
                  >
                    <Save className="w-4 h-4 mr-1" /> Save {selectedIds.size > 0 && `(${selectedIds.size})`}
                  </Button>
                </div>

                {/* Bulk Action Toolbar */}
                {selectedIds.size > 0 && (
                  <div className="flex items-center gap-3 mt-4 p-3 bg-cyan-500/10 border border-cyan-500/30 rounded-lg">
                    <span className="text-sm text-cyan-300 font-medium">
                      {selectedIds.size} selected
                    </span>
                    <Select value={bulkStatus} onValueChange={(val: string) => setBulkStatus(val as LeadStatus)}>
                      <SelectTrigger className="px-3 py-1.5 bg-navy-800 border border-navy-600 rounded-lg text-white text-sm">
                        <SelectValue placeholder="Select status" />
                      </SelectTrigger>
                      <SelectContent>
                        {Object.entries(statusLabels).map(([v, l]) => (
                          <SelectItem key={v} value={v}>{l}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Button size="sm" onClick={handleBulkStatusUpdate} disabled={isLoading}>
                      {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Update Status'}
                    </Button>
                    <Button size="sm" onClick={handleSaveToCRM} disabled={isSavingToCRM} className="bg-green-600 hover:bg-green-700">
                      {isSavingToCRM ? <Loader2 className="w-4 h-4 animate-spin" /> : <><Users className="w-4 h-4 mr-1" /> Save to CRM</>}
                    </Button>
                    <Button size="sm" variant="secondary" onClick={deselectAll}>
                      Clear Selection
                    </Button>
                  </div>
                )}

                {/* Save to CRM Success Message */}
                {saveToCRMResult && (
                  <div className="flex items-center gap-3 mt-4 p-3 bg-green-500/10 border border-green-500/30 rounded-lg">
                    <CheckCircle className="w-5 h-5 text-green-400" />
                    <span className="text-sm text-green-300">{saveToCRMResult.message}</span>
                    <button
                      onClick={() => setSaveToCRMResult(null)}
                      className="ml-auto text-gray-400 hover:text-white"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Select All Row */}
            {displayedProspects.length > 0 && (
              <div className="flex items-center gap-3 px-4">
                <button
                  onClick={allOnPageSelected ? deselectAll : selectAllOnPage}
                  className="flex items-center gap-2 text-sm text-gray-400 hover:text-cyan-400 transition-colors"
                >
                  {allOnPageSelected ? (
                    <CheckSquare className="w-5 h-5 text-cyan-400" />
                  ) : (
                    <Square className="w-5 h-5" />
                  )}
                  {allOnPageSelected ? 'Deselect all' : 'Select all on page'}
                </button>
                <span className="text-sm text-gray-500">
                  Page {currentPage} of {totalPages}
                </span>
              </div>
            )}

            {/* Prospects List */}
            <div className="space-y-3">
              {displayedProspects.length === 0 ? (
                <Card className="bg-navy-800/50 border-navy-600/50">
                  <CardContent className="py-12 text-center text-gray-400">
                    <Building2 className="w-12 h-12 mx-auto mb-4 opacity-50" />
                    <p>No prospects match the current filters.</p>
                  </CardContent>
                </Card>
              ) : (
                displayedProspects.map((prospect: Prospect) => (
                  <Card
                    key={prospect.id}
                    className={`bg-navy-800/50 border-navy-600/50 transition-colors ${
                      !prospect.has_website ? 'border-l-4 border-l-orange-500' : ''
                    } ${selectedIds.has(prospect.id) ? 'ring-2 ring-cyan-500/50' : ''} ${prospect.is_saved ? 'border-r-4 border-r-amber-500' : ''}`}
                  >
                    <CardContent className="p-4">
                      <div className="flex items-start gap-4">
                        {/* Checkbox */}
                        <button
                          onClick={() => toggleSelectProspect(prospect.id)}
                          className="flex-shrink-0 mt-1"
                        >
                          {selectedIds.has(prospect.id) ? (
                            <CheckSquare className="w-5 h-5 text-cyan-400" />
                          ) : (
                            <Square className="w-5 h-5 text-gray-500 hover:text-gray-300" />
                          )}
                        </button>

                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-3 mb-2">
                            <h3 className="text-lg font-semibold text-white truncate">
                              {prospect.name}
                            </h3>
                            {!prospect.has_website && (
                              <span className="px-2 py-0.5 bg-orange-500/20 text-orange-400 text-xs rounded-full border border-orange-500/30">
                                No Website
                              </span>
                            )}
                            {prospect.is_saved && (
                              <span className="px-2 py-0.5 bg-amber-500/20 text-amber-400 text-xs rounded-full border border-amber-500/30 flex items-center gap-1">
                                <BookmarkPlus className="w-3 h-3" />
                                Saved
                              </span>
                            )}
                            {prospect.rating && (
                              <span className="flex items-center gap-1 text-yellow-400 text-sm">
                                <Star className="w-4 h-4 fill-current" />
                                {prospect.rating.toFixed(1)}
                                {prospect.user_ratings_total && (
                                  <span className="text-gray-500">
                                    ({prospect.user_ratings_total})
                                  </span>
                                )}
                              </span>
                            )}
                          </div>

                          <div className="space-y-1 text-sm">
                            {prospect.formatted_address && (
                              <p className="text-gray-400 flex items-center gap-2">
                                <MapPin className="w-4 h-4 flex-shrink-0" />
                                {prospect.formatted_address}
                              </p>
                            )}
                            {prospect.phone && (
                              <p className="text-gray-400 flex items-center gap-2">
                                <Phone className="w-4 h-4 flex-shrink-0" />
                                <a
                                  href={`tel:${prospect.phone}`}
                                  className="text-cyan-400 hover:underline"
                                >
                                  {prospect.phone}
                                </a>
                              </p>
                            )}
                            {prospect.website && (
                              <p className="text-gray-400 flex items-center gap-2">
                                <Globe className="w-4 h-4 flex-shrink-0" />
                                <a
                                  href={prospect.website}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="text-cyan-400 hover:underline truncate"
                                >
                                  {prospect.website}
                                  <ExternalLink className="w-3 h-3 inline ml-1" />
                                </a>
                              </p>
                            )}
                          </div>

                          {/* Notes section */}
                          {editingProspect === prospect.id ? (
                            <div className="mt-3 flex gap-2">
                              <input
                                type="text"
                                value={editNotes}
                                onChange={(e) => setEditNotes(e.target.value)}
                                placeholder="Add notes..."
                                className="flex-1 px-3 py-2 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm"
                              />
                              <Button
                                size="sm"
                                onClick={() => updateProspectNotes(prospect.id)}
                              >
                                Save
                              </Button>
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => {
                                  setEditingProspect(null)
                                  setEditNotes('')
                                }}
                              >
                                Cancel
                              </Button>
                            </div>
                          ) : prospect.notes ? (
                            <p
                              className="mt-2 text-sm text-gray-500 italic cursor-pointer hover:text-gray-400"
                              onClick={() => {
                                setEditingProspect(prospect.id)
                                setEditNotes(prospect.notes || '')
                              }}
                            >
                              {prospect.notes}
                            </p>
                          ) : (
                            <button
                              className="mt-2 text-xs text-gray-500 hover:text-cyan-400"
                              onClick={() => {
                                setEditingProspect(prospect.id)
                                setEditNotes('')
                              }}
                            >
                              + Add notes
                            </button>
                          )}
                        </div>

                        {/* Status & Actions */}
                        <div className="flex flex-col items-end gap-2">
                          <Select
                            value={prospect.lead_status}
                            onValueChange={(val: string) => updateProspectStatus(prospect.id, val as LeadStatus)}
                          >
                            <SelectTrigger className={`px-3 py-1.5 rounded-lg border text-sm font-medium ${
                              statusColors[prospect.lead_status as LeadStatus]
                            } bg-navy-800 cursor-pointer`}>
                              <SelectValue placeholder="Select status" />
                            </SelectTrigger>
                            <SelectContent>
                              {Object.entries(statusLabels).map(([value, label]) => (
                                <SelectItem key={value} value={value}>
                                  {label}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>

                          {prospect.types && prospect.types.length > 0 && (
                            <div className="flex flex-wrap gap-1 justify-end">
                              {prospect.types.slice(0, 3).map((type) => (
                                <span
                                  key={type}
                                  className="px-2 py-0.5 bg-navy-700/50 text-gray-400 text-xs rounded"
                                >
                                  {type.replace(/_/g, ' ')}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                ))
              )}
            </div>

            {/* Pagination Controls */}
            {totalPages > 1 && (
              <div className="flex items-center justify-center gap-2 py-6">
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={currentPage === 1}
                  onClick={() => setCurrentPage(p => p - 1)}
                >
                  <ChevronLeft className="w-4 h-4 mr-1" />
                  Previous
                </Button>

                <div className="flex gap-1">
                  {Array.from({ length: Math.min(7, totalPages) }, (_, i) => {
                    let page: number
                    if (totalPages <= 7) {
                      page = i + 1
                    } else if (currentPage <= 4) {
                      page = i + 1
                    } else if (currentPage >= totalPages - 3) {
                      page = totalPages - 6 + i
                    } else {
                      page = currentPage - 3 + i
                    }

                    if (page < 1 || page > totalPages) return null

                    return (
                      <button
                        key={page}
                        onClick={() => setCurrentPage(page)}
                        className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors ${
                          currentPage === page
                            ? 'bg-cyan-500 text-white'
                            : 'bg-navy-700 text-gray-300 hover:bg-navy-600'
                        }`}
                      >
                        {page}
                      </button>
                    )
                  })}
                </div>

                <Button
                  variant="secondary"
                  size="sm"
                  disabled={currentPage === totalPages}
                  onClick={() => setCurrentPage(p => p + 1)}
                >
                  Next
                  <ChevronRight className="w-4 h-4 ml-1" />
                </Button>

                <span className="text-sm text-gray-400 ml-4">
                  {filteredTotal} total results
                </span>
              </div>
            )}
          </div>
        )}

        {/* Map View */}
        {viewMode === 'map' && currentSearch && (
          <div className="space-y-6">
            {/* Map Header */}
            <Card className="bg-navy-800/50 border-navy-600/50">
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-xl font-bold text-white">
                      {currentSearch.search_name || `${currentSearch.business_type} in ${currentSearch.location}`}
                    </h2>
                    <p className="text-sm text-gray-400">
                      Showing {allFilteredProspects.filter((p: Prospect) => p.latitude && p.longitude).length} locations on map
                    </p>
                  </div>
                  <div className="flex items-center gap-4">
                    <div className="flex items-center gap-2 text-sm">
                      <span className="w-3 h-3 rounded-full bg-orange-500"></span>
                      <span className="text-gray-400">No Website</span>
                    </div>
                    <div className="flex items-center gap-2 text-sm">
                      <span className="w-3 h-3 rounded-full bg-cyan-500"></span>
                      <span className="text-gray-400">Has Website</span>
                    </div>
                  </div>
                </div>

                {/* Filters (same as results view) */}
                <div className="flex flex-wrap items-center gap-4 mt-4 pt-4 border-t border-navy-600/50">
                  <Filter className="w-4 h-4 text-gray-400" />
                  <Select value={filterStatus || '__all__'} onValueChange={(val: string) => setFilterStatus(val === '__all__' ? '' : val as LeadStatus)}>
                    <SelectTrigger className="px-3 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm focus:border-cyan-500">
                      <SelectValue placeholder="All Statuses" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="__all__">All Statuses</SelectItem>
                      {Object.entries(statusLabels).map(([v, l]) => (
                        <SelectItem key={v} value={v}>{l}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  <Select value={filterRating} onValueChange={(val: string) => setFilterRating(val as RatingFilter)}>
                    <SelectTrigger className="px-3 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm focus:border-cyan-500">
                      <SelectValue placeholder="All Ratings" />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="all">All Ratings</SelectItem>
                      <SelectItem value="4+">4+ Stars</SelectItem>
                      <SelectItem value="3+">3+ Stars</SelectItem>
                      <SelectItem value="rated">Rated Only</SelectItem>
                      <SelectItem value="unrated">Unrated</SelectItem>
                    </SelectContent>
                  </Select>
                  <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={filterNoWebsite}
                      onChange={(e) => setFilterNoWebsite(e.target.checked)}
                      className="rounded border-navy-600 bg-navy-900 text-cyan-500 focus:ring-cyan-500"
                    />
                    No Website Only
                  </label>
                </div>
              </CardContent>
            </Card>

            {/* Map Container */}
            <Card className="bg-navy-800/50 border-navy-600/50 overflow-hidden">
              <CardContent className="p-0">
                <div style={{ height: '600px', width: '100%' }}>
                  <MapContainer
                    center={[currentSearch.latitude || 26.3683, currentSearch.longitude || -80.1289]}
                    zoom={12}
                    style={{ height: '100%', width: '100%' }}
                  >
                    <TileLayer
                      attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                      url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                    />
                    {allFilteredProspects.map((prospect: Prospect) => {
                      if (!prospect.latitude || !prospect.longitude) return null
                      return (
                        <Marker
                          key={prospect.id}
                          position={[prospect.latitude, prospect.longitude]}
                          icon={prospect.has_website ? defaultIcon : noWebsiteIcon}
                        >
                          <Popup>
                            <div className="min-w-[200px]">
                              <h3 className="font-bold text-gray-900">{prospect.name}</h3>
                              {prospect.formatted_address && (
                                <p className="text-sm text-gray-600 mt-1">{prospect.formatted_address}</p>
                              )}
                              {prospect.phone && (
                                <p className="text-sm mt-1">
                                  <a href={`tel:${prospect.phone}`} className="text-blue-600 hover:underline">
                                    {prospect.phone}
                                  </a>
                                </p>
                              )}
                              {prospect.rating && (
                                <p className="text-sm text-yellow-600 mt-1">
                                  ★ {prospect.rating.toFixed(1)} ({prospect.user_ratings_total} reviews)
                                </p>
                              )}
                              {!prospect.has_website && (
                                <p className="text-sm font-medium text-orange-600 mt-2">
                                  No Website - Potential Lead!
                                </p>
                              )}
                              <p className="text-xs text-gray-500 mt-2">
                                Status: {statusLabels[prospect.lead_status as LeadStatus]}
                              </p>
                            </div>
                          </Popup>
                        </Marker>
                      )
                    })}
                  </MapContainer>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {/* My Leads Dashboard View */}
        {viewMode === 'saved' && (
          <div className="flex gap-4">
            {/* Folders Sidebar */}
            <div className="w-56 flex-shrink-0">
              <Card className="bg-navy-800/50 border-navy-600/50 sticky top-4">
                <CardHeader className="p-3 pb-2">
                  <div className="flex items-center justify-between">
                    <CardTitle className="text-sm font-medium text-white flex items-center gap-2">
                      <FolderIcon className="w-4 h-4 text-cyan-400" />
                      Folders
                    </CardTitle>
                    <button
                      onClick={() => setShowCreateFolder(true)}
                      className="p-1 text-gray-400 hover:text-cyan-400 transition-colors"
                      title="Create folder"
                    >
                      <Plus className="w-4 h-4" />
                    </button>
                  </div>
                </CardHeader>
                <CardContent className="p-2 pt-0">
                  {/* All Leads option */}
                  <button
                    onClick={() => setSelectedFolderId(null)}
                    className={`w-full flex items-center gap-2 px-2 py-1.5 rounded text-sm transition-colors ${
                      selectedFolderId === null
                        ? 'bg-cyan-500/20 text-cyan-400'
                        : 'text-gray-300 hover:bg-navy-700/50'
                    }`}
                  >
                    <Users className="w-4 h-4" />
                    <span className="flex-1 text-left">All Leads</span>
                    <span className="text-xs text-gray-500">{savedLeads.length}</span>
                  </button>

                  {/* Create folder input */}
                  {showCreateFolder && (
                    <div className="mt-2 p-2 bg-navy-900/50 rounded border border-navy-600">
                      <input
                        type="text"
                        value={newFolderName}
                        onChange={(e) => setNewFolderName(e.target.value)}
                        placeholder="Folder name"
                        className="w-full px-2 py-1 bg-navy-800 border border-navy-600 rounded text-white text-sm mb-2"
                        autoFocus
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') createFolder()
                          if (e.key === 'Escape') { setShowCreateFolder(false); setNewFolderName('') }
                        }}
                      />
                      <div className="flex gap-1 mb-2">
                        {FOLDER_COLORS.map(color => (
                          <button
                            key={color}
                            onClick={() => setNewFolderColor(color)}
                            className={`w-5 h-5 rounded-full border-2 transition-all ${
                              newFolderColor === color ? 'border-white scale-110' : 'border-transparent'
                            }`}
                            style={{ backgroundColor: getFolderColorHex(color) }}
                          />
                        ))}
                      </div>
                      <div className="flex gap-1">
                        <button
                          onClick={createFolder}
                          className="flex-1 px-2 py-1 bg-cyan-500 hover:bg-cyan-600 text-white rounded text-xs"
                        >
                          Create
                        </button>
                        <button
                          onClick={() => { setShowCreateFolder(false); setNewFolderName('') }}
                          className="px-2 py-1 bg-gray-600 hover:bg-gray-500 text-white rounded text-xs"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Folder list */}
                  <div className="mt-2 space-y-0.5">
                    {folders.map(folder => (
                      <div
                        key={folder.id}
                        className={`group relative flex items-center gap-2 px-2 py-1.5 rounded text-sm transition-colors cursor-pointer ${
                          selectedFolderId === folder.id
                            ? 'bg-cyan-500/20 text-cyan-400'
                            : 'text-gray-300 hover:bg-navy-700/50'
                        }`}
                        onClick={() => setSelectedFolderId(folder.id)}
                      >
                        <div
                          className="w-3 h-3 rounded-sm flex-shrink-0"
                          style={{ backgroundColor: getFolderColorHex(folder.color) }}
                        />
                        <span className="flex-1 truncate">{folder.name}</span>
                        <span className="text-xs text-gray-500">{folder.prospect_count}</span>
                        <button
                          onClick={(e) => { e.stopPropagation(); setShowFolderMenu(showFolderMenu === folder.id ? null : folder.id) }}
                          className="opacity-0 group-hover:opacity-100 p-0.5 text-gray-400 hover:text-white"
                        >
                          <MoreVertical className="w-3 h-3" />
                        </button>

                        {/* Folder menu */}
                        {showFolderMenu === folder.id && (
                          <div className="absolute right-0 top-full mt-1 z-10 bg-navy-800 border border-navy-600 rounded shadow-lg py-1 min-w-[100px]">
                            <button
                              onClick={(e) => { e.stopPropagation(); setEditingFolder(folder); setShowFolderMenu(null) }}
                              className="w-full px-3 py-1 text-left text-sm text-gray-300 hover:bg-navy-700 flex items-center gap-2"
                            >
                              <Edit2 className="w-3 h-3" /> Edit
                            </button>
                            <button
                              onClick={(e) => { e.stopPropagation(); deleteFolder(folder.id) }}
                              className="w-full px-3 py-1 text-left text-sm text-red-400 hover:bg-navy-700 flex items-center gap-2"
                            >
                              <Trash2 className="w-3 h-3" /> Delete
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>

                  {folders.length === 0 && !showCreateFolder && (
                    <p className="text-xs text-gray-500 text-center py-2">No folders yet</p>
                  )}
                </CardContent>
              </Card>

              {/* Edit folder modal */}
              {editingFolder && (
                <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50" onClick={() => setEditingFolder(null)}>
                  <div className="bg-navy-800 border border-navy-600 rounded-lg p-4 w-80" onClick={e => e.stopPropagation()}>
                    <h3 className="text-white font-medium mb-3">Edit Folder</h3>
                    <input
                      type="text"
                      value={editingFolder.name}
                      onChange={(e) => setEditingFolder({ ...editingFolder, name: e.target.value })}
                      className="w-full px-3 py-2 bg-navy-900 border border-navy-600 rounded text-white mb-3"
                    />
                    <div className="flex gap-1 mb-3">
                      {FOLDER_COLORS.map(color => (
                        <button
                          key={color}
                          onClick={() => setEditingFolder({ ...editingFolder, color })}
                          className={`w-6 h-6 rounded-full border-2 transition-all ${
                            editingFolder.color === color ? 'border-white scale-110' : 'border-transparent'
                          }`}
                          style={{ backgroundColor: getFolderColorHex(color) }}
                        />
                      ))}
                    </div>
                    <div className="flex gap-2">
                      <button
                        onClick={() => updateFolder(editingFolder.id, { name: editingFolder.name, color: editingFolder.color })}
                        className="flex-1 px-3 py-2 bg-cyan-500 hover:bg-cyan-600 text-white rounded"
                      >
                        Save
                      </button>
                      <button
                        onClick={() => setEditingFolder(null)}
                        className="px-3 py-2 bg-gray-600 hover:bg-gray-500 text-white rounded"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Main Content */}
            <div className="flex-1 space-y-4">
            {/* Stats Cards Row */}
            {isLoadingSaved && savedLeads.length === 0 ? (
              <StatsSkeleton />
            ) : (
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
              <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-3 outline-none ring-0 focus:ring-0">
                <div className="flex items-center gap-2">
                  <div className="p-1.5 bg-cyan-500/20 rounded-lg">
                    <Users className="w-5 h-5 text-cyan-400" />
                  </div>
                  <div>
                    <p className="text-xl font-bold text-white">{myLeadsTotalCount}</p>
                    <p className="text-xs text-gray-400">Total Leads</p>
                  </div>
                </div>
              </div>
              <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-3 outline-none ring-0 focus:ring-0">
                <div className="flex items-center gap-2">
                  <div className="p-1.5 bg-blue-500/20 rounded-lg">
                    <Star className="w-5 h-5 text-blue-400" />
                  </div>
                  <div>
                    <p className="text-xl font-bold text-white">{savedLeads.filter(l => l.lead_status === 'new').length}</p>
                    <p className="text-xs text-gray-400">New</p>
                  </div>
                </div>
              </div>
              <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-3 outline-none ring-0 focus:ring-0">
                <div className="flex items-center gap-2">
                  <div className="p-1.5 bg-yellow-500/20 rounded-lg">
                    <Phone className="w-5 h-5 text-yellow-400" />
                  </div>
                  <div>
                    <p className="text-xl font-bold text-white">{savedLeads.filter(l => l.lead_status === 'contacted').length}</p>
                    <p className="text-xs text-gray-400">Contacted</p>
                  </div>
                </div>
              </div>
              <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-3 outline-none ring-0 focus:ring-0">
                <div className="flex items-center gap-2">
                  <div className="p-1.5 bg-green-500/20 rounded-lg">
                    <CheckCircle className="w-5 h-5 text-green-400" />
                  </div>
                  <div>
                    <p className="text-xl font-bold text-white">{savedLeads.filter(l => l.lead_status === 'converted').length}</p>
                    <p className="text-xs text-gray-400">Converted</p>
                  </div>
                </div>
              </div>
              <div className="bg-navy-800/50 border border-navy-600/50 rounded-lg p-3 outline-none ring-0 focus:ring-0">
                <div className="flex items-center gap-2">
                  <div className="p-1.5 bg-orange-500/20 rounded-lg">
                    <Globe className="w-5 h-5 text-orange-400" />
                  </div>
                  <div>
                    <p className="text-xl font-bold text-white">{savedLeads.filter(l => !l.has_website).length}</p>
                    <p className="text-xs text-gray-400">No Website</p>
                  </div>
                </div>
              </div>
            </div>
            )}

            {/* Controls Bar */}
            <Card className="bg-navy-800/50 border-navy-600/50">
              <CardContent className="p-3">
                <div className="flex flex-col lg:flex-row items-start lg:items-center gap-3">
                  {/* Search */}
                  <div className="relative flex-1 w-full lg:max-w-xs">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                    <input
                      type="text"
                      placeholder="Search leads..."
                      value={myLeadsSearch}
                      onChange={(e) => setMyLeadsSearch(e.target.value)}
                      className="w-full pl-9 pr-3 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/50"
                    />
                  </div>

                  {/* Filters */}
                  <div className="flex flex-wrap items-center gap-2">
                    <Select value={myLeadsStatusFilter} onValueChange={setMyLeadsStatusFilter}>
                      <SelectTrigger className="px-2 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm">
                        <SelectValue placeholder="All Status" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All Status</SelectItem>
                        {Object.entries(statusLabels).map(([v, l]) => (
                          <SelectItem key={v} value={v}>{l}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>

                    <Select value={myLeadsWebsiteFilter} onValueChange={setMyLeadsWebsiteFilter}>
                      <SelectTrigger className="px-2 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm">
                        <SelectValue placeholder="All Websites" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All Websites</SelectItem>
                        <SelectItem value="no">No Website</SelectItem>
                        <SelectItem value="yes">Has Website</SelectItem>
                      </SelectContent>
                    </Select>

                    <Select value={myLeadsRatingFilter} onValueChange={setMyLeadsRatingFilter}>
                      <SelectTrigger className="px-2 py-1.5 bg-navy-900/50 border border-navy-600 rounded-lg text-white text-sm">
                        <SelectValue placeholder="All Ratings" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All Ratings</SelectItem>
                        <SelectItem value="4+">4+ Stars</SelectItem>
                        <SelectItem value="3+">3+ Stars</SelectItem>
                        <SelectItem value="rated">Has Rating</SelectItem>
                        <SelectItem value="unrated">No Rating</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>

                  {/* Actions */}
                  <div className="flex items-center gap-2 ml-auto">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => exportLeadsToCsv(false)}
                      disabled={myLeadsTotalCount === 0 || isBulkExporting}
                    >
                      {isBulkExporting ? <Loader2 className="w-4 h-4 mr-1 animate-spin" /> : <Download className="w-4 h-4 mr-1" />}
                      Export All
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => loadSavedLeads()}
                      disabled={isLoadingSaved}
                    >
                      {isLoadingSaved ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Refresh'}
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => setShowCreateLeadModal(true)}
                      className="bg-cyan-600 hover:bg-cyan-700"
                    >
                      <Plus className="w-4 h-4 mr-1" />
                      Add Lead
                    </Button>
                  </div>
                </div>

                {/* Pagination info */}
                {myLeadsTotalCount > 0 && (
                  <div className="flex items-center justify-between mt-2 pt-2 border-t border-navy-600/50 text-xs text-gray-400">
                    <span>
                      Showing {((myLeadsPage - 1) * myLeadsPageSize) + 1} - {Math.min(myLeadsPage * myLeadsPageSize, myLeadsTotalCount)} of {myLeadsTotalCount} leads
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => goToPage(myLeadsPage - 1)}
                        disabled={!myLeadsHasPrev}
                        className="p-1 hover:bg-navy-700 rounded disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        <ChevronLeft className="w-4 h-4" />
                      </button>
                      <span>Page {myLeadsPage} of {myLeadsTotalPages}</span>
                      <button
                        onClick={() => goToPage(myLeadsPage + 1)}
                        disabled={!myLeadsHasNext}
                        className="p-1 hover:bg-navy-700 rounded disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        <ChevronRight className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                )}

                {/* Bulk Actions Bar */}
                {selectedIds.size > 0 && (
                  <div className="flex items-center gap-2 mt-3 pt-3 border-t border-navy-600 flex-wrap">
                    <span className="text-sm text-cyan-400 font-medium">{selectedIds.size} selected</span>
                    <div className="h-4 w-px bg-navy-600" />

                    {/* Add to Folder dropdown */}
                    {folders.length > 0 && (
                      <div className="relative">
                        <Button
                          size="sm"
                          variant="secondary"
                          className="flex items-center gap-1"
                          onClick={(e) => {
                            e.stopPropagation()
                            setShowBulkFolderDropdown(!showBulkFolderDropdown)
                          }}
                        >
                          <FolderIcon className="w-3 h-3" /> Add to Folder
                        </Button>
                        {showBulkFolderDropdown && (
                          <div className="absolute top-full left-0 mt-1 w-40 bg-navy-800 border border-navy-600 rounded shadow-lg py-1 z-10">
                            {folders.map(folder => (
                              <button
                                key={folder.id}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  assignSelectedToFolder(folder.id)
                                  setShowBulkFolderDropdown(false)
                                }}
                                className="w-full px-3 py-1.5 text-left text-sm text-gray-300 hover:bg-navy-700 flex items-center gap-2"
                              >
                                <div
                                  className="w-3 h-3 rounded-sm flex-shrink-0"
                                  style={{ backgroundColor: getFolderColorHex(folder.color) }}
                                />
                                {folder.name}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* Remove from folder if viewing a folder */}
                    {selectedFolderId && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={removeSelectedFromFolder}
                        className="text-orange-400 hover:text-orange-300"
                      >
                        <X className="w-3 h-3 mr-1" /> Remove from Folder
                      </Button>
                    )}

                    <div className="h-4 w-px bg-navy-600" />

                    {/* Bulk Status Update */}
                    <div className="relative">
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={(e) => {
                          e.stopPropagation()
                          setShowBulkStatusDropdown(!showBulkStatusDropdown)
                        }}
                        disabled={isLoading}
                      >
                        Set Status
                      </Button>
                      {showBulkStatusDropdown && (
                        <div className="absolute top-full left-0 mt-1 w-36 bg-navy-800 border border-navy-600 rounded shadow-lg py-1 z-10">
                          {Object.entries(statusLabels).map(([value, label]) => (
                            <button
                              key={value}
                              onClick={(e) => {
                                e.stopPropagation()
                                bulkUpdateSelectedStatus(value)
                              }}
                              className="w-full px-3 py-1.5 text-left text-sm text-gray-300 hover:bg-navy-700"
                            >
                              {label}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Export Selected */}
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => exportLeadsToCsv(true)}
                      disabled={isBulkExporting}
                    >
                      {isBulkExporting ? <Loader2 className="w-3 h-3 mr-1 animate-spin" /> : <Download className="w-3 h-3 mr-1" />}
                      Export Selected
                    </Button>

                    {/* Delete Selected */}
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={bulkDeleteSelectedLeads}
                      disabled={isBulkDeleting}
                      className="text-red-400 hover:text-red-300"
                    >
                      {isBulkDeleting ? <Loader2 className="w-3 h-3 mr-1 animate-spin" /> : <Trash2 className="w-3 h-3 mr-1" />}
                      Delete
                    </Button>

                    <Button size="sm" variant="secondary" onClick={deselectAll}>
                      Clear
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Spreadsheet Table */}
            {isLoadingSaved && savedLeads.length === 0 ? (
              <Card className="bg-navy-800/30 border-navy-600/50 overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-navy-900/80 border-b border-navy-600">
                        <th className="w-10 p-2"></th>
                        <th className="p-2 text-left text-gray-400 font-medium">Business Name</th>
                        <th className="p-2 text-left text-gray-400 font-medium">Address</th>
                        <th className="p-2 text-left text-gray-400 font-medium">Phone</th>
                        <th className="p-2 text-center text-gray-400 font-medium">Website</th>
                        <th className="p-2 text-center text-gray-400 font-medium">Rating</th>
                        <th className="p-2 text-left text-gray-400 font-medium">Status</th>
                        <th className="p-2 w-10"></th>
                      </tr>
                    </thead>
                    <tbody>
                      <TableSkeleton rows={10} />
                    </tbody>
                  </table>
                </div>
              </Card>
            ) : savedLeads.length === 0 && !isLoadingSaved ? (
              <Card className="bg-navy-800/50 border-navy-600/50">
                {selectedFolderId ? (
                  <FolderEmptyState onAddLeads={() => setSelectedFolderId(null)} />
                ) : (
                  <NoLeadsEmptyState onStartSearch={() => setViewMode('search')} />
                )}
              </Card>
            ) : (
              <Card className="bg-navy-800/30 border-navy-600/50 overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="bg-navy-900/80 border-b border-navy-600">
                        <th className="w-10 p-2 text-center">
                          <button
                            onClick={() => {
                              const filteredIds = filteredMyLeads.map(p => p.id)
                              if (selectedIds.size === filteredIds.length && filteredIds.length > 0) {
                                deselectAll()
                              } else {
                                setSelectedIds(new Set(filteredIds))
                              }
                            }}
                            className="text-gray-400 hover:text-cyan-400"
                          >
                            {selectedIds.size === filteredMyLeads.length && filteredMyLeads.length > 0 ? (
                              <CheckSquare className="w-4 h-4 text-cyan-400" />
                            ) : (
                              <Square className="w-4 h-4" />
                            )}
                          </button>
                        </th>
                        <th
                          className="p-2 text-left text-gray-400 font-medium cursor-pointer hover:text-white"
                          onClick={() => {
                            if (myLeadsSortField === 'name') {
                              setMyLeadsSortOrder(myLeadsSortOrder === 'asc' ? 'desc' : 'asc')
                            } else {
                              setMyLeadsSortField('name')
                              setMyLeadsSortOrder('asc')
                            }
                          }}
                        >
                          <span className="flex items-center gap-1">
                            Business Name
                            {myLeadsSortField === 'name' && <ArrowUpDown className="w-3 h-3" />}
                          </span>
                        </th>
                        <th className="p-2 text-left text-gray-400 font-medium">Address</th>
                        <th className="p-2 text-left text-gray-400 font-medium">Phone</th>
                        <th className="p-2 text-center text-gray-400 font-medium">Website</th>
                        <th
                          className="p-2 text-center text-gray-400 font-medium cursor-pointer hover:text-white"
                          onClick={() => {
                            if (myLeadsSortField === 'rating') {
                              setMyLeadsSortOrder(myLeadsSortOrder === 'asc' ? 'desc' : 'asc')
                            } else {
                              setMyLeadsSortField('rating')
                              setMyLeadsSortOrder('desc')
                            }
                          }}
                        >
                          <span className="flex items-center justify-center gap-1">
                            Rating
                            {myLeadsSortField === 'rating' && <ArrowUpDown className="w-3 h-3" />}
                          </span>
                        </th>
                        <th className="p-2 text-center text-gray-400 font-medium">Reviews</th>
                        <th
                          className="p-2 text-left text-gray-400 font-medium cursor-pointer hover:text-white"
                          onClick={() => {
                            if (myLeadsSortField === 'status') {
                              setMyLeadsSortOrder(myLeadsSortOrder === 'asc' ? 'desc' : 'asc')
                            } else {
                              setMyLeadsSortField('status')
                              setMyLeadsSortOrder('asc')
                            }
                          }}
                        >
                          <span className="flex items-center gap-1">
                            Status
                            {myLeadsSortField === 'status' && <ArrowUpDown className="w-3 h-3" />}
                          </span>
                        </th>
                        <th className="p-2 text-left text-gray-400 font-medium">Notes</th>
                        {/* Custom Columns Headers */}
                        {customColumns.map(col => (
                          <th key={col.id} className="p-2 text-left text-gray-400 font-medium group">
                            <div className="flex items-center gap-1">
                              <span>{col.name}</span>
                              <button
                                onClick={() => deleteCustomColumn(col.id)}
                                className="opacity-0 group-hover:opacity-100 text-red-400 hover:text-red-300 transition-opacity"
                                title={`Delete ${col.name} column`}
                              >
                                <X className="w-3 h-3" />
                              </button>
                            </div>
                          </th>
                        ))}
                        {/* Add Column Button */}
                        <th className="p-2 text-center">
                          {showAddColumn ? (
                            <div className="flex items-center gap-1">
                              <input
                                type="text"
                                value={newColumnName}
                                onChange={(e) => setNewColumnName(e.target.value)}
                                placeholder="Column name"
                                className="w-24 px-2 py-1 bg-navy-900 border border-cyan-500 rounded text-white text-xs"
                                autoFocus
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') addCustomColumn()
                                  if (e.key === 'Escape') { setShowAddColumn(false); setNewColumnName('') }
                                }}
                              />
                              <button onClick={addCustomColumn} className="text-green-400 hover:text-green-300">
                                <CheckCircle className="w-4 h-4" />
                              </button>
                              <button onClick={() => { setShowAddColumn(false); setNewColumnName('') }} className="text-gray-400 hover:text-gray-300">
                                <X className="w-4 h-4" />
                              </button>
                            </div>
                          ) : (
                            <button
                              onClick={() => setShowAddColumn(true)}
                              className="text-gray-500 hover:text-cyan-400 transition-colors"
                              title="Add custom column"
                            >
                              <span className="text-lg">+</span>
                            </button>
                          )}
                        </th>
                        <th className="w-10 p-2"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredMyLeads.map((prospect, idx) => (
                        <tr
                          key={prospect.id}
                          className={`border-b border-navy-700/50 hover:bg-navy-700/30 transition-colors ${
                            selectedIds.has(prospect.id) ? 'bg-cyan-500/10' : idx % 2 === 0 ? 'bg-navy-800/20' : 'bg-navy-800/40'
                          }`}
                        >
                          {/* Checkbox */}
                          <td className="p-2 text-center">
                            <button onClick={() => toggleSelectProspect(prospect.id)}>
                              {selectedIds.has(prospect.id) ? (
                                <CheckSquare className="w-4 h-4 text-cyan-400" />
                              ) : (
                                <Square className="w-4 h-4 text-gray-500 hover:text-gray-300" />
                              )}
                            </button>
                          </td>

                          {/* Business Name */}
                          <td className="p-2">
                            <span className="text-white font-medium">{prospect.name}</span>
                          </td>

                          {/* Address */}
                          <td className="p-2 text-gray-400 max-w-xs truncate" title={prospect.formatted_address || ''}>
                            {prospect.formatted_address || '-'}
                          </td>

                          {/* Phone */}
                          <td className="p-2">
                            {prospect.phone ? (
                              <a href={`tel:${prospect.phone}`} className="text-cyan-400 hover:underline">
                                {prospect.phone}
                              </a>
                            ) : (
                              <span className="text-gray-500">-</span>
                            )}
                          </td>

                          {/* Website */}
                          <td className="p-2 text-center">
                            {prospect.has_website ? (
                              prospect.website ? (
                                <a href={prospect.website} target="_blank" rel="noopener noreferrer" className="text-cyan-400 hover:text-cyan-300">
                                  <ExternalLink className="w-4 h-4 inline" />
                                </a>
                              ) : (
                                <span className="text-green-400">Yes</span>
                              )
                            ) : (
                              <span className="px-1.5 py-0.5 bg-orange-500/20 text-orange-400 text-xs rounded">No</span>
                            )}
                          </td>

                          {/* Rating */}
                          <td className="p-2 text-center">
                            {prospect.rating ? (
                              <span className="flex items-center justify-center gap-1 text-yellow-400">
                                <Star className="w-3 h-3 fill-current" />
                                {prospect.rating.toFixed(1)}
                              </span>
                            ) : (
                              <span className="text-gray-500">-</span>
                            )}
                          </td>

                          {/* Reviews */}
                          <td className="p-2 text-center text-gray-400">
                            {prospect.user_ratings_total || '-'}
                          </td>

                          {/* Status - Editable */}
                          <td className="p-2">
                            <Select value={prospect.lead_status} onValueChange={(val: string) => handleStatusChange(prospect.id, val as LeadStatus)}>
                              <SelectTrigger className={`px-2 py-1 rounded text-xs border ${statusColors[prospect.lead_status as LeadStatus] || statusColors.new} bg-transparent cursor-pointer`}>
                                <SelectValue placeholder="Select status" />
                              </SelectTrigger>
                              <SelectContent>
                                {Object.entries(statusLabels).map(([v, l]) => (
                                  <SelectItem key={v} value={v}>{l}</SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </td>

                          {/* Notes - Editable */}
                          <td className="p-2">
                            {editingProspect === prospect.id ? (
                              <div className="flex items-center gap-1">
                                <input
                                  type="text"
                                  value={editNotes}
                                  onChange={(e) => setEditNotes(e.target.value)}
                                  className="w-full px-2 py-1 bg-navy-900 border border-cyan-500 rounded text-white text-xs"
                                  autoFocus
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter') handleSaveNotes(prospect.id)
                                    if (e.key === 'Escape') setEditingProspect(null)
                                  }}
                                />
                                <button onClick={() => handleSaveNotes(prospect.id)} className="text-green-400 hover:text-green-300">
                                  <CheckCircle className="w-4 h-4" />
                                </button>
                                <button onClick={() => setEditingProspect(null)} className="text-gray-400 hover:text-gray-300">
                                  <X className="w-4 h-4" />
                                </button>
                              </div>
                            ) : (
                              <button
                                onClick={() => {
                                  setEditingProspect(prospect.id)
                                  setEditNotes(prospect.notes || '')
                                }}
                                className="text-left text-gray-400 hover:text-white w-full truncate max-w-[150px]"
                                title={prospect.notes || 'Click to add notes'}
                              >
                                {prospect.notes || <span className="text-gray-600 italic">Add notes...</span>}
                              </button>
                            )}
                          </td>

                          {/* Custom Column Cells */}
                          {customColumns.map(col => (
                            <td key={col.id} className="p-2">
                              {editingCustomCell?.prospectId === prospect.id && editingCustomCell?.columnId === col.id ? (
                                <div className="flex items-center gap-1">
                                  <input
                                    type="text"
                                    value={editingCustomValue}
                                    onChange={(e) => setEditingCustomValue(e.target.value)}
                                    className="w-full px-2 py-1 bg-navy-900 border border-cyan-500 rounded text-white text-xs"
                                    autoFocus
                                    onKeyDown={(e) => {
                                      if (e.key === 'Enter') saveCustomCellValue(prospect.id, col.id)
                                      if (e.key === 'Escape') { setEditingCustomCell(null); setEditingCustomValue('') }
                                    }}
                                  />
                                  <button onClick={() => saveCustomCellValue(prospect.id, col.id)} className="text-green-400 hover:text-green-300">
                                    <CheckCircle className="w-4 h-4" />
                                  </button>
                                  <button onClick={() => { setEditingCustomCell(null); setEditingCustomValue('') }} className="text-gray-400 hover:text-gray-300">
                                    <X className="w-4 h-4" />
                                  </button>
                                </div>
                              ) : (
                                <button
                                  onClick={() => {
                                    setEditingCustomCell({ prospectId: prospect.id, columnId: col.id })
                                    setEditingCustomValue(getCustomCellValue(prospect.id, col.id))
                                  }}
                                  className="text-left text-gray-400 hover:text-white w-full truncate max-w-[120px]"
                                  title={getCustomCellValue(prospect.id, col.id) || 'Click to add'}
                                >
                                  {getCustomCellValue(prospect.id, col.id) || <span className="text-gray-600 italic">-</span>}
                                </button>
                              )}
                            </td>
                          ))}

                          {/* Empty cell for add column button alignment */}
                          <td className="p-2"></td>

                          {/* Actions - Dropdown with folder management */}
                          <td className="p-2">
                            <div className="relative">
                              <button
                                onClick={() => {
                                  setOpenRowMenu(openRowMenu === prospect.id ? null : prospect.id)
                                  setShowFolderSubmenu(false)
                                }}
                                className="text-gray-500 hover:text-white transition-colors p-1"
                              >
                                <MoreVertical className="w-4 h-4" />
                              </button>
                              {openRowMenu === prospect.id && (
                                <div className="absolute right-0 top-full mt-1 w-48 bg-navy-800 border border-navy-600 rounded shadow-lg py-1 z-20">
                                  {/* Add to folder submenu */}
                                  {folders.length > 0 && (
                                    <div className="relative">
                                      <button
                                        onClick={(e) => {
                                          e.stopPropagation()
                                          setShowFolderSubmenu(!showFolderSubmenu)
                                        }}
                                        className="w-full px-3 py-1.5 text-left text-sm text-gray-300 hover:bg-navy-700 flex items-center gap-2"
                                      >
                                        <FolderIcon className="w-3 h-3" /> Add to Folder
                                        <ChevronRight className="w-3 h-3 ml-auto" />
                                      </button>
                                      {showFolderSubmenu && (
                                        <div className="absolute right-full top-0 mr-1 w-40 bg-navy-800 border border-navy-600 rounded shadow-lg py-1 z-30">
                                          {folders.map(folder => (
                                            <button
                                              key={folder.id}
                                              onClick={(e) => {
                                                e.stopPropagation()
                                                addLeadToFolder(prospect.id, folder.id)
                                                setOpenRowMenu(null)
                                                setShowFolderSubmenu(false)
                                              }}
                                              className="w-full px-3 py-1.5 text-left text-sm text-gray-300 hover:bg-navy-700 flex items-center gap-2"
                                            >
                                              <div className="w-3 h-3 rounded-sm" style={{ backgroundColor: getFolderColorHex(folder.color) }} />
                                              {folder.name}
                                            </button>
                                          ))}
                                        </div>
                                      )}
                                    </div>
                                  )}
                                  {/* Remove from current folder */}
                                  {selectedFolderId && folderProspectIds.has(prospect.id) && (
                                    <button
                                      onClick={() => {
                                        removeLeadFromFolder(prospect.id, selectedFolderId)
                                        setOpenRowMenu(null)
                                      }}
                                      className="w-full px-3 py-1.5 text-left text-sm text-orange-400 hover:bg-navy-700 flex items-center gap-2"
                                    >
                                      <X className="w-3 h-3" /> Remove from Folder
                                    </button>
                                  )}
                                  <div className="border-t border-navy-600 my-1"></div>
                                  {/* Quick status changes */}
                                  <div className="px-3 py-1 text-xs text-gray-500 uppercase">Set Status</div>
                                  {Object.entries(statusLabels).map(([status, label]) => (
                                    <button
                                      key={status}
                                      onClick={() => {
                                        handleStatusChange(prospect.id, status as LeadStatus)
                                        setOpenRowMenu(null)
                                      }}
                                      className={`w-full px-3 py-1 text-left text-sm hover:bg-navy-700 flex items-center gap-2 ${
                                        prospect.lead_status === status ? 'text-cyan-400' : 'text-gray-300'
                                      }`}
                                    >
                                      {prospect.lead_status === status && <CheckCircle className="w-3 h-3" />}
                                      <span className={prospect.lead_status === status ? '' : 'ml-5'}>{label}</span>
                                    </button>
                                  ))}
                                  <div className="border-t border-navy-600 my-1"></div>
                                  {/* Delete */}
                                  <button
                                    onClick={() => {
                                      removeFromSavedLeads(prospect.id)
                                      setOpenRowMenu(null)
                                    }}
                                    className="w-full px-3 py-1.5 text-left text-sm text-red-400 hover:bg-navy-700 flex items-center gap-2"
                                  >
                                    <Trash2 className="w-3 h-3" /> Remove from My Leads
                                  </button>
                                </div>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Table Footer */}
                <div className="p-3 bg-navy-900/50 border-t border-navy-600 flex items-center justify-between text-sm text-gray-400">
                  <span>Showing {filteredMyLeads.length} of {savedLeads.length} leads</span>
                  <span>Google Place IDs stored for reference</span>
                </div>
              </Card>
            )}
            </div>
          </div>
        )}

        {/* Website Leads View */}
        {viewMode === 'website-leads' && (
          <div className="space-y-6">
            {/* Stats Cards */}
            {websiteLeadsStats && (
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <Card className="bg-navy-800/50 border-navy-600/50">
                  <CardContent className="p-4">
                    <div className="flex items-center gap-3">
                      <div className="p-2 bg-purple-500/20 rounded-lg">
                        <Users className="w-6 h-6 text-purple-400" />
                      </div>
                      <div>
                        <p className="text-2xl font-bold text-white">{websiteLeadsStats.total_contacts}</p>
                        <p className="text-xs text-gray-400">Total Contacts</p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
                <Card className="bg-navy-800/50 border-navy-600/50">
                  <CardContent className="p-4">
                    <div className="flex items-center gap-3">
                      <div className="p-2 bg-pink-500/20 rounded-lg">
                        <FileText className="w-6 h-6 text-pink-400" />
                      </div>
                      <div>
                        <p className="text-2xl font-bold text-white">{websiteLeadsStats.total_assessments}</p>
                        <p className="text-xs text-gray-400">Total Assessments</p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
                <Card className="bg-navy-800/50 border-navy-600/50">
                  <CardContent className="p-4">
                    <div className="flex items-center gap-3">
                      <div className="p-2 bg-green-500/20 rounded-lg">
                        <Clock className="w-6 h-6 text-green-400" />
                      </div>
                      <div>
                        <p className="text-2xl font-bold text-white">{websiteLeadsStats.contacts_today + websiteLeadsStats.assessments_today}</p>
                        <p className="text-xs text-gray-400">Today</p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
                <Card className="bg-navy-800/50 border-navy-600/50">
                  <CardContent className="p-4">
                    <div className="flex items-center gap-3">
                      <div className="p-2 bg-cyan-500/20 rounded-lg">
                        <Star className="w-6 h-6 text-cyan-400" />
                      </div>
                      <div>
                        <p className="text-2xl font-bold text-white">{websiteLeadsStats.contacts_this_week + websiteLeadsStats.assessments_this_week}</p>
                        <p className="text-xs text-gray-400">This Week</p>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </div>
            )}

            {/* Search and Tab Toggle */}
            <Card className="bg-navy-800/50 border-navy-600/50">
              <CardContent className="p-4">
                <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
                  <div className="flex gap-2">
                    <Button
                      variant={websiteLeadsTab === 'contacts' ? 'primary' : 'secondary'}
                      onClick={() => setWebsiteLeadsTab('contacts')}
                    >
                      <Users className="w-4 h-4 mr-2" />
                      Contacts ({websiteContacts.length})
                    </Button>
                    <Button
                      variant={websiteLeadsTab === 'assessments' ? 'primary' : 'secondary'}
                      onClick={() => setWebsiteLeadsTab('assessments')}
                    >
                      <FileText className="w-4 h-4 mr-2" />
                      Assessments ({websiteAssessments.length})
                    </Button>
                  </div>
                  <div className="flex items-center gap-2 w-full md:w-auto">
                    <div className="relative flex-1 md:w-64">
                      <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                      <input
                        type="text"
                        placeholder="Search by name or email..."
                        value={websiteLeadsSearch}
                        onChange={(e) => setWebsiteLeadsSearch(e.target.value)}
                        className="w-full pl-10 pr-4 py-2 bg-navy-900/50 border border-navy-600 rounded-lg text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/50"
                      />
                    </div>
                    <Button variant="secondary" onClick={loadWebsiteLeads} disabled={isLoadingWebsiteLeads}>
                      {isLoadingWebsiteLeads ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Refresh'}
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>

            {/* Loading State */}
            {isLoadingWebsiteLeads && (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="w-8 h-8 animate-spin text-cyan-400" />
              </div>
            )}

            {/* Contacts Tab */}
            {!isLoadingWebsiteLeads && websiteLeadsTab === 'contacts' && (
              <div className="space-y-3">
                {websiteContacts.length === 0 ? (
                  <Card className="bg-navy-800/50 border-navy-600/50">
                    <CardContent className="py-12 text-center text-gray-400">
                      <Users className="w-12 h-12 mx-auto mb-4 opacity-50" />
                      <p className="text-lg mb-2">No contact submissions yet</p>
                      <p className="text-sm">Contact form submissions from your website will appear here.</p>
                    </CardContent>
                  </Card>
                ) : (
                  websiteContacts.map((contact) => (
                    <Card key={contact.id} className="bg-navy-800/50 border-navy-600/50 border-l-4 border-l-purple-500">
                      <CardContent className="p-4">
                        <div className="flex items-start justify-between gap-4">
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-3 mb-2">
                              <h3 className="text-lg font-semibold text-white truncate">{contact.name}</h3>
                              <span className="px-2 py-0.5 bg-purple-500/20 text-purple-300 text-xs rounded-full">
                                Contact
                              </span>
                            </div>
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-sm">
                              <div className="flex items-center gap-2 text-gray-300">
                                <Globe className="w-4 h-4 text-cyan-400 flex-shrink-0" />
                                <a href={`mailto:${contact.email}`} className="hover:text-cyan-400 truncate">
                                  {contact.email}
                                </a>
                              </div>
                              {contact.phone && (
                                <div className="flex items-center gap-2 text-gray-300">
                                  <Phone className="w-4 h-4 text-green-400 flex-shrink-0" />
                                  <a href={`tel:${contact.phone}`} className="hover:text-green-400">
                                    {contact.phone}
                                  </a>
                                </div>
                              )}
                            </div>
                            {contact.message && (
                              <div className="mt-3 p-3 bg-navy-900/50 rounded-lg">
                                <p className="text-sm text-gray-300 whitespace-pre-wrap">{contact.message}</p>
                              </div>
                            )}
                          </div>
                          <div className="flex flex-col items-end gap-2 flex-shrink-0">
                            <div className="text-right">
                              <p className="text-xs text-gray-500">
                                {new Date(contact.created_at).toLocaleDateString()}
                              </p>
                              <p className="text-xs text-gray-500">
                                {new Date(contact.created_at).toLocaleTimeString()}
                              </p>
                            </div>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => importWebsiteContact(contact.id)}
                              className="text-xs bg-cyan-500/10 border-cyan-500/30 text-cyan-400 hover:bg-cyan-500/20"
                            >
                              <Plus className="w-3 h-3 mr-1" />
                              Import to My Leads
                            </Button>
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                  ))
                )}
              </div>
            )}

            {/* Assessments Tab */}
            {!isLoadingWebsiteLeads && websiteLeadsTab === 'assessments' && (
              <div className="space-y-3">
                {websiteAssessments.length === 0 ? (
                  <Card className="bg-navy-800/50 border-navy-600/50">
                    <CardContent className="py-12 text-center text-gray-400">
                      <FileText className="w-12 h-12 mx-auto mb-4 opacity-50" />
                      <p className="text-lg mb-2">No assessment submissions yet</p>
                      <p className="text-sm">Assessment form submissions from your website will appear here.</p>
                    </CardContent>
                  </Card>
                ) : (
                  websiteAssessments.map((assessment) => (
                    <Card key={assessment.id} className="bg-navy-800/50 border-navy-600/50 border-l-4 border-l-pink-500">
                      <CardContent className="p-4">
                        <div className="flex items-start justify-between gap-4">
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-3 mb-2">
                              <h3 className="text-lg font-semibold text-white truncate">{assessment.contact_name}</h3>
                              <span className="px-2 py-0.5 bg-pink-500/20 text-pink-300 text-xs rounded-full">
                                {assessment.service_type}
                              </span>
                            </div>
                            <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-sm mb-3">
                              <div className="flex items-center gap-2 text-gray-300">
                                <Globe className="w-4 h-4 text-cyan-400 flex-shrink-0" />
                                <a href={`mailto:${assessment.contact_email}`} className="hover:text-cyan-400 truncate">
                                  {assessment.contact_email}
                                </a>
                              </div>
                              {assessment.contact_phone && (
                                <div className="flex items-center gap-2 text-gray-300">
                                  <Phone className="w-4 h-4 text-green-400 flex-shrink-0" />
                                  <a href={`tel:${assessment.contact_phone}`} className="hover:text-green-400">
                                    {assessment.contact_phone}
                                  </a>
                                </div>
                              )}
                              {assessment.contact_company && (
                                <div className="flex items-center gap-2 text-gray-300">
                                  <Building2 className="w-4 h-4 text-amber-400 flex-shrink-0" />
                                  <span className="truncate">{assessment.contact_company}</span>
                                </div>
                              )}
                            </div>

                            {/* Answers Section */}
                            <div className="mt-3">
                              <button
                                onClick={() => setSelectedAssessment(selectedAssessment?.id === assessment.id ? null : assessment)}
                                className="flex items-center gap-2 text-sm text-cyan-400 hover:text-cyan-300"
                              >
                                <FileText className="w-4 h-4" />
                                {selectedAssessment?.id === assessment.id ? 'Hide Answers' : 'View Answers'}
                              </button>
                              {selectedAssessment?.id === assessment.id && (
                                <div className="mt-3 p-4 bg-navy-900/50 rounded-lg space-y-2">
                                  {Object.entries(assessment.answers).map(([question, answer]) => (
                                    <div key={question} className="border-b border-navy-700 pb-2 last:border-0 last:pb-0">
                                      <p className="text-xs text-gray-500 mb-1">{question}</p>
                                      <p className="text-sm text-gray-200">{String(answer)}</p>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>

                            {assessment.notes && (
                              <div className="mt-3 p-3 bg-amber-500/10 border border-amber-500/20 rounded-lg">
                                <p className="text-xs text-amber-400 mb-1">Notes</p>
                                <p className="text-sm text-gray-300">{assessment.notes}</p>
                              </div>
                            )}
                          </div>
                          <div className="flex flex-col items-end gap-2 flex-shrink-0">
                            <div className="text-right">
                              <p className="text-xs text-gray-500">
                                {new Date(assessment.created_at).toLocaleDateString()}
                              </p>
                              <p className="text-xs text-gray-500">
                                {new Date(assessment.created_at).toLocaleTimeString()}
                              </p>
                            </div>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => importWebsiteAssessment(assessment.id)}
                              className="text-xs bg-pink-500/10 border-pink-500/30 text-pink-400 hover:bg-pink-500/20"
                            >
                              <Plus className="w-3 h-3 mr-1" />
                              Import to My Leads
                            </Button>
                          </div>
                        </div>
                      </CardContent>
                    </Card>
                  ))
                )}
              </div>
            )}

            {/* Service Type Breakdown */}
            {websiteLeadsStats && Object.keys(websiteLeadsStats.service_type_breakdown).length > 0 && (
              <Card className="bg-navy-800/50 border-navy-600/50">
                <CardHeader>
                  <CardTitle className="text-white text-lg">Assessments by Service Type</CardTitle>
                </CardHeader>
                <CardContent>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    {Object.entries(websiteLeadsStats.service_type_breakdown).map(([type, count]) => (
                      <div key={type} className="p-3 bg-navy-900/50 rounded-lg">
                        <p className="text-lg font-bold text-white">{count}</p>
                        <p className="text-xs text-gray-400 capitalize">{type.replace(/_/g, ' ')}</p>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            )}
          </div>
        )}

        {/* Create Lead Modal */}
        {showCreateLeadModal && (
          <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
            <div className="bg-navy-800 border border-navy-600 rounded-lg shadow-xl w-full max-w-md mx-4 max-h-[90vh] overflow-y-auto">
              <div className="flex items-center justify-between p-4 border-b border-navy-600 sticky top-0 bg-navy-800 z-10">
                <h3 className="text-lg font-semibold text-white">Create New Lead</h3>
                <button
                  onClick={() => {
                    setShowCreateLeadModal(false)
                    setDuplicateMatches([])
                    setShowDuplicateWarning(false)
                  }}
                  className="text-gray-400 hover:text-white"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
              <div className="p-4 space-y-4">
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Name *</label>
                  <input
                    type="text"
                    value={newLeadName}
                    onChange={(e) => setNewLeadName(e.target.value)}
                    onBlur={checkDuplicates}
                    placeholder="Lead name"
                    className="w-full px-3 py-2 bg-navy-900/50 border border-navy-600 rounded text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  />
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Phone</label>
                    <input
                      type="text"
                      value={newLeadPhone}
                      onChange={(e) => setNewLeadPhone(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="Phone number"
                      className="w-full px-3 py-2 bg-navy-900/50 border border-navy-600 rounded text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                    />
                  </div>
                  <div>
                    <label className="block text-sm text-gray-400 mb-1">Email</label>
                    <input
                      type="email"
                      value={newLeadEmail}
                      onChange={(e) => setNewLeadEmail(e.target.value)}
                      onBlur={checkDuplicates}
                      placeholder="Email address"
                      className="w-full px-3 py-2 bg-navy-900/50 border border-navy-600 rounded text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                    />
                  </div>
                </div>

                {/* Duplicate Warning */}
                {duplicateMatches.length > 0 && (
                  <div className="p-3 bg-yellow-500/10 border border-yellow-500/30 rounded-lg">
                    <div className="flex items-start gap-2">
                      <AlertTriangle className="w-5 h-5 text-yellow-400 flex-shrink-0 mt-0.5" />
                      <div className="flex-1">
                        <p className="text-sm font-medium text-yellow-400">Potential duplicates found</p>
                        <p className="text-xs text-gray-400 mt-1">This lead may already exist:</p>
                        <ul className="mt-2 space-y-1">
                          {duplicateMatches.slice(0, 3).map((match) => (
                            <li key={match.id} className="text-xs text-gray-300 flex items-center gap-2">
                              <span className={`px-1.5 py-0.5 rounded text-xs ${
                                match.confidence === 'high' ? 'bg-red-500/20 text-red-400' :
                                match.confidence === 'medium' ? 'bg-yellow-500/20 text-yellow-400' :
                                'bg-gray-500/20 text-gray-400'
                              }`}>
                                {match.confidence}
                              </span>
                              <span className="font-medium">{match.name}</span>
                              {match.phone && <span className="text-gray-500">• {match.phone}</span>}
                              <span className="text-gray-500 text-xs">({match.match_reason})</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </div>
                )}

                <div>
                  <label className="block text-sm text-gray-400 mb-1">Company</label>
                  <input
                    type="text"
                    value={newLeadCompany}
                    onChange={(e) => setNewLeadCompany(e.target.value)}
                    placeholder="Company name"
                    className="w-full px-3 py-2 bg-navy-900/50 border border-navy-600 rounded text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  />
                </div>
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Address</label>
                  <input
                    type="text"
                    value={newLeadAddress}
                    onChange={(e) => setNewLeadAddress(e.target.value)}
                    placeholder="Address"
                    className="w-full px-3 py-2 bg-navy-900/50 border border-navy-600 rounded text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  />
                </div>
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Website</label>
                  <input
                    type="text"
                    value={newLeadWebsite}
                    onChange={(e) => setNewLeadWebsite(e.target.value)}
                    placeholder="https://example.com"
                    className="w-full px-3 py-2 bg-navy-900/50 border border-navy-600 rounded text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500"
                  />
                </div>
                <div>
                  <label className="block text-sm text-gray-400 mb-1">Notes</label>
                  <textarea
                    value={newLeadNotes}
                    onChange={(e) => setNewLeadNotes(e.target.value)}
                    placeholder="Additional notes..."
                    rows={3}
                    className="w-full px-3 py-2 bg-navy-900/50 border border-navy-600 rounded text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500 resize-none"
                  />
                </div>
              </div>
              <div className="flex justify-end gap-2 p-4 border-t border-navy-600 sticky bottom-0 bg-navy-800">
                <Button
                  variant="secondary"
                  onClick={() => {
                    setShowCreateLeadModal(false)
                    setDuplicateMatches([])
                    setShowDuplicateWarning(false)
                  }}
                >
                  Cancel
                </Button>
                <Button
                  onClick={createCustomLead}
                  disabled={isCreatingLead || !newLeadName.trim()}
                  className="bg-cyan-600 hover:bg-cyan-700"
                >
                  {isCreatingLead ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : <Plus className="w-4 h-4 mr-1" />}
                  {duplicateMatches.length > 0 ? 'Create Anyway' : 'Create Lead'}
                </Button>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}
