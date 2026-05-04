import { Palette } from 'lucide-react'
import type { ColorPalette } from './types'

const COLOR_PALETTES: ColorPalette[] = [
  { id: 'ocean', name: 'Ocean', primary: '#0ea5e9', secondary: '#0284c7', accent: '#38bdf8' },
  { id: 'sunset', name: 'Sunset', primary: '#f97316', secondary: '#ea580c', accent: '#fb923c' },
  { id: 'forest', name: 'Forest', primary: '#22c55e', secondary: '#16a34a', accent: '#4ade80' },
  { id: 'lavender', name: 'Lavender', primary: '#a855f7', secondary: '#9333ea', accent: '#c084fc' },
  { id: 'coral', name: 'Coral', primary: '#f43f5e', secondary: '#e11d48', accent: '#fb7185' },
  { id: 'gold', name: 'Gold', primary: '#eab308', secondary: '#ca8a04', accent: '#facc15' },
  { id: 'neutral', name: 'Neutral', primary: '#6b7280', secondary: '#4b5563', accent: '#9ca3af' },
  { id: 'brand', name: 'Custom', primary: '#06b6d4', secondary: '#0891b2', accent: '#22d3ee' },
]

export interface ColorPalettePickerProps {
  colorPalette: ColorPalette
  customColor: string
  onPaletteChange: (p: ColorPalette) => void
  onCustomColorChange: (color: string) => void
}

export const ColorPalettePicker = ({
  colorPalette,
  customColor,
  onPaletteChange,
  onCustomColorChange,
}: ColorPalettePickerProps) => {
  return (
    <div>
      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
        <Palette className="w-4 h-4 text-rose-400" />
        Color Palette
      </label>
      <div className="flex flex-wrap gap-3">
        {COLOR_PALETTES.map((palette) => (
          <button
            key={palette.id}
            onClick={() => onPaletteChange(palette)}
            className={`group relative flex items-center gap-2 px-4 py-3 rounded-xl border-2 transition-all duration-300 ${
              colorPalette.id === palette.id
                ? 'border-rose-500 bg-gradient-to-r from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50'
            }`}
          >
            <div className="flex -space-x-1">
              <div className="w-6 h-6 rounded-full border-2 border-navy-800" style={{ backgroundColor: palette.primary }}></div>
              <div className="w-6 h-6 rounded-full border-2 border-navy-800" style={{ backgroundColor: palette.secondary }}></div>
              <div className="w-6 h-6 rounded-full border-2 border-navy-800" style={{ backgroundColor: palette.accent }}></div>
            </div>
            <span className={`text-sm font-medium ${colorPalette.id === palette.id ? 'text-white' : 'text-gray-400'}`}>{palette.name}</span>
          </button>
        ))}
      </div>
      {/* Custom color picker for Custom palette */}
      {colorPalette.id === 'brand' ? (
        <div className="mt-3 flex items-center gap-3 p-3 bg-navy-700/40 rounded-xl border border-navy-600/50 hover:border-navy-500 transition-colors animate-fadeIn">
          <label className="text-sm text-gray-400">Pick your color:</label>
          <input
            type="color"
            value={customColor}
            onChange={(e) => onCustomColorChange(e.target.value)}
            className="w-10 h-10 rounded-lg cursor-pointer border-2 border-navy-500 focus:ring-2 focus:ring-rose-500/30"
          />
          <span className="text-sm text-gray-300 font-mono">{customColor}</span>
        </div>
      ) : (
        <p className="mt-2 text-xs text-gray-600">Select "Custom" to pick your own brand color.</p>
      )}
    </div>
  )
}
