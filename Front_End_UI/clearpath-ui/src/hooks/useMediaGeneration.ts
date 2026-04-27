import React, { useState, useRef, useEffect, useCallback, type ReactElement } from 'react'
import {
  Film, Heart, Moon, Flame, Leaf, LayoutTemplate,
  Sun, Zap, Building2, Lightbulb,
  Smartphone, Columns, Layers,
} from 'lucide-react'
import { mediaApi, type Capabilities } from '../services/mediaApi'
import { API_URL } from '../config'

// ---------------------------------------------------------------------------
// Type Aliases
// ---------------------------------------------------------------------------

export type MediaType = 'image' | 'video'
export type VideoLength = '5' | '10' | '15' | '20'
export type CreationMode = 'guided' | 'chat' | 'editor' | 'publish'
export type StylePreset = 'cinematic' | 'corporate' | 'emotional' | 'minimal' | 'bold' | 'nature'
export type MoodTone = 'hopeful' | 'urgent' | 'calm' | 'professional' | 'warm' | 'inspiring'
export type TextPosition = 'top' | 'center' | 'bottom'
export type TextAlignment = 'left' | 'center' | 'right'
export type TextAnimation = 'none' | 'fade' | 'slide' | 'typewriter'
export type FontFamily = 'default' | 'inter' | 'roboto' | 'montserrat' | 'playfair'
export type LogoPosition =
  | 'top-left' | 'top-center' | 'top-right'
  | 'middle-left' | 'middle-center' | 'middle-right'
  | 'bottom-left' | 'bottom-center' | 'bottom-right'
export type ImageSize = '1024x1024' | '1536x1024' | '1024x1536' | '1024x1792' | '1792x1024' | 'auto'
export type Placement = 'feed' | 'stories_reels' | 'right_column' | 'carousel'
export type PreviewMode = 'feed' | 'stories'
export type RightPanelTab = 'preview' | 'gallery'

// ---------------------------------------------------------------------------
// Interfaces
// ---------------------------------------------------------------------------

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

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

export const STYLE_PRESETS: { id: StylePreset; label: string; description: string; icon: React.ReactNode }[] = [
  { id: 'cinematic', label: 'Cinematic', description: 'Film-quality visuals', icon: React.createElement(Film, { className: 'w-4 h-4' }) },
  { id: 'corporate', label: 'Corporate', description: 'Professional & clean', icon: React.createElement(LayoutTemplate, { className: 'w-4 h-4' }) },
  { id: 'emotional', label: 'Emotional', description: 'Heartfelt & touching', icon: React.createElement(Heart, { className: 'w-4 h-4' }) },
  { id: 'minimal', label: 'Minimal', description: 'Simple & elegant', icon: React.createElement(Moon, { className: 'w-4 h-4' }) },
  { id: 'bold', label: 'Bold', description: 'Vibrant & energetic', icon: React.createElement(Flame, { className: 'w-4 h-4' }) },
  { id: 'nature', label: 'Nature', description: 'Organic & serene', icon: React.createElement(Leaf, { className: 'w-4 h-4' }) },
]

export const MOOD_TONES: { id: MoodTone; label: string; icon: ReactElement }[] = [
  { id: 'hopeful', label: 'Hopeful', icon: React.createElement(Sun, { className: 'w-4 h-4' }) },
  { id: 'urgent', label: 'Urgent', icon: React.createElement(Zap, { className: 'w-4 h-4' }) },
  { id: 'calm', label: 'Calm', icon: React.createElement(Heart, { className: 'w-4 h-4' }) },
  { id: 'professional', label: 'Professional', icon: React.createElement(Building2, { className: 'w-4 h-4' }) },
  { id: 'warm', label: 'Warm', icon: React.createElement(Flame, { className: 'w-4 h-4' }) },
  { id: 'inspiring', label: 'Inspiring', icon: React.createElement(Lightbulb, { className: 'w-4 h-4' }) },
]

export const COLOR_PALETTES: ColorPalette[] = [
  { id: 'ocean', name: 'Ocean', primary: '#0ea5e9', secondary: '#0284c7', accent: '#38bdf8' },
  { id: 'sunset', name: 'Sunset', primary: '#f97316', secondary: '#ea580c', accent: '#fb923c' },
  { id: 'forest', name: 'Forest', primary: '#22c55e', secondary: '#16a34a', accent: '#4ade80' },
  { id: 'lavender', name: 'Lavender', primary: '#a855f7', secondary: '#9333ea', accent: '#c084fc' },
  { id: 'coral', name: 'Coral', primary: '#f43f5e', secondary: '#e11d48', accent: '#fb7185' },
  { id: 'gold', name: 'Gold', primary: '#eab308', secondary: '#ca8a04', accent: '#facc15' },
  { id: 'neutral', name: 'Neutral', primary: '#6b7280', secondary: '#4b5563', accent: '#9ca3af' },
  { id: 'brand', name: 'Custom', primary: '#06b6d4', secondary: '#0891b2', accent: '#22d3ee' },
]

export const TEXT_ANIMATIONS: { id: TextAnimation; label: string }[] = [
  { id: 'none', label: 'None' },
  { id: 'fade', label: 'Fade In' },
  { id: 'slide', label: 'Slide Up' },
  { id: 'typewriter', label: 'Typewriter' },
]

export const FONT_FAMILIES: { id: FontFamily; label: string }[] = [
  { id: 'default', label: 'Default (System)' },
  { id: 'inter', label: 'Inter' },
  { id: 'roboto', label: 'Roboto' },
  { id: 'montserrat', label: 'Montserrat' },
  { id: 'playfair', label: 'Playfair Display' },
]

export const LOGO_POSITIONS: LogoPosition[] = [
  'top-left', 'top-center', 'top-right',
  'middle-left', 'middle-center', 'middle-right',
  'bottom-left', 'bottom-center', 'bottom-right',
]

export const META_PLACEMENTS: { id: Placement; label: string; subtitle: string; ratio: string; size: ImageSize; icon: ReactElement }[] = [
  { id: 'feed', label: 'Feed', subtitle: 'Facebook / Instagram', ratio: '1:1', size: '1024x1024', icon: React.createElement(Smartphone, { className: 'w-5 h-5' }) },
  { id: 'stories_reels', label: 'Stories / Reels', subtitle: 'Full-screen vertical', ratio: '9:16', size: '1024x1792', icon: React.createElement(Film, { className: 'w-5 h-5' }) },
  { id: 'right_column', label: 'Right Column', subtitle: 'Marketplace / Sidebar', ratio: '1.91:1', size: '1792x1024', icon: React.createElement(Columns, { className: 'w-5 h-5' }) },
  { id: 'carousel', label: 'Carousel', subtitle: 'Multi-card swipe', ratio: '1:1', size: '1024x1024', icon: React.createElement(Layers, { className: 'w-5 h-5' }) },
]

export const WELCOME_MESSAGE: ChatMessage = {
  id: '1',
  role: 'assistant',
  content: `Welcome to **Meta Ad Creator**! I'm your AI creative strategist powered by **Claude** and **GPT Image 1.5**.

I learn from your top-performing Meta ads to create better creatives. I analyze your CTAs, demographics, and visual patterns to know what works best.

**How to use me:**
1. Upload your logo using the button below
2. Tell me what you need: "Make me a Feed ad for addiction treatment"
3. I'll generate it instantly with optimized visuals!

**Need ideas?** Just say:
- "Recommend some ad ideas"
- "Create a Stories ad for detox services"
- "Give me suggestions for carousel ads"

I'll share data-driven prompts based on your top-performing Meta ads!`,
  timestamp: new Date(),
}

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

export function useMediaGeneration() {
  // --- Guided mode state ---
  const [mediaType, setMediaType] = useState<MediaType>('video')
  const [videoLength, setVideoLength] = useState<VideoLength>('15')
  const [includeAudio, setIncludeAudio] = useState<boolean>(false)
  const [promptText, setPromptText] = useState('')
  const [overlayText, setOverlayText] = useState('')
  const [ctaText, setCtaText] = useState('')
  const [logoFile, setLogoFile] = useState<File | null>(null)
  const [logoPreview, setLogoPreview] = useState<string | null>(null)

  // Style / mood
  const [stylePreset, setStylePreset] = useState<StylePreset>('cinematic')
  const [moodTone, setMoodTone] = useState<MoodTone>('hopeful')
  const [colorPalette, setColorPalette] = useState<ColorPalette>(COLOR_PALETTES[0])
  const [customColor, setCustomColor] = useState('#06b6d4')

  // Text overlay settings
  const [textPosition, setTextPosition] = useState<TextPosition>('bottom')
  const [textAlignment, setTextAlignment] = useState<TextAlignment>('center')
  const [textAnimation, setTextAnimation] = useState<TextAnimation>('fade')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [headlineColor, setHeadlineColor] = useState<string>('')
  const [ctaTextColor, setCtaTextColor] = useState<string>('#FFFFFF')
  const [ctaBgColor, setCtaBgColor] = useState<string>('#06b6d4')
  const [ctaPadding, setCtaPadding] = useState<number>(20)
  const [headlineFontSize, setHeadlineFontSize] = useState<number>(72)
  const [ctaFontSize, setCtaFontSize] = useState<number>(42)
  const [fontFamily, setFontFamily] = useState<FontFamily>('default')
  const [textShadow, setTextShadow] = useState<boolean>(true)
  const [textOutline, setTextOutline] = useState<boolean>(false)
  const [textOutlineColor, setTextOutlineColor] = useState<string>('#000000')

  // Logo positioning
  const [logoPosition, setLogoPosition] = useState<LogoPosition>('top-right')
  const [logoScale, setLogoScale] = useState<number>(15)
  const [logoOpacity, setLogoOpacity] = useState<number>(100)

  // Meta placement
  const [placement, setPlacement] = useState<Placement>('feed')
  const [primaryText, setPrimaryText] = useState('')
  const effectiveImageSize = META_PLACEMENTS.find(p => p.id === placement)?.size ?? '1024x1024'

  // Model selection
  const [selectedModel, setSelectedModel] = useState<string>('')
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null)

  // AI Learning
  const [selectedAccount, setSelectedAccount] = useState<string | null>(null)
  const [accounts, setAccounts] = useState<MetaAccount[]>([])
  const [aiRecommendations, setAiRecommendations] = useState<VisualPatternRecommendation | null>(null)
  const [isLoadingRecommendations, setIsLoadingRecommendations] = useState(false)
  const [showAiInsights, setShowAiInsights] = useState(true)

  // Chat mode
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME_MESSAGE])
  const [chatInput, setChatInput] = useState('')

  // Right panel
  const [rightPanelTab, setRightPanelTab] = useState<RightPanelTab>('gallery')
  const [previewMode, setPreviewMode] = useState<PreviewMode>('feed')

  // Editing tools
  const [editToolsOpen, setEditToolsOpen] = useState(false)
  const [editToolLoading, setEditToolLoading] = useState(false)
  const [upscaleFactor, setUpscaleFactor] = useState<'2x' | '4x' | '8x' | '16x'>('2x')
  const [relightPrompt, setRelightPrompt] = useState('')
  const [styleRefUrl, setStyleRefUrl] = useState('')
  const [editTargetMedia, setEditTargetMedia] = useState<GeneratedMedia | null>(null)

  // Audio
  const [audioOpen, setAudioOpen] = useState(false)
  const [audioLoading, setAudioLoading] = useState(false)
  const [musicPrompt, setMusicPrompt] = useState('')
  const [musicDuration, setMusicDuration] = useState(15)
  const [sfxText, setSfxText] = useState('')
  const [sfxDuration, setSfxDuration] = useState(5)
  const [generatedAudioUrl, setGeneratedAudioUrl] = useState<string | null>(null)

  // Video editing
  const [editingMedia, setEditingMedia] = useState<GeneratedMedia | null>(null)
  const [trimStart, setTrimStart] = useState<number>(0)
  const [trimEnd, setTrimEnd] = useState<number>(8)
  const [videoDuration, setVideoDuration] = useState<number>(8)
  const [isApplyingEdits, setIsApplyingEdits] = useState(false)

  // Generation
  const [generationStep, setGenerationStep] = useState<string | null>(null)
  const [successMessage, setSuccessMessage] = useState<string | null>(null)
  const showSuccess = useCallback((msg: string) => {
    setSuccessMessage(msg)
    setTimeout(() => setSuccessMessage(null), 3000)
  }, [])
  const [isGenerating, setIsGenerating] = useState(false)
  const [generatedMedia, setGeneratedMedia] = useState<GeneratedMedia[]>(() => {
    const saved = localStorage.getItem('generatedMedia')
    if (saved) {
      try {
        const parsed = JSON.parse(saved)
        return parsed
          .filter((m: GeneratedMedia) => m.url && !m.url.startsWith('data:'))
          .map((m: GeneratedMedia) => ({
            ...m,
            timestamp: new Date(m.timestamp)
          }))
      } catch {
        localStorage.removeItem('generatedMedia')
        return []
      }
    }
    return []
  })
  const [error, setError] = useState<string | null>(null)

  // Refs
  const chatEndRef = useRef<HTMLDivElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const chatLogoInputRef = useRef<HTMLInputElement>(null)

  // ---------------------------------------------------------------------------
  // Effects
  // ---------------------------------------------------------------------------

  // Load capabilities on mount
  useEffect(() => {
    mediaApi.getCapabilities().then(setCapabilities).catch((err) => {
      console.warn('Failed to load AI model capabilities:', err?.message || err)
    })
  }, [])

  // Load media history from server on mount (supplements localStorage)
  useEffect(() => {
    const loadHistory = async () => {
      try {
        const history = await mediaApi.getHistory(20, 0)
        if (history && history.length > 0) {
          setGeneratedMedia(prev => {
            const existingIds = new Set(prev.map(m => m.id))
            const newItems: GeneratedMedia[] = history
              .filter((h: any) => !existingIds.has(h.id as string) && (h.url || h.external_url))
              .map((h: any) => ({
                id: h.id as string,
                type: ((h.media_type || h.type || 'image') as string) as MediaType,
                url: (h.url || h.external_url || '') as string,
                prompt: (h.prompt || '') as string,
                timestamp: new Date((h.created_at as string) || Date.now()),
                status: 'complete' as const,
                placement: h.placement as string | undefined,
                primary_text: h.primary_text as string | undefined,
              }))
            return newItems.length > 0 ? [...prev, ...newItems].slice(0, 30) : prev
          })
        }
      } catch {
        // Non-critical — localStorage data is the fallback
      }
    }
    loadHistory()
  }, [])

  // Reset model when media type changes
  useEffect(() => { setSelectedModel('') }, [mediaType])

  // Auto-scroll chat
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Persist generated media to localStorage
  useEffect(() => {
    if (generatedMedia.length > 0) {
      try {
        const persistableMedia = generatedMedia
          .filter(m => !m.url.startsWith('data:'))
          .slice(0, 20)

        if (persistableMedia.length > 0) {
          localStorage.setItem('generatedMedia', JSON.stringify(persistableMedia))
        }
      } catch (err) {
        console.warn('localStorage quota exceeded, clearing old media data')
        try {
          localStorage.removeItem('generatedMedia')
        } catch {
          // Ignore if removal fails
        }
      }
    }
  }, [generatedMedia])

  // Fetch Meta accounts on mount
  useEffect(() => {
    const fetchAccounts = async () => {
      try {
        const token = localStorage.getItem('auth_token')
        const response = await fetch(`${API_URL}/meta/accounts`, {
          headers: token ? { 'Authorization': `Bearer ${token}` } : {}
        })

        if (response.ok) {
          const data = await response.json()
          const accountsList = Array.isArray(data) ? data : (data.accounts || [])
          const mappedAccounts = accountsList.map((acc: { account_id: string; name: string }) => ({
            account_id: acc.account_id,
            account_name: acc.name || acc.account_id
          }))
          setAccounts(mappedAccounts)
        }
      } catch (err) {
        console.error('Failed to fetch accounts:', err)
      }
    }
    fetchAccounts()
  }, [])

  // Fetch AI recommendations when account changes
  const fetchRecommendations = useCallback(async (accountId: string | null) => {
    setIsLoadingRecommendations(true)
    try {
      const url = accountId
        ? `${API_URL}/visual-patterns/recommendations/${accountId}`
        : `${API_URL}/visual-patterns/summary`

      const response = await fetch(url, {
        headers: {
          'Authorization': `Bearer ${localStorage.getItem('auth_token')}`
        }
      })

      if (response.ok) {
        const data = await response.json()
        const recs = data.recommendations || data.recommended_settings
        if (recs) {
          setAiRecommendations(recs)
          if (recs.style_preset && STYLE_PRESETS.find(s => s.id === recs.style_preset)) {
            setStylePreset(recs.style_preset as StylePreset)
          }
          if (recs.mood_tone && MOOD_TONES.find(m => m.id === recs.mood_tone)) {
            setMoodTone(recs.mood_tone as MoodTone)
          }
        }
      }
    } catch (err) {
      console.error('Failed to fetch recommendations:', err)
    } finally {
      setIsLoadingRecommendations(false)
    }
  }, [])

  // Load global recommendations on mount
  useEffect(() => {
    fetchRecommendations(null)
  }, [fetchRecommendations])

  // ---------------------------------------------------------------------------
  // Handlers
  // ---------------------------------------------------------------------------

  const handleAccountChange = (accountId: string) => {
    setSelectedAccount(accountId || null)
    fetchRecommendations(accountId || null)
  }

  const handleLogoUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      setLogoFile(file)
      const reader = new FileReader()
      reader.onloadend = () => {
        setLogoPreview(reader.result as string)
      }
      reader.readAsDataURL(file)
    }
  }

  const handleChatLogoUpload = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      setLogoFile(file)
      const reader = new FileReader()
      reader.onloadend = () => {
        setLogoPreview(reader.result as string)
      }
      reader.readAsDataURL(file)
    }
    if (chatLogoInputRef.current) {
      chatLogoInputRef.current.value = ''
    }
  }

  const handleCustomColorChange = (color: string) => {
    setCustomColor(color)
    if (colorPalette.id === 'brand') {
      setColorPalette({
        ...colorPalette,
        primary: color,
        secondary: color,
        accent: color,
      })
    }
  }

  const resolveMediaUrl = (url: string) => {
    if (!url) return url
    return url.startsWith('/') ? `${API_URL}${url}` : url
  }

  const handleGenerate = async () => {
    if (!promptText.trim()) {
      setError('Please enter a description for your creative')
      return
    }

    setIsGenerating(true)
    setError(null)
    setGenerationStep('Optimizing prompt with AI...')

    const newMedia: GeneratedMedia = {
      id: Date.now().toString(),
      type: mediaType,
      url: '',
      prompt: promptText,
      timestamp: new Date(),
      status: 'generating'
    }

    setGeneratedMedia(prev => [newMedia, ...prev])

    // Hoist timer refs so they can be cleaned up in finally
    const stepTimer = setTimeout(() => setGenerationStep(mediaType === 'video' ? 'Generating video with AI...' : 'Generating image with AI...'), 3000)
    const stepTimer2 = setTimeout(() => setGenerationStep('Applying overlays and saving...'), 15000)

    try {
      const data = await mediaApi.generateMedia({
        media_type: mediaType,
        prompt: promptText,
        account_id: selectedAccount || undefined,
        video_length: mediaType === 'video' ? parseInt(videoLength) : undefined,
        include_audio: mediaType === 'video' ? includeAudio : undefined,
        placement: placement,
        primary_text: primaryText || undefined,
        image_size: effectiveImageSize,
        overlay_text: overlayText || undefined,
        cta_text: ctaText || undefined,
        has_logo: !!logoPreview,
        logo_base64: logoPreview || undefined,
        model: selectedModel || undefined,
        style_preset: stylePreset,
        mood_tone: moodTone,
        color_palette: {
          primary: colorPalette.primary,
          secondary: colorPalette.secondary,
          accent: colorPalette.accent,
        },
        text_overlay_settings: {
          position: textPosition,
          alignment: textAlignment,
          animation: textAnimation,
          headline_color: headlineColor || null,
          cta_text_color: ctaTextColor,
          headline_font_size: headlineFontSize,
          cta_font_size: ctaFontSize,
          font_family: fontFamily,
          text_shadow: textShadow,
          text_outline: textOutline,
          text_outline_color: textOutlineColor,
          cta_bg_color: ctaBgColor,
          cta_padding: ctaPadding,
        },
        logo_settings: logoPreview ? {
          position: logoPosition,
          max_height: 120,
          scale: logoScale / 100,
          opacity: logoOpacity / 100,
        } : null,
        apply_overlays: true,
      })

      setGeneratedMedia(prev => prev.map(m =>
        m.id === newMedia.id
          ? { ...m, url: data.url, status: 'complete', placement: data.placement, primary_text: data.primary_text }
          : m
      ))
      setRightPanelTab('preview')
      showSuccess(`${mediaType === 'video' ? 'Video' : 'Image'} generated successfully`)
    } catch (err: unknown) {
      const errorMessage = err instanceof Error ? err.message : 'Generation failed. Please try again.'

      setGeneratedMedia(prev => prev.map(m =>
        m.id === newMedia.id
          ? { ...m, status: 'error', error: errorMessage }
          : m
      ))
      setError(errorMessage)
    } finally {
      clearTimeout(stepTimer)
      clearTimeout(stepTimer2)
      setIsGenerating(false)
      setGenerationStep(null)
    }
  }

  const handleDownload = async (media: GeneratedMedia) => {
    try {
      const downloadUrl = resolveMediaUrl(media.url)
      const response = await fetch(downloadUrl)
      const blob = await response.blob()
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `media-${media.id}.${media.type === 'image' ? 'png' : 'mp4'}`
      document.body.appendChild(a)
      a.click()
      window.URL.revokeObjectURL(url)
      document.body.removeChild(a)
    } catch {
      window.open(resolveMediaUrl(media.url), '_blank')
    }
  }

  const handleSendMessage = async (overrideMessage?: string) => {
    const messageText = overrideMessage || chatInput.trim()
    if (!messageText || isGenerating) return

    const userMessage: ChatMessage = {
      id: Date.now().toString(),
      role: 'user',
      content: messageText,
      timestamp: new Date()
    }

    setMessages(prev => [...prev, userMessage])
    setChatInput('')
    setIsGenerating(true)

    try {
      const data = await mediaApi.chat({
        message: messageText,
        conversation_history: [...messages, userMessage].map(m => ({
          role: m.role as 'user' | 'assistant',
          content: m.content
        })),
        account_id: selectedAccount || null,
        logo_base64: logoPreview || null,
      })

      const assistantMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: data.message,
        timestamp: new Date(),
        media: data.generated_media ? {
          id: data.generated_media.id,
          type: data.generated_media.type,
          url: data.generated_media.url,
          prompt: data.generated_media.prompt,
          timestamp: new Date(),
          status: 'complete'
        } : undefined,
        suggestedSettings: data.suggested_settings || undefined
      }

      setMessages(prev => [...prev, assistantMessage])

      if (data.generated_media) {
        const gm = data.generated_media
        setGeneratedMedia(prev => [{
          id: gm.id,
          type: gm.type,
          url: gm.url,
          prompt: gm.prompt,
          timestamp: new Date(),
          status: 'complete',
          placement: gm.placement,
          primary_text: gm.primary_text,
        }, ...prev])
        setRightPanelTab('preview')
        showSuccess('Ad creative generated')
      }
    } catch (err) {
      const detail = err instanceof Error ? err.message : 'Chat request failed'
      const errorMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: `Sorry, I encountered an error: ${detail}. Please try again.`,
        timestamp: new Date()
      }
      setMessages(prev => [...prev, errorMessage])
      setError(detail)
    } finally {
      setIsGenerating(false)
    }
  }

  const handleClearChat = () => {
    setMessages([WELCOME_MESSAGE])
  }

  // ---------------------------------------------------------------------------
  // Return
  // ---------------------------------------------------------------------------

  return {
    // Guided mode state
    mediaType, setMediaType,
    videoLength, setVideoLength,
    includeAudio, setIncludeAudio,
    promptText, setPromptText,
    overlayText, setOverlayText,
    ctaText, setCtaText,
    logoFile, setLogoFile,
    logoPreview, setLogoPreview,

    // Style / mood
    stylePreset, setStylePreset,
    moodTone, setMoodTone,
    colorPalette, setColorPalette,
    customColor, setCustomColor,

    // Text overlay settings
    textPosition, setTextPosition,
    textAlignment, setTextAlignment,
    textAnimation, setTextAnimation,
    showAdvanced, setShowAdvanced,
    headlineColor, setHeadlineColor,
    ctaTextColor, setCtaTextColor,
    ctaBgColor, setCtaBgColor,
    ctaPadding, setCtaPadding,
    headlineFontSize, setHeadlineFontSize,
    ctaFontSize, setCtaFontSize,
    fontFamily, setFontFamily,
    textShadow, setTextShadow,
    textOutline, setTextOutline,
    textOutlineColor, setTextOutlineColor,

    // Logo positioning
    logoPosition, setLogoPosition,
    logoScale, setLogoScale,
    logoOpacity, setLogoOpacity,

    // Meta placement
    placement, setPlacement,
    primaryText, setPrimaryText,
    effectiveImageSize,

    // Model selection
    selectedModel, setSelectedModel,
    capabilities,

    // AI Learning
    selectedAccount,
    accounts,
    aiRecommendations,
    isLoadingRecommendations,
    showAiInsights, setShowAiInsights,

    // Chat mode
    messages, setMessages,
    chatInput, setChatInput,

    // Right panel
    rightPanelTab, setRightPanelTab,
    previewMode, setPreviewMode,

    // Editing tools
    editToolsOpen, setEditToolsOpen,
    editToolLoading, setEditToolLoading,
    upscaleFactor, setUpscaleFactor,
    relightPrompt, setRelightPrompt,
    styleRefUrl, setStyleRefUrl,
    editTargetMedia, setEditTargetMedia,

    // Audio
    audioOpen, setAudioOpen,
    audioLoading, setAudioLoading,
    musicPrompt, setMusicPrompt,
    musicDuration, setMusicDuration,
    sfxText, setSfxText,
    sfxDuration, setSfxDuration,
    generatedAudioUrl, setGeneratedAudioUrl,

    // Video editing
    editingMedia, setEditingMedia,
    trimStart, setTrimStart,
    trimEnd, setTrimEnd,
    videoDuration, setVideoDuration,
    isApplyingEdits, setIsApplyingEdits,

    // Generation
    isGenerating,
    generationStep,
    generatedMedia, setGeneratedMedia,
    error, setError,
    successMessage,

    // Refs
    chatEndRef,
    fileInputRef,
    chatLogoInputRef,

    // Handlers
    handleGenerate,
    handleSendMessage,
    handleDownload,
    handleClearChat,
    handleLogoUpload,
    handleChatLogoUpload,
    handleCustomColorChange,
    handleAccountChange,
    fetchRecommendations,
    resolveMediaUrl,
  }
}
