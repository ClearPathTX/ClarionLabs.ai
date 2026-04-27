import { Cpu, AlertTriangle } from 'lucide-react'
import type { MediaType, Capabilities } from './types'

export interface ModelSelectorProps {
  mediaType: MediaType
  selectedModel: string
  capabilities: Capabilities | null
  onModelChange: (model: string) => void
}

export const ModelSelector = ({
  mediaType,
  selectedModel,
  capabilities,
  onModelChange,
}: ModelSelectorProps) => {
  if (!capabilities) return (
    <div className="animate-fadeIn">
      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
        <Cpu className="w-4 h-4 text-rose-400" />
        AI Model
      </label>
      <div className="flex items-center gap-3 p-4 bg-navy-700/30 rounded-xl border border-navy-600/50">
        <AlertTriangle className="w-5 h-5 text-amber-400 flex-shrink-0" />
        <div>
          <p className="text-sm text-gray-300">Using default model</p>
          <p className="text-xs text-gray-500">Model picker unavailable — generation will use GPT Image (images) or Google Veo (videos).</p>
        </div>
      </div>
    </div>
  )

  const models = mediaType === 'image' ? capabilities.image_models : capabilities.video_models

  return (
    <div className="animate-fadeIn">
      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
        <Cpu className="w-4 h-4 text-rose-400" />
        AI Model
      </label>
      <div className="grid grid-cols-2 gap-3">
        {Object.entries(models)
          .filter(([, m]) => m.available)
          .map(([key, m]) => {
            const isActive = selectedModel === key || (!selectedModel && m.default)
            return (
              <button
                key={key}
                onClick={() => onModelChange(selectedModel === key ? '' : key)}
                className={`group relative text-left p-4 rounded-xl border-2 transition-all duration-300 ${
                  isActive
                    ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                    : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50 hover:bg-navy-700/50'
                }`}
              >
                <div className={`absolute inset-0 rounded-xl bg-gradient-to-br from-rose-500/20 to-pink-500/20 opacity-0 group-hover:opacity-100 transition-opacity duration-300 ${isActive ? 'opacity-100' : ''}`} />
                <div className="relative">
                  <div className="flex items-center justify-between mb-1">
                    <span className={`text-sm font-bold ${isActive ? 'text-white' : 'text-gray-300'}`}>
                      {m.label}
                    </span>
                    {m.speed && (
                      <span className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${
                        m.speed === 'instant' ? 'bg-green-500/20 text-green-300'
                        : m.speed === 'fast' ? 'bg-blue-500/20 text-blue-300'
                        : 'bg-gray-500/20 text-gray-400'
                      }`}>{m.speed}</span>
                    )}
                  </div>
                  <p className={`text-xs leading-snug ${isActive ? 'text-rose-200/80' : 'text-gray-500'}`}>{m.description}</p>
                  {m.default && !selectedModel && (
                    <span className="mt-2 inline-block text-[10px] bg-rose-500/30 text-rose-300 px-2 py-0.5 rounded-full font-semibold">default</span>
                  )}
                </div>
              </button>
            )
          })}
      </div>
    </div>
  )
}
