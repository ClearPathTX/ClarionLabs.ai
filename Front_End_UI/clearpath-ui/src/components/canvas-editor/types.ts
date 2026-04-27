/**
 * Canvas Editor types — Fabric.js-based Canva-like editor
 */

export type CanvasObjectType = 'text' | 'image' | 'logo' | 'shape'

export interface CanvasTextProps {
  text: string
  fontFamily: string
  fontSize: number
  fill: string
  fontWeight: 'normal' | 'bold'
  fontStyle: 'normal' | 'italic'
  textAlign: 'left' | 'center' | 'right'
  underline: boolean
  shadow: string | null
  stroke: string | null
  strokeWidth: number
}

export interface CanvasObjectProps {
  left: number
  top: number
  width: number
  height: number
  scaleX: number
  scaleY: number
  angle: number
  opacity: number
  fill: string
}

export interface SelectedObjectInfo {
  id: string
  type: CanvasObjectType
  props: CanvasObjectProps
  textProps?: CanvasTextProps
}

export interface FreepikSearchResult {
  id: string
  url: string
  thumbnail_url: string
  width: number
  height: number
  alt_text: string | null
  attribution: string | null
  source: string
}

export interface FreepikSearchResponse {
  results: FreepikSearchResult[]
  total: number
  page: number
  per_page: number
}

export type EditorTool = 'select' | 'text' | 'image' | 'shape' | 'search'

export interface CanvasSize {
  width: number
  height: number
  label: string
}

export const CANVAS_SIZES: Record<string, CanvasSize> = {
  feed: { width: 1080, height: 1080, label: 'Feed (1:1)' },
  stories_reels: { width: 1080, height: 1920, label: 'Stories/Reels (9:16)' },
  landscape: { width: 1200, height: 628, label: 'Landscape (1.91:1)' },
  carousel: { width: 1080, height: 1080, label: 'Carousel (1:1)' },
}

export const FONT_OPTIONS = [
  { id: 'Arial', label: 'Arial' },
  { id: 'Helvetica', label: 'Helvetica' },
  { id: 'Inter', label: 'Inter' },
  { id: 'Roboto', label: 'Roboto' },
  { id: 'Montserrat', label: 'Montserrat' },
  { id: 'Playfair Display', label: 'Playfair Display' },
  { id: 'Georgia', label: 'Georgia' },
  { id: 'Times New Roman', label: 'Times New Roman' },
  { id: 'Impact', label: 'Impact' },
  { id: 'Courier New', label: 'Courier New' },
] as const

export const SHAPE_TYPES = ['rect', 'circle', 'triangle', 'line'] as const
export type ShapeType = typeof SHAPE_TYPES[number]
