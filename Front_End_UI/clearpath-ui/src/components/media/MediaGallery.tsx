import {
  Eye, GalleryHorizontalEnd, Trash2, Music,
  Loader2, X, LayoutTemplate, ImageIcon,
  Download, Scissors, Wand2, ChevronDown,
  RefreshCw,
} from 'lucide-react'
import { Button } from '../ui/Button'
import type {
  GeneratedMedia,
  RightPanelTab,
  PreviewMode,
  Placement,
  Capabilities,
} from './types'

export interface MediaGalleryProps {
  generatedMedia: GeneratedMedia[]
  rightPanelTab: RightPanelTab
  previewMode: PreviewMode
  placement: Placement
  capabilities: Capabilities | null
  primaryText: string
  overlayText: string
  ctaText: string
  audioOpen: boolean
  generationStep: string | null
  onRightPanelTabChange: (tab: RightPanelTab) => void
  onPreviewModeChange: (mode: PreviewMode) => void
  onDownload: (media: GeneratedMedia) => void
  onRetry: (media: GeneratedMedia) => void
  onClearGallery: () => void
  onEditVideo: (media: GeneratedMedia) => void
  onEditImage: (media: GeneratedMedia) => void
  onDelete: (media: GeneratedMedia) => void
  onAudioOpen: () => void
  resolveMediaUrl: (url: string) => string
}

export const MediaGallery = ({
  generatedMedia,
  rightPanelTab,
  previewMode: _previewMode,
  placement,
  capabilities,
  primaryText,
  overlayText,
  ctaText,
  generationStep,
  onRightPanelTabChange,
  onPreviewModeChange: _onPreviewModeChange,
  onDownload,
  onRetry,
  onClearGallery,
  onEditVideo,
  onEditImage,
  onDelete,
  onAudioOpen,
  resolveMediaUrl,
}: MediaGalleryProps) => {
  // Aspect ratio class for feed media area based on placement
  const feedAspectClass =
    placement === 'right_column' ? 'aspect-[1.91/1]'
    : placement === 'stories_reels' ? 'aspect-[9/16]'
    : 'aspect-square' // feed + carousel = 1:1

  return (
    <div className="w-[420px] border-l border-white/[0.06] bg-navy-900/70 backdrop-blur-2xl flex-shrink-0 flex flex-col overflow-hidden">
      {/* Tab Header */}
      <div className="px-4 py-3 border-b border-white/[0.06]">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center bg-white/[0.04] rounded-full p-0.5 border border-white/[0.08]">
            <button
              onClick={() => onRightPanelTabChange('preview')}
              className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[11px] font-semibold tracking-wide transition-all duration-300 ${
                rightPanelTab === 'preview'
                  ? 'bg-gradient-to-r from-rose-500 to-pink-600 text-white shadow-lg shadow-rose-500/25'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              <Eye className="w-3 h-3" />
              Preview
            </button>
            <button
              onClick={() => onRightPanelTabChange('gallery')}
              className={`flex items-center gap-1.5 px-3.5 py-1.5 rounded-full text-[11px] font-semibold tracking-wide transition-all duration-300 ${
                rightPanelTab === 'gallery'
                  ? 'bg-gradient-to-r from-rose-500 to-pink-600 text-white shadow-lg shadow-rose-500/25'
                  : 'text-gray-500 hover:text-gray-300'
              }`}
            >
              <GalleryHorizontalEnd className="w-3 h-3" />
              Gallery
              {generatedMedia.length > 0 && (
                <span className="text-[9px] bg-rose-500/20 text-rose-300 px-1.5 py-0.5 rounded-full font-bold">{generatedMedia.length}</span>
              )}
            </button>
          </div>
          <div className="flex items-center gap-2">
            {capabilities?.audio_tools && (
              <button onClick={onAudioOpen} className="text-xs text-gray-500 hover:text-green-400 transition-colors" title="AI Audio Generator">
                <Music className="w-4 h-4" />
              </button>
            )}
            {generatedMedia.length > 0 && (
              <button onClick={onClearGallery} className="text-xs text-gray-500 hover:text-red-400 transition-colors" title="Clear gallery">
                <Trash2 className="w-4 h-4" />
              </button>
            )}
          </div>
        </div>

        {/* Placement indicator (only in preview tab) */}
        {rightPanelTab === 'preview' && (
          <div className="flex items-center gap-2">
            <span className="text-[10px] text-gray-500 uppercase tracking-wider font-semibold">Preview:</span>
            <span className="text-[10px] bg-rose-500/20 text-rose-300 px-2 py-0.5 rounded-full font-medium">
              {placement === 'stories_reels' ? 'Stories / Reels' : placement === 'right_column' ? 'Right Column' : placement === 'carousel' ? 'Carousel' : 'Feed'}
            </span>
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 sleek-scrollbar">
        {/* ===== AD PREVIEW TAB ===== */}
        {rightPanelTab === 'preview' && (() => {
          const latestMedia = generatedMedia.find(m => m.status === 'complete')
          const displayPrimaryText = primaryText || latestMedia?.primary_text || ''
          const displayHeadline = overlayText || ''
          const displayCta = ctaText || 'Learn More'

          const renderMedia = (className: string) => (
            latestMedia?.type === 'video' ? (
              <video src={resolveMediaUrl(latestMedia.url)} autoPlay muted loop playsInline className={className} />
            ) : latestMedia?.url ? (
              <img src={resolveMediaUrl(latestMedia.url)} alt="Ad preview" className={className} />
            ) : (
              <div className={`${className} flex items-center justify-center bg-gradient-to-br from-gray-100 to-gray-200`}>
                <div className="text-center">
                  <ImageIcon className="w-10 h-10 text-gray-300 mx-auto mb-2" />
                  <p className="text-xs text-gray-400">Generate an ad to preview</p>
                </div>
              </div>
            )
          )

          // ─── STORIES / REELS PREVIEW ───
          if (placement === 'stories_reels') {
            return (
              <div className="flex justify-center animate-fadeIn">
                <div className="w-64 rounded-2xl overflow-hidden bg-black shadow-2xl border border-navy-700/30" style={{ aspectRatio: '9/16' }}>
                  <div className="relative z-10 px-3 pt-4 pb-2">
                    <div className="w-full h-0.5 bg-white/30 rounded-full mb-3">
                      <div className="w-1/3 h-full bg-white rounded-full" />
                    </div>
                    <div className="flex items-center gap-2">
                      <div className="w-7 h-7 bg-gradient-to-br from-pink-500 to-purple-600 rounded-full border-2 border-white" />
                      <span className="text-white text-xs font-medium">your_page</span>
                      <span className="text-white/60 text-xs">Sponsored</span>
                    </div>
                  </div>
                  <div className="flex-1 relative" style={{ height: 'calc(100% - 120px)' }}>
                    {renderMedia("absolute inset-0 w-full h-full object-cover")}
                  </div>
                  <div className="relative z-10 px-4 py-3 bg-gradient-to-t from-black/90 to-transparent">
                    <div className="flex flex-col items-center gap-1">
                      <ChevronDown className="w-5 h-5 text-white/80 rotate-180" />
                      <span className="text-white text-xs font-medium">{displayCta}</span>
                    </div>
                  </div>
                </div>
              </div>
            )
          }

          // ─── RIGHT COLUMN PREVIEW ───
          if (placement === 'right_column') {
            return (
              <div className="bg-white/95 backdrop-blur-sm rounded-2xl overflow-hidden shadow-xl border border-gray-200/50 animate-fadeIn">
                <div className="flex gap-3 p-3">
                  <div className="w-32 flex-shrink-0 aspect-[1.91/1] bg-gray-100 rounded-xl overflow-hidden">
                    {renderMedia("w-full h-full object-cover")}
                  </div>
                  <div className="flex-1 min-w-0 flex flex-col justify-between py-0.5">
                    <div>
                      <p className="text-xs font-semibold text-gray-900 line-clamp-2 leading-tight">
                        {displayHeadline || <span className="text-gray-400">Headline</span>}
                      </p>
                      <p className="text-[10px] text-gray-500 mt-0.5 truncate">Sponsored</p>
                    </div>
                    <button className="self-start mt-1.5 px-3 py-1 bg-[#1877F2] hover:bg-[#1565C0] rounded-md text-[10px] font-semibold text-white transition-colors">
                      {displayCta}
                    </button>
                  </div>
                </div>
              </div>
            )
          }

          // ─── FEED / CAROUSEL PREVIEW (default) ───
          return (
            <div className="bg-white/95 backdrop-blur-sm rounded-2xl overflow-hidden shadow-xl border border-gray-200/50 animate-fadeIn">
              {/* Facebook-style header */}
              <div className="flex items-center gap-2.5 px-3 py-2.5">
                <div className="w-9 h-9 bg-gradient-to-br from-[#1877F2] to-[#1565C0] rounded-full flex items-center justify-center shadow-md">
                  <span className="text-white text-xs font-bold">Ad</span>
                </div>
                <div className="flex-1 min-w-0">
                  <p className="text-[13px] font-semibold text-gray-900 truncate">Your Page</p>
                  <p className="text-[11px] text-gray-500">Sponsored</p>
                </div>
              </div>

              {/* Primary text */}
              <div className="px-3 pb-2">
                <p className="text-[13px] text-gray-800 leading-relaxed">
                  {displayPrimaryText || <span className="text-gray-400 italic">Primary text will appear here...</span>}
                </p>
              </div>

              {/* Image/Video — aspect ratio follows placement */}
              <div className={`w-full ${feedAspectClass} bg-gray-100 relative`}>
                {renderMedia("w-full h-full object-cover")}
              </div>

              {/* Headline + CTA row */}
              <div className="px-3 py-2.5 bg-gray-50/80 border-t border-gray-200/60">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex-1 min-w-0">
                    <p className="text-[13px] font-semibold text-gray-900 truncate">
                      {displayHeadline || <span className="text-gray-400">Headline</span>}
                    </p>
                  </div>
                  <button className="flex-shrink-0 px-4 py-1.5 bg-[#1877F2] hover:bg-[#1565C0] rounded-md text-[13px] font-semibold text-white transition-colors shadow-sm">
                    {displayCta}
                  </button>
                </div>
              </div>

              {/* Reactions bar */}
              <div className="px-3 py-2 border-t border-gray-100 flex items-center justify-between text-xs text-gray-500">
                <span>Like</span>
                <span>Comment</span>
                <span>Share</span>
              </div>
            </div>
          )
        })()}

        {/* ===== GALLERY TAB ===== */}
        {rightPanelTab === 'gallery' && (
          <>
            {generatedMedia.length === 0 ? (
              <div className="text-center py-16 animate-fadeIn">
                <div className="w-16 h-16 mx-auto rounded-2xl bg-gradient-to-br from-navy-800/60 to-navy-900/60 border border-navy-700/40 flex items-center justify-center mb-4 shadow-lg">
                  <LayoutTemplate className="w-8 h-8 text-gray-500" />
                </div>
                <p className="text-gray-400 text-sm font-medium">No creatives yet</p>
                <p className="text-gray-600 text-xs mt-1">Generated ads will appear here</p>
              </div>
            ) : (
              <div className="space-y-4">
                {generatedMedia.map((media) => (
                  <div
                    key={media.id}
                    className="relative rounded-2xl overflow-hidden bg-navy-800/50 border border-navy-700/40 hover:border-rose-500/30 transition-all duration-300 group shadow-lg hover:shadow-xl hover:shadow-rose-500/10"
                  >
                    {media.status === 'generating' ? (
                      <div className="aspect-video flex items-center justify-center bg-gradient-to-br from-navy-800 to-navy-900 relative overflow-hidden">
                        {/* Animated shimmer */}
                        <div className="absolute inset-0 bg-gradient-to-r from-transparent via-rose-500/5 to-transparent animate-[shimmer_2s_infinite]" style={{ backgroundSize: '200% 100%' }} />
                        {/* Pulsing glow ring */}
                        <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                          <div className="w-24 h-24 rounded-full bg-rose-500/10 animate-ping" />
                        </div>
                        <div className="relative text-center px-4">
                          <div className="w-14 h-14 mx-auto mb-4 rounded-2xl bg-gradient-to-br from-rose-500/20 to-pink-500/20 border border-rose-500/30 flex items-center justify-center">
                            <Loader2 className="w-7 h-7 animate-spin text-rose-400" />
                          </div>
                          <p className="text-sm text-white font-semibold">{generationStep || 'Generating...'}</p>
                          <p className="text-xs text-gray-500 mt-1">This may take a moment</p>
                        </div>
                      </div>
                    ) : media.status === 'error' ? (
                      <div className="aspect-video flex items-center justify-center bg-gradient-to-br from-red-900/20 to-red-950/30">
                        <div className="text-center text-red-400">
                          <X className="w-8 h-8 mx-auto mb-2" />
                          <p className="text-sm mb-3 px-4">{media.error}</p>
                          <button
                            onClick={() => onRetry(media)}
                            className="inline-flex items-center gap-1.5 px-4 py-2 bg-rose-500/20 hover:bg-rose-500/30 border border-rose-500/40 rounded-lg text-xs font-medium text-rose-300 transition-colors"
                          >
                            <RefreshCw className="w-3.5 h-3.5" />
                            Retry
                          </button>
                        </div>
                      </div>
                    ) : media.type === 'image' ? (
                      <img src={resolveMediaUrl(media.url)} alt="Generated" className="w-full aspect-video object-cover" />
                    ) : (
                      <video src={resolveMediaUrl(media.url)} controls className="w-full aspect-video" />
                    )}

                    {/* Action bar — always visible on mobile, hover on desktop */}
                    {media.status === 'complete' && (
                      <div className="absolute bottom-0 left-0 right-0 p-3 bg-gradient-to-t from-black/90 via-black/70 to-transparent sm:opacity-0 sm:group-hover:opacity-100 transition-opacity duration-300">
                        <div className="flex items-center justify-between">
                          <span className="text-xs text-gray-300 truncate flex-1 mr-2 font-medium">
                            {media.prompt.substring(0, 40)}...
                          </span>
                          <div className="flex items-center gap-1">
                            {media.type === 'video' && (
                              <Button size="sm" variant="tertiary" className="text-white hover:bg-white/20 rounded-lg" onClick={() => onEditVideo(media)} title="Edit video">
                                <Scissors className="w-4 h-4" />
                              </Button>
                            )}
                            {media.type === 'image' && capabilities?.edit_tools && (
                              <Button size="sm" variant="tertiary" className="text-white hover:bg-white/20 rounded-lg" onClick={() => onEditImage(media)} title="AI editing tools">
                                <Wand2 className="w-4 h-4" />
                              </Button>
                            )}
                            <Button size="sm" variant="tertiary" className="text-white hover:bg-white/20 rounded-lg" onClick={() => onDownload(media)} title="Download">
                              <Download className="w-4 h-4" />
                            </Button>
                            <Button size="sm" variant="tertiary" className="text-red-400 hover:bg-red-500/20 rounded-lg" onClick={() => onDelete(media)} title="Delete">
                              <Trash2 className="w-4 h-4" />
                            </Button>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
