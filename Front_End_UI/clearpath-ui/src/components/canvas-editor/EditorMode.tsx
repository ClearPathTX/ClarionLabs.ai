/**
 * EditorMode — Assembles the full Canva-like editor layout.
 *
 * Layout: Toolbar (left, 64px) | Canvas (center, flex) | PropertyPanel (right, 256px)
 * Overlay: FreepikSearch slides out from the toolbar.
 *
 * Accepts generated media from the gallery to load as background.
 */

import { useState, useCallback } from 'react'
import { useCanvasEditor } from './useCanvasEditor'
import { CanvasEditor } from './CanvasEditor'
import { EditorToolbar } from './EditorToolbar'
import { PropertyPanel } from './PropertyPanel'
import { FreepikSearch } from './FreepikSearch'
import type { GeneratedMedia } from '../media/types'

interface EditorModeProps {
  /** Generated media the user can load as background */
  generatedMedia: GeneratedMedia[]
  /** Resolve a media URL for display */
  resolveMediaUrl: (url: string) => string
  /** Callback when user exports canvas */
  onExportComplete?: (dataUrl: string) => void
}

export function EditorMode({ generatedMedia, resolveMediaUrl, onExportComplete }: EditorModeProps) {
  const editor = useCanvasEditor()
  const [searchOpen, setSearchOpen] = useState(false)
  const [showMediaPicker, setShowMediaPicker] = useState(false)

  const completedMedia = generatedMedia.filter(m => m.status === 'complete')

  const handleExport = useCallback(() => {
    const dataUrl = editor.exportToDataUrl('png')
    if (dataUrl) {
      // Download
      const a = document.createElement('a')
      a.href = dataUrl
      a.download = `canvas-export-${Date.now()}.png`
      a.click()
      onExportComplete?.(dataUrl)
    }
  }, [editor, onExportComplete])

  const handleSearchImageSelect = useCallback((url: string) => {
    editor.addImage(url)
    setSearchOpen(false)
  }, [editor])

  const handleLoadBackground = useCallback((media: GeneratedMedia) => {
    const url = resolveMediaUrl(media.url)
    editor.setBackground(url)
    setShowMediaPicker(false)
  }, [editor, resolveMediaUrl])

  return (
    <div className="flex-1 flex overflow-hidden relative">
      {/* Left Toolbar */}
      <EditorToolbar
        editor={editor}
        onOpenSearch={() => setSearchOpen(!searchOpen)}
        onExport={handleExport}
      />

      {/* Freepik Search Overlay */}
      <FreepikSearch
        open={searchOpen}
        onClose={() => setSearchOpen(false)}
        onSelectImage={handleSearchImageSelect}
      />

      {/* Center: Canvas + top bar */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {/* Top bar: Background picker + canvas info */}
        <div className="flex items-center gap-2 px-4 py-2 bg-navy-900/60 border-b border-navy-700/50 flex-shrink-0">
          <button
            onClick={() => setShowMediaPicker(!showMediaPicker)}
            className="px-3 py-1.5 bg-navy-800 hover:bg-navy-700 border border-navy-600/50 rounded-lg text-xs text-gray-300 transition-colors"
          >
            Set Background
          </button>

          {showMediaPicker && completedMedia.length > 0 && (
            <div className="absolute top-12 left-20 z-40 bg-navy-800 border border-navy-700 rounded-xl shadow-2xl p-3 max-w-md max-h-64 overflow-y-auto">
              <p className="text-[10px] text-gray-500 uppercase tracking-wider mb-2">Select from Gallery</p>
              <div className="grid grid-cols-4 gap-2">
                {completedMedia.map(m => (
                  <button
                    key={m.id}
                    onClick={() => handleLoadBackground(m)}
                    className="aspect-square bg-navy-700 rounded-lg overflow-hidden border border-navy-600/50 hover:border-rose-500/50 transition-all"
                  >
                    {m.type === 'image' ? (
                      <img src={resolveMediaUrl(m.url)} alt="" className="w-full h-full object-cover" />
                    ) : (
                      <video src={resolveMediaUrl(m.url)} className="w-full h-full object-cover" muted />
                    )}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="flex-1" />
          <span className="text-[10px] text-gray-500">
            {editor.canvasSize.width} x {editor.canvasSize.height} · {Math.round(editor.zoom * 100)}%
          </span>
        </div>

        {/* Canvas */}
        <CanvasEditor editor={editor} />
      </div>

      {/* Right Property Panel */}
      <PropertyPanel editor={editor} />

      {/* Click-away overlay for media picker */}
      {showMediaPicker && (
        <div className="fixed inset-0 z-30" onClick={() => setShowMediaPicker(false)} />
      )}
    </div>
  )
}
