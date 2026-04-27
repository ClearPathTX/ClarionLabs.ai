/**
 * Shared types for Media Generator components.
 * These mirror the types defined in MediaGenerator.tsx and will eventually
 * be consolidated into a single source of truth (e.g. useMediaGeneration hook).
 */

import type { ReactElement } from 'react'
import type { Capabilities } from '../../services/mediaApi'

export type MediaType = 'image' | 'video'
export type VideoLength = '5' | '10' | '15' | '20'
export type CreationMode = 'guided' | 'chat' | 'editor' | 'publish'
export type StylePreset = 'cinematic' | 'corporate' | 'emotional' | 'minimal' | 'bold' | 'nature'
export type MoodTone = 'hopeful' | 'urgent' | 'calm' | 'professional' | 'warm' | 'inspiring'
export type TextPosition = 'top' | 'center' | 'bottom'
export type TextAlignment = 'left' | 'center' | 'right'
export type TextAnimation = 'none' | 'fade' | 'slide' | 'typewriter'
export type FontFamily = 'default' | 'inter' | 'roboto' | 'montserrat' | 'playfair'
export type LogoPosition = 'top-left' | 'top-center' | 'top-right' | 'middle-left' | 'middle-center' | 'middle-right' | 'bottom-left' | 'bottom-center' | 'bottom-right'
export type ImageSize = '1024x1024' | '1536x1024' | '1024x1536' | '1024x1792' | '1792x1024' | 'auto'
export type Placement = 'feed' | 'stories_reels' | 'right_column' | 'carousel'
export type PreviewMode = 'feed' | 'stories'
export type RightPanelTab = 'preview' | 'gallery'
export type ColorPaletteType = ColorPalette

export interface ColorPalette {
  id: string
  name: string
  primary: string
  secondary: string
  accent: string
}

export interface GeneratedMedia {
  id: string
  type: MediaType
  url: string
  prompt: string
  timestamp: Date
  status: 'generating' | 'complete' | 'error'
  error?: string
  job_id?: string
  placement?: string
  primary_text?: string
}

export interface SuggestedSettings {
  media_type?: string
  video_length?: number
  overlay_text?: string
  cta_text?: string
  primary_text?: string
  style_preset?: string
  mood_tone?: string
  image_size?: string
  placement?: string
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: Date
  media?: GeneratedMedia
  suggestedSettings?: SuggestedSettings
}

export interface VisualPatternRecommendation {
  style_preset: string
  mood_tone: string
  visual_guidelines: Array<{
    type: string
    importance: string
    description: string
  }>
  prompt_enhancements: string[]
}

export interface MetaAccount {
  account_id: string
  account_name: string
}

export interface StylePresetItem {
  id: StylePreset
  label: string
  description: string
  icon: React.ReactNode
}

export interface MoodToneItem {
  id: MoodTone
  label: string
  icon: ReactElement
}

export interface MetaPlacementItem {
  id: Placement
  label: string
  subtitle: string
  ratio: string
  size: ImageSize
  icon: ReactElement
}

export type { Capabilities }
