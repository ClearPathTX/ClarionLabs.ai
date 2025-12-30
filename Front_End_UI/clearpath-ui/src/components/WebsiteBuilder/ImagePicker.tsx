/**
 * ImagePicker - Modal for searching and selecting images
 *
 * Search Unsplash or Freepik for stock images, upload from computer, or use URL.
 */
import { useState, useEffect, useCallback, useRef } from 'react'
import {
  X,
  Search,
  Loader2,
  Image as ImageIcon,
  Check,
  AlertCircle,
  Upload,
} from 'lucide-react'
import { Button } from '../ui/Button'
import { websiteBuilderApi } from '../../services/websiteBuilderApi'
import { API_URL } from '../../config'
import type { ImageSearchResult, ImageSearchResponse } from '../../types/websiteBuilder'

interface ImagePickerProps {
  isOpen: boolean
  websiteId: number
  onClose: () => void
  onSelect: (imageUrl: string, asset?: { id: number; attribution?: string }) => void
}

type ImageSource = 'unsplash' | 'freepik'
type TabMode = 'search' | 'upload'

export const ImagePicker = ({ isOpen, websiteId, onClose, onSelect }: ImagePickerProps) => {
  const [tabMode, setTabMode] = useState<TabMode>('upload')
  const [query, setQuery] = useState('')
  const [source, setSource] = useState<ImageSource>('unsplash')
  const [results, setResults] = useState<ImageSearchResult[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [isLoading, setIsLoading] = useState(false)
  const [isAdding, setIsAdding] = useState<string | null>(null)
  const [isUploading, setIsUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selectedImage, setSelectedImage] = useState<ImageSearchResult | null>(null)
  const [dragOver, setDragOver] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Debounced search
  const [searchTimeout, setSearchTimeout] = useState<ReturnType<typeof setTimeout> | null>(null)

  const performSearch = useCallback(async (searchQuery: string, searchSource: ImageSource, searchPage: number) => {
    if (!searchQuery.trim()) {
      setResults([])
      setTotal(0)
      return
    }

    setIsLoading(true)
    setError(null)

    try {
      const response: ImageSearchResponse = await websiteBuilderApi.searchImages(
        searchQuery,
        searchSource,
        searchPage,
        20
      )

      if (searchPage === 1) {
        setResults(response.results)
      } else {
        setResults(prev => [...prev, ...response.results])
      }
      setTotal(response.total)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Search failed')
    } finally {
      setIsLoading(false)
    }
  }, [])

  // Handle search input change with debounce
  const handleQueryChange = (newQuery: string) => {
    setQuery(newQuery)
    setPage(1)

    if (searchTimeout) {
      clearTimeout(searchTimeout)
    }

    const timeout = setTimeout(() => {
      performSearch(newQuery, source, 1)
    }, 500)

    setSearchTimeout(timeout)
  }

  // Handle source change
  const handleSourceChange = (newSource: ImageSource) => {
    setSource(newSource)
    setPage(1)
    setResults([])
    if (query.trim()) {
      performSearch(query, newSource, 1)
    }
  }

  // Load more results
  const handleLoadMore = () => {
    const nextPage = page + 1
    setPage(nextPage)
    performSearch(query, source, nextPage)
  }

  // Add image as asset and select it
  const handleSelectImage = async (image: ImageSearchResult) => {
    setIsAdding(image.id)
    setError(null)

    try {
      // Add image as website asset (downloads and stores locally)
      const asset = await websiteBuilderApi.addImageAsset(websiteId, image)

      // Return the stored asset URL (we'll serve from local storage)
      // For now, use the original URL - in production this would be the local path
      onSelect(image.url, {
        id: asset.id,
        attribution: image.attribution,
      })

      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add image')
    } finally {
      setIsAdding(null)
    }
  }

  // Use URL directly without downloading (for quick testing)
  const handleUseUrl = (image: ImageSearchResult) => {
    onSelect(image.url)
    onClose()
  }

  // Handle file upload
  const handleFileUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return

    const file = files[0]

    // Validate file type
    if (!file.type.startsWith('image/')) {
      setError('Please select an image file')
      return
    }

    // Validate file size (max 10MB)
    if (file.size > 10 * 1024 * 1024) {
      setError('Image must be less than 10MB')
      return
    }

    setIsUploading(true)
    setError(null)

    try {
      const asset = await websiteBuilderApi.uploadImage(websiteId, file)
      // Prepend API URL to the relative file_url from backend
      const fullUrl = asset.file_url.startsWith('http') ? asset.file_url : `${API_URL}${asset.file_url}`
      onSelect(fullUrl, { id: asset.id })
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to upload image')
    } finally {
      setIsUploading(false)
    }
  }

  // Handle drag and drop
  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(true)
  }

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    handleFileUpload(e.dataTransfer.files)
  }

  // Reset state when modal closes
  useEffect(() => {
    if (!isOpen) {
      setQuery('')
      setResults([])
      setTotal(0)
      setPage(1)
      setError(null)
      setSelectedImage(null)
    }
  }, [isOpen])

  // Cleanup timeout
  useEffect(() => {
    return () => {
      if (searchTimeout) {
        clearTimeout(searchTimeout)
      }
    }
  }, [searchTimeout])

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/70 backdrop-blur-sm"
        onClick={onClose}
      />

      {/* Modal */}
      <div className="relative bg-gray-900 rounded-xl shadow-2xl w-full max-w-4xl max-h-[85vh] flex flex-col border border-gray-700">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-gray-700">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-lime-500/20 rounded-lg">
              <ImageIcon className="w-5 h-5 text-lime-400" />
            </div>
            <h2 className="text-lg font-semibold">Select Image</h2>
          </div>
          <button
            onClick={onClose}
            className="p-2 hover:bg-gray-800 rounded-lg transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Tab Switcher */}
        <div className="p-4 border-b border-gray-700">
          <div className="flex bg-gray-800 rounded-lg p-1 mb-4">
            <button
              onClick={() => setTabMode('upload')}
              className={`flex-1 px-4 py-2 rounded text-sm font-medium transition-colors flex items-center justify-center gap-2 ${
                tabMode === 'upload'
                  ? 'bg-lime-500 text-black'
                  : 'text-gray-400 hover:text-white'
              }`}
            >
              <Upload className="w-4 h-4" />
              Upload
            </button>
            <button
              onClick={() => setTabMode('search')}
              className={`flex-1 px-4 py-2 rounded text-sm font-medium transition-colors flex items-center justify-center gap-2 ${
                tabMode === 'search'
                  ? 'bg-lime-500 text-black'
                  : 'text-gray-400 hover:text-white'
              }`}
            >
              <Search className="w-4 h-4" />
              Search Stock Images
            </button>
          </div>

          {/* Search Controls (only shown in search mode) */}
          {tabMode === 'search' && (
            <>
              <div className="flex gap-3">
                {/* Source Toggle */}
                <div className="flex bg-gray-800 rounded-lg p-1">
                  <button
                    onClick={() => handleSourceChange('unsplash')}
                    className={`px-3 py-1.5 rounded text-sm font-medium transition-colors ${
                      source === 'unsplash'
                        ? 'bg-lime-500 text-black'
                        : 'text-gray-400 hover:text-white'
                    }`}
                  >
                    Unsplash
                  </button>
                  <button
                    onClick={() => handleSourceChange('freepik')}
                    className={`px-3 py-1.5 rounded text-sm font-medium transition-colors ${
                      source === 'freepik'
                        ? 'bg-lime-500 text-black'
                        : 'text-gray-400 hover:text-white'
                    }`}
                  >
                    Freepik
                  </button>
                </div>

                {/* Search Input */}
                <div className="flex-1 relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-500" />
                  <input
                    type="text"
                    value={query}
                    onChange={(e) => handleQueryChange(e.target.value)}
                    placeholder="Search for images..."
                    className="w-full pl-10 pr-4 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm focus:border-lime-500 focus:outline-none"
                    autoFocus
                  />
                </div>
              </div>

              {/* Results count */}
              {total > 0 && (
                <div className="mt-2 text-sm text-gray-500">
                  Found {total.toLocaleString()} images
                </div>
              )}
            </>
          )}
        </div>

        {/* Error */}
        {error && (
          <div className="mx-4 mt-4 p-3 bg-red-500/20 border border-red-500/30 rounded-lg flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-red-400" />
            <span className="text-sm text-red-400">{error}</span>
          </div>
        )}

        {/* Content Area */}
        <div className="flex-1 overflow-y-auto p-4">
          {/* Upload Mode */}
          {tabMode === 'upload' && (
            <div className="h-full flex flex-col items-center justify-center">
              {/* Hidden file input */}
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                onChange={(e) => handleFileUpload(e.target.files)}
                className="hidden"
              />

              {/* Drop zone */}
              <div
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                className={`
                  w-full max-w-md p-12 rounded-xl border-2 border-dashed cursor-pointer
                  transition-all flex flex-col items-center justify-center gap-4
                  ${dragOver
                    ? 'border-lime-500 bg-lime-500/10'
                    : 'border-gray-600 hover:border-gray-500 hover:bg-gray-800/50'
                  }
                  ${isUploading ? 'pointer-events-none opacity-50' : ''}
                `}
              >
                {isUploading ? (
                  <>
                    <Loader2 className="w-12 h-12 text-lime-400 animate-spin" />
                    <p className="text-gray-400">Uploading...</p>
                  </>
                ) : (
                  <>
                    <div className={`p-4 rounded-full ${dragOver ? 'bg-lime-500/20' : 'bg-gray-800'}`}>
                      <Upload className={`w-8 h-8 ${dragOver ? 'text-lime-400' : 'text-gray-400'}`} />
                    </div>
                    <div className="text-center">
                      <p className="text-white font-medium">
                        {dragOver ? 'Drop image here' : 'Click to upload or drag & drop'}
                      </p>
                      <p className="text-sm text-gray-500 mt-1">
                        PNG, JPG, GIF, WebP up to 10MB
                      </p>
                    </div>
                  </>
                )}
              </div>
            </div>
          )}

          {/* Search Mode - Results Grid */}
          {tabMode === 'search' && (
            <>
              {isLoading && results.length === 0 ? (
                <div className="flex items-center justify-center py-12">
                  <Loader2 className="w-8 h-8 animate-spin text-lime-400" />
                </div>
              ) : results.length === 0 ? (
                <div className="flex flex-col items-center justify-center py-12 text-gray-500">
                  <ImageIcon className="w-12 h-12 mb-4 opacity-50" />
                  <p>
                    {query.trim()
                      ? 'No images found. Try a different search term.'
                      : 'Enter a search term to find images'}
                  </p>
                </div>
              ) : (
                <>
                  <div className="grid grid-cols-4 gap-3">
                    {results.map((image) => (
                      <div
                        key={image.id}
                        className={`
                          relative group aspect-square rounded-lg overflow-hidden cursor-pointer
                          border-2 transition-all
                          ${selectedImage?.id === image.id
                            ? 'border-lime-500 ring-2 ring-lime-500/30'
                            : 'border-transparent hover:border-gray-600'
                          }
                        `}
                        onClick={() => setSelectedImage(image)}
                      >
                        <img
                          src={image.thumbnail_url}
                          alt={image.alt_text || 'Image'}
                          className="w-full h-full object-cover"
                          loading="lazy"
                        />

                        {/* Hover overlay */}
                        <div className="absolute inset-0 bg-black/60 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center gap-2">
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              handleSelectImage(image)
                            }}
                            disabled={isAdding === image.id}
                            className="px-3 py-1.5 bg-lime-500 text-black rounded-lg text-sm font-medium hover:bg-lime-400 disabled:opacity-50"
                          >
                            {isAdding === image.id ? (
                              <Loader2 className="w-4 h-4 animate-spin" />
                            ) : (
                              'Add'
                            )}
                          </button>
                          <button
                            onClick={(e) => {
                              e.stopPropagation()
                              handleUseUrl(image)
                            }}
                            className="px-3 py-1.5 bg-gray-700 text-white rounded-lg text-sm font-medium hover:bg-gray-600"
                            title="Use URL without downloading"
                          >
                            URL
                          </button>
                        </div>

                        {/* Selection indicator */}
                        {selectedImage?.id === image.id && (
                          <div className="absolute top-2 right-2 w-6 h-6 bg-lime-500 rounded-full flex items-center justify-center">
                            <Check className="w-4 h-4 text-black" />
                          </div>
                        )}

                        {/* Size badge */}
                        <div className="absolute bottom-2 left-2 px-1.5 py-0.5 bg-black/70 rounded text-xs text-white">
                          {image.width} × {image.height}
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Load More */}
                  {results.length < total && (
                    <div className="flex justify-center mt-6">
                      <Button
                        variant="secondary"
                        onClick={handleLoadMore}
                        disabled={isLoading}
                      >
                        {isLoading ? (
                          <>
                            <Loader2 className="w-4 h-4 animate-spin mr-2" />
                            Loading...
                          </>
                        ) : (
                          `Load More (${results.length} of ${total})`
                        )}
                      </Button>
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>

        {/* Footer with selected image preview */}
        {selectedImage && (
          <div className="p-4 border-t border-gray-700 bg-gray-800/50">
            <div className="flex items-center gap-4">
              <img
                src={selectedImage.thumbnail_url}
                alt=""
                className="w-16 h-16 rounded-lg object-cover"
              />
              <div className="flex-1 min-w-0">
                <div className="text-sm font-medium truncate">
                  {selectedImage.alt_text || 'Untitled image'}
                </div>
                <div className="text-xs text-gray-500 mt-1">
                  {selectedImage.width} × {selectedImage.height} • {selectedImage.source}
                </div>
                {selectedImage.attribution && (
                  <div className="text-xs text-gray-500 truncate">
                    {selectedImage.attribution}
                  </div>
                )}
              </div>
              <div className="flex gap-2">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => handleUseUrl(selectedImage)}
                >
                  Use URL
                </Button>
                <Button
                  size="sm"
                  onClick={() => handleSelectImage(selectedImage)}
                  disabled={isAdding === selectedImage.id}
                >
                  {isAdding === selectedImage.id ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin mr-2" />
                      Adding...
                    </>
                  ) : (
                    <>
                      <Check className="w-4 h-4 mr-2" />
                      Add to Assets
                    </>
                  )}
                </Button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default ImagePicker
