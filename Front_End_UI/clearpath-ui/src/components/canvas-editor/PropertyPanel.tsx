/**
 * PropertyPanel — Right-side panel for editing selected object properties.
 *
 * Shows text styling (font, size, color, weight, alignment) for text objects,
 * and position/size/rotation/opacity for all objects.
 */

import {
  Bold, Italic, Underline, AlignLeft, AlignCenter, AlignRight,
  RotateCcw, Palette,
} from 'lucide-react'
import type { CanvasEditorState } from './useCanvasEditor'
import { FONT_OPTIONS, CANVAS_SIZES } from './types'

interface PropertyPanelProps {
  editor: CanvasEditorState
}

export function PropertyPanel({ editor }: PropertyPanelProps) {
  const sel = editor.selectedObject

  return (
    <div className="w-64 bg-navy-900/80 border-l border-navy-700/50 flex flex-col overflow-y-auto flex-shrink-0">
      {/* Canvas Preset Selector */}
      <div className="p-3 border-b border-navy-700/50">
        <label className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1.5 block">Canvas Size</label>
        <select
          value={editor.canvasPreset}
          onChange={(e) => editor.setCanvasPreset(e.target.value)}
          className="w-full bg-navy-800 border border-navy-600/50 rounded-lg px-2.5 py-2 text-sm text-gray-200 focus:outline-none focus:border-rose-500/50"
        >
          {Object.entries(CANVAS_SIZES).map(([key, size]) => (
            <option key={key} value={key}>{size.label}</option>
          ))}
        </select>
        <p className="text-[10px] text-gray-500 mt-1">{editor.canvasSize.width} x {editor.canvasSize.height}</p>
      </div>

      {!sel && (
        <div className="flex-1 flex items-center justify-center p-4">
          <p className="text-sm text-gray-500 text-center">Select an object to edit its properties</p>
        </div>
      )}

      {sel && (
        <>
          {/* Object Type Header */}
          <div className="px-3 pt-3 pb-1">
            <span className="text-[10px] font-bold text-rose-400 uppercase tracking-wider">
              {sel.type === 'text' ? 'Text' : sel.type === 'logo' ? 'Logo' : sel.type === 'image' ? 'Image' : 'Shape'}
            </span>
          </div>

          {/* Text Properties */}
          {sel.textProps && (
            <div className="p-3 space-y-3 border-b border-navy-700/50">
              {/* Font Family */}
              <div>
                <label className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1 block">Font</label>
                <select
                  value={sel.textProps.fontFamily}
                  onChange={(e) => editor.updateSelected({ fontFamily: e.target.value })}
                  className="w-full bg-navy-800 border border-navy-600/50 rounded-lg px-2.5 py-1.5 text-sm text-gray-200 focus:outline-none focus:border-rose-500/50"
                >
                  {FONT_OPTIONS.map(f => <option key={f.id} value={f.id}>{f.label}</option>)}
                </select>
              </div>

              {/* Font Size */}
              <div>
                <label className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1 flex items-center justify-between">
                  <span>Size</span>
                  <span className="text-rose-400">{sel.textProps.fontSize}px</span>
                </label>
                <input
                  type="range" min={12} max={200} step={1}
                  value={sel.textProps.fontSize}
                  onChange={(e) => editor.updateSelected({ fontSize: Number(e.target.value) })}
                  className="w-full h-1.5 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-rose-500"
                />
              </div>

              {/* Text Color */}
              <div>
                <label className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1 flex items-center gap-1.5">
                  <Palette className="w-3 h-3" /> Color
                </label>
                <div className="flex items-center gap-2">
                  <input
                    type="color"
                    value={sel.textProps.fill}
                    onChange={(e) => editor.updateSelected({ fill: e.target.value })}
                    className="w-8 h-8 rounded-lg border border-navy-600 cursor-pointer bg-transparent"
                  />
                  <input
                    type="text"
                    value={sel.textProps.fill}
                    onChange={(e) => editor.updateSelected({ fill: e.target.value })}
                    className="flex-1 bg-navy-800 border border-navy-600/50 rounded-lg px-2 py-1 text-xs text-gray-300 font-mono focus:outline-none focus:border-rose-500/50"
                  />
                </div>
              </div>

              {/* Bold / Italic / Underline */}
              <div className="flex gap-1">
                <button
                  onClick={() => editor.updateSelected({ fontWeight: sel.textProps!.fontWeight === 'bold' ? 'normal' : 'bold' })}
                  className={`flex-1 py-2 rounded-lg text-sm font-medium transition-all flex items-center justify-center gap-1 ${
                    sel.textProps.fontWeight === 'bold' ? 'bg-rose-500/20 text-rose-400' : 'bg-navy-800 text-gray-400 hover:bg-navy-700'
                  }`}
                >
                  <Bold className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => editor.updateSelected({ fontStyle: sel.textProps!.fontStyle === 'italic' ? 'normal' : 'italic' })}
                  className={`flex-1 py-2 rounded-lg text-sm font-medium transition-all flex items-center justify-center gap-1 ${
                    sel.textProps.fontStyle === 'italic' ? 'bg-rose-500/20 text-rose-400' : 'bg-navy-800 text-gray-400 hover:bg-navy-700'
                  }`}
                >
                  <Italic className="w-3.5 h-3.5" />
                </button>
                <button
                  onClick={() => editor.updateSelected({ underline: !sel.textProps!.underline })}
                  className={`flex-1 py-2 rounded-lg text-sm font-medium transition-all flex items-center justify-center gap-1 ${
                    sel.textProps.underline ? 'bg-rose-500/20 text-rose-400' : 'bg-navy-800 text-gray-400 hover:bg-navy-700'
                  }`}
                >
                  <Underline className="w-3.5 h-3.5" />
                </button>
              </div>

              {/* Text Align */}
              <div className="flex gap-1">
                {([
                  { val: 'left', icon: <AlignLeft className="w-3.5 h-3.5" /> },
                  { val: 'center', icon: <AlignCenter className="w-3.5 h-3.5" /> },
                  { val: 'right', icon: <AlignRight className="w-3.5 h-3.5" /> },
                ] as const).map(a => (
                  <button
                    key={a.val}
                    onClick={() => editor.updateSelected({ textAlign: a.val })}
                    className={`flex-1 py-2 rounded-lg text-sm font-medium transition-all flex items-center justify-center ${
                      sel.textProps!.textAlign === a.val ? 'bg-rose-500/20 text-rose-400' : 'bg-navy-800 text-gray-400 hover:bg-navy-700'
                    }`}
                  >
                    {a.icon}
                  </button>
                ))}
              </div>

              {/* Text Shadow Toggle */}
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={!!sel.textProps.shadow}
                  onChange={(e) => editor.updateSelected({
                    shadow: e.target.checked ? 'rgba(0,0,0,0.6) 2px 2px 6px' : null
                  })}
                  className="w-4 h-4 rounded bg-navy-800 border-navy-600 text-rose-500 focus:ring-rose-500/30"
                />
                <span className="text-xs text-gray-400">Drop Shadow</span>
              </label>

              {/* Stroke / Outline */}
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={(sel.textProps.strokeWidth ?? 0) > 0}
                  onChange={(e) => editor.updateSelected({
                    stroke: e.target.checked ? '#000000' : null,
                    strokeWidth: e.target.checked ? 1 : 0,
                  })}
                  className="w-4 h-4 rounded bg-navy-800 border-navy-600 text-rose-500 focus:ring-rose-500/30"
                />
                <span className="text-xs text-gray-400">Text Outline</span>
              </label>
            </div>
          )}

          {/* Position / Size — all objects */}
          <div className="p-3 space-y-3 border-b border-navy-700/50">
            <label className="text-[10px] font-bold text-gray-500 uppercase tracking-wider block">Position & Size</label>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <span className="text-[10px] text-gray-500">X</span>
                <input type="number" value={sel.props.left}
                  onChange={(e) => editor.updateSelected({ left: Number(e.target.value) })}
                  className="w-full bg-navy-800 border border-navy-600/50 rounded px-2 py-1 text-xs text-gray-300 font-mono focus:outline-none focus:border-rose-500/50" />
              </div>
              <div>
                <span className="text-[10px] text-gray-500">Y</span>
                <input type="number" value={sel.props.top}
                  onChange={(e) => editor.updateSelected({ top: Number(e.target.value) })}
                  className="w-full bg-navy-800 border border-navy-600/50 rounded px-2 py-1 text-xs text-gray-300 font-mono focus:outline-none focus:border-rose-500/50" />
              </div>
              <div>
                <span className="text-[10px] text-gray-500">W</span>
                <input type="number" value={sel.props.width} readOnly
                  className="w-full bg-navy-800/50 border border-navy-700/30 rounded px-2 py-1 text-xs text-gray-500 font-mono" />
              </div>
              <div>
                <span className="text-[10px] text-gray-500">H</span>
                <input type="number" value={sel.props.height} readOnly
                  className="w-full bg-navy-800/50 border border-navy-700/30 rounded px-2 py-1 text-xs text-gray-500 font-mono" />
              </div>
            </div>

            {/* Rotation */}
            <div>
              <label className="text-[10px] text-gray-500 flex items-center gap-1 mb-1">
                <RotateCcw className="w-3 h-3" /> Rotation
                <span className="ml-auto text-rose-400">{sel.props.angle}°</span>
              </label>
              <input type="range" min={0} max={360} value={sel.props.angle}
                onChange={(e) => editor.updateSelected({ angle: Number(e.target.value) })}
                className="w-full h-1.5 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-rose-500" />
            </div>

            {/* Opacity */}
            <div>
              <label className="text-[10px] text-gray-500 flex items-center justify-between mb-1">
                <span>Opacity</span>
                <span className="text-rose-400">{Math.round(sel.props.opacity * 100)}%</span>
              </label>
              <input type="range" min={0} max={1} step={0.05} value={sel.props.opacity}
                onChange={(e) => editor.updateSelected({ opacity: Number(e.target.value) })}
                className="w-full h-1.5 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-rose-500" />
            </div>
          </div>

          {/* Shape Fill Color */}
          {sel.type === 'shape' && (
            <div className="p-3 border-b border-navy-700/50">
              <label className="text-[10px] font-bold text-gray-500 uppercase tracking-wider mb-1.5 flex items-center gap-1.5">
                <Palette className="w-3 h-3" /> Fill Color
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="color"
                  value={sel.props.fill || '#e11d48'}
                  onChange={(e) => editor.updateSelected({ fill: e.target.value })}
                  className="w-8 h-8 rounded-lg border border-navy-600 cursor-pointer bg-transparent"
                />
                <input
                  type="text"
                  value={sel.props.fill || '#e11d48'}
                  onChange={(e) => editor.updateSelected({ fill: e.target.value })}
                  className="flex-1 bg-navy-800 border border-navy-600/50 rounded-lg px-2 py-1 text-xs text-gray-300 font-mono focus:outline-none focus:border-rose-500/50"
                />
              </div>
            </div>
          )}
        </>
      )}

      {/* Canvas Info */}
      <div className="mt-auto p-3 border-t border-navy-700/50">
        <p className="text-[10px] text-gray-600 text-center">
          {editor.objectCount} object{editor.objectCount !== 1 ? 's' : ''} on canvas
        </p>
        <p className="text-[10px] text-gray-600 text-center mt-0.5">
          Ctrl+Z undo · Ctrl+D duplicate · Del remove
        </p>
      </div>
    </div>
  )
}
