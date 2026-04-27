import type { ReactElement } from 'react'
import { Smartphone, Film, Columns, Layers, LayoutTemplate } from 'lucide-react'
import type { Placement, MediaType, ImageSize } from './types'

interface MetaPlacementOption {
  id: Placement
  label: string
  subtitle: string
  ratio: string
  size: ImageSize
  icon: ReactElement
}

const META_PLACEMENTS: MetaPlacementOption[] = [
  { id: 'feed', label: 'Feed', subtitle: 'Facebook / Instagram', ratio: '1:1', size: '1024x1024', icon: <Smartphone className="w-5 h-5" /> },
  { id: 'stories_reels', label: 'Stories / Reels', subtitle: 'Full-screen vertical', ratio: '9:16', size: '1024x1792', icon: <Film className="w-5 h-5" /> },
  { id: 'right_column', label: 'Right Column', subtitle: 'Marketplace / Sidebar', ratio: '1.91:1', size: '1792x1024', icon: <Columns className="w-5 h-5" /> },
  { id: 'carousel', label: 'Carousel', subtitle: 'Multi-card swipe', ratio: '1:1', size: '1024x1024', icon: <Layers className="w-5 h-5" /> },
]

export interface PlacementPickerProps {
  placement: Placement
  mediaType: MediaType
  onPlacementChange: (p: Placement) => void
}

export const PlacementPicker = ({
  placement,
  mediaType,
  onPlacementChange,
}: PlacementPickerProps) => {
  return (
    <div>
      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
        <LayoutTemplate className="w-4 h-4 text-rose-400" />
        Meta Placement
      </label>
      <div className="grid grid-cols-2 gap-3">
        {META_PLACEMENTS.map((p) => {
          const disabled = mediaType === 'video' && p.id === 'right_column'
          return (
            <button
              key={p.id}
              onClick={() => !disabled && onPlacementChange(p.id)}
              disabled={disabled}
              title={disabled ? 'Video is not supported for Right Column placement' : undefined}
              className={`group relative p-4 rounded-xl border-2 transition-all duration-300 ${
                disabled
                  ? 'border-navy-700 bg-navy-800/40 opacity-30 grayscale cursor-not-allowed'
                  : placement === p.id
                    ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                    : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50 hover:bg-navy-700/50'
              }`}
            >
              <div className={`flex items-center gap-2 mb-1 ${placement === p.id && !disabled ? 'text-rose-400' : 'text-gray-400 group-hover:text-rose-400'}`}>
                {p.icon}
                <span className={`text-sm font-bold ${placement === p.id && !disabled ? 'text-white' : 'text-gray-300'}`}>{p.label}</span>
              </div>
              <p className="text-xs text-gray-500">{disabled ? 'Images only — switch to Image mode' : p.subtitle}</p>
              <div className="flex items-center gap-1.5 mt-1.5">
                <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
                  placement === p.id && !disabled ? 'bg-rose-500/20 text-rose-300' : 'bg-navy-600/50 text-gray-500'
                }`}>{p.ratio}</span>
                <span className="text-[10px] text-gray-600">{p.size.replace('x', ' x ')}</span>
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}
