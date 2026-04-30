import {
  Type, ChevronDown, Move,
  AlignLeft, AlignCenter, AlignRight,
} from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import type { TextPosition, TextAlignment, TextAnimation, FontFamily } from './types'

const TEXT_ANIMATIONS: { id: TextAnimation; label: string }[] = [
  { id: 'none', label: 'None' },
  { id: 'fade', label: 'Fade In' },
  { id: 'slide', label: 'Slide Up' },
  { id: 'typewriter', label: 'Typewriter' },
]

const FONT_FAMILIES: { id: FontFamily; label: string }[] = [
  { id: 'default', label: 'Default (System)' },
  { id: 'inter', label: 'Inter' },
  { id: 'roboto', label: 'Roboto' },
  { id: 'montserrat', label: 'Montserrat' },
  { id: 'playfair', label: 'Playfair Display' },
]

export interface TextOverlayControlsProps {
  overlayText: string
  ctaText: string
  textPosition: TextPosition
  textAlignment: TextAlignment
  textAnimation: TextAnimation
  showAdvanced: boolean
  headlineColor: string
  ctaTextColor: string
  ctaBgColor: string
  ctaPadding: number
  headlineFontSize: number
  ctaFontSize: number
  fontFamily: FontFamily
  textShadow: boolean
  textOutline: boolean
  textOutlineColor: string
  onOverlayTextChange: (v: string) => void
  onCtaTextChange: (v: string) => void
  onTextPositionChange: (v: TextPosition) => void
  onTextAlignmentChange: (v: TextAlignment) => void
  onTextAnimationChange: (v: TextAnimation) => void
  onToggleAdvanced: () => void
  onHeadlineColorChange: (v: string) => void
  onCtaTextColorChange: (v: string) => void
  onCtaBgColorChange: (v: string) => void
  onCtaPaddingChange: (v: number) => void
  onHeadlineFontSizeChange: (v: number) => void
  onCtaFontSizeChange: (v: number) => void
  onFontFamilyChange: (v: FontFamily) => void
  onTextShadowChange: (v: boolean) => void
  onTextOutlineChange: (v: boolean) => void
  onTextOutlineColorChange: (v: string) => void
}

export const TextOverlayControls = ({
  overlayText,
  ctaText,
  textPosition,
  textAlignment,
  textAnimation,
  showAdvanced,
  headlineColor,
  ctaTextColor,
  ctaBgColor,
  ctaPadding,
  headlineFontSize,
  ctaFontSize,
  fontFamily,
  textShadow,
  textOutline,
  textOutlineColor,
  onOverlayTextChange,
  onCtaTextChange,
  onTextPositionChange,
  onTextAlignmentChange,
  onTextAnimationChange,
  onToggleAdvanced,
  onHeadlineColorChange,
  onCtaTextColorChange,
  onCtaBgColorChange,
  onCtaPaddingChange,
  onHeadlineFontSizeChange,
  onCtaFontSizeChange,
  onFontFamilyChange,
  onTextShadowChange,
  onTextOutlineChange,
  onTextOutlineColorChange,
}: TextOverlayControlsProps) => {
  return (
    <div>
      <div className="flex items-center justify-between mb-3">
        <label className="text-sm font-semibold text-gray-200 flex items-center gap-2">
          <Type className="w-4 h-4 text-rose-400" />
          Text Overlays
          <span className="text-xs text-green-400/80 font-normal">(auto-applied to image)</span>
        </label>
        <button
          onClick={onToggleAdvanced}
          className="text-xs text-rose-400 hover:text-rose-300 flex items-center gap-1 transition-colors"
        >
          Advanced
          <ChevronDown className={`w-3 h-3 transition-transform ${showAdvanced ? 'rotate-180' : ''}`} />
        </button>
      </div>

      <p className="text-xs text-gray-500 mb-3">
        Your text will be automatically added to the generated image with professional styling.
      </p>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="block text-xs text-gray-400 mb-2">Hook / Headline</label>
          <input
            type="text"
            value={overlayText}
            onChange={(e) => onOverlayTextChange(e.target.value.slice(0, 500))}
            placeholder="Your journey starts here"
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 focus:ring-2 focus:ring-rose-500/20 transition-all duration-300 hover:border-navy-500"
          />
          <p className={`text-xs mt-1 text-right ${overlayText.length > 40 ? 'text-amber-400' : 'text-gray-600'}`}>{overlayText.length}/500</p>
        </div>
        <div>
          <label className="block text-xs text-gray-400 mb-2">Call to Action</label>
          <input
            type="text"
            value={ctaText}
            onChange={(e) => onCtaTextChange(e.target.value.slice(0, 100))}
            placeholder="Call Now"
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 focus:ring-2 focus:ring-rose-500/20 transition-all duration-300 hover:border-navy-500"
          />
          <p className={`text-xs mt-1 text-right ${ctaText.length > 30 ? 'text-amber-400' : 'text-gray-600'}`}>{ctaText.length}/100</p>
        </div>
      </div>

      {/* Advanced Text Controls */}
      {showAdvanced && (
        <div className="mt-4 p-4 bg-navy-700/40 rounded-xl border border-navy-600/40 space-y-4 animate-fadeIn">
          {/* Text Position */}
          <div>
            <label className="block text-xs text-gray-400 mb-2 flex items-center gap-2">
              <Move className="w-3 h-3" />
              Position
            </label>
            <div className="flex gap-2">
              {(['top', 'center', 'bottom'] as TextPosition[]).map((pos) => (
                <button
                  key={pos}
                  onClick={() => onTextPositionChange(pos)}
                  className={`flex-1 py-2 px-3 rounded-lg border transition-all ${
                    textPosition === pos
                      ? 'border-rose-500 bg-rose-500/20 text-white'
                      : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                  }`}
                >
                  <span className="text-xs font-medium capitalize">{pos}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Text Alignment */}
          <div>
            <label className="block text-xs text-gray-400 mb-2">Alignment</label>
            <div className="flex gap-2">
              <button
                onClick={() => onTextAlignmentChange('left')}
                className={`flex-1 py-2 px-3 rounded-lg border transition-all flex items-center justify-center ${
                  textAlignment === 'left'
                    ? 'border-rose-500 bg-rose-500/20 text-white'
                    : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                }`}
              >
                <AlignLeft className="w-4 h-4" />
              </button>
              <button
                onClick={() => onTextAlignmentChange('center')}
                className={`flex-1 py-2 px-3 rounded-lg border transition-all flex items-center justify-center ${
                  textAlignment === 'center'
                    ? 'border-rose-500 bg-rose-500/20 text-white'
                    : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                }`}
              >
                <AlignCenter className="w-4 h-4" />
              </button>
              <button
                onClick={() => onTextAlignmentChange('right')}
                className={`flex-1 py-2 px-3 rounded-lg border transition-all flex items-center justify-center ${
                  textAlignment === 'right'
                    ? 'border-rose-500 bg-rose-500/20 text-white'
                    : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                }`}
              >
                <AlignRight className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Font Family */}
          <div className="pt-2 border-t border-navy-600/50">
            <label className="block text-xs text-gray-400 mb-2">Font Family</label>
            <Select
              value={fontFamily}
              onValueChange={(val) => onFontFamilyChange(val as FontFamily)}
            >
              <SelectTrigger className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white focus:outline-none focus:border-rose-500/50 cursor-pointer">
                <SelectValue placeholder="Select font" />
              </SelectTrigger>
              <SelectContent>
                {FONT_FAMILIES.map((font) => (
                  <SelectItem key={font.id} value={font.id}>{font.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* Font Size Sliders */}
          <div className="grid grid-cols-2 gap-4">
            {/* Headline Font Size */}
            <div>
              <label className="block text-xs text-gray-400 mb-2">
                Headline Size: <span className="text-white font-medium">{headlineFontSize}px</span>
              </label>
              <input
                type="range"
                min="24"
                max="120"
                value={headlineFontSize}
                onChange={(e) => onHeadlineFontSizeChange(parseInt(e.target.value))}
                className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
              />
            </div>

            {/* CTA Font Size */}
            <div>
              <label className="block text-xs text-gray-400 mb-2">
                CTA Size: <span className="text-white font-medium">{ctaFontSize}px</span>
              </label>
              <input
                type="range"
                min="16"
                max="80"
                value={ctaFontSize}
                onChange={(e) => onCtaFontSizeChange(parseInt(e.target.value))}
                className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
              />
            </div>
          </div>

          {/* Text Effects */}
          <div className="flex items-center gap-6">
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={textShadow}
                onChange={(e) => onTextShadowChange(e.target.checked)}
                className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30 cursor-pointer"
              />
              <span className="text-xs text-gray-400">Text Shadow</span>
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={textOutline}
                onChange={(e) => onTextOutlineChange(e.target.checked)}
                className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30 cursor-pointer"
              />
              <span className="text-xs text-gray-400">Text Outline</span>
            </label>
            {textOutline && (
              <div className="flex items-center gap-2">
                <input
                  type="color"
                  value={textOutlineColor}
                  onChange={(e) => onTextOutlineColorChange(e.target.value)}
                  className="w-6 h-6 rounded cursor-pointer border border-navy-500"
                />
                <span className="text-xs text-gray-500">{textOutlineColor}</span>
              </div>
            )}
          </div>

          {/* Text Animation */}
          <div>
            <label className="block text-xs text-gray-400 mb-2">Animation</label>
            <div className="flex gap-2">
              {TEXT_ANIMATIONS.map((anim) => (
                <button
                  key={anim.id}
                  onClick={() => onTextAnimationChange(anim.id)}
                  className={`flex-1 py-2 px-3 rounded-lg border transition-all ${
                    textAnimation === anim.id
                      ? 'border-rose-500 bg-rose-500/20 text-white'
                      : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                  }`}
                >
                  <span className="text-xs font-medium">{anim.label}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Text Colors */}
          <div className="grid grid-cols-2 gap-4 pt-2 border-t border-navy-600/50">
            {/* Headline Color */}
            <div>
              <label className="block text-xs text-gray-400 mb-2">Headline Color</label>
              <div className="flex items-center gap-2">
                <input
                  type="color"
                  value={headlineColor || '#FFFFFF'}
                  onChange={(e) => onHeadlineColorChange(e.target.value)}
                  className="w-8 h-8 rounded cursor-pointer border border-navy-500"
                />
                <input
                  type="text"
                  value={headlineColor || ''}
                  onChange={(e) => onHeadlineColorChange(e.target.value)}
                  placeholder="Auto"
                  className="flex-1 px-2 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded text-xs text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50"
                />
                {headlineColor && (
                  <button
                    onClick={() => onHeadlineColorChange('')}
                    className="text-xs text-gray-500 hover:text-rose-400"
                    title="Reset to auto"
                  >
                    Auto
                  </button>
                )}
              </div>
            </div>

            {/* CTA Text Color */}
            <div>
              <label className="block text-xs text-gray-400 mb-2">CTA Text Color</label>
              <div className="flex items-center gap-2">
                <input
                  type="color"
                  value={ctaTextColor}
                  onChange={(e) => onCtaTextColorChange(e.target.value)}
                  className="w-8 h-8 rounded cursor-pointer border border-navy-500"
                />
                <input
                  type="text"
                  value={ctaTextColor}
                  onChange={(e) => onCtaTextColorChange(e.target.value)}
                  placeholder="#FFFFFF"
                  className="flex-1 px-2 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded text-xs text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50"
                />
              </div>
            </div>

            {/* CTA Button Background Color */}
            <div>
              <label className="block text-xs text-gray-400 mb-2">CTA Button Color</label>
              <div className="flex items-center gap-2">
                <input
                  type="color"
                  value={ctaBgColor}
                  onChange={(e) => onCtaBgColorChange(e.target.value)}
                  className="w-8 h-8 rounded cursor-pointer border border-navy-500"
                />
                <input
                  type="text"
                  value={ctaBgColor}
                  onChange={(e) => onCtaBgColorChange(e.target.value)}
                  placeholder="#06b6d4"
                  className="flex-1 px-2 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded text-xs text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50"
                />
              </div>
            </div>
          </div>

          {/* CTA Button Padding/Size */}
          <div className="pt-2 border-t border-navy-600/50">
            <label className="block text-xs text-gray-400 mb-2">
              CTA Button Size: <span className="text-white font-medium">{ctaPadding}px padding</span>
            </label>
            <input
              type="range"
              min="10"
              max="40"
              value={ctaPadding}
              onChange={(e) => onCtaPaddingChange(parseInt(e.target.value))}
              className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
            />
            <div className="flex justify-between text-xs text-gray-500 mt-1">
              <span>Small</span>
              <span>Large</span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
