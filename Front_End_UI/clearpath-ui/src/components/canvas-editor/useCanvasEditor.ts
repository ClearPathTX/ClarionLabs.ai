/**
 * useCanvasEditor — Central state + operations for the Fabric.js canvas editor.
 *
 * Manages canvas lifecycle, object CRUD, undo/redo, selection sync, and export.
 */

import { useState, useRef, useCallback, useEffect } from 'react'
import { Canvas, IText, FabricImage, Rect, Circle, Triangle, Line, FabricObject, Shadow } from 'fabric'
import type {
  CanvasObjectType,
  SelectedObjectInfo,
  CanvasTextProps,
  EditorTool,
  ShapeType,
} from './types'
import { CANVAS_SIZES } from './types'

const OBJ_ID_KEY = '_editorId'
const OBJ_TYPE_KEY = '_editorType'

let idCounter = 0
function nextId(): string {
  return `obj_${++idCounter}_${Date.now()}`
}

function tagObject(obj: FabricObject, type: CanvasObjectType) {
  ;(obj as any)[OBJ_ID_KEY] = nextId()
  ;(obj as any)[OBJ_TYPE_KEY] = type
}

function readTag(obj: FabricObject): { id: string; type: CanvasObjectType } {
  return { id: (obj as any)[OBJ_ID_KEY] ?? '', type: (obj as any)[OBJ_TYPE_KEY] ?? 'shape' }
}

export function useCanvasEditor() {
  const canvasRef = useRef<Canvas | null>(null)
  const canvasElRef = useRef<HTMLCanvasElement | null>(null)

  // State
  const [selectedObject, setSelectedObject] = useState<SelectedObjectInfo | null>(null)
  const [activeTool, setActiveTool] = useState<EditorTool>('select')
  const [canvasPreset, setCanvasPreset] = useState<string>('feed')
  const [zoom, setZoom] = useState(0.5)
  const [history, setHistory] = useState<string[]>([])
  const [historyIdx, setHistoryIdx] = useState(-1)
  const [objectCount, setObjectCount] = useState(0)
  const undoingRef = useRef(false)

  const canvasSize = CANVAS_SIZES[canvasPreset] ?? CANVAS_SIZES.feed

  // ───── Helpers ─────────────────────────────────────────────────────────────

  const saveHistory = useCallback(() => {
    const c = canvasRef.current
    if (!c || undoingRef.current) return
    const json = JSON.stringify(c.toObject([OBJ_ID_KEY, OBJ_TYPE_KEY]))
    setHistory(prev => {
      const trimmed = prev.slice(0, historyIdx + 1)
      const next = [...trimmed, json].slice(-40) // keep last 40 states
      setHistoryIdx(next.length - 1)
      return next
    })
  }, [historyIdx])

  const syncSelection = useCallback(() => {
    const c = canvasRef.current
    if (!c) return
    const active = c.getActiveObject()
    if (!active) {
      setSelectedObject(null)
      return
    }
    const { id, type } = readTag(active)
    const info: SelectedObjectInfo = {
      id,
      type,
      props: {
        left: Math.round(active.left ?? 0),
        top: Math.round(active.top ?? 0),
        width: Math.round((active.width ?? 0) * (active.scaleX ?? 1)),
        height: Math.round((active.height ?? 0) * (active.scaleY ?? 1)),
        scaleX: active.scaleX ?? 1,
        scaleY: active.scaleY ?? 1,
        angle: Math.round(active.angle ?? 0),
        opacity: active.opacity ?? 1,
        fill: (active.fill as string) ?? '#e11d48',
      },
    }
    if (active instanceof IText) {
      info.textProps = {
        text: active.text ?? '',
        fontFamily: active.fontFamily ?? 'Arial',
        fontSize: active.fontSize ?? 40,
        fill: (active.fill as string) ?? '#ffffff',
        fontWeight: (active.fontWeight as 'normal' | 'bold') ?? 'normal',
        fontStyle: (active.fontStyle as 'normal' | 'italic') ?? 'normal',
        textAlign: (active.textAlign as 'left' | 'center' | 'right') ?? 'left',
        underline: active.underline ?? false,
        shadow: active.shadow ? String(active.shadow) : null,
        stroke: (active.stroke as string) ?? null,
        strokeWidth: active.strokeWidth ?? 0,
      }
    }
    setSelectedObject(info)
  }, [])

  // ───── Init / Dispose ─────────────────────────────────────────────────────

  const initCanvas = useCallback((el: HTMLCanvasElement) => {
    if (canvasRef.current) {
      canvasRef.current.dispose()
    }
    canvasElRef.current = el
    const c = new Canvas(el, {
      width: canvasSize.width,
      height: canvasSize.height,
      backgroundColor: '#1a1a2e',
      preserveObjectStacking: true,
      selection: true,
    })

    c.on('selection:created', syncSelection)
    c.on('selection:updated', syncSelection)
    c.on('selection:cleared', () => setSelectedObject(null))
    c.on('object:modified', () => {
      syncSelection()
      saveHistory()
      setObjectCount(c.getObjects().length)
    })
    c.on('object:added', () => setObjectCount(c.getObjects().length))
    c.on('object:removed', () => setObjectCount(c.getObjects().length))

    canvasRef.current = c

    // Save initial empty state
    const json = JSON.stringify(c.toObject([OBJ_ID_KEY, OBJ_TYPE_KEY]))
    setHistory([json])
    setHistoryIdx(0)
  }, [canvasSize.width, canvasSize.height, syncSelection, saveHistory])

  const disposeCanvas = useCallback(() => {
    if (canvasRef.current) {
      canvasRef.current.dispose()
      canvasRef.current = null
    }
  }, [])

  // ───── Object Operations ──────────────────────────────────────────────────

  const addText = useCallback((text = 'Your text here', options?: Partial<CanvasTextProps>) => {
    const c = canvasRef.current
    if (!c) return
    const t = new IText(text, {
      left: canvasSize.width / 2 - 150,
      top: canvasSize.height / 2 - 30,
      fontFamily: options?.fontFamily ?? 'Arial',
      fontSize: options?.fontSize ?? 48,
      fill: options?.fill ?? '#ffffff',
      fontWeight: options?.fontWeight ?? 'bold',
      textAlign: options?.textAlign ?? 'center',
      shadow: new Shadow('rgba(0,0,0,0.5) 2px 2px 4px'),
      editable: true,
    })
    tagObject(t, 'text')
    c.add(t)
    c.setActiveObject(t)
    c.requestRenderAll()
    saveHistory()
    setActiveTool('select')
  }, [canvasSize, saveHistory])

  const addImage = useCallback(async (url: string, type: CanvasObjectType = 'image') => {
    const c = canvasRef.current
    if (!c) return
    try {
      const img = await FabricImage.fromURL(url, { crossOrigin: 'anonymous' })
      // Scale to fit within canvas while maintaining aspect ratio
      const maxW = canvasSize.width * 0.6
      const maxH = canvasSize.height * 0.6
      const scale = Math.min(maxW / (img.width ?? 1), maxH / (img.height ?? 1), 1)
      img.set({
        left: (canvasSize.width - (img.width ?? 0) * scale) / 2,
        top: (canvasSize.height - (img.height ?? 0) * scale) / 2,
        scaleX: scale,
        scaleY: scale,
      })
      tagObject(img, type)
      c.add(img)
      c.setActiveObject(img)
      c.requestRenderAll()
      saveHistory()
      setActiveTool('select')
    } catch (err) {
      console.error('Failed to add image to canvas:', err)
    }
  }, [canvasSize, saveHistory])

  const addLogo = useCallback(async (dataUrl: string) => {
    const c = canvasRef.current
    if (!c) return
    try {
      const img = await FabricImage.fromURL(dataUrl)
      const maxSize = canvasSize.width * 0.15
      const scale = Math.min(maxSize / (img.width ?? 1), maxSize / (img.height ?? 1))
      img.set({
        left: canvasSize.width - (img.width ?? 0) * scale - 40,
        top: 40,
        scaleX: scale,
        scaleY: scale,
      })
      tagObject(img, 'logo')
      c.add(img)
      c.setActiveObject(img)
      c.requestRenderAll()
      saveHistory()
    } catch (err) {
      console.error('Failed to add logo:', err)
    }
  }, [canvasSize, saveHistory])

  const addShape = useCallback((shapeType: ShapeType) => {
    const c = canvasRef.current
    if (!c) return
    const cx = canvasSize.width / 2
    const cy = canvasSize.height / 2
    let obj: FabricObject

    switch (shapeType) {
      case 'rect':
        obj = new Rect({ left: cx - 75, top: cy - 75, width: 150, height: 150, fill: '#e11d48', rx: 8, ry: 8 })
        break
      case 'circle':
        obj = new Circle({ left: cx - 75, top: cy - 75, radius: 75, fill: '#e11d48' })
        break
      case 'triangle':
        obj = new Triangle({ left: cx - 75, top: cy - 75, width: 150, height: 150, fill: '#e11d48' })
        break
      case 'line':
        obj = new Line([cx - 100, cy, cx + 100, cy], { stroke: '#ffffff', strokeWidth: 3 })
        break
      default:
        return
    }
    tagObject(obj, 'shape')
    c.add(obj)
    c.setActiveObject(obj)
    c.requestRenderAll()
    saveHistory()
    setActiveTool('select')
  }, [canvasSize, saveHistory])

  const deleteSelected = useCallback(() => {
    const c = canvasRef.current
    if (!c) return
    const active = c.getActiveObject()
    if (active) {
      c.remove(active)
      c.discardActiveObject()
      c.requestRenderAll()
      setSelectedObject(null)
      saveHistory()
    }
  }, [saveHistory])

  const duplicateSelected = useCallback(async () => {
    const c = canvasRef.current
    if (!c) return
    const active = c.getActiveObject()
    if (!active) return
    const cloned = await active.clone()
    cloned.set({ left: (active.left ?? 0) + 20, top: (active.top ?? 0) + 20 })
    tagObject(cloned, readTag(active).type)
    c.add(cloned)
    c.setActiveObject(cloned)
    c.requestRenderAll()
    saveHistory()
  }, [saveHistory])

  // ───── Update Selected ────────────────────────────────────────────────────

  const updateSelected = useCallback((props: Record<string, any>) => {
    const c = canvasRef.current
    if (!c) return
    const active = c.getActiveObject()
    if (!active) return
    active.set(props)
    c.requestRenderAll()
    syncSelection()
    saveHistory()
  }, [syncSelection, saveHistory])

  // ───── Background ─────────────────────────────────────────────────────────

  const setBackground = useCallback(async (url: string) => {
    const c = canvasRef.current
    if (!c) return
    try {
      const img = await FabricImage.fromURL(url, { crossOrigin: 'anonymous' })
      const scaleX = canvasSize.width / (img.width ?? 1)
      const scaleY = canvasSize.height / (img.height ?? 1)
      const scale = Math.max(scaleX, scaleY) // cover
      img.set({
        scaleX: scale,
        scaleY: scale,
        left: (canvasSize.width - (img.width ?? 1) * scale) / 2,
        top: (canvasSize.height - (img.height ?? 1) * scale) / 2,
        selectable: false,
        evented: false,
        excludeFromExport: false,
      })
      // Remove existing background objects
      c.getObjects().forEach(obj => {
        if ((obj as any)._isBackground) c.remove(obj)
      })
      ;(img as any)._isBackground = true
      c.insertAt(0, img)
      c.requestRenderAll()
      saveHistory()
    } catch (err) {
      console.error('Failed to set background:', err)
    }
  }, [canvasSize, saveHistory])

  // ───── Layer Order ────────────────────────────────────────────────────────

  const bringForward = useCallback(() => {
    const c = canvasRef.current
    const active = c?.getActiveObject()
    if (c && active) { c.bringObjectForward(active); c.requestRenderAll(); saveHistory() }
  }, [saveHistory])

  const sendBackward = useCallback(() => {
    const c = canvasRef.current
    const active = c?.getActiveObject()
    if (c && active) { c.sendObjectBackwards(active); c.requestRenderAll(); saveHistory() }
  }, [saveHistory])

  // ───── Undo / Redo ────────────────────────────────────────────────────────

  const undo = useCallback(() => {
    if (historyIdx <= 0) return
    const newIdx = historyIdx - 1
    const c = canvasRef.current
    if (!c) return
    undoingRef.current = true
    c.loadFromJSON(JSON.parse(history[newIdx])).then(() => {
      c.requestRenderAll()
      setHistoryIdx(newIdx)
      setObjectCount(c.getObjects().length)
      undoingRef.current = false
    })
  }, [history, historyIdx])

  const redo = useCallback(() => {
    if (historyIdx >= history.length - 1) return
    const newIdx = historyIdx + 1
    const c = canvasRef.current
    if (!c) return
    undoingRef.current = true
    c.loadFromJSON(JSON.parse(history[newIdx])).then(() => {
      c.requestRenderAll()
      setHistoryIdx(newIdx)
      setObjectCount(c.getObjects().length)
      undoingRef.current = false
    })
  }, [history, historyIdx])

  const canUndo = historyIdx > 0
  const canRedo = historyIdx < history.length - 1

  // ───── Zoom ───────────────────────────────────────────────────────────────

  const setZoomLevel = useCallback((z: number) => {
    const clamped = Math.min(Math.max(z, 0.1), 2)
    setZoom(clamped)
  }, [])

  // ───── Export ─────────────────────────────────────────────────────────────

  const exportToDataUrl = useCallback((format: 'png' | 'jpeg' = 'png'): string | null => {
    const c = canvasRef.current
    if (!c) return null
    return c.toDataURL({ format, multiplier: 1, quality: 0.95 })
  }, [])

  const exportToBlob = useCallback(async (format: 'png' | 'jpeg' = 'png'): Promise<Blob | null> => {
    const dataUrl = exportToDataUrl(format)
    if (!dataUrl) return null
    const res = await fetch(dataUrl)
    return res.blob()
  }, [exportToDataUrl])

  // ───── Keyboard Shortcuts ─────────────────────────────────────────────────

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      // Don't intercept when editing text
      const active = canvasRef.current?.getActiveObject()
      if (active instanceof IText && active.isEditing) return

      if ((e.metaKey || e.ctrlKey) && e.key === 'z' && !e.shiftKey) {
        e.preventDefault()
        undo()
      } else if ((e.metaKey || e.ctrlKey) && e.key === 'z' && e.shiftKey) {
        e.preventDefault()
        redo()
      } else if (e.key === 'Delete' || e.key === 'Backspace') {
        if (active && !(active instanceof IText && active.isEditing)) {
          e.preventDefault()
          deleteSelected()
        }
      } else if ((e.metaKey || e.ctrlKey) && e.key === 'd') {
        e.preventDefault()
        duplicateSelected()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [undo, redo, deleteSelected, duplicateSelected])

  return {
    // Refs
    canvasRef,
    canvasElRef,
    // State
    selectedObject,
    activeTool,
    setActiveTool,
    canvasPreset,
    setCanvasPreset,
    canvasSize,
    zoom,
    setZoomLevel,
    canUndo,
    canRedo,
    objectCount,
    // Lifecycle
    initCanvas,
    disposeCanvas,
    // Object ops
    addText,
    addImage,
    addLogo,
    addShape,
    deleteSelected,
    duplicateSelected,
    updateSelected,
    // Background
    setBackground,
    // Layers
    bringForward,
    sendBackward,
    // History
    undo,
    redo,
    // Export
    exportToDataUrl,
    exportToBlob,
  }
}

export type CanvasEditorState = ReturnType<typeof useCanvasEditor>
