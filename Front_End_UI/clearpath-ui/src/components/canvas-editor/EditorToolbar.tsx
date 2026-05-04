/**
 * EditorToolbar — Left-side tool panel for the canvas editor.
 *
 * Contains tool buttons (select, text, image, shapes, search) and
 * canvas size presets, zoom controls, undo/redo, export.
 */

import { useRef } from 'react'
import {
  MousePointer2, Type, ImagePlus, Upload,
  Square, Circle, Triangle, Minus,
  Search, Undo2, Redo2, ZoomIn, ZoomOut,
  Download, Trash2, Copy, ArrowUp, ArrowDown,
} from 'lucide-react'
import type { CanvasEditorState } from './useCanvasEditor'
import type { EditorTool, ShapeType } from './types'

interface EditorToolbarProps {
  editor: CanvasEditorState
  onOpenSearch: () => void
  onExport: () => void
}

const TOOLS: { id: EditorTool; label: string; icon: React.ReactNode }[] = [
  { id: 'select', label: 'Select', icon: <MousePointer2 className="w-5 h-5" /> },
  { id: 'text', label: 'Text', icon: <Type className="w-5 h-5" /> },
  { id: 'image', label: 'Image', icon: <ImagePlus className="w-5 h-5" /> },
  { id: 'shape', label: 'Shapes', icon: <Square className="w-5 h-5" /> },
  { id: 'search', label: 'Stock', icon: <Search className="w-5 h-5" /> },
]

const SHAPES: { id: ShapeType; icon: React.ReactNode }[] = [
  { id: 'rect', icon: <Square className="w-4 h-4" /> },
  { id: 'circle', icon: <Circle className="w-4 h-4" /> },
  { id: 'triangle', icon: <Triangle className="w-4 h-4" /> },
  { id: 'line', icon: <Minus className="w-4 h-4" /> },
]

export function EditorToolbar({ editor, onOpenSearch, onExport }: EditorToolbarProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const logoInputRef = useRef<HTMLInputElement>(null)

  const handleImageUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        editor.addImage(reader.result)
      }
    }
    reader.readAsDataURL(file)
    e.target.value = ''
  }

  const handleLogoUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        editor.addLogo(reader.result)
      }
    }
    reader.readAsDataURL(file)
    e.target.value = ''
  }

  return (
    <div className="w-16 bg-navy-900/80 border-r border-navy-700/50 flex flex-col items-center py-3 gap-1 flex-shrink-0">
      {/* Main Tools */}
      {TOOLS.map(tool => (
        <button
          key={tool.id}
          title={tool.label}
          onClick={() => {
            editor.setActiveTool(tool.id)
            if (tool.id === 'text') editor.addText()
            if (tool.id === 'search') onOpenSearch()
            if (tool.id === 'image') fileInputRef.current?.click()
          }}
          className={`w-11 h-11 rounded-xl flex items-center justify-center transition-all ${
            editor.activeTool === tool.id
              ? 'bg-rose-500/20 text-rose-400 ring-1 ring-rose-500/40'
              : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
          }`}
        >
          {tool.icon}
        </button>
      ))}

      {/* Shape sub-tools */}
      {editor.activeTool === 'shape' && (
        <div className="flex flex-col gap-1 py-1 border-t border-navy-700/50 mt-1 pt-2">
          {SHAPES.map(s => (
            <button
              key={s.id}
              title={s.id}
              onClick={() => editor.addShape(s.id)}
              className="w-9 h-9 rounded-lg flex items-center justify-center text-gray-400 hover:text-rose-400 hover:bg-navy-700/50 transition-all"
            >
              {s.icon}
            </button>
          ))}
        </div>
      )}

      <div className="border-t border-navy-700/50 w-8 my-1" />

      {/* Logo Upload */}
      <button
        title="Upload Logo"
        onClick={() => logoInputRef.current?.click()}
        className="w-11 h-11 rounded-xl flex items-center justify-center text-gray-400 hover:text-white hover:bg-navy-700/50 transition-all"
      >
        <Upload className="w-5 h-5" />
      </button>

      <div className="border-t border-navy-700/50 w-8 my-1" />

      {/* Layer Controls */}
      {editor.selectedObject && (
        <>
          <button title="Bring Forward" onClick={editor.bringForward}
            className="w-9 h-9 rounded-lg flex items-center justify-center text-gray-400 hover:text-white hover:bg-navy-700/50 transition-all">
            <ArrowUp className="w-4 h-4" />
          </button>
          <button title="Send Backward" onClick={editor.sendBackward}
            className="w-9 h-9 rounded-lg flex items-center justify-center text-gray-400 hover:text-white hover:bg-navy-700/50 transition-all">
            <ArrowDown className="w-4 h-4" />
          </button>
          <button title="Duplicate" onClick={editor.duplicateSelected}
            className="w-9 h-9 rounded-lg flex items-center justify-center text-gray-400 hover:text-cyan-400 hover:bg-navy-700/50 transition-all">
            <Copy className="w-4 h-4" />
          </button>
          <button title="Delete" onClick={editor.deleteSelected}
            className="w-9 h-9 rounded-lg flex items-center justify-center text-gray-400 hover:text-red-400 hover:bg-navy-700/50 transition-all">
            <Trash2 className="w-4 h-4" />
          </button>
          <div className="border-t border-navy-700/50 w-8 my-1" />
        </>
      )}

      {/* Undo / Redo */}
      <button title="Undo (Ctrl+Z)" onClick={editor.undo} disabled={!editor.canUndo}
        className={`w-9 h-9 rounded-lg flex items-center justify-center transition-all ${editor.canUndo ? 'text-gray-400 hover:text-white hover:bg-navy-700/50' : 'text-gray-600 cursor-not-allowed'}`}>
        <Undo2 className="w-4 h-4" />
      </button>
      <button title="Redo (Ctrl+Shift+Z)" onClick={editor.redo} disabled={!editor.canRedo}
        className={`w-9 h-9 rounded-lg flex items-center justify-center transition-all ${editor.canRedo ? 'text-gray-400 hover:text-white hover:bg-navy-700/50' : 'text-gray-600 cursor-not-allowed'}`}>
        <Redo2 className="w-4 h-4" />
      </button>

      <div className="flex-1" />

      {/* Zoom */}
      <button title="Zoom Out" onClick={() => editor.setZoomLevel(editor.zoom - 0.1)}
        className="w-9 h-9 rounded-lg flex items-center justify-center text-gray-400 hover:text-white hover:bg-navy-700/50 transition-all">
        <ZoomOut className="w-4 h-4" />
      </button>
      <span className="text-[10px] text-gray-500 font-mono">{Math.round(editor.zoom * 100)}%</span>
      <button title="Zoom In" onClick={() => editor.setZoomLevel(editor.zoom + 0.1)}
        className="w-9 h-9 rounded-lg flex items-center justify-center text-gray-400 hover:text-white hover:bg-navy-700/50 transition-all">
        <ZoomIn className="w-4 h-4" />
      </button>

      <div className="border-t border-navy-700/50 w-8 my-1" />

      {/* Export */}
      <button title="Export PNG" onClick={onExport}
        className="w-11 h-11 rounded-xl flex items-center justify-center text-emerald-400 hover:bg-emerald-500/20 hover:ring-1 hover:ring-emerald-500/40 transition-all">
        <Download className="w-5 h-5" />
      </button>

      {/* Hidden file inputs */}
      <input ref={fileInputRef} type="file" accept="image/*" className="hidden" onChange={handleImageUpload} />
      <input ref={logoInputRef} type="file" accept="image/*" className="hidden" onChange={handleLogoUpload} />
    </div>
  )
}
