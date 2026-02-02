/**
 * PropertiesPanel - Edit section content and settings
 *
 * Provides forms for editing section content based on section type.
 * Uses the section registry for field definitions.
 */
import { useState, useEffect } from 'react'
import {
  Settings,
  Type,
  Image as ImageIcon,
  Plus,
  Trash2,
  ChevronDown,
  ChevronRight,
  Layout,
  Square,
  Sparkles,
  AlignLeft,
  AlignCenter,
  AlignRight,
  Layers,
} from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import type {
  Section,
  WebsitePage,
  FontFamily,
  FontSize,
  FontWeight,
  TextAlign,
  AnimationType,
  AnimationTrigger,
  ButtonVariant,
  ObjectFit,
  ImageFilter,
  OverlayType,
  MaxWidth,
  SpacingSize,
} from '../../types/websiteBuilder'
import { API_URL } from '../../config'
import { getSectionDefinition, getSectionFields, getSectionVariants, type FieldDefinition } from '../../config/sectionRegistry'

// Helper to get full image URL (handles relative API paths)
const getImageUrl = (url: string | undefined | null): string => {
  if (!url || typeof url !== 'string') return ''
  const trimmed = url.trim()
  // If it's a relative path (starts with /), prepend the API URL
  if (trimmed.startsWith('/') && !trimmed.startsWith('//')) {
    return `${API_URL}${trimmed}`
  }
  return trimmed
}

interface PropertiesPanelProps {
  page: WebsitePage | null
  selectedSection: Section | null
  onUpdateSection: (sectionId: string, updates: Partial<Section>) => void
  onUpdatePage: (updates: Partial<WebsitePage>) => void
  onOpenImagePicker: (field: string) => void
}

// Field definitions now come from the section registry (sectionRegistry.ts)
// Using getSectionFields(sectionType) to get fields dynamically

// Text input component
const TextInput = ({
  value,
  onChange,
  placeholder,
}: {
  value: string
  onChange: (value: string) => void
  placeholder?: string
}) => (
  <input
    type="text"
    value={value || ''}
    onChange={(e) => onChange(e.target.value)}
    placeholder={placeholder}
    className="w-full px-2.5 py-1.5 bg-gray-800/50 border border-gray-700/50 rounded text-sm focus:border-lime-500/50 focus:outline-none focus:bg-gray-800 transition-colors"
  />
)

// Textarea component
const TextArea = ({
  value,
  onChange,
  placeholder,
  rows = 3,
}: {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  rows?: number
}) => (
  <textarea
    value={value || ''}
    onChange={(e) => onChange(e.target.value)}
    placeholder={placeholder}
    rows={rows}
    className="w-full px-2.5 py-1.5 bg-gray-800/50 border border-gray-700/50 rounded text-sm focus:border-lime-500/50 focus:outline-none focus:bg-gray-800 transition-colors resize-none"
  />
)

// Checkbox component
const Checkbox = ({
  checked,
  onChange,
  label,
}: {
  checked: boolean
  onChange: (checked: boolean) => void
  label: string
}) => (
  <label className="flex items-center gap-2 cursor-pointer">
    <input
      type="checkbox"
      checked={checked || false}
      onChange={(e) => onChange(e.target.checked)}
      className="w-4 h-4 rounded border-gray-600 bg-gray-800 text-lime-500 focus:ring-lime-500 focus:ring-offset-gray-900"
    />
    <span className="text-sm text-gray-300">{label}</span>
  </label>
)

// Image field component
const ImageField = ({
  value,
  onChange,
  onPickImage,
}: {
  value: string
  onChange: (value: string) => void
  onPickImage: () => void
}) => (
  <div className="space-y-2">
    {value && (
      <div className="relative">
        <img
          src={getImageUrl(value)}
          alt="Preview"
          className="w-full h-24 object-cover rounded-lg"
        />
        <button
          onClick={() => onChange('')}
          className="absolute top-1 right-1 p-1 bg-red-500 text-white rounded-full hover:bg-red-600"
        >
          <Trash2 className="w-3 h-3" />
        </button>
      </div>
    )}
    <div className="flex gap-2">
      <button
        onClick={onPickImage}
        className="flex-1 px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm hover:bg-gray-700 transition-colors flex items-center justify-center gap-2"
      >
        <ImageIcon className="w-4 h-4" />
        Pick Image
      </button>
    </div>
    <TextInput
      value={value}
      onChange={onChange}
      placeholder="Or paste image URL..."
    />
  </div>
)

// Array field component (for features, testimonials, etc.)
const ArrayField = ({
  value,
  onChange,
  itemFields,
  label,
  onOpenImagePicker,
}: {
  value: any[]
  onChange: (value: any[]) => void
  itemFields: FieldDefinition[]
  label: string
  onOpenImagePicker: (field: string) => void
}) => {
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null)
  const items = value || []

  const addItem = () => {
    const newItem: Record<string, any> = {}
    itemFields.forEach(f => {
      newItem[f.key] = f.type === 'checkbox' ? false : ''
    })
    onChange([...items, newItem])
    setExpandedIndex(items.length)
  }

  const updateItem = (index: number, field: string, fieldValue: any) => {
    const newItems = [...items]
    newItems[index] = { ...newItems[index], [field]: fieldValue }
    onChange(newItems)
  }

  const removeItem = (index: number) => {
    onChange(items.filter((_, i) => i !== index))
    setExpandedIndex(null)
  }

  return (
    <div className="space-y-2">
      {items.map((item, index) => (
        <div key={index} className="border border-gray-700 rounded-lg overflow-hidden">
          <button
            onClick={() => setExpandedIndex(expandedIndex === index ? null : index)}
            className="w-full px-3 py-2 bg-gray-800 flex items-center justify-between hover:bg-gray-750"
          >
            <span className="text-sm text-gray-300">
              {item[itemFields[0]?.key] || `${label.replace(/s$/, '')} ${index + 1}`}
            </span>
            {expandedIndex === index ? (
              <ChevronDown className="w-4 h-4 text-gray-400" />
            ) : (
              <ChevronRight className="w-4 h-4 text-gray-400" />
            )}
          </button>

          {expandedIndex === index && (
            <div className="p-3 space-y-3 border-t border-gray-700">
              {itemFields.map(field => (
                <div key={field.key}>
                  <label className="block text-xs text-gray-500 mb-1">
                    {field.label}
                  </label>
                  {field.type === 'text' && (
                    <TextInput
                      value={item[field.key]}
                      onChange={(v) => updateItem(index, field.key, v)}
                    />
                  )}
                  {field.type === 'textarea' && (
                    <TextArea
                      value={item[field.key]}
                      onChange={(v) => updateItem(index, field.key, v)}
                      rows={2}
                    />
                  )}
                  {field.type === 'image' && (
                    <ImageField
                      value={item[field.key]}
                      onChange={(v) => updateItem(index, field.key, v)}
                      onPickImage={() => onOpenImagePicker(`${index}.${field.key}`)}
                    />
                  )}
                </div>
              ))}
              <button
                onClick={() => removeItem(index)}
                className="w-full px-3 py-2 text-sm text-red-400 hover:bg-red-500/20 rounded-lg transition-colors flex items-center justify-center gap-2"
              >
                <Trash2 className="w-4 h-4" />
                Remove
              </button>
            </div>
          )}
        </div>
      ))}

      <button
        onClick={addItem}
        className="w-full px-3 py-2 border border-dashed border-gray-600 rounded-lg text-sm text-gray-400 hover:text-gray-200 hover:border-gray-500 transition-colors flex items-center justify-center gap-2"
      >
        <Plus className="w-4 h-4" />
        Add {label.replace(/s$/, '')}
      </button>
    </div>
  )
}

export const PropertiesPanel = ({
  page,
  selectedSection,
  onUpdateSection,
  onUpdatePage,
  onOpenImagePicker,
}: PropertiesPanelProps) => {
  const [activeTab, setActiveTab] = useState<'content' | 'settings' | 'page'>('content')

  // Reset to content tab when section changes
  useEffect(() => {
    if (selectedSection) {
      setActiveTab('content')
    } else if (page) {
      setActiveTab('page')
    }
  }, [selectedSection?.id, page?.id])

  const handleContentChange = (key: string, value: any) => {
    if (!selectedSection) return
    onUpdateSection(selectedSection.id, {
      content: { ...selectedSection.content, [key]: value },
    })
  }

  const handleSettingsChange = (key: string, value: any) => {
    if (!selectedSection) return
    onUpdateSection(selectedSection.id, {
      settings: { ...selectedSection.settings, [key]: value },
    })
  }

  // No selection state
  if (!page && !selectedSection) {
    return (
      <div className="p-4 text-sm text-gray-500 text-center">
        <p className="mb-1">No selection</p>
        <p className="text-xs text-gray-600">Click on a section to edit</p>
      </div>
    )
  }

  // Section editing
  if (selectedSection) {
    // Get fields and definition from registry
    const sectionDef = getSectionDefinition(selectedSection.type)
    const fields = getSectionFields(selectedSection.type)
    const variants = getSectionVariants(selectedSection.type)
    const styleOptions = sectionDef?.styleOptions || { hasVariant: false, hasColumns: false, hasImageControls: false, hasButtonStyle: false }

    return (
      <div className="h-full flex flex-col">
        {/* Tabs */}
        <div className="flex border-b border-gray-800 bg-gray-900/50">
          <button
            onClick={() => setActiveTab('content')}
            className={`flex-1 px-3 py-2 text-xs font-medium transition-colors flex items-center justify-center gap-1.5 ${
              activeTab === 'content'
                ? 'text-lime-400 border-b-2 border-lime-400 bg-gray-800/50'
                : 'text-gray-500 hover:text-gray-300'
            }`}
          >
            <Type className="w-3.5 h-3.5" />
            Content
          </button>
          <button
            onClick={() => setActiveTab('settings')}
            className={`flex-1 px-3 py-2 text-xs font-medium transition-colors flex items-center justify-center gap-1.5 ${
              activeTab === 'settings'
                ? 'text-lime-400 border-b-2 border-lime-400 bg-gray-800/50'
                : 'text-gray-500 hover:text-gray-300'
            }`}
          >
            <Settings className="w-3.5 h-3.5" />
            Style
          </button>
        </div>

        {/* Content tab */}
        {activeTab === 'content' && (
          <div className="flex-1 overflow-y-auto p-3 space-y-3">
            <div className="text-[10px] text-gray-500 uppercase tracking-wider font-semibold">
              {selectedSection.type.replace(/-/g, ' ')} section
            </div>

            {fields.map(field => (
              <div key={field.key}>
                <label className="block text-sm font-medium text-gray-400 mb-1">
                  {field.label}
                </label>

                {field.type === 'text' && (
                  <TextInput
                    value={selectedSection.content[field.key]}
                    onChange={(v) => handleContentChange(field.key, v)}
                  />
                )}

                {field.type === 'textarea' && (
                  <TextArea
                    value={selectedSection.content[field.key]}
                    onChange={(v) => handleContentChange(field.key, v)}
                  />
                )}

                {field.type === 'checkbox' && (
                  <Checkbox
                    checked={selectedSection.content[field.key]}
                    onChange={(v) => handleContentChange(field.key, v)}
                    label={field.label}
                  />
                )}

                {field.type === 'image' && (
                  <ImageField
                    value={selectedSection.content[field.key]}
                    onChange={(v) => handleContentChange(field.key, v)}
                    onPickImage={() => onOpenImagePicker(field.key)}
                  />
                )}

                {field.type === 'array' && field.itemFields && (
                  <ArrayField
                    value={selectedSection.content[field.key]}
                    onChange={(v) => handleContentChange(field.key, v)}
                    itemFields={field.itemFields}
                    label={field.label}
                    onOpenImagePicker={onOpenImagePicker}
                  />
                )}

                {field.type === 'select' && field.options && (
                  <Select value={selectedSection.content[field.key] || field.options[0]?.value || ''} onValueChange={(val: string) => handleContentChange(field.key, val)}>
                    <SelectTrigger className="w-full px-2.5 py-1.5 bg-gray-800/50 border border-gray-700/50 rounded text-sm focus:border-lime-500/50 focus:outline-none focus:bg-gray-800 transition-colors">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      {field.options.map(opt => (
                        <SelectItem key={opt.value} value={opt.value}>{opt.label}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}

                {field.type === 'url' && (
                  <TextInput
                    value={selectedSection.content[field.key]}
                    onChange={(v) => handleContentChange(field.key, v)}
                    placeholder={field.placeholder || 'https://...'}
                  />
                )}

                {field.type === 'number' && (
                  <input
                    type="number"
                    value={selectedSection.content[field.key] || ''}
                    onChange={(e) => handleContentChange(field.key, parseInt(e.target.value) || 0)}
                    className="w-full px-2.5 py-1.5 bg-gray-800/50 border border-gray-700/50 rounded text-sm focus:border-lime-500/50 focus:outline-none focus:bg-gray-800 transition-colors"
                  />
                )}

                {field.type === 'color' && (
                  <div className="flex gap-1">
                    <input
                      type="color"
                      value={selectedSection.content[field.key] || '#000000'}
                      onChange={(e) => handleContentChange(field.key, e.target.value)}
                      className="w-8 h-8 rounded cursor-pointer"
                    />
                    <TextInput
                      value={selectedSection.content[field.key] || ''}
                      onChange={(v) => handleContentChange(field.key, v)}
                      placeholder="#000000"
                    />
                  </div>
                )}

                {field.type === 'imageArray' && (
                  <div className="space-y-2">
                    <div className="grid grid-cols-3 gap-2">
                      {(selectedSection.content[field.key] || []).map((img: string, i: number) => (
                        <div key={i} className="relative aspect-square bg-gray-800 rounded overflow-hidden">
                          {img ? (
                            <>
                              <img src={img} alt="" className="w-full h-full object-cover" />
                              <button
                                onClick={() => {
                                  const newImages = [...(selectedSection.content[field.key] || [])]
                                  newImages.splice(i, 1)
                                  handleContentChange(field.key, newImages)
                                }}
                                className="absolute top-1 right-1 p-0.5 bg-red-500 text-white rounded-full"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </>
                          ) : (
                            <button
                              onClick={() => onOpenImagePicker(`${field.key}.${i}`)}
                              className="w-full h-full flex items-center justify-center text-gray-500 hover:text-gray-300"
                            >
                              <Plus className="w-6 h-6" />
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                    <button
                      onClick={() => {
                        const newImages = [...(selectedSection.content[field.key] || []), '']
                        handleContentChange(field.key, newImages)
                      }}
                      className="w-full px-3 py-2 border border-dashed border-gray-600 rounded-lg text-sm text-gray-400 hover:text-gray-200"
                    >
                      <Plus className="w-4 h-4 inline mr-1" />
                      Add Image
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Settings/Style tab */}
        {activeTab === 'settings' && (
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {/* Component Variant - dynamically populated from registry */}
            {styleOptions.hasVariant && variants.length > 1 && (
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-1">
                  <Layers className="w-4 h-4 inline mr-1" />
                  Variant
                </label>
                <Select value={selectedSection.settings.variant || variants[0]?.id || 'default'} onValueChange={(val: string) => handleSettingsChange('variant', val)}>
                  <SelectTrigger className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm focus:border-lime-500 focus:outline-none">
                    <SelectValue placeholder="Select variant..." />
                  </SelectTrigger>
                  <SelectContent>
                    {variants.map(v => (
                      <SelectItem key={v.id} value={v.id}>{v.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}

            {/* Button Variant - dynamically shown based on styleOptions */}
            {styleOptions.hasButtonStyle && (
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-1">
                  Button Style
                </label>
                <Select value={selectedSection.settings.buttonVariant || 'default'} onValueChange={(val: string) => handleSettingsChange('buttonVariant', val as ButtonVariant)}>
                  <SelectTrigger className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm focus:border-lime-500 focus:outline-none">
                    <SelectValue placeholder="Select style..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="default">Default</SelectItem>
                    <SelectItem value="outline">Outline</SelectItem>
                    <SelectItem value="ghost">Ghost</SelectItem>
                    <SelectItem value="link">Link</SelectItem>
                    <SelectItem value="gradient">Gradient</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            )}

            {/* Layout Section */}
            <div className="pt-3 border-t border-gray-700">
              <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                <Layout className="w-3 h-3 inline mr-1" />
                Layout
              </div>

              {/* Max Width */}
              <div className="mb-3">
                <label className="block text-xs text-gray-500 mb-1">Max Width</label>
                <Select value={selectedSection.settings.maxWidth || 'full'} onValueChange={(val: string) => handleSettingsChange('maxWidth', val as MaxWidth)}>
                  <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                    <SelectValue placeholder="Select width..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="sm">Small (640px)</SelectItem>
                    <SelectItem value="md">Medium (768px)</SelectItem>
                    <SelectItem value="lg">Large (1024px)</SelectItem>
                    <SelectItem value="xl">XL (1280px)</SelectItem>
                    <SelectItem value="2xl">2XL (1536px)</SelectItem>
                    <SelectItem value="full">Full Width</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {/* Content Alignment */}
              <div className="mb-3">
                <label className="block text-xs text-gray-500 mb-1">Content Align</label>
                <div className="flex gap-1">
                  {[
                    { value: 'start', icon: AlignLeft },
                    { value: 'center', icon: AlignCenter },
                    { value: 'end', icon: AlignRight },
                  ].map(({ value, icon: Icon }) => (
                    <button
                      key={value}
                      onClick={() => handleSettingsChange('contentAlign', value)}
                      className={`flex-1 p-2 rounded transition-colors ${
                        (selectedSection.settings.contentAlign || 'center') === value
                          ? 'bg-lime-500/20 text-lime-400 border border-lime-500/50'
                          : 'bg-gray-800 text-gray-400 border border-gray-700 hover:bg-gray-750'
                      }`}
                    >
                      <Icon className="w-4 h-4 mx-auto" />
                    </button>
                  ))}
                </div>
              </div>

              {/* Padding */}
              <div className="grid grid-cols-2 gap-2 mb-3">
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Padding X</label>
                  <Select value={selectedSection.settings.paddingX || 'md'} onValueChange={(val: string) => handleSettingsChange('paddingX', val as SpacingSize)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="xs">XS</SelectItem>
                      <SelectItem value="sm">SM</SelectItem>
                      <SelectItem value="md">MD</SelectItem>
                      <SelectItem value="lg">LG</SelectItem>
                      <SelectItem value="xl">XL</SelectItem>
                      <SelectItem value="2xl">2XL</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Padding Y</label>
                  <Select value={selectedSection.settings.paddingY || 'md'} onValueChange={(val: string) => handleSettingsChange('paddingY', val as SpacingSize)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="xs">XS</SelectItem>
                      <SelectItem value="sm">SM</SelectItem>
                      <SelectItem value="md">MD</SelectItem>
                      <SelectItem value="lg">LG</SelectItem>
                      <SelectItem value="xl">XL</SelectItem>
                      <SelectItem value="2xl">2XL</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              {/* Columns (for grid sections) - dynamically shown based on styleOptions */}
              {styleOptions.hasColumns && (
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Columns</label>
                  <Select value={String(selectedSection.settings.columns || 3)} onValueChange={(val: string) => handleSettingsChange('columns', parseInt(val))}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="1">1 Column</SelectItem>
                      <SelectItem value="2">2 Columns</SelectItem>
                      <SelectItem value="3">3 Columns</SelectItem>
                      <SelectItem value="4">4 Columns</SelectItem>
                      <SelectItem value="5">5 Columns</SelectItem>
                      <SelectItem value="6">6 Columns</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              )}
            </div>

            {/* Typography Section */}
            <div className="pt-3 border-t border-gray-700">
              <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                <Type className="w-3 h-3 inline mr-1" />
                Typography
              </div>

              {/* Font Family */}
              <div className="mb-3">
                <label className="block text-xs text-gray-500 mb-1">Font Family</label>
                <Select value={selectedSection.settings.fontFamily || 'Inter'} onValueChange={(val: string) => handleSettingsChange('fontFamily', val as FontFamily)}>
                  <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                    <SelectValue placeholder="Select font..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="Inter">Inter</SelectItem>
                    <SelectItem value="Roboto">Roboto</SelectItem>
                    <SelectItem value="Open Sans">Open Sans</SelectItem>
                    <SelectItem value="Lato">Lato</SelectItem>
                    <SelectItem value="Montserrat">Montserrat</SelectItem>
                    <SelectItem value="Poppins">Poppins</SelectItem>
                    <SelectItem value="Playfair Display">Playfair Display</SelectItem>
                    <SelectItem value="Merriweather">Merriweather</SelectItem>
                    <SelectItem value="Source Sans Pro">Source Sans Pro</SelectItem>
                    <SelectItem value="Raleway">Raleway</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {/* Heading Size */}
              <div className="grid grid-cols-2 gap-2 mb-3">
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Heading Size</label>
                  <Select value={selectedSection.settings.headingSize || '2xl'} onValueChange={(val: string) => handleSettingsChange('headingSize', val as FontSize)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="lg">Large</SelectItem>
                      <SelectItem value="xl">XL</SelectItem>
                      <SelectItem value="2xl">2XL</SelectItem>
                      <SelectItem value="3xl">3XL</SelectItem>
                      <SelectItem value="4xl">4XL</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Body Size</label>
                  <Select value={selectedSection.settings.bodySize || 'base'} onValueChange={(val: string) => handleSettingsChange('bodySize', val as FontSize)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="xs">XS</SelectItem>
                      <SelectItem value="sm">Small</SelectItem>
                      <SelectItem value="base">Base</SelectItem>
                      <SelectItem value="lg">Large</SelectItem>
                      <SelectItem value="xl">XL</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              {/* Font Weight */}
              <div className="mb-3">
                <label className="block text-xs text-gray-500 mb-1">Font Weight</label>
                <Select value={selectedSection.settings.fontWeight || 'normal'} onValueChange={(val: string) => handleSettingsChange('fontWeight', val as FontWeight)}>
                  <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                    <SelectValue placeholder="Select..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="normal">Normal</SelectItem>
                    <SelectItem value="medium">Medium</SelectItem>
                    <SelectItem value="semibold">Semibold</SelectItem>
                    <SelectItem value="bold">Bold</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {/* Text Alignment */}
              <div className="mb-3">
                <label className="block text-xs text-gray-500 mb-1">Text Align</label>
                <div className="flex gap-1">
                  {[
                    { value: 'left', icon: AlignLeft },
                    { value: 'center', icon: AlignCenter },
                    { value: 'right', icon: AlignRight },
                  ].map(({ value, icon: Icon }) => (
                    <button
                      key={value}
                      onClick={() => handleSettingsChange('textAlign', value as TextAlign)}
                      className={`flex-1 p-2 rounded transition-colors ${
                        (selectedSection.settings.textAlign || 'center') === value
                          ? 'bg-lime-500/20 text-lime-400 border border-lime-500/50'
                          : 'bg-gray-800 text-gray-400 border border-gray-700 hover:bg-gray-750'
                      }`}
                    >
                      <Icon className="w-4 h-4 mx-auto" />
                    </button>
                  ))}
                </div>
              </div>

              {/* Colors */}
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Text Color</label>
                  <div className="flex gap-1">
                    <input
                      type="color"
                      value={selectedSection.settings.textColor || '#000000'}
                      onChange={(e) => handleSettingsChange('textColor', e.target.value)}
                      className="w-8 h-8 rounded cursor-pointer"
                    />
                    <TextInput
                      value={selectedSection.settings.textColor || ''}
                      onChange={(v) => handleSettingsChange('textColor', v)}
                      placeholder="#000"
                    />
                  </div>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Background</label>
                  <div className="flex gap-1">
                    <input
                      type="color"
                      value={selectedSection.settings.backgroundColor || '#ffffff'}
                      onChange={(e) => handleSettingsChange('backgroundColor', e.target.value)}
                      className="w-8 h-8 rounded cursor-pointer"
                    />
                    <TextInput
                      value={selectedSection.settings.backgroundColor || ''}
                      onChange={(v) => handleSettingsChange('backgroundColor', v)}
                      placeholder="#fff"
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* Borders & Shadows */}
            <div className="pt-3 border-t border-gray-700">
              <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                <Square className="w-3 h-3 inline mr-1" />
                Borders & Shadows
              </div>

              <div className="grid grid-cols-2 gap-2 mb-3">
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Border Radius</label>
                  <Select value={selectedSection.settings.borderRadius || 'none'} onValueChange={(val: string) => handleSettingsChange('borderRadius', val)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="sm">Small</SelectItem>
                      <SelectItem value="md">Medium</SelectItem>
                      <SelectItem value="lg">Large</SelectItem>
                      <SelectItem value="xl">XL</SelectItem>
                      <SelectItem value="full">Full</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Shadow</label>
                  <Select value={selectedSection.settings.shadow || 'none'} onValueChange={(val: string) => handleSettingsChange('shadow', val)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="sm">Small</SelectItem>
                      <SelectItem value="md">Medium</SelectItem>
                      <SelectItem value="lg">Large</SelectItem>
                      <SelectItem value="xl">XL</SelectItem>
                      <SelectItem value="2xl">2XL</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Border Width</label>
                  <Select value={selectedSection.settings.borderWidth || 'none'} onValueChange={(val: string) => handleSettingsChange('borderWidth', val)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="1">1px</SelectItem>
                      <SelectItem value="2">2px</SelectItem>
                      <SelectItem value="4">4px</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Border Color</label>
                  <div className="flex gap-1">
                    <input
                      type="color"
                      value={selectedSection.settings.borderColor || '#e5e7eb'}
                      onChange={(e) => handleSettingsChange('borderColor', e.target.value)}
                      className="w-8 h-8 rounded cursor-pointer"
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* Image Controls (for sections with images) - dynamically shown based on styleOptions */}
            {styleOptions.hasImageControls && (
              <div className="pt-3 border-t border-gray-700">
                <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                  <ImageIcon className="w-3 h-3 inline mr-1" />
                  Image Controls
                </div>

                <div className="grid grid-cols-2 gap-2 mb-3">
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Object Fit</label>
                    <Select value={selectedSection.settings.imageFit || 'cover'} onValueChange={(val: string) => handleSettingsChange('imageFit', val as ObjectFit)}>
                      <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                        <SelectValue placeholder="Select..." />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="cover">Cover</SelectItem>
                        <SelectItem value="contain">Contain</SelectItem>
                        <SelectItem value="fill">Fill</SelectItem>
                        <SelectItem value="none">None</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Position</label>
                    <Select value={selectedSection.settings.imagePosition || 'center'} onValueChange={(val: string) => handleSettingsChange('imagePosition', val)}>
                      <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                        <SelectValue placeholder="Select..." />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="center">Center</SelectItem>
                        <SelectItem value="top">Top</SelectItem>
                        <SelectItem value="bottom">Bottom</SelectItem>
                        <SelectItem value="left">Left</SelectItem>
                        <SelectItem value="right">Right</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                <div className="mb-3">
                  <label className="block text-xs text-gray-500 mb-1">Filter</label>
                  <Select value={selectedSection.settings.imageFilter || 'none'} onValueChange={(val: string) => handleSettingsChange('imageFilter', val as ImageFilter)}>
                    <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                      <SelectValue placeholder="Select..." />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="grayscale">Grayscale</SelectItem>
                      <SelectItem value="sepia">Sepia</SelectItem>
                      <SelectItem value="blur">Blur</SelectItem>
                      <SelectItem value="brightness">Brightness</SelectItem>
                      <SelectItem value="contrast">High Contrast</SelectItem>
                      <SelectItem value="saturate">Saturate</SelectItem>
                    </SelectContent>
                  </Select>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Overlay</label>
                    <Select value={selectedSection.settings.imageOverlay || 'none'} onValueChange={(val: string) => handleSettingsChange('imageOverlay', val as OverlayType)}>
                      <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                        <SelectValue placeholder="Select..." />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="none">None</SelectItem>
                        <SelectItem value="dark">Dark</SelectItem>
                        <SelectItem value="light">Light</SelectItem>
                        <SelectItem value="gradient">Gradient</SelectItem>
                        <SelectItem value="color">Color</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  {selectedSection.settings.imageOverlay === 'color' && (
                    <div>
                      <label className="block text-xs text-gray-500 mb-1">Overlay Color</label>
                      <input
                        type="color"
                        value={selectedSection.settings.imageOverlayColor || '#000000'}
                        onChange={(e) => handleSettingsChange('imageOverlayColor', e.target.value)}
                        className="w-full h-8 rounded cursor-pointer"
                      />
                    </div>
                  )}
                </div>

                {selectedSection.settings.imageOverlay && selectedSection.settings.imageOverlay !== 'none' && (
                  <div className="mt-2">
                    <label className="block text-xs text-gray-500 mb-1">Overlay Opacity: {selectedSection.settings.imageOverlayOpacity || 50}%</label>
                    <input
                      type="range"
                      min="0"
                      max="100"
                      value={selectedSection.settings.imageOverlayOpacity || 50}
                      onChange={(e) => handleSettingsChange('imageOverlayOpacity', parseInt(e.target.value))}
                      className="w-full"
                    />
                  </div>
                )}
              </div>
            )}

            {/* Animation */}
            <div className="pt-3 border-t border-gray-700">
              <div className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">
                <Sparkles className="w-3 h-3 inline mr-1" />
                Animation
              </div>

              <div className="mb-3">
                <label className="block text-xs text-gray-500 mb-1">Entry Animation</label>
                <Select value={selectedSection.settings.animation || 'none'} onValueChange={(val: string) => handleSettingsChange('animation', val as AnimationType)}>
                  <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                    <SelectValue placeholder="Select..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">None</SelectItem>
                    <SelectItem value="fade-in">Fade In</SelectItem>
                    <SelectItem value="slide-up">Slide Up</SelectItem>
                    <SelectItem value="slide-down">Slide Down</SelectItem>
                    <SelectItem value="slide-in-left">Slide In Left</SelectItem>
                    <SelectItem value="slide-in-right">Slide In Right</SelectItem>
                    <SelectItem value="scale-in">Scale In</SelectItem>
                    <SelectItem value="scale-up">Scale Up</SelectItem>
                    <SelectItem value="rotate-in">Rotate In</SelectItem>
                    <SelectItem value="bounce-in">Bounce In</SelectItem>
                    <SelectItem value="flip-in">Flip In</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {selectedSection.settings.animation && selectedSection.settings.animation !== 'none' && (
                <>
                  <div className="grid grid-cols-2 gap-2 mb-3">
                    <div>
                      <label className="block text-xs text-gray-500 mb-1">Trigger</label>
                      <Select value={selectedSection.settings.animationTrigger || 'load'} onValueChange={(val: string) => handleSettingsChange('animationTrigger', val as AnimationTrigger)}>
                        <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                          <SelectValue placeholder="Select..." />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="load">On Load</SelectItem>
                          <SelectItem value="scroll">On Scroll</SelectItem>
                          <SelectItem value="hover">On Hover</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <label className="block text-xs text-gray-500 mb-1">Duration</label>
                      <Select value={selectedSection.settings.animationDuration || 'normal'} onValueChange={(val: string) => handleSettingsChange('animationDuration', val)}>
                        <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                          <SelectValue placeholder="Select..." />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="fast">Fast (0.3s)</SelectItem>
                          <SelectItem value="normal">Normal (0.5s)</SelectItem>
                          <SelectItem value="slow">Slow (1s)</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Delay</label>
                    <Select value={String(selectedSection.settings.animationDelay || 0)} onValueChange={(val: string) => handleSettingsChange('animationDelay', parseInt(val))}>
                      <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                        <SelectValue placeholder="Select..." />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="0">No delay</SelectItem>
                        <SelectItem value="100">100ms</SelectItem>
                        <SelectItem value="200">200ms</SelectItem>
                        <SelectItem value="300">300ms</SelectItem>
                        <SelectItem value="500">500ms</SelectItem>
                        <SelectItem value="700">700ms</SelectItem>
                        <SelectItem value="1000">1000ms</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </>
              )}

              {/* Hover Animation */}
              <div className="mt-3">
                <label className="block text-xs text-gray-500 mb-1">Hover Effect</label>
                <Select value={selectedSection.settings.hoverAnimation || 'none'} onValueChange={(val: string) => handleSettingsChange('hoverAnimation', val)}>
                  <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
                    <SelectValue placeholder="Select..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">None</SelectItem>
                    <SelectItem value="lift">Lift</SelectItem>
                    <SelectItem value="glow">Glow</SelectItem>
                    <SelectItem value="scale">Scale</SelectItem>
                    <SelectItem value="tilt">Tilt</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
          </div>
        )}
      </div>
    )
  }

  // Page editing (no section selected)
  return (
    <div className="p-4 space-y-4">
      <div className="text-xs text-gray-500 uppercase tracking-wide">
        Page Settings
      </div>

      <div>
        <label className="block text-sm font-medium text-gray-400 mb-1">
          Page Name
        </label>
        <TextInput
          value={page?.name || ''}
          onChange={(v) => onUpdatePage({ name: v })}
        />
      </div>

      <div>
        <label className="block text-sm font-medium text-gray-400 mb-1">
          URL Path
        </label>
        <TextInput
          value={page?.path || ''}
          onChange={(v) => onUpdatePage({ path: v })}
          placeholder="/about"
        />
      </div>

      <div className="pt-4 border-t border-gray-700">
        <div className="text-xs text-gray-500 uppercase tracking-wide mb-3">
          SEO Settings
        </div>

        <div className="space-y-3">
          <div>
            <label className="block text-sm font-medium text-gray-400 mb-1">
              Meta Title
            </label>
            <TextInput
              value={page?.seo_meta?.title || ''}
              onChange={(v) => onUpdatePage({
                seo_meta: { ...page?.seo_meta, title: v },
              })}
              placeholder="Page title for search engines"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-400 mb-1">
              Meta Description
            </label>
            <TextArea
              value={page?.seo_meta?.description || ''}
              onChange={(v) => onUpdatePage({
                seo_meta: { ...page?.seo_meta, description: v },
              })}
              placeholder="Brief description for search results"
              rows={3}
            />
          </div>
        </div>
      </div>

      <div className="pt-4 border-t border-gray-700">
        <Checkbox
          checked={page?.show_in_nav || false}
          onChange={(v) => onUpdatePage({ show_in_nav: v })}
          label="Show in navigation"
        />
      </div>
    </div>
  )
}

export default PropertiesPanel
