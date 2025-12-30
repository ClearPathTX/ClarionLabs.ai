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
                  <select
                    value={selectedSection.content[field.key] || ''}
                    onChange={(e) => handleContentChange(field.key, e.target.value)}
                    className="w-full px-2.5 py-1.5 bg-gray-800/50 border border-gray-700/50 rounded text-sm focus:border-lime-500/50 focus:outline-none focus:bg-gray-800 transition-colors"
                  >
                    {field.options.map(opt => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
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
                <select
                  value={selectedSection.settings.variant || variants[0]?.id || 'default'}
                  onChange={(e) => handleSettingsChange('variant', e.target.value)}
                  className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm focus:border-lime-500 focus:outline-none"
                >
                  {variants.map(v => (
                    <option key={v.id} value={v.id}>{v.name}</option>
                  ))}
                </select>
              </div>
            )}

            {/* Button Variant - dynamically shown based on styleOptions */}
            {styleOptions.hasButtonStyle && (
              <div>
                <label className="block text-sm font-medium text-gray-400 mb-1">
                  Button Style
                </label>
                <select
                  value={selectedSection.settings.buttonVariant || 'default'}
                  onChange={(e) => handleSettingsChange('buttonVariant', e.target.value as ButtonVariant)}
                  className="w-full px-3 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm focus:border-lime-500 focus:outline-none"
                >
                  <option value="default">Default</option>
                  <option value="outline">Outline</option>
                  <option value="ghost">Ghost</option>
                  <option value="link">Link</option>
                  <option value="gradient">Gradient</option>
                </select>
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
                <select
                  value={selectedSection.settings.maxWidth || 'full'}
                  onChange={(e) => handleSettingsChange('maxWidth', e.target.value as MaxWidth)}
                  className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                >
                  <option value="sm">Small (640px)</option>
                  <option value="md">Medium (768px)</option>
                  <option value="lg">Large (1024px)</option>
                  <option value="xl">XL (1280px)</option>
                  <option value="2xl">2XL (1536px)</option>
                  <option value="full">Full Width</option>
                </select>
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
                  <select
                    value={selectedSection.settings.paddingX || 'md'}
                    onChange={(e) => handleSettingsChange('paddingX', e.target.value as SpacingSize)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="none">None</option>
                    <option value="xs">XS</option>
                    <option value="sm">SM</option>
                    <option value="md">MD</option>
                    <option value="lg">LG</option>
                    <option value="xl">XL</option>
                    <option value="2xl">2XL</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Padding Y</label>
                  <select
                    value={selectedSection.settings.paddingY || 'md'}
                    onChange={(e) => handleSettingsChange('paddingY', e.target.value as SpacingSize)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="none">None</option>
                    <option value="xs">XS</option>
                    <option value="sm">SM</option>
                    <option value="md">MD</option>
                    <option value="lg">LG</option>
                    <option value="xl">XL</option>
                    <option value="2xl">2XL</option>
                  </select>
                </div>
              </div>

              {/* Columns (for grid sections) - dynamically shown based on styleOptions */}
              {styleOptions.hasColumns && (
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Columns</label>
                  <select
                    value={selectedSection.settings.columns || 3}
                    onChange={(e) => handleSettingsChange('columns', parseInt(e.target.value))}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value={1}>1 Column</option>
                    <option value={2}>2 Columns</option>
                    <option value={3}>3 Columns</option>
                    <option value={4}>4 Columns</option>
                    <option value={5}>5 Columns</option>
                    <option value={6}>6 Columns</option>
                  </select>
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
                <select
                  value={selectedSection.settings.fontFamily || 'Inter'}
                  onChange={(e) => handleSettingsChange('fontFamily', e.target.value as FontFamily)}
                  className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                >
                  <option value="Inter">Inter</option>
                  <option value="Roboto">Roboto</option>
                  <option value="Open Sans">Open Sans</option>
                  <option value="Lato">Lato</option>
                  <option value="Montserrat">Montserrat</option>
                  <option value="Poppins">Poppins</option>
                  <option value="Playfair Display">Playfair Display</option>
                  <option value="Merriweather">Merriweather</option>
                  <option value="Source Sans Pro">Source Sans Pro</option>
                  <option value="Raleway">Raleway</option>
                </select>
              </div>

              {/* Heading Size */}
              <div className="grid grid-cols-2 gap-2 mb-3">
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Heading Size</label>
                  <select
                    value={selectedSection.settings.headingSize || '2xl'}
                    onChange={(e) => handleSettingsChange('headingSize', e.target.value as FontSize)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="lg">Large</option>
                    <option value="xl">XL</option>
                    <option value="2xl">2XL</option>
                    <option value="3xl">3XL</option>
                    <option value="4xl">4XL</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Body Size</label>
                  <select
                    value={selectedSection.settings.bodySize || 'base'}
                    onChange={(e) => handleSettingsChange('bodySize', e.target.value as FontSize)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="xs">XS</option>
                    <option value="sm">Small</option>
                    <option value="base">Base</option>
                    <option value="lg">Large</option>
                    <option value="xl">XL</option>
                  </select>
                </div>
              </div>

              {/* Font Weight */}
              <div className="mb-3">
                <label className="block text-xs text-gray-500 mb-1">Font Weight</label>
                <select
                  value={selectedSection.settings.fontWeight || 'normal'}
                  onChange={(e) => handleSettingsChange('fontWeight', e.target.value as FontWeight)}
                  className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                >
                  <option value="normal">Normal</option>
                  <option value="medium">Medium</option>
                  <option value="semibold">Semibold</option>
                  <option value="bold">Bold</option>
                </select>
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
                  <select
                    value={selectedSection.settings.borderRadius || 'none'}
                    onChange={(e) => handleSettingsChange('borderRadius', e.target.value)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="none">None</option>
                    <option value="sm">Small</option>
                    <option value="md">Medium</option>
                    <option value="lg">Large</option>
                    <option value="xl">XL</option>
                    <option value="full">Full</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Shadow</label>
                  <select
                    value={selectedSection.settings.shadow || 'none'}
                    onChange={(e) => handleSettingsChange('shadow', e.target.value)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="none">None</option>
                    <option value="sm">Small</option>
                    <option value="md">Medium</option>
                    <option value="lg">Large</option>
                    <option value="xl">XL</option>
                    <option value="2xl">2XL</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs text-gray-500 mb-1">Border Width</label>
                  <select
                    value={selectedSection.settings.borderWidth || 'none'}
                    onChange={(e) => handleSettingsChange('borderWidth', e.target.value)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="none">None</option>
                    <option value="1">1px</option>
                    <option value="2">2px</option>
                    <option value="4">4px</option>
                  </select>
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
                    <select
                      value={selectedSection.settings.imageFit || 'cover'}
                      onChange={(e) => handleSettingsChange('imageFit', e.target.value as ObjectFit)}
                      className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                    >
                      <option value="cover">Cover</option>
                      <option value="contain">Contain</option>
                      <option value="fill">Fill</option>
                      <option value="none">None</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Position</label>
                    <select
                      value={selectedSection.settings.imagePosition || 'center'}
                      onChange={(e) => handleSettingsChange('imagePosition', e.target.value)}
                      className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                    >
                      <option value="center">Center</option>
                      <option value="top">Top</option>
                      <option value="bottom">Bottom</option>
                      <option value="left">Left</option>
                      <option value="right">Right</option>
                    </select>
                  </div>
                </div>

                <div className="mb-3">
                  <label className="block text-xs text-gray-500 mb-1">Filter</label>
                  <select
                    value={selectedSection.settings.imageFilter || 'none'}
                    onChange={(e) => handleSettingsChange('imageFilter', e.target.value as ImageFilter)}
                    className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                  >
                    <option value="none">None</option>
                    <option value="grayscale">Grayscale</option>
                    <option value="sepia">Sepia</option>
                    <option value="blur">Blur</option>
                    <option value="brightness">Brightness</option>
                    <option value="contrast">High Contrast</option>
                    <option value="saturate">Saturate</option>
                  </select>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Overlay</label>
                    <select
                      value={selectedSection.settings.imageOverlay || 'none'}
                      onChange={(e) => handleSettingsChange('imageOverlay', e.target.value as OverlayType)}
                      className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                    >
                      <option value="none">None</option>
                      <option value="dark">Dark</option>
                      <option value="light">Light</option>
                      <option value="gradient">Gradient</option>
                      <option value="color">Color</option>
                    </select>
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
                <select
                  value={selectedSection.settings.animation || 'none'}
                  onChange={(e) => handleSettingsChange('animation', e.target.value as AnimationType)}
                  className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                >
                  <option value="none">None</option>
                  <option value="fade-in">Fade In</option>
                  <option value="slide-up">Slide Up</option>
                  <option value="slide-down">Slide Down</option>
                  <option value="slide-in-left">Slide In Left</option>
                  <option value="slide-in-right">Slide In Right</option>
                  <option value="scale-in">Scale In</option>
                  <option value="scale-up">Scale Up</option>
                  <option value="rotate-in">Rotate In</option>
                  <option value="bounce-in">Bounce In</option>
                  <option value="flip-in">Flip In</option>
                </select>
              </div>

              {selectedSection.settings.animation && selectedSection.settings.animation !== 'none' && (
                <>
                  <div className="grid grid-cols-2 gap-2 mb-3">
                    <div>
                      <label className="block text-xs text-gray-500 mb-1">Trigger</label>
                      <select
                        value={selectedSection.settings.animationTrigger || 'load'}
                        onChange={(e) => handleSettingsChange('animationTrigger', e.target.value as AnimationTrigger)}
                        className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                      >
                        <option value="load">On Load</option>
                        <option value="scroll">On Scroll</option>
                        <option value="hover">On Hover</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs text-gray-500 mb-1">Duration</label>
                      <select
                        value={selectedSection.settings.animationDuration || 'normal'}
                        onChange={(e) => handleSettingsChange('animationDuration', e.target.value)}
                        className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                      >
                        <option value="fast">Fast (0.3s)</option>
                        <option value="normal">Normal (0.5s)</option>
                        <option value="slow">Slow (1s)</option>
                      </select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs text-gray-500 mb-1">Delay</label>
                    <select
                      value={selectedSection.settings.animationDelay || 0}
                      onChange={(e) => handleSettingsChange('animationDelay', parseInt(e.target.value))}
                      className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                    >
                      <option value={0}>No delay</option>
                      <option value={100}>100ms</option>
                      <option value={200}>200ms</option>
                      <option value={300}>300ms</option>
                      <option value={500}>500ms</option>
                      <option value={700}>700ms</option>
                      <option value={1000}>1000ms</option>
                    </select>
                  </div>
                </>
              )}

              {/* Hover Animation */}
              <div className="mt-3">
                <label className="block text-xs text-gray-500 mb-1">Hover Effect</label>
                <select
                  value={selectedSection.settings.hoverAnimation || 'none'}
                  onChange={(e) => handleSettingsChange('hoverAnimation', e.target.value)}
                  className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none"
                >
                  <option value="none">None</option>
                  <option value="lift">Lift</option>
                  <option value="glow">Glow</option>
                  <option value="scale">Scale</option>
                  <option value="tilt">Tilt</option>
                </select>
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
