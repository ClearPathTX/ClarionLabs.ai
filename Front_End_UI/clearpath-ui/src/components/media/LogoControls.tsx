import { Upload, X } from 'lucide-react'
import type { LogoPosition } from './types'

const LOGO_POSITIONS: LogoPosition[] = [
  'top-left', 'top-center', 'top-right',
  'middle-left', 'middle-center', 'middle-right',
  'bottom-left', 'bottom-center', 'bottom-right',
]

export interface LogoControlsProps {
  logoPreview: string | null
  logoPosition: LogoPosition
  logoScale: number
  logoOpacity: number
  fileInputRef: React.RefObject<HTMLInputElement | null>
  onLogoUpload: (e: React.ChangeEvent<HTMLInputElement>) => void
  onRemoveLogo: () => void
  onPositionChange: (p: LogoPosition) => void
  onScaleChange: (v: number) => void
  onOpacityChange: (v: number) => void
}

export const LogoControls = ({
  logoPreview,
  logoPosition,
  logoScale,
  logoOpacity,
  fileInputRef,
  onLogoUpload,
  onRemoveLogo,
  onPositionChange,
  onScaleChange,
  onOpacityChange,
}: LogoControlsProps) => {
  return (
    <div>
      <label className="block text-sm font-semibold text-gray-200 mb-2 flex items-center gap-2">
        <Upload className="w-4 h-4 text-rose-400" />
        Logo (Optional)
        <span className="text-xs text-green-400/80 font-normal">(auto-applied to image)</span>
      </label>
      <p className="text-xs text-gray-500 mb-3">
        Your logo will be automatically placed on the generated image. <span className="text-gray-600">PNG or SVG, max 2 MB.</span>
      </p>
      <div className="flex items-start gap-4">
        <div className="flex flex-col gap-3">
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*"
            onChange={onLogoUpload}
            className="hidden"
          />
          <button
            onClick={() => fileInputRef.current?.click()}
            className="flex items-center gap-2 px-5 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-gray-400 hover:text-white hover:border-rose-500/50 hover:bg-navy-700/60 transition-all duration-300"
          >
            <Upload className="w-4 h-4" />
            Upload Logo
          </button>
          {logoPreview && (
            <div className="flex items-center gap-2 p-2 bg-navy-700/40 rounded-lg border border-navy-600/50">
              <img src={logoPreview} alt="Logo preview" className="h-10 w-auto rounded" />
              <button
                onClick={onRemoveLogo}
                className="p-1.5 text-gray-400 hover:text-red-400 hover:bg-red-500/10 rounded-lg transition-colors"
                title="Remove logo"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          )}
        </div>

        {/* Logo Position Grid - Only show when logo is uploaded */}
        {logoPreview && (
          <div className="flex flex-col gap-2 animate-fadeIn">
            <label className="text-xs text-gray-400">Position</label>
            <div className="grid grid-cols-3 gap-1 w-36 bg-navy-800/50 p-1.5 rounded-lg border border-navy-700/50">
              {LOGO_POSITIONS.map((pos) => {
                const label = pos.split('-').map(w => w[0].toUpperCase()).join('')
                return (
                  <button
                    key={pos}
                    onClick={() => onPositionChange(pos)}
                    title={pos.replace('-', ' ')}
                    className={`py-1.5 rounded text-[10px] font-medium transition-all ${
                      logoPosition === pos
                        ? 'bg-rose-500/30 text-rose-300 border border-rose-500/50'
                        : 'text-gray-500 hover:bg-navy-700/60 hover:text-gray-300 border border-transparent'
                    }`}
                  >
                    {label}
                  </button>
                )
              })}
            </div>
            <span className="text-xs text-gray-500 capitalize">{logoPosition.replace('-', ' ')}</span>

            {/* Logo Size Slider */}
            <div className="mt-3">
              <label className="text-xs text-gray-400 flex justify-between">
                <span>Size</span>
                <span className="text-gray-500">{logoScale}%</span>
              </label>
              <input
                type="range"
                min="5"
                max="40"
                value={logoScale}
                onChange={(e) => onScaleChange(Number(e.target.value))}
                className="w-full h-1.5 mt-1 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-rose-500 focus:outline-none focus:ring-2 focus:ring-rose-500/30 focus:ring-offset-0"
              />
            </div>

            {/* Logo Opacity Slider */}
            <div className="mt-2">
              <label className="text-xs text-gray-400 flex justify-between">
                <span>Opacity</span>
                <span className="text-gray-500">{logoOpacity}%</span>
              </label>
              <input
                type="range"
                min="20"
                max="100"
                value={logoOpacity}
                onChange={(e) => onOpacityChange(Number(e.target.value))}
                className="w-full h-1.5 mt-1 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-rose-500 focus:outline-none focus:ring-2 focus:ring-rose-500/30 focus:ring-offset-0"
              />
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
