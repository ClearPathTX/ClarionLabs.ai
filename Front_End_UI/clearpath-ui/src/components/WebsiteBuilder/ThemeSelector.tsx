/**
 * ThemeSelector - Choose DaisyUI theme for the website
 *
 * Displays a grid of theme previews with color swatches.
 * Organized by category: Light, Dark, Colorful
 */
import { useState } from 'react'
import { Check, Sun, Moon, Palette, X } from 'lucide-react'
import type { DaisyUITheme } from '../../types/websiteBuilder'
import { DAISYUI_THEMES } from '../../types/websiteBuilder'

interface ThemeSelectorProps {
  currentTheme: DaisyUITheme
  onSelectTheme: (theme: DaisyUITheme) => void
  onClose: () => void
}

// Theme color swatches for preview (approximate colors for each theme)
const themeColors: Record<DaisyUITheme, { primary: string; secondary: string; accent: string; base: string }> = {
  light: { primary: '#570df8', secondary: '#f000b8', accent: '#37cdbe', base: '#ffffff' },
  dark: { primary: '#661ae6', secondary: '#d926aa', accent: '#1fb2a5', base: '#2a303c' },
  cupcake: { primary: '#65c3c8', secondary: '#ef9fbc', accent: '#eeaf3a', base: '#faf7f5' },
  corporate: { primary: '#4b6bfb', secondary: '#7b92b2', accent: '#67cba0', base: '#ffffff' },
  retro: { primary: '#ef9995', secondary: '#a4cbb4', accent: '#dc8850', base: '#e4d8b4' },
  cyberpunk: { primary: '#ff7598', secondary: '#75d1f0', accent: '#c07eec', base: '#ffee00' },
  valentine: { primary: '#e96d7b', secondary: '#a991f7', accent: '#88dbdf', base: '#f0d6e8' },
  aqua: { primary: '#09ecf3', secondary: '#966fb3', accent: '#ffe999', base: '#345da7' },
  lofi: { primary: '#0d0d0d', secondary: '#1a1919', accent: '#262626', base: '#ffffff' },
  fantasy: { primary: '#6e0b75', secondary: '#007ebd', accent: '#f8860d', base: '#ffffff' },
  luxury: { primary: '#ffffff', secondary: '#152747', accent: '#513448', base: '#09090b' },
  dracula: { primary: '#ff79c6', secondary: '#bd93f9', accent: '#ffb86c', base: '#282a36' },
  business: { primary: '#1c4f82', secondary: '#7c909a', accent: '#ea6947', base: '#ffffff' },
  night: { primary: '#38bdf8', secondary: '#818cf8', accent: '#f471b5', base: '#0f172a' },
  coffee: { primary: '#db924b', secondary: '#6f4e37', accent: '#10576d', base: '#20161f' },
  winter: { primary: '#047aff', secondary: '#463aa2', accent: '#c149ad', base: '#ffffff' },
  nord: { primary: '#5e81ac', secondary: '#81a1c1', accent: '#88c0d0', base: '#eceff4' },
  sunset: { primary: '#ff865b', secondary: '#fd6f9c', accent: '#b387fa', base: '#1a103d' },
}

// Theme preview card
const ThemeCard = ({
  theme,
  isSelected,
  onClick,
}: {
  theme: { id: DaisyUITheme; name: string; category: string }
  isSelected: boolean
  onClick: () => void
}) => {
  const colors = themeColors[theme.id]

  return (
    <button
      onClick={onClick}
      className={`relative p-3 rounded-lg border-2 transition-all hover:scale-105 ${
        isSelected
          ? 'border-lime-500 ring-2 ring-lime-500/30'
          : 'border-gray-700 hover:border-gray-600'
      }`}
      style={{ backgroundColor: colors.base }}
    >
      {isSelected && (
        <div className="absolute -top-2 -right-2 w-5 h-5 bg-lime-500 rounded-full flex items-center justify-center">
          <Check className="w-3 h-3 text-white" />
        </div>
      )}

      {/* Color swatches */}
      <div className="flex gap-1 mb-2">
        <div
          className="w-6 h-6 rounded-full"
          style={{ backgroundColor: colors.primary }}
          title="Primary"
        />
        <div
          className="w-6 h-6 rounded-full"
          style={{ backgroundColor: colors.secondary }}
          title="Secondary"
        />
        <div
          className="w-6 h-6 rounded-full"
          style={{ backgroundColor: colors.accent }}
          title="Accent"
        />
      </div>

      {/* Sample button */}
      <div
        className="px-2 py-1 rounded text-xs font-medium text-center mb-1"
        style={{ backgroundColor: colors.primary, color: '#fff' }}
      >
        Button
      </div>

      {/* Theme name */}
      <div
        className="text-xs font-medium text-center"
        style={{ color: colors.base === '#ffffff' || colors.base === '#faf7f5' || colors.base === '#eceff4' || colors.base === '#e4d8b4' || colors.base === '#f0d6e8' ? '#333' : '#fff' }}
      >
        {theme.name}
      </div>
    </button>
  )
}

export const ThemeSelector = ({ currentTheme, onSelectTheme, onClose }: ThemeSelectorProps) => {
  const [filter, setFilter] = useState<'all' | 'light' | 'dark' | 'colorful'>('all')

  const filteredThemes = filter === 'all'
    ? DAISYUI_THEMES
    : DAISYUI_THEMES.filter(t => t.category === filter)

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
      <div className="bg-gray-900 rounded-xl border border-gray-700 shadow-2xl w-full max-w-2xl max-h-[80vh] overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-700">
          <div>
            <h2 className="text-lg font-semibold text-white">Choose Theme</h2>
            <p className="text-sm text-gray-400">Select a color theme for your website</p>
          </div>
          <button
            onClick={onClose}
            className="p-2 text-gray-400 hover:text-white hover:bg-gray-800 rounded-lg transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Filter tabs */}
        <div className="flex gap-2 px-6 py-3 border-b border-gray-800">
          <button
            onClick={() => setFilter('all')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors flex items-center gap-1.5 ${
              filter === 'all' ? 'bg-lime-500 text-white' : 'bg-gray-800 text-gray-400 hover:text-white'
            }`}
          >
            <Palette className="w-4 h-4" />
            All
          </button>
          <button
            onClick={() => setFilter('light')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors flex items-center gap-1.5 ${
              filter === 'light' ? 'bg-lime-500 text-white' : 'bg-gray-800 text-gray-400 hover:text-white'
            }`}
          >
            <Sun className="w-4 h-4" />
            Light
          </button>
          <button
            onClick={() => setFilter('dark')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors flex items-center gap-1.5 ${
              filter === 'dark' ? 'bg-lime-500 text-white' : 'bg-gray-800 text-gray-400 hover:text-white'
            }`}
          >
            <Moon className="w-4 h-4" />
            Dark
          </button>
          <button
            onClick={() => setFilter('colorful')}
            className={`px-3 py-1.5 rounded-lg text-sm font-medium transition-colors flex items-center gap-1.5 ${
              filter === 'colorful' ? 'bg-lime-500 text-white' : 'bg-gray-800 text-gray-400 hover:text-white'
            }`}
          >
            <Palette className="w-4 h-4" />
            Colorful
          </button>
        </div>

        {/* Theme grid */}
        <div className="p-6 overflow-y-auto max-h-[50vh]">
          <div className="grid grid-cols-4 gap-4">
            {filteredThemes.map((theme) => (
              <ThemeCard
                key={theme.id}
                theme={theme}
                isSelected={theme.id === currentTheme}
                onClick={() => {
                  onSelectTheme(theme.id)
                  onClose()
                }}
              />
            ))}
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-gray-700 bg-gray-800/50">
          <p className="text-xs text-gray-500 text-center">
            Themes powered by DaisyUI. Changes apply to all sections.
          </p>
        </div>
      </div>
    </div>
  )
}

export default ThemeSelector
