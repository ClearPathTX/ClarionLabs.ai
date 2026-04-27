/**
 * CanvasEditor — Fabric.js canvas wrapper.
 *
 * Renders the canvas at the correct dimensions, applies zoom via CSS transform,
 * and handles canvas initialization/disposal.
 */

import { useEffect, useRef } from 'react'
import type { CanvasEditorState } from './useCanvasEditor'

interface CanvasEditorProps {
  editor: CanvasEditorState
}

export function CanvasEditor({ editor }: CanvasEditorProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const canvasElRef = useRef<HTMLCanvasElement>(null)
  const initializedRef = useRef(false)

  // Initialize Fabric canvas on mount and re-initialize when canvas size changes
  useEffect(() => {
    if (canvasElRef.current) {
      editor.initCanvas(canvasElRef.current)
      initializedRef.current = true
    }
    return () => {
      if (initializedRef.current) {
        editor.disposeCanvas()
        initializedRef.current = false
      }
    }
    // Re-run when canvas dimensions change (preset switch)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editor.canvasSize.width, editor.canvasSize.height])

  // Handle mouse wheel zoom
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const handler = (e: WheelEvent) => {
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault()
        const delta = e.deltaY > 0 ? -0.05 : 0.05
        editor.setZoomLevel(editor.zoom + delta)
      }
    }
    container.addEventListener('wheel', handler, { passive: false })
    return () => container.removeEventListener('wheel', handler)
  }, [editor])

  return (
    <div
      ref={containerRef}
      className="flex-1 overflow-auto flex items-center justify-center bg-navy-950/50"
      style={{ minHeight: 0 }}
    >
      <div
        className="relative shadow-2xl shadow-black/40"
        style={{
          transform: `scale(${editor.zoom})`,
          transformOrigin: 'center center',
          transition: 'transform 0.15s ease-out',
        }}
      >
        {/* Transparent grid background to show canvas bounds */}
        <div
          className="absolute inset-0 rounded-lg opacity-10"
          style={{
            backgroundImage: `
              linear-gradient(45deg, #374151 25%, transparent 25%),
              linear-gradient(-45deg, #374151 25%, transparent 25%),
              linear-gradient(45deg, transparent 75%, #374151 75%),
              linear-gradient(-45deg, transparent 75%, #374151 75%)
            `,
            backgroundSize: '20px 20px',
            backgroundPosition: '0 0, 0 10px, 10px -10px, -10px 0px',
          }}
        />
        <canvas ref={canvasElRef} />
      </div>
    </div>
  )
}
