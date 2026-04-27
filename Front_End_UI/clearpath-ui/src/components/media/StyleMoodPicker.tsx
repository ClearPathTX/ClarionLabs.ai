import type { ReactElement } from 'react'
import {
  Film, LayoutTemplate, Heart, Moon, Flame, Leaf,
  Sun, Zap, Building2, Lightbulb, Palette
} from 'lucide-react'
import type { StylePreset, MoodTone } from './types'

interface StylePresetItem {
  id: StylePreset
  label: string
  description: string
  icon: React.ReactNode
}

interface MoodToneItem {
  id: MoodTone
  label: string
  icon: ReactElement
}

const STYLE_PRESETS: StylePresetItem[] = [
  { id: 'cinematic', label: 'Cinematic', description: 'Film-quality visuals', icon: <Film className="w-4 h-4" /> },
  { id: 'corporate', label: 'Corporate', description: 'Professional & clean', icon: <LayoutTemplate className="w-4 h-4" /> },
  { id: 'emotional', label: 'Emotional', description: 'Heartfelt & touching', icon: <Heart className="w-4 h-4" /> },
  { id: 'minimal', label: 'Minimal', description: 'Simple & elegant', icon: <Moon className="w-4 h-4" /> },
  { id: 'bold', label: 'Bold', description: 'Vibrant & energetic', icon: <Flame className="w-4 h-4" /> },
  { id: 'nature', label: 'Nature', description: 'Organic & serene', icon: <Leaf className="w-4 h-4" /> },
]

const MOOD_TONES: MoodToneItem[] = [
  { id: 'hopeful', label: 'Hopeful', icon: <Sun className="w-4 h-4" /> },
  { id: 'urgent', label: 'Urgent', icon: <Zap className="w-4 h-4" /> },
  { id: 'calm', label: 'Calm', icon: <Heart className="w-4 h-4" /> },
  { id: 'professional', label: 'Professional', icon: <Building2 className="w-4 h-4" /> },
  { id: 'warm', label: 'Warm', icon: <Flame className="w-4 h-4" /> },
  { id: 'inspiring', label: 'Inspiring', icon: <Lightbulb className="w-4 h-4" /> },
]

export interface StyleMoodPickerProps {
  stylePreset: StylePreset
  moodTone: MoodTone
  recommendedStyle?: string | null
  recommendedMood?: string | null
  onStyleChange: (s: StylePreset) => void
  onMoodChange: (m: MoodTone) => void
}

export const StyleMoodPicker = ({
  stylePreset,
  moodTone,
  recommendedStyle,
  recommendedMood,
  onStyleChange,
  onMoodChange,
}: StyleMoodPickerProps) => {
  return (
    <>
      {/* Style Presets */}
      <div>
        <label className="block text-sm font-semibold text-gray-200 mb-2 flex items-center gap-2">
          <Palette className="w-4 h-4 text-rose-400" />
          Style Preset
        </label>
        <p className="text-xs text-gray-500 mb-3">Defines the visual treatment of your creative.</p>
        <div className="grid grid-cols-3 gap-3">
          {STYLE_PRESETS.map((preset) => {
            const isRecommended = recommendedStyle === preset.id
            return (
              <button
                key={preset.id}
                onClick={() => onStyleChange(preset.id)}
                className={`group relative p-4 rounded-xl border-2 transition-all duration-300 ${
                  stylePreset === preset.id
                    ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                    : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50 hover:bg-navy-700/50'
                }`}
              >
                {isRecommended && (
                  <span className="absolute -top-2 -right-2 text-[9px] px-1.5 py-0.5 bg-emerald-500 text-white rounded-full font-bold shadow-lg">AI</span>
                )}
                <div className={`flex items-center gap-2 mb-1 ${stylePreset === preset.id ? 'text-rose-400' : 'text-gray-400 group-hover:text-rose-400'}`}>
                  {preset.icon}
                  <span className={`text-sm font-bold ${stylePreset === preset.id ? 'text-white' : 'text-gray-300'}`}>{preset.label}</span>
                </div>
                <p className="text-xs text-gray-500">{preset.description}</p>
              </button>
            )
          })}
        </div>
      </div>

      {/* Mood/Tone Selector */}
      <div>
        <label className="block text-sm font-semibold text-gray-200 mb-2 flex items-center gap-2">
          <Sun className="w-4 h-4 text-rose-400" />
          Mood / Tone
        </label>
        <p className="text-xs text-gray-500 mb-3">Sets the emotional tone of the creative.</p>
        <div className="flex flex-wrap gap-2">
          {MOOD_TONES.map((mood) => {
            const isRecommended = recommendedMood === mood.id
            return (
              <button
                key={mood.id}
                onClick={() => onMoodChange(mood.id)}
                className={`relative px-4 py-2.5 rounded-full border-2 transition-all duration-300 flex items-center gap-2 ${
                  moodTone === mood.id
                    ? 'border-rose-500 bg-gradient-to-r from-rose-500/20 to-pink-500/20 text-white shadow-lg shadow-rose-500/20'
                    : 'border-navy-600 bg-navy-700/30 text-gray-400 hover:border-rose-500/50 hover:text-white'
                }`}
              >
                {isRecommended && (
                  <span className="absolute -top-1.5 -right-1.5 text-[9px] px-1.5 py-0.5 bg-emerald-500 text-white rounded-full font-bold shadow-lg">AI</span>
                )}
                <span>{mood.icon}</span>
                <span className="text-sm font-medium">{mood.label}</span>
              </button>
            )
          })}
        </div>
      </div>
    </>
  )
}
