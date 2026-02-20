/**
 * GlobalStylesPanel - Site-wide style configuration
 *
 * Allows users to set global styles that apply to the entire website:
 * - Color palette
 * - Typography defaults
 * - Button styles
 * - Link styles
 * - Default spacing
 */
import { useState } from 'react'
import {
  X,
  Palette,
  Type,
  Box,
  Link2,
  Sparkles,
  ChevronDown,
  ChevronRight,
} from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import type {
  ThemeConfig,
  FontSize,
  FontWeight,
  ButtonVariant,
  AnimationType,
  MaxWidth,
  SpacingSize,
} from '../../types/websiteBuilder'

interface GlobalStylesPanelProps {
  isOpen: boolean
  themeConfig: ThemeConfig
  onUpdateTheme: (updates: Partial<ThemeConfig>) => void
  onClose: () => void
}

// Collapsible section component
const StyleSection = ({
  title,
  icon: Icon,
  children,
  defaultOpen = false,
}: {
  title: string
  icon: React.ComponentType<{ className?: string }>
  children: React.ReactNode
  defaultOpen?: boolean
}) => {
  const [isOpen, setIsOpen] = useState(defaultOpen)

  return (
    <div className="border-b border-gray-700 last:border-b-0">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full px-4 py-3 flex items-center justify-between hover:bg-gray-800/50 transition-colors"
      >
        <div className="flex items-center gap-2 text-gray-300">
          <Icon className="w-4 h-4 text-lime-400" />
          <span className="font-medium text-sm">{title}</span>
        </div>
        {isOpen ? (
          <ChevronDown className="w-4 h-4 text-gray-500" />
        ) : (
          <ChevronRight className="w-4 h-4 text-gray-500" />
        )}
      </button>
      {isOpen && <div className="px-4 pb-4 space-y-3">{children}</div>}
    </div>
  )
}

// Color input with preview
const ColorInput = ({
  label,
  value,
  onChange,
  placeholder = '#000000',
}: {
  label: string
  value?: string
  onChange: (value: string) => void
  placeholder?: string
}) => (
  <div>
    <label className="block text-xs text-gray-500 mb-1">{label}</label>
    <div className="flex gap-2">
      <input
        type="color"
        value={value || placeholder}
        onChange={(e) => onChange(e.target.value)}
        className="w-10 h-10 rounded cursor-pointer border border-gray-700"
      />
      <input
        type="text"
        value={value || ''}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="flex-1 px-2 py-1.5 bg-gray-800/50 border border-gray-700/50 rounded text-sm focus:border-lime-500/50 focus:outline-none"
      />
    </div>
  </div>
)

// Select input
const SelectInput = ({
  label,
  value,
  onChange,
  options,
}: {
  label: string
  value?: string
  onChange: (value: string) => void
  options: { value: string; label: string }[]
}) => (
  <div>
    <label className="block text-xs text-gray-500 mb-1">{label}</label>
    <Select value={value || options[0]?.value} onValueChange={onChange}>
      <SelectTrigger className="w-full px-2 py-1.5 bg-gray-800 border border-gray-700 rounded text-sm focus:border-lime-500 focus:outline-none">
        <SelectValue placeholder="Select..." />
      </SelectTrigger>
      <SelectContent>
        {options.filter((opt) => opt.value).map((opt) => (
          <SelectItem key={opt.value} value={opt.value}>
            {opt.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  </div>
)

// Checkbox input
const CheckboxInput = ({
  label,
  checked,
  onChange,
}: {
  label: string
  checked?: boolean
  onChange: (checked: boolean) => void
}) => (
  <label className="flex items-center gap-2 cursor-pointer">
    <input
      type="checkbox"
      checked={checked || false}
      onChange={(e) => onChange(e.target.checked)}
      className="w-4 h-4 rounded border-gray-600 bg-gray-800 text-lime-500 focus:ring-lime-500"
    />
    <span className="text-sm text-gray-300">{label}</span>
  </label>
)

export const GlobalStylesPanel = ({
  isOpen,
  themeConfig,
  onUpdateTheme,
  onClose,
}: GlobalStylesPanelProps) => {
  if (!isOpen) return null

  const fontFamilyOptions = [
    { value: 'Inter', label: 'Inter' },
    { value: 'Roboto', label: 'Roboto' },
    { value: 'Open Sans', label: 'Open Sans' },
    { value: 'Lato', label: 'Lato' },
    { value: 'Montserrat', label: 'Montserrat' },
    { value: 'Poppins', label: 'Poppins' },
    { value: 'Playfair Display', label: 'Playfair Display' },
    { value: 'Merriweather', label: 'Merriweather' },
    { value: 'Source Sans Pro', label: 'Source Sans Pro' },
    { value: 'Raleway', label: 'Raleway' },
  ]

  const fontSizeOptions = [
    { value: 'xs', label: 'Extra Small' },
    { value: 'sm', label: 'Small' },
    { value: 'base', label: 'Base' },
    { value: 'lg', label: 'Large' },
    { value: 'xl', label: 'Extra Large' },
  ]

  const fontWeightOptions = [
    { value: 'normal', label: 'Normal' },
    { value: 'medium', label: 'Medium' },
    { value: 'semibold', label: 'Semibold' },
    { value: 'bold', label: 'Bold' },
  ]

  const buttonStyleOptions = [
    { value: 'default', label: 'Default (Solid)' },
    { value: 'outline', label: 'Outline' },
    { value: 'ghost', label: 'Ghost' },
    { value: 'link', label: 'Link' },
    { value: 'gradient', label: 'Gradient' },
  ]

  const borderRadiusOptions = [
    { value: 'none', label: 'None (Square)' },
    { value: 'sm', label: 'Small' },
    { value: 'md', label: 'Medium' },
    { value: 'lg', label: 'Large' },
    { value: 'full', label: 'Full (Pill)' },
  ]

  const spacingOptions = [
    { value: 'none', label: 'None' },
    { value: 'xs', label: 'Extra Small' },
    { value: 'sm', label: 'Small' },
    { value: 'md', label: 'Medium' },
    { value: 'lg', label: 'Large' },
    { value: 'xl', label: 'Extra Large' },
    { value: '2xl', label: '2XL' },
  ]

  const maxWidthOptions = [
    { value: 'sm', label: 'Small (640px)' },
    { value: 'md', label: 'Medium (768px)' },
    { value: 'lg', label: 'Large (1024px)' },
    { value: 'xl', label: 'XL (1280px)' },
    { value: '2xl', label: '2XL (1536px)' },
    { value: 'full', label: 'Full Width' },
  ]

  const shadowOptions = [
    { value: 'none', label: 'None' },
    { value: 'sm', label: 'Small' },
    { value: 'md', label: 'Medium' },
    { value: 'lg', label: 'Large' },
  ]

  const animationOptions = [
    { value: 'none', label: 'None' },
    { value: 'fade-in', label: 'Fade In' },
    { value: 'slide-up', label: 'Slide Up' },
    { value: 'slide-in-left', label: 'Slide In Left' },
    { value: 'scale-in', label: 'Scale In' },
  ]

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
        onClick={onClose}
      />

      {/* Panel */}
      <div className="relative w-full max-w-lg max-h-[85vh] bg-gray-900 border border-gray-700 rounded-xl shadow-2xl flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-gray-700">
          <div className="flex items-center gap-2">
            <Palette className="w-5 h-5 text-lime-400" />
            <h2 className="text-lg font-semibold">Global Styles</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1 hover:bg-gray-800 rounded transition-colors"
          >
            <X className="w-5 h-5 text-gray-400" />
          </button>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto">
          {/* Color Palette */}
          <StyleSection title="Color Palette" icon={Palette} defaultOpen>
            <div className="grid grid-cols-2 gap-3">
              <ColorInput
                label="Primary Color"
                value={themeConfig.primaryColor}
                onChange={(v) => onUpdateTheme({ primaryColor: v })}
                placeholder="#0080ff"
              />
              <ColorInput
                label="Secondary Color"
                value={themeConfig.secondaryColor}
                onChange={(v) => onUpdateTheme({ secondaryColor: v })}
                placeholder="#6366f1"
              />
              <ColorInput
                label="Accent Color"
                value={themeConfig.accentColor}
                onChange={(v) => onUpdateTheme({ accentColor: v })}
                placeholder="#10b981"
              />
              <ColorInput
                label="Neutral Color"
                value={themeConfig.neutralColor}
                onChange={(v) => onUpdateTheme({ neutralColor: v })}
                placeholder="#1f2937"
              />
            </div>
          </StyleSection>

          {/* Typography */}
          <StyleSection title="Typography" icon={Type}>
            <div className="space-y-3">
              <SelectInput
                label="Body Font"
                value={themeConfig.fontFamily}
                onChange={(v) => onUpdateTheme({ fontFamily: v })}
                options={fontFamilyOptions}
              />
              <SelectInput
                label="Heading Font"
                value={themeConfig.headingFontFamily || themeConfig.fontFamily}
                onChange={(v) => onUpdateTheme({ headingFontFamily: v })}
                options={fontFamilyOptions}
              />
              <div className="grid grid-cols-2 gap-3">
                <SelectInput
                  label="Base Font Size"
                  value={themeConfig.baseFontSize || 'base'}
                  onChange={(v) => onUpdateTheme({ baseFontSize: v as FontSize })}
                  options={fontSizeOptions}
                />
                <SelectInput
                  label="Heading Weight"
                  value={themeConfig.headingFontWeight || 'bold'}
                  onChange={(v) => onUpdateTheme({ headingFontWeight: v as FontWeight })}
                  options={fontWeightOptions}
                />
              </div>
            </div>
          </StyleSection>

          {/* Layout & Spacing */}
          <StyleSection title="Layout & Spacing" icon={Box}>
            <div className="space-y-3">
              <SelectInput
                label="Default Content Max Width"
                value={themeConfig.defaultContentMaxWidth || 'xl'}
                onChange={(v) => onUpdateTheme({ defaultContentMaxWidth: v as MaxWidth })}
                options={maxWidthOptions}
              />
              <SelectInput
                label="Default Section Padding"
                value={themeConfig.defaultSectionPadding || 'lg'}
                onChange={(v) => onUpdateTheme({ defaultSectionPadding: v as SpacingSize })}
                options={spacingOptions}
              />
              <div className="grid grid-cols-2 gap-3">
                <SelectInput
                  label="Border Radius"
                  value={themeConfig.borderRadius || 'md'}
                  onChange={(v) => onUpdateTheme({ borderRadius: v as ThemeConfig['borderRadius'] })}
                  options={borderRadiusOptions}
                />
                <SelectInput
                  label="Default Shadow"
                  value={themeConfig.defaultShadow || 'sm'}
                  onChange={(v) => onUpdateTheme({ defaultShadow: v as ThemeConfig['defaultShadow'] })}
                  options={shadowOptions}
                />
              </div>
            </div>
          </StyleSection>

          {/* Button Styles */}
          <StyleSection title="Button Styles" icon={Box}>
            <div className="space-y-3">
              <SelectInput
                label="Default Button Style"
                value={themeConfig.buttonStyle || 'default'}
                onChange={(v) => onUpdateTheme({ buttonStyle: v as ButtonVariant })}
                options={buttonStyleOptions}
              />
              <SelectInput
                label="Button Border Radius"
                value={themeConfig.buttonBorderRadius || 'md'}
                onChange={(v) => onUpdateTheme({ buttonBorderRadius: v as ThemeConfig['buttonBorderRadius'] })}
                options={borderRadiusOptions}
              />

              {/* Button Preview */}
              <div className="pt-2">
                <label className="block text-xs text-gray-500 mb-2">Preview</label>
                <div className="flex gap-2">
                  <button className="btn btn-primary btn-sm">Primary</button>
                  <button className="btn btn-secondary btn-sm">Secondary</button>
                  <button className="btn btn-outline btn-sm">Outline</button>
                </div>
              </div>
            </div>
          </StyleSection>

          {/* Link Styles */}
          <StyleSection title="Link Styles" icon={Link2}>
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <ColorInput
                  label="Link Color"
                  value={themeConfig.linkColor}
                  onChange={(v) => onUpdateTheme({ linkColor: v })}
                  placeholder="#0080ff"
                />
                <ColorInput
                  label="Hover Color"
                  value={themeConfig.linkHoverColor}
                  onChange={(v) => onUpdateTheme({ linkHoverColor: v })}
                  placeholder="#0066cc"
                />
              </div>
              <CheckboxInput
                label="Underline links"
                checked={themeConfig.linkUnderline}
                onChange={(v) => onUpdateTheme({ linkUnderline: v })}
              />
            </div>
          </StyleSection>

          {/* Animations */}
          <StyleSection title="Animations" icon={Sparkles}>
            <div className="space-y-3">
              <CheckboxInput
                label="Enable animations"
                checked={themeConfig.enableAnimations !== false}
                onChange={(v) => onUpdateTheme({ enableAnimations: v })}
              />
              {themeConfig.enableAnimations !== false && (
                <SelectInput
                  label="Default Entry Animation"
                  value={themeConfig.defaultAnimation || 'fade-in'}
                  onChange={(v) => onUpdateTheme({ defaultAnimation: v as AnimationType })}
                  options={animationOptions}
                />
              )}
            </div>
          </StyleSection>
        </div>

        {/* Footer */}
        <div className="px-4 py-3 border-t border-gray-700 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="px-4 py-2 text-sm text-gray-400 hover:text-white transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  )
}

export default GlobalStylesPanel
