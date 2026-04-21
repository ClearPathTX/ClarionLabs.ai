import { useState, useRef, useEffect, useCallback, type ReactElement } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Video, Send, Sparkles, Download, Loader2,
  MessageSquare, Sliders, Upload, Type, ImageIcon,
  Clock, X, Trash2, ChevronDown,
  Wand2, Film, Palette, LayoutTemplate, Zap,
  Move, AlignLeft, AlignCenter, AlignRight,
  Sun, Moon, Heart, Flame, Leaf,
  Brain, TrendingUp, Building2, Lightbulb,
  Scissors, Check,
  Cpu, ArrowUpCircle, Lamp, Paintbrush, Music, Volume2
} from 'lucide-react'
import { mediaApi, type Capabilities } from '../services/mediaApi'
import { Button } from '../components/ui/Button'
import { Badge } from '../components/ui/Badge'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { ProfileButton } from '../components/ProfileButton'
import { API_URL } from '../config'

type MediaType = 'image' | 'video'
type VideoLength = '5' | '10' | '15' | '20'
type CreationMode = 'guided' | 'chat'
type StylePreset = 'cinematic' | 'corporate' | 'emotional' | 'minimal' | 'bold' | 'nature'
type MoodTone = 'hopeful' | 'urgent' | 'calm' | 'professional' | 'warm' | 'inspiring'
type TextPosition = 'top' | 'center' | 'bottom'
type TextAlignment = 'left' | 'center' | 'right'
type TextAnimation = 'none' | 'fade' | 'slide' | 'typewriter'
type FontFamily = 'default' | 'inter' | 'roboto' | 'montserrat' | 'playfair'
type LogoPosition = 'top-left' | 'top-center' | 'top-right' | 'middle-left' | 'middle-center' | 'middle-right' | 'bottom-left' | 'bottom-center' | 'bottom-right'
type ImageSize = '1024x1024' | '1536x1024' | '1024x1536' | 'auto'

interface ColorPalette {
  id: string
  name: string
  primary: string
  secondary: string
  accent: string
}

interface GeneratedMedia {
  id: string
  type: MediaType
  url: string
  prompt: string
  timestamp: Date
  status: 'generating' | 'complete' | 'error'
  error?: string
}

interface SuggestedSettings {
  media_type?: string
  video_length?: number
  overlay_text?: string  // Headline
  cta_text?: string
  primary_text?: string  // Body text
  style_preset?: string
  mood_tone?: string
  image_size?: string
  placement?: string
}

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: Date
  media?: GeneratedMedia
  suggestedSettings?: SuggestedSettings
}

interface VisualPatternRecommendation {
  style_preset: string
  mood_tone: string
  visual_guidelines: Array<{
    type: string
    importance: string
    description: string
  }>
  prompt_enhancements: string[]
}

interface MetaAccount {
  account_id: string
  account_name: string
}

const STYLE_PRESETS: { id: StylePreset; label: string; description: string; icon: React.ReactNode }[] = [
  { id: 'cinematic', label: 'Cinematic', description: 'Film-quality visuals', icon: <Film className="w-4 h-4" /> },
  { id: 'corporate', label: 'Corporate', description: 'Professional & clean', icon: <LayoutTemplate className="w-4 h-4" /> },
  { id: 'emotional', label: 'Emotional', description: 'Heartfelt & touching', icon: <Heart className="w-4 h-4" /> },
  { id: 'minimal', label: 'Minimal', description: 'Simple & elegant', icon: <Moon className="w-4 h-4" /> },
  { id: 'bold', label: 'Bold', description: 'Vibrant & energetic', icon: <Flame className="w-4 h-4" /> },
  { id: 'nature', label: 'Nature', description: 'Organic & serene', icon: <Leaf className="w-4 h-4" /> },
]

const MOOD_TONES: { id: MoodTone; label: string; icon: ReactElement }[] = [
  { id: 'hopeful', label: 'Hopeful', icon: <Sun className="w-4 h-4" /> },
  { id: 'urgent', label: 'Urgent', icon: <Zap className="w-4 h-4" /> },
  { id: 'calm', label: 'Calm', icon: <Heart className="w-4 h-4" /> },
  { id: 'professional', label: 'Professional', icon: <Building2 className="w-4 h-4" /> },
  { id: 'warm', label: 'Warm', icon: <Flame className="w-4 h-4" /> },
  { id: 'inspiring', label: 'Inspiring', icon: <Lightbulb className="w-4 h-4" /> },
]

const COLOR_PALETTES: ColorPalette[] = [
  { id: 'ocean', name: 'Ocean', primary: '#0ea5e9', secondary: '#0284c7', accent: '#38bdf8' },
  { id: 'sunset', name: 'Sunset', primary: '#f97316', secondary: '#ea580c', accent: '#fb923c' },
  { id: 'forest', name: 'Forest', primary: '#22c55e', secondary: '#16a34a', accent: '#4ade80' },
  { id: 'lavender', name: 'Lavender', primary: '#a855f7', secondary: '#9333ea', accent: '#c084fc' },
  { id: 'coral', name: 'Coral', primary: '#f43f5e', secondary: '#e11d48', accent: '#fb7185' },
  { id: 'gold', name: 'Gold', primary: '#eab308', secondary: '#ca8a04', accent: '#facc15' },
  { id: 'neutral', name: 'Neutral', primary: '#6b7280', secondary: '#4b5563', accent: '#9ca3af' },
  { id: 'brand', name: 'Custom', primary: '#06b6d4', secondary: '#0891b2', accent: '#22d3ee' },
]

const TEXT_ANIMATIONS: { id: TextAnimation; label: string }[] = [
  { id: 'none', label: 'None' },
  { id: 'fade', label: 'Fade In' },
  { id: 'slide', label: 'Slide Up' },
  { id: 'typewriter', label: 'Typewriter' },
]

const FONT_FAMILIES: { id: FontFamily; label: string }[] = [
  { id: 'default', label: 'Default (System)' },
  { id: 'inter', label: 'Inter' },
  { id: 'roboto', label: 'Roboto' },
  { id: 'montserrat', label: 'Montserrat' },
  { id: 'playfair', label: 'Playfair Display' },
]

const LOGO_POSITIONS: LogoPosition[] = [
  'top-left', 'top-center', 'top-right',
  'middle-left', 'middle-center', 'middle-right',
  'bottom-left', 'bottom-center', 'bottom-right',
]

const IMAGE_SIZES: { id: ImageSize; label: string; ratio: string; use: string }[] = [
  { id: '1024x1024', label: 'Square', ratio: '1:1', use: 'Instagram posts' },
  { id: '1536x1024', label: 'Landscape', ratio: '3:2', use: 'Facebook/Website banners' },
  { id: '1024x1536', label: 'Portrait', ratio: '2:3', use: 'Pinterest/Stories' },
  { id: 'auto', label: 'Auto', ratio: 'AI', use: 'Let AI decide best ratio' },
]

const WELCOME_MESSAGE: ChatMessage = {
  id: '1',
  role: 'assistant',
  content: `Welcome to Media Generator! I'm your AI creative strategist powered by **Claude** and **GPT Image 1.5**.

🧠 **I learn from your top-performing Meta ads** to create better creatives. I analyze your CTAs, demographics, and visual patterns to know what works best.

**How to use me:**
1. Upload your logo using the button below
2. Tell me what you need: "Make me an ad for addiction treatment"
3. I'll generate it instantly with optimized visuals!

**Need ideas?** Just say:
- "Recommend some ad ideas"
- "What should I create?"
- "Give me suggestions"

I'll share data-driven prompts based on your top-performing ads!`,
  timestamp: new Date(),
}

export const MediaGenerator = () => {
  const navigate = useNavigate()

  // Mode state
  const [creationMode, setCreationMode] = useState<CreationMode>('guided')

  // Guided mode state
  const [mediaType, setMediaType] = useState<MediaType>('video')
  const [videoLength, setVideoLength] = useState<VideoLength>('15')
  const [includeAudio, setIncludeAudio] = useState<boolean>(false)  // AI-generated audio (can include speech)
  const [promptText, setPromptText] = useState('')
  const [overlayText, setOverlayText] = useState('')
  const [ctaText, setCtaText] = useState('')
  const [logoFile, setLogoFile] = useState<File | null>(null)
  const [logoPreview, setLogoPreview] = useState<string | null>(null)

  // New enhanced controls
  const [stylePreset, setStylePreset] = useState<StylePreset>('cinematic')
  const [moodTone, setMoodTone] = useState<MoodTone>('hopeful')
  const [colorPalette, setColorPalette] = useState<ColorPalette>(COLOR_PALETTES[0])
  const [customColor, setCustomColor] = useState('#06b6d4')
  const [textPosition, setTextPosition] = useState<TextPosition>('bottom')
  const [textAlignment, setTextAlignment] = useState<TextAlignment>('center')
  const [textAnimation, setTextAnimation] = useState<TextAnimation>('fade')
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [headlineColor, setHeadlineColor] = useState<string>('')  // Empty = auto-detect
  const [ctaTextColor, setCtaTextColor] = useState<string>('#FFFFFF')  // Default white
  // CTA button styling
  const [ctaBgColor, setCtaBgColor] = useState<string>('#06b6d4')  // Cyan default
  const [ctaPadding, setCtaPadding] = useState<number>(20)  // Default padding
  // New font options
  const [headlineFontSize, setHeadlineFontSize] = useState<number>(72)
  const [ctaFontSize, setCtaFontSize] = useState<number>(42)
  const [fontFamily, setFontFamily] = useState<FontFamily>('default')
  // New text styling options
  const [textShadow, setTextShadow] = useState<boolean>(true)
  const [textOutline, setTextOutline] = useState<boolean>(false)
  const [textOutlineColor, setTextOutlineColor] = useState<string>('#000000')
  // New logo positioning and styling
  const [logoPosition, setLogoPosition] = useState<LogoPosition>('top-right')
  const [logoScale, setLogoScale] = useState<number>(15) // 15% of video width
  const [logoOpacity, setLogoOpacity] = useState<number>(100) // 100% opacity
  // Image size/aspect ratio
  const [imageSize, setImageSize] = useState<ImageSize>('1024x1024')

  // Model selection (Freepik + built-in)
  const [selectedModel, setSelectedModel] = useState<string>('')
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null)

  // Editing tools state
  const [editToolsOpen, setEditToolsOpen] = useState(false)
  const [editToolLoading, setEditToolLoading] = useState(false)
  const [upscaleFactor, setUpscaleFactor] = useState<'2x' | '4x' | '8x' | '16x'>('2x')
  const [relightPrompt, setRelightPrompt] = useState('')
  const [styleRefUrl, setStyleRefUrl] = useState('')
  const [editTargetMedia, setEditTargetMedia] = useState<GeneratedMedia | null>(null)

  // Audio generation state
  const [audioOpen, setAudioOpen] = useState(false)
  const [audioLoading, setAudioLoading] = useState(false)
  const [musicPrompt, setMusicPrompt] = useState('')
  const [musicDuration, setMusicDuration] = useState(15)
  const [sfxText, setSfxText] = useState('')
  const [sfxDuration, setSfxDuration] = useState(5)
  const [generatedAudioUrl, setGeneratedAudioUrl] = useState<string | null>(null)

  // Video editing state
  const [editingMedia, setEditingMedia] = useState<GeneratedMedia | null>(null)
  const [trimStart, setTrimStart] = useState<number>(0)
  const [trimEnd, setTrimEnd] = useState<number>(8)
  const [videoDuration, setVideoDuration] = useState<number>(8)
  const [isApplyingEdits, setIsApplyingEdits] = useState(false)

  // AI Learning state - for visual pattern recommendations
  const [selectedAccount, setSelectedAccount] = useState<string | null>(null)
  const [accounts, setAccounts] = useState<MetaAccount[]>([])
  const [aiRecommendations, setAiRecommendations] = useState<VisualPatternRecommendation | null>(null)
  const [isLoadingRecommendations, setIsLoadingRecommendations] = useState(false)
  const [showAiInsights, setShowAiInsights] = useState(true)

  // Chat mode state
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME_MESSAGE])
  const [chatInput, setChatInput] = useState('')

  // Generation state
  const [isGenerating, setIsGenerating] = useState(false)
  const [generatedMedia, setGeneratedMedia] = useState<GeneratedMedia[]>(() => {
    // Load from localStorage on initial render
    const saved = localStorage.getItem('generatedMedia')
    if (saved) {
      try {
        const parsed = JSON.parse(saved)
        // Filter out any base64 data URLs that might have been saved
        // and convert timestamp strings back to Date objects
        return parsed
          .filter((m: GeneratedMedia) => m.url && !m.url.startsWith('data:'))
          .map((m: GeneratedMedia) => ({
            ...m,
            timestamp: new Date(m.timestamp)
          }))
      } catch {
        // If parsing fails, clear corrupted data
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

  // Load Freepik capabilities on mount
  useEffect(() => {
    mediaApi.getCapabilities().then(setCapabilities).catch((err) => {
      console.warn('Failed to load AI model capabilities:', err?.message || err)
    })
  }, [])

  // Reset model when media type changes
  useEffect(() => { setSelectedModel('') }, [mediaType])

  // Auto-scroll chat
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Persist generated media to localStorage (only non-base64 URLs to avoid quota issues)
  useEffect(() => {
    if (generatedMedia.length > 0) {
      try {
        // Filter out base64 data URLs to avoid localStorage quota issues
        // Only persist media with actual URLs (not data:image/png;base64,...)
        const persistableMedia = generatedMedia
          .filter(m => !m.url.startsWith('data:'))
          .slice(0, 20) // Keep only last 20 items

        if (persistableMedia.length > 0) {
          localStorage.setItem('generatedMedia', JSON.stringify(persistableMedia))
        }
      } catch (err) {
        // If quota exceeded, clear old data and try again with fewer items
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
        console.log('Fetching Meta accounts from:', `${API_URL}/meta/accounts`)
        const token = localStorage.getItem('auth_token')
        console.log('Auth token present:', !!token)

        const response = await fetch(`${API_URL}/meta/accounts`, {
          headers: token ? {
            'Authorization': `Bearer ${token}`
          } : {}
        })

        console.log('Accounts response status:', response.status)

        if (response.ok) {
          const data = await response.json()
          console.log('Accounts data received:', data)
          // API returns array directly, not wrapped in {accounts: []}
          const accountsList = Array.isArray(data) ? data : (data.accounts || [])
          console.log('Parsed accounts list:', accountsList)
          const mappedAccounts = accountsList.map((acc: { account_id: string; name: string }) => ({
            account_id: acc.account_id,
            account_name: acc.name || acc.account_id
          }))
          console.log('Mapped accounts:', mappedAccounts)
          setAccounts(mappedAccounts)
        } else {
          const errorText = await response.text()
          console.error('Failed to fetch accounts - Status:', response.status, 'Error:', errorText)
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
          // Auto-apply the recommended settings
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

  // Handle account selection
  const handleAccountChange = (accountId: string) => {
    setSelectedAccount(accountId || null)
    fetchRecommendations(accountId || null)
  }

  // Handle logo upload (guided mode)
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

  // Handle logo upload from chat mode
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
    // Reset the input so the same file can be selected again
    if (chatLogoInputRef.current) {
      chatLogoInputRef.current.value = ''
    }
  }

  // Handle custom color for brand palette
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

  // Generate media (guided mode)
  const handleGenerate = async () => {
    if (!promptText.trim()) {
      setError('Please enter a description for your creative')
      return
    }

    setIsGenerating(true)
    setError(null)

    const newMedia: GeneratedMedia = {
      id: Date.now().toString(),
      type: mediaType,
      url: '',
      prompt: promptText,
      timestamp: new Date(),
      status: 'generating'
    }

    setGeneratedMedia(prev => [newMedia, ...prev])

    try {
      // Debug: log what we're sending
      console.log('MediaGenerator: Sending request with:', {
        hasLogoFile: !!logoFile,
        hasLogoPreview: !!logoPreview,
        logoPreviewLength: logoPreview?.length || 0,
        overlayText,
        ctaText
      })

      const response = await fetch(`${API_URL}/media/generate`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('auth_token')}`
        },
        body: JSON.stringify({
          media_type: mediaType,
          prompt: promptText,
          account_id: selectedAccount || null,  // Pass account for AI learning
          video_length: mediaType === 'video' ? parseInt(videoLength) : null,
          include_audio: mediaType === 'video' ? includeAudio : null,  // AI-generated audio for videos
          image_size: mediaType === 'image' ? imageSize : null,
          overlay_text: overlayText || null,
          cta_text: ctaText || null,
          has_logo: !!logoPreview,  // Use logoPreview instead of logoFile to be accurate
          logo_base64: logoPreview || null,  // Send the base64 logo image
          // Model override (empty = default per media type)
          model: selectedModel || null,
          // New enhanced parameters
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
            headline_color: headlineColor || null,  // null = auto-detect based on background
            cta_text_color: ctaTextColor,
            // Font options
            headline_font_size: headlineFontSize,
            cta_font_size: ctaFontSize,
            font_family: fontFamily,
            // Text styling options
            text_shadow: textShadow,
            text_outline: textOutline,
            text_outline_color: textOutlineColor,
            // CTA button styling
            cta_bg_color: ctaBgColor,
            cta_padding: ctaPadding,
          },
          // Logo settings
          logo_settings: logoPreview ? {
            position: logoPosition,
            max_height: 120,
            scale: logoScale / 100,
            opacity: logoOpacity / 100,
          } : null,
          apply_overlays: true  // Enable overlay compositing
        })
      })

      if (!response.ok) {
        // Try to get error detail from response
        let errorDetail = 'Failed to generate media'
        try {
          const errorData = await response.json()
          errorDetail = errorData.detail || errorData.message || errorDetail
        } catch {
          // Use status text if JSON parsing fails
          errorDetail = response.statusText || errorDetail
        }
        throw new Error(errorDetail)
      }

      const data = await response.json()

      setGeneratedMedia(prev => prev.map(m =>
        m.id === newMedia.id
          ? { ...m, url: data.url, status: 'complete' }
          : m
      ))
    } catch (err: unknown) {
      const errorMessage = err instanceof Error ? err.message : 'Generation failed. Please try again.'

      setGeneratedMedia(prev => prev.map(m =>
        m.id === newMedia.id
          ? { ...m, status: 'error', error: errorMessage }
          : m
      ))
      setError(errorMessage)
    } finally {
      setIsGenerating(false)
    }
  }

  // Helper to resolve media URLs (prepend API_URL for relative paths)
  const resolveMediaUrl = (url: string) => {
    if (!url) return url
    return url.startsWith('/') ? `${API_URL}${url}` : url
  }

  // Download media
  const handleDownload = async (media: GeneratedMedia) => {
    try {
      // Prepend API_URL for relative paths (e.g., /media/file/{id})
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
    } catch (err) {
      // Fallback: open in new tab
      window.open(resolveMediaUrl(media.url), '_blank')
    }
  }

  // Send chat message
  const handleSendMessage = async () => {
    if (!chatInput.trim() || isGenerating) return

    const userMessage: ChatMessage = {
      id: Date.now().toString(),
      role: 'user',
      content: chatInput,
      timestamp: new Date()
    }

    setMessages(prev => [...prev, userMessage])
    setChatInput('')
    setIsGenerating(true)

    try {
      const response = await fetch(`${API_URL}/media/chat`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('auth_token')}`
        },
        body: JSON.stringify({
          message: chatInput,
          conversation_history: messages.map(m => ({
            role: m.role,
            content: m.content
          })),
          account_id: selectedAccount || null,  // Pass selected account for AI learning
          logo_base64: logoPreview || null       // Pass logo if uploaded
        })
      })

      if (!response.ok) {
        throw new Error('Failed to get response')
      }

      const data = await response.json()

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
        setGeneratedMedia(prev => [{
          id: data.generated_media.id,
          type: data.generated_media.type,
          url: data.generated_media.url,
          prompt: data.generated_media.prompt,
          timestamp: new Date(),
          status: 'complete'
        }, ...prev])
      }
    } catch (err) {
      const errorMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        role: 'assistant',
        content: 'Sorry, I encountered an error. Please try again.',
        timestamp: new Date()
      }
      setMessages(prev => [...prev, errorMessage])
    } finally {
      setIsGenerating(false)
    }
  }

  const handleClearChat = () => {
    setMessages([WELCOME_MESSAGE])
  }

  return (
    <div className="h-screen flex flex-col hexagon-bg">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-rose-500/20 px-6 py-4 flex-shrink-0 relative shadow-lg shadow-rose-500/5">
        {/* Subtle top glow line */}
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-rose-500/30 to-transparent"></div>

        <div className="max-w-full flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div
              className="relative group cursor-pointer"
              onClick={() => navigate('/home')}
            >
              <div className="absolute -inset-1 bg-gradient-to-r from-rose-500 to-pink-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
              <div className="relative w-11 h-11 rounded-xl bg-gradient-to-br from-rose-500 to-pink-600 flex items-center justify-center shadow-lg shadow-rose-500/30">
                <Video className="w-6 h-6 text-white" />
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-rose-400" />
              <div className="flex flex-col">
                <h1 className="text-xl font-bold bg-gradient-to-r from-white via-rose-100 to-pink-100 bg-clip-text text-transparent">
                  Media Generator
                </h1>
                <p className="text-xs text-rose-400/70 font-medium flex items-center gap-2">
                  <Badge variant="success" className="text-xs bg-gradient-to-r from-rose-500/20 to-pink-500/20 border-rose-500/30">Claude + Veo 3</Badge>
                </p>
              </div>
            </div>
          </div>

          {/* Mode Toggle */}
          <div className="flex items-center gap-1 bg-navy-800/60 rounded-full p-1.5 border border-navy-700/50 shadow-inner">
            <button
              onClick={() => setCreationMode('guided')}
              className={`flex items-center gap-2 px-5 py-2.5 rounded-full text-sm font-medium transition-all duration-300 ${
                creationMode === 'guided'
                  ? 'bg-gradient-to-r from-rose-500 to-pink-600 text-white shadow-lg shadow-rose-500/30'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
              }`}
            >
              <Sliders className="w-4 h-4" />
              Guided
            </button>
            <button
              onClick={() => setCreationMode('chat')}
              className={`flex items-center gap-2 px-5 py-2.5 rounded-full text-sm font-medium transition-all duration-300 ${
                creationMode === 'chat'
                  ? 'bg-gradient-to-r from-rose-500 to-pink-600 text-white shadow-lg shadow-rose-500/30'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
              }`}
            >
              <MessageSquare className="w-4 h-4" />
              Chat
            </button>
          </div>

          <div className="flex items-center gap-2">
            {creationMode === 'chat' && (
              <Button
                variant="tertiary"
                size="sm"
                onClick={handleClearChat}
                className="rounded-full hover:shadow-lg hover:shadow-red-500/40 hover:scale-105 active:scale-95 transition-all duration-200"
              >
                <Trash2 className="w-4 h-4 mr-2" />
                Clear
              </Button>
            )}
            <ProfileButton />
          </div>
        </div>

        {/* Bottom subtle glow line */}
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-rose-500/20 to-transparent"></div>
      </header>

      <main className="flex-1 flex overflow-hidden">
        {/* Left Panel - Controls or Chat */}
        <div className="flex-1 flex flex-col overflow-hidden">
          {creationMode === 'guided' ? (
            /* Guided Mode */
            <div className="flex-1 overflow-y-auto px-6 py-6">
              <div className="max-w-3xl mx-auto space-y-6">
                {/* AI Learning Panel */}
                <div className="bg-gradient-to-br from-emerald-900/30 via-teal-900/20 to-cyan-900/30 border border-emerald-500/30 backdrop-blur-md shadow-xl rounded-2xl">
                  <div className="px-6 py-4 border-b border-emerald-500/20 bg-gradient-to-r from-emerald-500/10 to-teal-500/10">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 to-teal-600 flex items-center justify-center shadow-lg shadow-emerald-500/30">
                          <Brain className="w-5 h-5 text-white" />
                        </div>
                        <div>
                          <h2 className="text-lg font-bold text-white flex items-center gap-2">
                            AI Learning
                            {isLoadingRecommendations && <Loader2 className="w-4 h-4 animate-spin text-emerald-400" />}
                          </h2>
                          <p className="text-xs text-emerald-400/70">Learning from your top-performing ads</p>
                        </div>
                      </div>
                      <button
                        onClick={() => setShowAiInsights(!showAiInsights)}
                        className="text-gray-400 hover:text-white transition-colors"
                      >
                        <ChevronDown className={`w-5 h-5 transition-transform ${showAiInsights ? '' : '-rotate-90'}`} />
                      </button>
                    </div>
                  </div>

                  {showAiInsights && (
                    <div className="p-6 space-y-4">
                      {/* Account Selector */}
                      <div>
                        <label className="block text-sm font-semibold text-gray-200 mb-2 flex items-center gap-2">
                          <Building2 className="w-4 h-4 text-emerald-400" />
                          Learn From Account
                        </label>
                        <Select
                          value={selectedAccount || '__all__'}
                          onValueChange={(val) => handleAccountChange(val === '__all__' ? '' : val)}
                        >
                          <SelectTrigger className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white focus:outline-none focus:border-emerald-500/50 focus:ring-2 focus:ring-emerald-500/20 cursor-pointer">
                            <SelectValue placeholder="All Accounts (Global Patterns)" />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="__all__">All Accounts (Global Patterns)</SelectItem>
                            {accounts.map((account) => (
                              <SelectItem key={account.account_id} value={account.account_id}>
                                {account.account_name || account.account_id}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>

                      {/* AI Recommendations Display */}
                      {aiRecommendations && (
                        <div className="space-y-3">
                          <div className="flex items-center gap-2 text-sm text-emerald-300">
                            <TrendingUp className="w-4 h-4" />
                            <span className="font-medium">What Works Best:</span>
                          </div>

                          <div className="grid grid-cols-2 gap-3">
                            <div className="p-3 bg-navy-800/50 rounded-lg border border-navy-700/50">
                              <p className="text-xs text-gray-400 mb-1">Recommended Style</p>
                              <p className="text-sm font-semibold text-white capitalize">{aiRecommendations.style_preset || 'corporate'}</p>
                            </div>
                            <div className="p-3 bg-navy-800/50 rounded-lg border border-navy-700/50">
                              <p className="text-xs text-gray-400 mb-1">Recommended Mood</p>
                              <p className="text-sm font-semibold text-white capitalize">{aiRecommendations.mood_tone || 'hopeful'}</p>
                            </div>
                          </div>

                          {aiRecommendations.visual_guidelines && aiRecommendations.visual_guidelines.length > 0 && (
                            <div className="space-y-2">
                              {aiRecommendations.visual_guidelines.slice(0, 3).map((guideline, idx) => (
                                <div key={idx} className="flex items-start gap-2 text-xs">
                                  <span className={`px-1.5 py-0.5 rounded text-white font-medium ${
                                    guideline.importance === 'high' ? 'bg-emerald-500' : 'bg-teal-600'
                                  }`}>
                                    {guideline.importance === 'high' ? 'Key' : 'Tip'}
                                  </span>
                                  <span className="text-gray-300">{guideline.description}</span>
                                </div>
                              ))}
                            </div>
                          )}

                          <p className="text-xs text-emerald-400/60 flex items-center gap-1">
                            <Sparkles className="w-3 h-3" />
                            These patterns are automatically applied to your prompts
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* Main Card */}
                <div className="bg-gradient-to-br from-navy-800/90 via-navy-850/90 to-navy-900/90 border border-rose-500/20 backdrop-blur-md shadow-xl rounded-2xl overflow-hidden">
                  {/* Card Header */}
                  <div className="px-6 py-5 border-b border-rose-500/20 bg-gradient-to-r from-rose-500/5 to-pink-500/5">
                    <div className="flex items-center gap-3">
                      <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-rose-500 to-pink-600 flex items-center justify-center shadow-lg shadow-rose-500/30">
                        <Wand2 className="w-5 h-5 text-white" />
                      </div>
                      <div>
                        <h2 className="text-lg font-bold text-white">Create Your Ad</h2>
                        <p className="text-xs text-gray-400">Configure your creative settings</p>
                      </div>
                    </div>
                  </div>

                  <div className="p-6 space-y-6">
                    {/* Media Type Selection */}
                    <div>
                      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                        <Zap className="w-4 h-4 text-rose-400" />
                        Media Type
                      </label>
                      <div className="grid grid-cols-2 gap-4">
                        <button
                          onClick={() => setMediaType('image')}
                          className={`group relative p-5 rounded-xl border-2 transition-all duration-300 ${
                            mediaType === 'image'
                              ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                              : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50 hover:bg-navy-700/50'
                          }`}
                        >
                          <div className={`absolute inset-0 rounded-xl bg-gradient-to-br from-rose-500/20 to-pink-500/20 opacity-0 group-hover:opacity-100 transition-opacity duration-300 ${mediaType === 'image' ? 'opacity-100' : ''}`}></div>
                          <ImageIcon className={`w-10 h-10 mx-auto mb-3 transition-colors ${mediaType === 'image' ? 'text-rose-400' : 'text-gray-400 group-hover:text-rose-400'}`} />
                          <p className={`text-sm font-bold ${mediaType === 'image' ? 'text-white' : 'text-gray-300'}`}>Image</p>
                          <p className="text-xs text-gray-500 mt-1">GPT Image 1.5 powered</p>
                        </button>
                        <button
                          onClick={() => setMediaType('video')}
                          className={`group relative p-5 rounded-xl border-2 transition-all duration-300 ${
                            mediaType === 'video'
                              ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                              : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50 hover:bg-navy-700/50'
                          }`}
                        >
                          <div className={`absolute inset-0 rounded-xl bg-gradient-to-br from-rose-500/20 to-pink-500/20 opacity-0 group-hover:opacity-100 transition-opacity duration-300 ${mediaType === 'video' ? 'opacity-100' : ''}`}></div>
                          <Film className={`w-10 h-10 mx-auto mb-3 transition-colors ${mediaType === 'video' ? 'text-rose-400' : 'text-gray-400 group-hover:text-rose-400'}`} />
                          <p className={`text-sm font-bold ${mediaType === 'video' ? 'text-white' : 'text-gray-300'}`}>Video</p>
                          <p className="text-xs text-gray-500 mt-1">Google Veo 3</p>
                        </button>
                      </div>
                    </div>

                    {/* AI Model Selection */}
                    {capabilities && (
                      <div className="animate-fadeIn">
                        <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                          <Cpu className="w-4 h-4 text-rose-400" />
                          AI Model
                        </label>
                        <div className="grid grid-cols-2 gap-3">
                          {Object.entries(
                            mediaType === 'image' ? capabilities.image_models : capabilities.video_models
                          )
                            .filter(([, m]) => m.available)
                            .map(([key, m]) => {
                              const isActive = selectedModel === key || (!selectedModel && m.default)
                              return (
                                <button
                                  key={key}
                                  onClick={() => setSelectedModel(selectedModel === key ? '' : key)}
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
                                    <p className={`text-xs leading-snug ${isActive ? 'text-rose-300/80' : 'text-gray-500'}`}>{m.description}</p>
                                    {m.default && !selectedModel && (
                                      <span className="mt-2 inline-block text-[10px] bg-rose-500/30 text-rose-300 px-2 py-0.5 rounded-full font-semibold">default</span>
                                    )}
                                  </div>
                                </button>
                              )
                            })}
                        </div>
                      </div>
                    )}

                    {/* Video Length (only for video) */}
                    {mediaType === 'video' && (
                      <div className="animate-fadeIn">
                        <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                          <Clock className="w-4 h-4 text-rose-400" />
                          Video Length
                        </label>
                        <div className="flex gap-3">
                          {([
                            { value: '5' as VideoLength, label: '4 sec', description: 'Short clip' },
                            { value: '10' as VideoLength, label: '6 sec', description: 'Medium clip' },
                            { value: '15' as VideoLength, label: '8 sec', description: 'Long clip' },
                          ]).map((opt) => (
                            <button
                              key={opt.value}
                              onClick={() => setVideoLength(opt.value)}
                              className={`flex-1 py-4 px-4 rounded-xl border-2 transition-all duration-300 ${
                                videoLength === opt.value
                                  ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                                  : 'border-navy-600 bg-navy-700/30 text-gray-400 hover:border-rose-500/50 hover:bg-navy-700/50'
                              }`}
                            >
                              <span className={`text-lg font-bold ${videoLength === opt.value ? 'text-white' : 'text-gray-300'}`}>{opt.label}</span>
                              <span className={`block text-xs mt-1 ${videoLength === opt.value ? 'text-rose-300' : 'text-gray-500'}`}>{opt.description}</span>
                            </button>
                          ))}
                        </div>
                        <p className="text-xs text-gray-500 mt-2 text-center">
                          Powered by Google Veo 3
                        </p>

                        {/* Audio Toggle */}
                        <div className="mt-4 p-3 bg-navy-700/30 rounded-xl border border-navy-600/50">
                          <label className="flex items-center justify-between cursor-pointer">
                            <div className="flex items-center gap-2">
                              <span className="text-sm font-medium text-gray-300">AI-Generated Audio</span>
                              <span className="text-xs text-gray-500">(may include speech)</span>
                            </div>
                            <div className="relative">
                              <input
                                type="checkbox"
                                checked={includeAudio}
                                onChange={(e) => setIncludeAudio(e.target.checked)}
                                className="sr-only peer"
                              />
                              <div className="w-11 h-6 bg-navy-600 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-rose-500"></div>
                            </div>
                          </label>
                        </div>
                      </div>
                    )}

                    {/* Image Size/Aspect Ratio (only for images) */}
                    {mediaType === 'image' && (
                      <div className="animate-fadeIn">
                        <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                          <ImageIcon className="w-4 h-4 text-rose-400" />
                          Image Size / Aspect Ratio
                        </label>
                        <div className="grid grid-cols-4 gap-2">
                          {IMAGE_SIZES.map((size) => (
                            <button
                              key={size.id}
                              onClick={() => setImageSize(size.id)}
                              className={`group relative p-3 rounded-xl border-2 transition-all duration-300 ${
                                imageSize === size.id
                                  ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                                  : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50 hover:bg-navy-700/50'
                              }`}
                              title={size.use}
                            >
                              {/* Visual aspect ratio preview */}
                              <div className="flex justify-center mb-2">
                                <div
                                  className={`border-2 ${imageSize === size.id ? 'border-rose-400' : 'border-gray-500'}`}
                                  style={{
                                    width: size.id === '1024x1024' ? '24px' :
                                           size.id === '1536x1024' ? '30px' :
                                           size.id === '1024x1536' ? '18px' : '22px',
                                    height: size.id === '1024x1024' ? '24px' :
                                            size.id === '1536x1024' ? '20px' :
                                            size.id === '1024x1536' ? '27px' : '22px',
                                  }}
                                />
                              </div>
                              <p className={`text-xs font-bold text-center ${imageSize === size.id ? 'text-white' : 'text-gray-300'}`}>{size.label}</p>
                              <p className={`text-xs text-center ${imageSize === size.id ? 'text-rose-300' : 'text-gray-500'}`}>{size.ratio}</p>
                            </button>
                          ))}
                        </div>
                        <p className="text-xs text-gray-500 mt-2 text-center">
                          {IMAGE_SIZES.find(s => s.id === imageSize)?.use}
                        </p>
                      </div>
                    )}

                    {/* Style Presets */}
                    <div>
                      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                        <Palette className="w-4 h-4 text-rose-400" />
                        Style Preset
                      </label>
                      <div className="grid grid-cols-3 gap-3">
                        {STYLE_PRESETS.map((preset) => (
                          <button
                            key={preset.id}
                            onClick={() => setStylePreset(preset.id)}
                            className={`group relative p-4 rounded-xl border-2 transition-all duration-300 ${
                              stylePreset === preset.id
                                ? 'border-rose-500 bg-gradient-to-br from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                                : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50 hover:bg-navy-700/50'
                            }`}
                          >
                            <div className={`flex items-center gap-2 mb-1 ${stylePreset === preset.id ? 'text-rose-400' : 'text-gray-400 group-hover:text-rose-400'}`}>
                              {preset.icon}
                              <span className={`text-sm font-bold ${stylePreset === preset.id ? 'text-white' : 'text-gray-300'}`}>{preset.label}</span>
                            </div>
                            <p className="text-xs text-gray-500">{preset.description}</p>
                          </button>
                        ))}
                      </div>
                    </div>

                    {/* Mood/Tone Selector */}
                    <div>
                      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                        <Sun className="w-4 h-4 text-rose-400" />
                        Mood / Tone
                      </label>
                      <div className="flex flex-wrap gap-2">
                        {MOOD_TONES.map((mood) => (
                          <button
                            key={mood.id}
                            onClick={() => setMoodTone(mood.id)}
                            className={`px-4 py-2.5 rounded-full border-2 transition-all duration-300 flex items-center gap-2 ${
                              moodTone === mood.id
                                ? 'border-rose-500 bg-gradient-to-r from-rose-500/20 to-pink-500/20 text-white shadow-lg shadow-rose-500/20'
                                : 'border-navy-600 bg-navy-700/30 text-gray-400 hover:border-rose-500/50 hover:text-white'
                            }`}
                          >
                            <span>{mood.icon}</span>
                            <span className="text-sm font-medium">{mood.label}</span>
                          </button>
                        ))}
                      </div>
                    </div>

                    {/* Color Palette Picker */}
                    <div>
                      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                        <Palette className="w-4 h-4 text-rose-400" />
                        Color Palette
                      </label>
                      <div className="flex flex-wrap gap-3">
                        {COLOR_PALETTES.map((palette) => (
                          <button
                            key={palette.id}
                            onClick={() => setColorPalette(palette)}
                            className={`group relative flex items-center gap-2 px-4 py-3 rounded-xl border-2 transition-all duration-300 ${
                              colorPalette.id === palette.id
                                ? 'border-rose-500 bg-gradient-to-r from-rose-500/10 to-pink-500/10 shadow-lg shadow-rose-500/20'
                                : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50'
                            }`}
                          >
                            <div className="flex -space-x-1">
                              <div className="w-5 h-5 rounded-full border-2 border-navy-800" style={{ backgroundColor: palette.primary }}></div>
                              <div className="w-5 h-5 rounded-full border-2 border-navy-800" style={{ backgroundColor: palette.secondary }}></div>
                              <div className="w-5 h-5 rounded-full border-2 border-navy-800" style={{ backgroundColor: palette.accent }}></div>
                            </div>
                            <span className={`text-sm font-medium ${colorPalette.id === palette.id ? 'text-white' : 'text-gray-400'}`}>{palette.name}</span>
                          </button>
                        ))}
                      </div>
                      {/* Custom color picker for Brand palette */}
                      {colorPalette.id === 'brand' && (
                        <div className="mt-3 flex items-center gap-3 p-3 bg-navy-700/30 rounded-xl border border-navy-600">
                          <label className="text-sm text-gray-400">Custom Color:</label>
                          <input
                            type="color"
                            value={customColor}
                            onChange={(e) => handleCustomColorChange(e.target.value)}
                            className="w-10 h-10 rounded-lg cursor-pointer border-2 border-navy-500"
                          />
                          <span className="text-sm text-gray-300 font-mono">{customColor}</span>
                        </div>
                      )}
                    </div>

                    {/* Creative Prompt */}
                    <div>
                      <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                        <Sparkles className="w-4 h-4 text-rose-400" />
                        Creative Description
                      </label>
                      <textarea
                        value={promptText}
                        onChange={(e) => setPromptText(e.target.value)}
                        placeholder="Describe your ad creative... e.g., 'A serene sunrise over mountains with a person meditating, conveying hope and new beginnings for recovery journey'"
                        className="w-full h-32 px-5 py-4 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 focus:ring-2 focus:ring-rose-500/20 resize-none transition-all duration-300 hover:border-navy-500"
                      />
                    </div>

                    {/* Text Overlays with Advanced Controls */}
                    <div>
                      <div className="flex items-center justify-between mb-3">
                        <label className="text-sm font-semibold text-gray-200 flex items-center gap-2">
                          <Type className="w-4 h-4 text-rose-400" />
                          Text Overlays
                          <span className="text-xs text-green-400/80 font-normal">(auto-applied to image)</span>
                        </label>
                        <button
                          onClick={() => setShowAdvanced(!showAdvanced)}
                          className="text-xs text-rose-400 hover:text-rose-300 flex items-center gap-1 transition-colors"
                        >
                          Advanced
                          <ChevronDown className={`w-3 h-3 transition-transform ${showAdvanced ? 'rotate-180' : ''}`} />
                        </button>
                      </div>

                      <p className="text-xs text-gray-500 mb-3">
                        Your text will be automatically added to the generated image with professional styling.
                      </p>

                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <label className="block text-xs text-gray-400 mb-2">Hook / Headline</label>
                          <input
                            type="text"
                            value={overlayText}
                            onChange={(e) => setOverlayText(e.target.value)}
                            placeholder="Your journey starts here"
                            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 focus:ring-2 focus:ring-rose-500/20 transition-all duration-300 hover:border-navy-500"
                          />
                        </div>
                        <div>
                          <label className="block text-xs text-gray-400 mb-2">Call to Action</label>
                          <input
                            type="text"
                            value={ctaText}
                            onChange={(e) => setCtaText(e.target.value)}
                            placeholder="Call Now"
                            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 focus:ring-2 focus:ring-rose-500/20 transition-all duration-300 hover:border-navy-500"
                          />
                        </div>
                      </div>

                      {/* Advanced Text Controls */}
                      {showAdvanced && (
                        <div className="mt-4 p-4 bg-navy-700/30 rounded-xl border border-navy-600/50 space-y-4 animate-fadeIn">
                          {/* Text Position */}
                          <div>
                            <label className="block text-xs text-gray-400 mb-2 flex items-center gap-2">
                              <Move className="w-3 h-3" />
                              Position
                            </label>
                            <div className="flex gap-2">
                              {(['top', 'center', 'bottom'] as TextPosition[]).map((pos) => (
                                <button
                                  key={pos}
                                  onClick={() => setTextPosition(pos)}
                                  className={`flex-1 py-2 px-3 rounded-lg border transition-all ${
                                    textPosition === pos
                                      ? 'border-rose-500 bg-rose-500/20 text-white'
                                      : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                                  }`}
                                >
                                  <span className="text-xs font-medium capitalize">{pos}</span>
                                </button>
                              ))}
                            </div>
                          </div>

                          {/* Text Alignment */}
                          <div>
                            <label className="block text-xs text-gray-400 mb-2">Alignment</label>
                            <div className="flex gap-2">
                              <button
                                onClick={() => setTextAlignment('left')}
                                className={`flex-1 py-2 px-3 rounded-lg border transition-all flex items-center justify-center ${
                                  textAlignment === 'left'
                                    ? 'border-rose-500 bg-rose-500/20 text-white'
                                    : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                                }`}
                              >
                                <AlignLeft className="w-4 h-4" />
                              </button>
                              <button
                                onClick={() => setTextAlignment('center')}
                                className={`flex-1 py-2 px-3 rounded-lg border transition-all flex items-center justify-center ${
                                  textAlignment === 'center'
                                    ? 'border-rose-500 bg-rose-500/20 text-white'
                                    : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                                }`}
                              >
                                <AlignCenter className="w-4 h-4" />
                              </button>
                              <button
                                onClick={() => setTextAlignment('right')}
                                className={`flex-1 py-2 px-3 rounded-lg border transition-all flex items-center justify-center ${
                                  textAlignment === 'right'
                                    ? 'border-rose-500 bg-rose-500/20 text-white'
                                    : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                                }`}
                              >
                                <AlignRight className="w-4 h-4" />
                              </button>
                            </div>
                          </div>

                          {/* Font Family */}
                          <div className="pt-2 border-t border-navy-600/50">
                            <label className="block text-xs text-gray-400 mb-2">Font Family</label>
                            <Select
                              value={fontFamily}
                              onValueChange={(val) => setFontFamily(val as FontFamily)}
                            >
                              <SelectTrigger className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white focus:outline-none focus:border-rose-500/50 cursor-pointer">
                                <SelectValue placeholder="Select font" />
                              </SelectTrigger>
                              <SelectContent>
                                {FONT_FAMILIES.map((font) => (
                                  <SelectItem key={font.id} value={font.id}>{font.label}</SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </div>

                          {/* Font Size Sliders */}
                          <div className="grid grid-cols-2 gap-4">
                            {/* Headline Font Size */}
                            <div>
                              <label className="block text-xs text-gray-400 mb-2">
                                Headline Size: <span className="text-white font-medium">{headlineFontSize}px</span>
                              </label>
                              <input
                                type="range"
                                min="24"
                                max="120"
                                value={headlineFontSize}
                                onChange={(e) => setHeadlineFontSize(parseInt(e.target.value))}
                                className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                              />
                            </div>

                            {/* CTA Font Size */}
                            <div>
                              <label className="block text-xs text-gray-400 mb-2">
                                CTA Size: <span className="text-white font-medium">{ctaFontSize}px</span>
                              </label>
                              <input
                                type="range"
                                min="16"
                                max="80"
                                value={ctaFontSize}
                                onChange={(e) => setCtaFontSize(parseInt(e.target.value))}
                                className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                              />
                            </div>
                          </div>

                          {/* Text Effects */}
                          <div className="flex items-center gap-6">
                            <label className="flex items-center gap-2 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={textShadow}
                                onChange={(e) => setTextShadow(e.target.checked)}
                                className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30 cursor-pointer"
                              />
                              <span className="text-xs text-gray-400">Text Shadow</span>
                            </label>
                            <label className="flex items-center gap-2 cursor-pointer">
                              <input
                                type="checkbox"
                                checked={textOutline}
                                onChange={(e) => setTextOutline(e.target.checked)}
                                className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30 cursor-pointer"
                              />
                              <span className="text-xs text-gray-400">Text Outline</span>
                            </label>
                            {textOutline && (
                              <div className="flex items-center gap-2">
                                <input
                                  type="color"
                                  value={textOutlineColor}
                                  onChange={(e) => setTextOutlineColor(e.target.value)}
                                  className="w-6 h-6 rounded cursor-pointer border border-navy-500"
                                />
                                <span className="text-xs text-gray-500">{textOutlineColor}</span>
                              </div>
                            )}
                          </div>

                          {/* Text Animation */}
                          <div>
                            <label className="block text-xs text-gray-400 mb-2">Animation</label>
                            <div className="flex gap-2">
                              {TEXT_ANIMATIONS.map((anim) => (
                                <button
                                  key={anim.id}
                                  onClick={() => setTextAnimation(anim.id)}
                                  className={`flex-1 py-2 px-3 rounded-lg border transition-all ${
                                    textAnimation === anim.id
                                      ? 'border-rose-500 bg-rose-500/20 text-white'
                                      : 'border-navy-600 text-gray-400 hover:border-rose-500/50'
                                  }`}
                                >
                                  <span className="text-xs font-medium">{anim.label}</span>
                                </button>
                              ))}
                            </div>
                          </div>

                          {/* Text Colors */}
                          <div className="grid grid-cols-2 gap-4 pt-2 border-t border-navy-600/50">
                            {/* Headline Color */}
                            <div>
                              <label className="block text-xs text-gray-400 mb-2">Headline Color</label>
                              <div className="flex items-center gap-2">
                                <input
                                  type="color"
                                  value={headlineColor || '#FFFFFF'}
                                  onChange={(e) => setHeadlineColor(e.target.value)}
                                  className="w-8 h-8 rounded cursor-pointer border border-navy-500"
                                />
                                <input
                                  type="text"
                                  value={headlineColor || ''}
                                  onChange={(e) => setHeadlineColor(e.target.value)}
                                  placeholder="Auto"
                                  className="flex-1 px-2 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded text-xs text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50"
                                />
                                {headlineColor && (
                                  <button
                                    onClick={() => setHeadlineColor('')}
                                    className="text-xs text-gray-500 hover:text-rose-400"
                                    title="Reset to auto"
                                  >
                                    Auto
                                  </button>
                                )}
                              </div>
                            </div>

                            {/* CTA Text Color */}
                            <div>
                              <label className="block text-xs text-gray-400 mb-2">CTA Text Color</label>
                              <div className="flex items-center gap-2">
                                <input
                                  type="color"
                                  value={ctaTextColor}
                                  onChange={(e) => setCtaTextColor(e.target.value)}
                                  className="w-8 h-8 rounded cursor-pointer border border-navy-500"
                                />
                                <input
                                  type="text"
                                  value={ctaTextColor}
                                  onChange={(e) => setCtaTextColor(e.target.value)}
                                  placeholder="#FFFFFF"
                                  className="flex-1 px-2 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded text-xs text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50"
                                />
                              </div>
                            </div>

                            {/* CTA Button Background Color */}
                            <div>
                              <label className="block text-xs text-gray-400 mb-2">CTA Button Color</label>
                              <div className="flex items-center gap-2">
                                <input
                                  type="color"
                                  value={ctaBgColor}
                                  onChange={(e) => setCtaBgColor(e.target.value)}
                                  className="w-8 h-8 rounded cursor-pointer border border-navy-500"
                                />
                                <input
                                  type="text"
                                  value={ctaBgColor}
                                  onChange={(e) => setCtaBgColor(e.target.value)}
                                  placeholder="#06b6d4"
                                  className="flex-1 px-2 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded text-xs text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50"
                                />
                              </div>
                            </div>
                          </div>

                          {/* CTA Button Padding/Size */}
                          <div className="pt-2 border-t border-navy-600/50">
                            <label className="block text-xs text-gray-400 mb-2">
                              CTA Button Size: <span className="text-white font-medium">{ctaPadding}px padding</span>
                            </label>
                            <input
                              type="range"
                              min="10"
                              max="40"
                              value={ctaPadding}
                              onChange={(e) => setCtaPadding(parseInt(e.target.value))}
                              className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                            />
                            <div className="flex justify-between text-xs text-gray-500 mt-1">
                              <span>Small</span>
                              <span>Large</span>
                            </div>
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Logo Upload */}
                    <div>
                      <label className="block text-sm font-semibold text-gray-200 mb-2 flex items-center gap-2">
                        <Upload className="w-4 h-4 text-rose-400" />
                        Logo (Optional)
                        <span className="text-xs text-green-400/80 font-normal">(auto-applied to image)</span>
                      </label>
                      <p className="text-xs text-gray-500 mb-3">
                        Your logo will be automatically placed on the generated image.
                      </p>
                      <div className="flex items-start gap-4">
                        <div className="flex flex-col gap-3">
                          <input
                            ref={fileInputRef}
                            type="file"
                            accept="image/*"
                            onChange={handleLogoUpload}
                            className="hidden"
                          />
                          <button
                            onClick={() => fileInputRef.current?.click()}
                            className="flex items-center gap-2 px-5 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-gray-400 hover:text-white hover:border-rose-500/50 hover:bg-navy-700/60 transition-all duration-300"
                          >
                            <Upload className="w-4 h-4" />
                            Upload Logo
                          </button>
                          {logoPreview && (
                            <div className="relative group">
                              <img src={logoPreview} alt="Logo preview" className="h-12 w-auto rounded-lg border border-navy-600" />
                              <button
                                onClick={() => { setLogoFile(null); setLogoPreview(null) }}
                                className="absolute -top-2 -right-2 w-6 h-6 bg-red-500 rounded-full flex items-center justify-center shadow-lg opacity-0 group-hover:opacity-100 transition-opacity"
                              >
                                <X className="w-3 h-3 text-white" />
                              </button>
                            </div>
                          )}
                        </div>

                        {/* Logo Position Grid - Only show when logo is uploaded */}
                        {logoPreview && (
                          <div className="flex flex-col gap-2 animate-fadeIn">
                            <label className="text-xs text-gray-400">Position</label>
                            <div className="grid grid-cols-3 gap-1.5 w-24">
                              {LOGO_POSITIONS.map((pos) => (
                                <button
                                  key={pos}
                                  onClick={() => setLogoPosition(pos)}
                                  title={pos.replace('-', ' ')}
                                  className={`aspect-square rounded border-2 transition-all ${
                                    logoPosition === pos
                                      ? 'border-rose-500 bg-rose-500/30'
                                      : 'border-navy-600 bg-navy-700/30 hover:border-rose-500/50'
                                  }`}
                                >
                                  {logoPosition === pos && (
                                    <div className="w-full h-full flex items-center justify-center">
                                      <div className="w-1.5 h-1.5 bg-rose-400 rounded-full"></div>
                                    </div>
                                  )}
                                </button>
                              ))}
                            </div>
                            <span className="text-xs text-gray-500 capitalize">{logoPosition.replace('-', ' ')}</span>

                            {/* Logo Size Slider */}
                            <div className="mt-3">
                              <label className="text-xs text-gray-400 flex justify-between">
                                <span>Size</span>
                                <span className="text-gray-500">{logoScale}%</span>
                              </label>
                              <input
                                type="range"
                                min="5"
                                max="40"
                                value={logoScale}
                                onChange={(e) => setLogoScale(Number(e.target.value))}
                                className="w-full h-1.5 mt-1 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-rose-500"
                              />
                            </div>

                            {/* Logo Opacity Slider */}
                            <div className="mt-2">
                              <label className="text-xs text-gray-400 flex justify-between">
                                <span>Opacity</span>
                                <span className="text-gray-500">{logoOpacity}%</span>
                              </label>
                              <input
                                type="range"
                                min="20"
                                max="100"
                                value={logoOpacity}
                                onChange={(e) => setLogoOpacity(Number(e.target.value))}
                                className="w-full h-1.5 mt-1 bg-navy-700 rounded-lg appearance-none cursor-pointer accent-rose-500"
                              />
                            </div>
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Error Display */}
                    {error && (
                      <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-xl text-red-400 text-sm flex items-center gap-3">
                        <div className="w-2 h-2 bg-red-400 rounded-full animate-pulse"></div>
                        {error}
                      </div>
                    )}

                    {/* Generate Button */}
                    <Button
                      onClick={handleGenerate}
                      disabled={isGenerating || !promptText.trim()}
                      variant="glow"
                      className="w-full py-4 text-lg font-bold !bg-gradient-to-r !from-rose-500 !to-pink-600 hover:!from-rose-600 hover:!to-pink-700 !shadow-[0_0_30px_rgba(244,63,94,0.4)] hover:!shadow-[0_0_50px_rgba(244,63,94,0.6)] !border-rose-400/60"
                    >
                      {isGenerating ? (
                        <>
                          <Loader2 className="w-5 h-5 mr-2 animate-spin" />
                          Generating...
                        </>
                      ) : (
                        <>
                          <Sparkles className="w-5 h-5 mr-2" />
                          Generate {mediaType === 'video' ? 'Video' : 'Image'}
                        </>
                      )}
                    </Button>
                  </div>
                </div>

                {/* Settings Summary Card */}
                <div className="bg-gradient-to-br from-navy-800/60 to-navy-900/60 border border-navy-700/50 backdrop-blur-md rounded-xl p-4">
                  <h3 className="text-sm font-semibold text-gray-300 mb-3">Current Settings</h3>
                  <div className="flex flex-wrap gap-2">
                    <Badge className="bg-rose-500/20 text-rose-300 border-rose-500/30">{stylePreset}</Badge>
                    <Badge className="bg-purple-500/20 text-purple-300 border-purple-500/30">{moodTone}</Badge>
                    <Badge className="bg-cyan-500/20 text-cyan-300 border-cyan-500/30">{colorPalette.name}</Badge>
                    {overlayText && <Badge className="bg-amber-500/20 text-amber-300 border-amber-500/30">Has Headline</Badge>}
                    {ctaText && <Badge className="bg-green-500/20 text-green-300 border-green-500/30">Has CTA</Badge>}
                    {mediaType === 'video' && <Badge className="bg-blue-500/20 text-blue-300 border-blue-500/30">{videoLength === '5' ? '4' : videoLength === '10' ? '6' : '8'}s video</Badge>}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            /* Chat Mode */
            <>
              {/* Chat Header with Account Selector */}
              <div className="bg-navy-800/60 border-b border-navy-700/50 px-6 py-3 flex-shrink-0">
                <div className="max-w-3xl mx-auto flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <Brain className="w-5 h-5 text-emerald-400" />
                    <span className="text-sm text-gray-300">AI Learning:</span>
                    <Select
                      value={selectedAccount || '__all__'}
                      onValueChange={(val) => handleAccountChange(val === '__all__' ? '' : val)}
                    >
                      <SelectTrigger className="px-3 py-1.5 text-sm bg-navy-700/60 border border-navy-600/50 rounded-lg text-white focus:outline-none focus:border-emerald-500/50 cursor-pointer">
                        <SelectValue placeholder="All Accounts" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="__all__">All Accounts</SelectItem>
                        {accounts.map((account) => (
                          <SelectItem key={account.account_id} value={account.account_id}>
                            {account.account_name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  {selectedAccount && (
                    <div className="flex items-center gap-2 text-xs text-emerald-400">
                      <TrendingUp className="w-3.5 h-3.5" />
                      <span>Using account-specific patterns</span>
                    </div>
                  )}
                </div>
              </div>

              {/* Messages */}
              <div className="flex-1 overflow-y-auto px-6 py-6">
                <div className="max-w-3xl mx-auto space-y-6">
                  {messages.map((message) => (
                    <div
                      key={message.id}
                      className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'} animate-fadeIn`}
                    >
                      <div
                        className={`max-w-[85%] rounded-2xl px-6 py-5 transition-all duration-300 ${
                          message.role === 'user'
                            ? 'bg-gradient-to-br from-rose-500 via-pink-500 to-rose-600 text-white shadow-lg shadow-rose-500/20 hover:shadow-xl hover:shadow-rose-500/30'
                            : 'bg-gradient-to-br from-navy-800/90 via-navy-850/90 to-navy-900/90 border border-rose-500/20 backdrop-blur-md shadow-xl hover:border-rose-500/40 hover:shadow-2xl hover:shadow-rose-500/10'
                        }`}
                      >
                        <div className="flex items-center gap-2.5 mb-3">
                          <div className={`w-1.5 h-1.5 rounded-full ${message.role === 'user' ? 'bg-white/80' : 'bg-rose-400 animate-pulse'}`}></div>
                          <Badge
                            variant={message.role === 'user' ? 'default' : 'success'}
                            className={`text-xs font-semibold px-3 py-1 ${message.role === 'assistant' ? 'bg-gradient-to-r from-rose-500/20 to-pink-500/20 border-rose-500/30' : ''}`}
                          >
                            {message.role === 'user' ? 'You' : 'Creative AI'}
                          </Badge>
                          <span className={`text-xs ${message.role === 'user' ? 'text-white/70' : 'text-gray-500'} font-medium`}>
                            {message.timestamp.toLocaleTimeString()}
                          </span>
                        </div>

                        <div className={`text-[15px] leading-relaxed whitespace-pre-wrap ${message.role === 'user' ? 'text-white font-medium' : 'text-gray-200'}`}>
                          {message.content.split('**').map((part, i) =>
                            i % 2 === 1 ? <strong key={i} className="text-white">{part}</strong> : part
                          )}
                        </div>

                        {/* Generated Ad Preview with Copy */}
                        {message.media && (
                          <div className="mt-4 space-y-3">
                            {/* Primary Text (Body) - appears above image like in Meta feed */}
                            {message.suggestedSettings?.primary_text && (
                              <div className="bg-navy-900/60 rounded-lg px-4 py-3 border border-navy-700/50">
                                <div className="flex items-center gap-2 mb-2">
                                  <Type className="w-3.5 h-3.5 text-emerald-400" />
                                  <span className="text-xs font-semibold text-emerald-400 uppercase tracking-wide">Primary Text</span>
                                </div>
                                <p className="text-sm text-gray-200 leading-relaxed">{message.suggestedSettings.primary_text}</p>
                              </div>
                            )}

                            {/* Generated Image/Video */}
                            <div className="rounded-xl overflow-hidden border border-rose-500/30 shadow-lg">
                              {message.media.type === 'image' ? (
                                <img src={resolveMediaUrl(message.media.url)} alt="Generated" className="w-full" />
                              ) : (
                                <video src={resolveMediaUrl(message.media.url)} controls className="w-full" />
                              )}
                            </div>

                            {/* Headline and CTA - appears below image like in Meta feed */}
                            {(message.suggestedSettings?.overlay_text || message.suggestedSettings?.cta_text) && (
                              <div className="bg-navy-900/60 rounded-lg px-4 py-3 border border-navy-700/50">
                                {message.suggestedSettings?.overlay_text && (
                                  <div className="mb-2">
                                    <div className="flex items-center gap-2 mb-1">
                                      <Type className="w-3.5 h-3.5 text-amber-400" />
                                      <span className="text-xs font-semibold text-amber-400 uppercase tracking-wide">Headline</span>
                                    </div>
                                    <p className="text-base font-bold text-white">{message.suggestedSettings.overlay_text}</p>
                                  </div>
                                )}
                                {message.suggestedSettings?.cta_text && (
                                  <div className="flex items-center gap-2 mt-2">
                                    <span className="px-4 py-2 bg-gradient-to-r from-rose-500 to-pink-600 text-white text-sm font-semibold rounded-lg shadow-lg">
                                      {message.suggestedSettings.cta_text}
                                    </span>
                                  </div>
                                )}
                              </div>
                            )}

                            {/* Copy to clipboard hint */}
                            {(message.suggestedSettings?.primary_text || message.suggestedSettings?.overlay_text) && (
                              <p className="text-xs text-gray-500 text-center">
                                Copy this text when creating your Meta ad
                              </p>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}

                  {isGenerating && (
                    <div className="flex justify-start animate-fadeIn">
                      <div className="bg-gradient-to-br from-navy-800/90 via-navy-850/90 to-navy-900/90 border border-rose-500/30 backdrop-blur-md shadow-xl rounded-2xl px-6 py-5">
                        <div className="flex items-center gap-4">
                          <div className="flex gap-1.5">
                            <div className="w-2.5 h-2.5 bg-rose-400 rounded-full animate-bounce shadow-lg shadow-rose-400/50" style={{ animationDelay: '0ms' }}></div>
                            <div className="w-2.5 h-2.5 bg-rose-400 rounded-full animate-bounce shadow-lg shadow-rose-400/50" style={{ animationDelay: '150ms' }}></div>
                            <div className="w-2.5 h-2.5 bg-rose-400 rounded-full animate-bounce shadow-lg shadow-rose-400/50" style={{ animationDelay: '300ms' }}></div>
                          </div>
                          <span className="text-sm text-gray-200 font-medium">Creating your masterpiece...</span>
                        </div>
                      </div>
                    </div>
                  )}
                  <div ref={chatEndRef} />
                </div>
              </div>

              {/* Input Area */}
              <div className="bg-surface/80 backdrop-blur-md px-6 py-4 flex-shrink-0 border-t border-navy-700/50">
                <div className="max-w-3xl mx-auto space-y-3">
                  {/* Logo indicator - shows when logo is uploaded */}
                  {logoPreview && (
                    <div className="flex items-center gap-2 px-4 py-2 bg-emerald-500/10 border border-emerald-500/30 rounded-full w-fit animate-fadeIn">
                      <img src={logoPreview} alt="Logo" className="h-6 w-auto rounded" />
                      <span className="text-xs text-emerald-400 font-medium">Logo attached</span>
                      <button
                        onClick={() => { setLogoFile(null); setLogoPreview(null) }}
                        className="ml-1 p-0.5 hover:bg-red-500/20 rounded-full transition-colors"
                        title="Remove logo"
                      >
                        <X className="w-3 h-3 text-gray-400 hover:text-red-400" />
                      </button>
                    </div>
                  )}

                  <div className="relative flex items-center gap-4 bg-navy-800/80 border border-navy-700/60 rounded-full px-5 py-4 shadow-xl shadow-rose-500/10 hover:shadow-2xl hover:shadow-rose-500/20 hover:border-rose-500/40 transition-all duration-300 focus-within:border-rose-500/50 focus-within:ring-2 focus-within:ring-rose-500/30">
                    {/* Hidden file input for chat logo upload */}
                    <input
                      ref={chatLogoInputRef}
                      type="file"
                      accept="image/*"
                      onChange={handleChatLogoUpload}
                      className="hidden"
                    />

                    {/* Logo upload button */}
                    <button
                      onClick={() => chatLogoInputRef.current?.click()}
                      className={`p-3 rounded-full transition-all duration-200 ${
                        logoPreview
                          ? 'bg-emerald-500/20 text-emerald-400 hover:bg-emerald-500/30'
                          : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
                      }`}
                      title={logoPreview ? "Change logo" : "Upload logo"}
                    >
                      <Upload className="w-6 h-6" />
                    </button>

                    <input
                      type="text"
                      value={chatInput}
                      onChange={(e) => setChatInput(e.target.value)}
                      onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && handleSendMessage()}
                      placeholder={logoPreview ? "Describe your ad..." : "Upload a logo and describe your ad..."}
                      className="flex-1 bg-transparent text-white placeholder-gray-500 focus:outline-none text-base py-2"
                    />
                    <Button
                      data-send-btn
                      onClick={handleSendMessage}
                      disabled={isGenerating || !chatInput.trim()}
                      size="lg"
                      className="rounded-full !bg-gradient-to-r !from-rose-500 !to-pink-600 hover:!from-rose-600 hover:!to-pink-700 !px-8 shadow-lg shadow-rose-500/30 hover:shadow-xl hover:shadow-rose-500/40 hover:scale-105 active:scale-95 transition-all duration-200"
                    >
                      <Send className="w-6 h-6" />
                    </Button>
                  </div>

                  {/* Quick actions */}
                  <div className="flex items-center justify-center gap-4">
                    <button
                      onClick={() => {
                        setChatInput("Give me some ad recommendations based on my best performers")
                        // Auto-send the message
                        setTimeout(() => {
                          const sendBtn = document.querySelector('[data-send-btn]') as HTMLButtonElement
                          if (sendBtn && !sendBtn.disabled) sendBtn.click()
                        }, 100)
                      }}
                      className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium text-amber-400 bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/30 rounded-full transition-all hover:scale-105 active:scale-95"
                    >
                      <Lightbulb className="w-5 h-5" />
                      Get AI Recommendations
                    </button>
                    <p className="text-sm text-gray-500">
                      {logoPreview
                        ? "Logo attached - ready to generate"
                        : "Upload logo for branded ads"}
                    </p>
                  </div>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Right Panel - Generated Media Gallery */}
        <div className="w-80 border-l border-navy-700/50 bg-navy-900/50 backdrop-blur-md flex-shrink-0 flex flex-col overflow-hidden">
          <div className="px-5 py-4 border-b border-navy-700/50 bg-gradient-to-r from-rose-500/5 to-pink-500/5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-rose-500 to-pink-600 flex items-center justify-center shadow-lg shadow-rose-500/30">
                  <Palette className="w-4 h-4 text-white" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-white">Generated Media</h3>
                  <p className="text-xs text-gray-500">{generatedMedia.length} items</p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                {capabilities?.audio_tools && (
                  <button
                    onClick={() => setAudioOpen(true)}
                    className="text-xs text-gray-500 hover:text-green-400 transition-colors"
                    title="AI Audio Generator"
                  >
                    <Music className="w-4 h-4" />
                  </button>
                )}
                {generatedMedia.length > 0 && (
                  <button
                    onClick={() => {
                      setGeneratedMedia([])
                      localStorage.removeItem('generatedMedia')
                    }}
                    className="text-xs text-gray-500 hover:text-red-400 transition-colors"
                    title="Clear gallery"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                )}
              </div>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto p-4">
            {generatedMedia.length === 0 ? (
              <div className="text-center py-12">
                <div className="w-16 h-16 mx-auto rounded-2xl bg-navy-800/50 border border-navy-700/50 flex items-center justify-center mb-4">
                  <LayoutTemplate className="w-8 h-8 text-gray-600" />
                </div>
                <p className="text-gray-500 text-sm">
                  Your generated creatives will appear here
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {generatedMedia.map((media) => (
                  <div
                    key={media.id}
                    className="relative rounded-xl overflow-hidden bg-navy-800/50 border border-navy-700/50 hover:border-rose-500/30 transition-all duration-300 group shadow-lg hover:shadow-xl hover:shadow-rose-500/10"
                  >
                    {media.status === 'generating' ? (
                      <div className="aspect-video flex items-center justify-center bg-gradient-to-br from-navy-800 to-navy-900">
                        <div className="text-center">
                          <Loader2 className="w-10 h-10 animate-spin text-rose-400 mx-auto mb-3" />
                          <p className="text-sm text-gray-400 font-medium">Generating...</p>
                        </div>
                      </div>
                    ) : media.status === 'error' ? (
                      <div className="aspect-video flex items-center justify-center bg-gradient-to-br from-red-900/20 to-red-950/30">
                        <div className="text-center text-red-400">
                          <X className="w-10 h-10 mx-auto mb-2" />
                          <p className="text-sm">{media.error}</p>
                        </div>
                      </div>
                    ) : media.type === 'image' ? (
                      <img src={resolveMediaUrl(media.url)} alt="Generated" className="w-full aspect-video object-cover" />
                    ) : (
                      <video src={resolveMediaUrl(media.url)} controls className="w-full aspect-video" />
                    )}

                    {media.status === 'complete' && (
                      <div className="absolute bottom-0 left-0 right-0 p-3 bg-gradient-to-t from-black/90 via-black/70 to-transparent opacity-0 group-hover:opacity-100 transition-opacity duration-300">
                        <div className="flex items-center justify-between">
                          <span className="text-xs text-gray-300 truncate flex-1 mr-2 font-medium">
                            {media.prompt.substring(0, 40)}...
                          </span>
                          <div className="flex items-center gap-1">
                            {/* Edit button - videos: trim, images: AI edit tools */}
                            {media.type === 'video' && (
                              <Button
                                size="sm"
                                variant="tertiary"
                                className="text-white hover:bg-white/20 rounded-lg"
                                onClick={() => {
                                  setEditingMedia(media)
                                  setTrimStart(0)
                                  setTrimEnd(8)
                                }}
                                title="Edit video"
                              >
                                <Scissors className="w-4 h-4" />
                              </Button>
                            )}
                            {media.type === 'image' && capabilities?.edit_tools && (
                              <Button
                                size="sm"
                                variant="tertiary"
                                className="text-white hover:bg-white/20 rounded-lg"
                                onClick={() => {
                                  setEditTargetMedia(media)
                                  setEditToolsOpen(true)
                                }}
                                title="AI editing tools"
                              >
                                <Wand2 className="w-4 h-4" />
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="tertiary"
                              className="text-white hover:bg-white/20 rounded-lg"
                              onClick={() => handleDownload(media)}
                            >
                              <Download className="w-4 h-4" />
                            </Button>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </main>

      {/* Video Editing Modal */}
      {editingMedia && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-navy-900 border border-navy-700 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl">
            {/* Modal Header */}
            <div className="flex items-center justify-between p-4 border-b border-navy-700">
              <div className="flex items-center gap-3">
                <Scissors className="w-5 h-5 text-rose-400" />
                <h3 className="text-lg font-semibold text-white">Edit Video</h3>
              </div>
              <button
                onClick={() => setEditingMedia(null)}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            {/* Video Preview */}
            <div className="p-4">
              <video
                src={resolveMediaUrl(editingMedia.url)}
                controls
                className="w-full rounded-xl bg-black"
                onLoadedMetadata={(e) => {
                  const video = e.target as HTMLVideoElement
                  setVideoDuration(video.duration)
                  setTrimEnd(video.duration)
                }}
              />
            </div>

            {/* Trim Controls */}
            <div className="px-4 pb-4 space-y-4">
              <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
                <label className="text-sm font-medium text-gray-300 mb-3 block">Trim Video</label>

                {/* Timeline visualization */}
                <div className="relative h-8 bg-navy-700 rounded-lg mb-4 overflow-hidden">
                  {/* Selected range highlight */}
                  <div
                    className="absolute h-full bg-rose-500/30 border-x-2 border-rose-500"
                    style={{
                      left: `${(trimStart / videoDuration) * 100}%`,
                      width: `${((trimEnd - trimStart) / videoDuration) * 100}%`
                    }}
                  />
                  {/* Time markers */}
                  <div className="absolute inset-0 flex items-center justify-between px-2 text-xs text-gray-500">
                    <span>0s</span>
                    <span>{videoDuration.toFixed(1)}s</span>
                  </div>
                </div>

                {/* Dual range sliders */}
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="text-xs text-gray-400 flex justify-between mb-1">
                      <span>Start</span>
                      <span className="text-rose-400">{trimStart.toFixed(1)}s</span>
                    </label>
                    <input
                      type="range"
                      min="0"
                      max={videoDuration}
                      step="0.1"
                      value={trimStart}
                      onChange={(e) => {
                        const val = Number(e.target.value)
                        if (val < trimEnd - 0.5) setTrimStart(val)
                      }}
                      className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                    />
                  </div>
                  <div>
                    <label className="text-xs text-gray-400 flex justify-between mb-1">
                      <span>End</span>
                      <span className="text-rose-400">{trimEnd.toFixed(1)}s</span>
                    </label>
                    <input
                      type="range"
                      min="0"
                      max={videoDuration}
                      step="0.1"
                      value={trimEnd}
                      onChange={(e) => {
                        const val = Number(e.target.value)
                        if (val > trimStart + 0.5) setTrimEnd(val)
                      }}
                      className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                    />
                  </div>
                </div>

                <p className="text-xs text-gray-500 mt-2">
                  Duration: {(trimEnd - trimStart).toFixed(1)}s
                </p>
              </div>

              {/* Logo Options */}
              <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
                <label className="text-sm font-medium text-gray-300 mb-3 block">Add Logo</label>

                {logoPreview ? (
                  <>
                    {/* Logo preview */}
                    <div className="flex items-center gap-3 mb-4 p-2 bg-navy-700/50 rounded-lg">
                      <img src={logoPreview} alt="Logo" className="w-12 h-12 object-contain rounded" />
                      <span className="text-sm text-gray-300 flex-1">Logo uploaded</span>
                      <button
                        onClick={() => {
                          setLogoFile(null)
                          setLogoPreview(null)
                        }}
                        className="p-1 hover:bg-navy-600 rounded text-gray-400 hover:text-red-400 transition-colors"
                        title="Remove logo"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>

                    {/* Logo controls */}
                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <label className="text-xs text-gray-400 flex justify-between mb-1">
                          <span>Position</span>
                        </label>
                        <Select
                          value={logoPosition}
                          onValueChange={(val) => setLogoPosition(val as LogoPosition)}
                        >
                          <SelectTrigger className="w-full px-3 py-2 bg-navy-700 border border-navy-600 rounded-lg text-white text-sm">
                            <SelectValue placeholder="Select position" />
                          </SelectTrigger>
                          <SelectContent>
                            {LOGO_POSITIONS.map((pos) => (
                              <SelectItem key={pos} value={pos}>
                                {pos.replace('-', ' ').replace(/\b\w/g, c => c.toUpperCase())}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <div>
                        <label className="text-xs text-gray-400 flex justify-between mb-1">
                          <span>Size</span>
                          <span>{logoScale}%</span>
                        </label>
                        <input
                          type="range"
                          min="5"
                          max="40"
                          value={logoScale}
                          onChange={(e) => setLogoScale(Number(e.target.value))}
                          className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                        />
                      </div>
                    </div>
                  </>
                ) : (
                  /* Upload logo prompt */
                  <div className="flex flex-col items-center justify-center py-4 border-2 border-dashed border-navy-600 rounded-lg hover:border-rose-500/50 transition-colors">
                    <Upload className="w-8 h-8 text-gray-500 mb-2" />
                    <p className="text-sm text-gray-400 mb-2">No logo uploaded</p>
                    <label className="cursor-pointer px-4 py-2 bg-rose-500/20 hover:bg-rose-500/30 text-rose-400 rounded-lg text-sm font-medium transition-colors">
                      Upload Logo
                      <input
                        type="file"
                        accept="image/*"
                        className="hidden"
                        onChange={handleLogoUpload}
                      />
                    </label>
                  </div>
                )}
              </div>
            </div>

            {/* Modal Footer */}
            <div className="flex items-center justify-end gap-3 p-4 border-t border-navy-700 bg-navy-800/50">
              <Button
                variant="secondary"
                onClick={() => setEditingMedia(null)}
              >
                Cancel
              </Button>
              <Button
                variant="glow"
                className="!bg-gradient-to-r !from-rose-500 !to-pink-600"
                onClick={async () => {
                  if (!editingMedia) return
                  setIsApplyingEdits(true)

                  try {
                    const response = await fetch(`${API_URL}/media/edit-video`, {
                      method: 'POST',
                      headers: { 'Content-Type': 'application/json' },
                      body: JSON.stringify({
                        media_id: editingMedia.id,
                        media_url: editingMedia.url,
                        trim_start: trimStart,
                        trim_end: trimEnd,
                        logo_base64: logoPreview,
                        logo_position: logoPosition,
                        logo_scale: logoScale / 100,
                        logo_opacity: logoOpacity / 100
                      })
                    })

                    if (!response.ok) throw new Error('Failed to edit video')

                    const result = await response.json()

                    // Update the media in state with new URL
                    setGeneratedMedia(prev => prev.map(m =>
                      m.id === editingMedia.id
                        ? { ...m, url: result.url }
                        : m
                    ))

                    setEditingMedia(null)
                  } catch (err) {
                    console.error('Video editing failed:', err)
                  } finally {
                    setIsApplyingEdits(false)
                  }
                }}
                disabled={isApplyingEdits}
              >
                {isApplyingEdits ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Applying...
                  </>
                ) : (
                  <>
                    <Check className="w-4 h-4 mr-2" />
                    Apply Changes
                  </>
                )}
              </Button>
            </div>
          </div>
        </div>
      )}
      {/* AI Editing Tools Modal */}
      {editToolsOpen && editTargetMedia && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-navy-900 border border-navy-700 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl">
            {/* Modal Header */}
            <div className="flex items-center justify-between p-4 border-b border-navy-700">
              <div className="flex items-center gap-3">
                <Wand2 className="w-5 h-5 text-rose-400" />
                <h3 className="text-lg font-semibold text-white">AI Editing Tools</h3>
              </div>
              <button
                onClick={() => { setEditToolsOpen(false); setEditTargetMedia(null) }}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            <div className="p-4 overflow-y-auto max-h-[75vh]">
              {/* Preview */}
              <div className="mb-4 rounded-xl overflow-hidden border border-navy-700/50 bg-black">
                <img src={resolveMediaUrl(editTargetMedia.url)} alt="Edit target" className="w-full max-h-52 object-contain" />
              </div>

              <div className="space-y-4">
                {/* Upscale */}
                <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
                  <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2">
                    <ArrowUpCircle className="w-4 h-4 text-rose-400" />
                    AI Upscale
                  </label>
                  <div className="flex gap-2 mb-3">
                    {(['2x', '4x', '8x', '16x'] as const).map(f => (
                      <button
                        key={f}
                        onClick={() => setUpscaleFactor(f)}
                        className={`flex-1 py-2.5 rounded-xl text-sm font-bold transition-all duration-300 ${
                          upscaleFactor === f
                            ? 'bg-gradient-to-br from-rose-500 to-pink-600 text-white shadow-lg shadow-rose-500/20'
                            : 'bg-navy-700 text-gray-400 hover:bg-navy-600 hover:text-gray-300'
                        }`}
                      >{f}</button>
                    ))}
                  </div>
                  <Button
                    className="w-full bg-gradient-to-r from-rose-500 to-pink-600 hover:from-rose-600 hover:to-pink-700 text-white font-semibold shadow-lg shadow-rose-500/20"
                    disabled={editToolLoading}
                    onClick={async () => {
                      setEditToolLoading(true)
                      try {
                        const result = await mediaApi.upscaleImage({
                          image_url: editTargetMedia.url,
                          scale_factor: upscaleFactor,
                        })
                        setGeneratedMedia(prev => [{
                          id: result.id, type: 'image', url: result.url,
                          prompt: `Upscaled ${upscaleFactor}`, timestamp: new Date(), status: 'complete'
                        }, ...prev])
                        setEditToolsOpen(false)
                        setEditTargetMedia(null)
                      } catch (e: unknown) {
                        setError(e instanceof Error ? e.message : 'Upscale failed')
                      } finally { setEditToolLoading(false) }
                    }}
                  >
                    {editToolLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <ArrowUpCircle className="w-4 h-4 mr-2" />}
                    Upscale {upscaleFactor}
                  </Button>
                </div>

                {/* Relight */}
                <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
                  <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2">
                    <Lamp className="w-4 h-4 text-rose-400" />
                    AI Relight
                  </label>
                  <input
                    type="text"
                    value={relightPrompt}
                    onChange={e => setRelightPrompt(e.target.value)}
                    placeholder="e.g. warm golden hour sunset lighting"
                    className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50 focus:ring-1 focus:ring-rose-500/20 transition-all"
                  />
                  <Button
                    className="w-full bg-gradient-to-r from-rose-500 to-pink-600 hover:from-rose-600 hover:to-pink-700 text-white font-semibold shadow-lg shadow-rose-500/20"
                    disabled={editToolLoading || !relightPrompt.trim()}
                    onClick={async () => {
                      setEditToolLoading(true)
                      try {
                        const result = await mediaApi.relightImage({
                          image_url: editTargetMedia.url,
                          prompt: relightPrompt,
                        })
                        setGeneratedMedia(prev => [{
                          id: result.id, type: 'image', url: result.url,
                          prompt: `Relight: ${relightPrompt}`, timestamp: new Date(), status: 'complete'
                        }, ...prev])
                        setEditToolsOpen(false)
                        setEditTargetMedia(null)
                        setRelightPrompt('')
                      } catch (e: unknown) {
                        setError(e instanceof Error ? e.message : 'Relight failed')
                      } finally { setEditToolLoading(false) }
                    }}
                  >
                    {editToolLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Lamp className="w-4 h-4 mr-2" />}
                    Apply Lighting
                  </Button>
                </div>

                {/* Style Transfer */}
                <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
                  <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2">
                    <Paintbrush className="w-4 h-4 text-rose-400" />
                    Style Transfer
                  </label>
                  <input
                    type="text"
                    value={styleRefUrl}
                    onChange={e => setStyleRefUrl(e.target.value)}
                    placeholder="Reference image URL (https://...)"
                    className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50 focus:ring-1 focus:ring-rose-500/20 transition-all"
                  />
                  <Button
                    className="w-full bg-gradient-to-r from-rose-500 to-pink-600 hover:from-rose-600 hover:to-pink-700 text-white font-semibold shadow-lg shadow-rose-500/20"
                    disabled={editToolLoading || !styleRefUrl.trim()}
                    onClick={async () => {
                      setEditToolLoading(true)
                      try {
                        const result = await mediaApi.styleTransfer({
                          image_url: editTargetMedia.url,
                          reference_image_url: styleRefUrl,
                        })
                        setGeneratedMedia(prev => [{
                          id: result.id, type: 'image', url: result.url,
                          prompt: 'Style transfer', timestamp: new Date(), status: 'complete'
                        }, ...prev])
                        setEditToolsOpen(false)
                        setEditTargetMedia(null)
                        setStyleRefUrl('')
                      } catch (e: unknown) {
                        setError(e instanceof Error ? e.message : 'Style transfer failed')
                      } finally { setEditToolLoading(false) }
                    }}
                  >
                    {editToolLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Paintbrush className="w-4 h-4 mr-2" />}
                    Apply Style
                  </Button>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Audio Generation Modal */}
      {audioOpen && (
        <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-navy-900 border border-navy-700 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl">
            {/* Modal Header */}
            <div className="flex items-center justify-between p-4 border-b border-navy-700">
              <div className="flex items-center gap-3">
                <Music className="w-5 h-5 text-rose-400" />
                <h3 className="text-lg font-semibold text-white">AI Audio Generator</h3>
              </div>
              <button
                onClick={() => {
                  setAudioOpen(false)
                  setGeneratedAudioUrl(null)
                }}
                className="p-2 hover:bg-navy-700 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            <div className="p-4 overflow-y-auto max-h-[75vh] space-y-4">
              {/* Music Generation */}
              <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
                <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2">
                  <Music className="w-4 h-4 text-rose-400" />
                  Background Music
                </label>
                <input
                  type="text"
                  value={musicPrompt}
                  onChange={e => setMusicPrompt(e.target.value)}
                  placeholder="e.g. uplifting corporate piano, hopeful and warm"
                  className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50 focus:ring-1 focus:ring-rose-500/20 transition-all"
                />
                <div className="flex items-center gap-3 mb-4">
                  <label className="text-xs text-gray-400 flex justify-between w-16">
                    <span>Duration</span>
                  </label>
                  <input
                    type="range" min={5} max={60} value={musicDuration}
                    onChange={e => setMusicDuration(Number(e.target.value))}
                    className="flex-1 h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                  />
                  <span className="text-xs text-rose-400 w-8 text-right font-medium">{musicDuration}s</span>
                </div>
                <Button
                  className="w-full bg-gradient-to-r from-rose-500 to-pink-600 hover:from-rose-600 hover:to-pink-700 text-white font-semibold shadow-lg shadow-rose-500/20"
                  disabled={audioLoading || !musicPrompt.trim()}
                  onClick={async () => {
                    setAudioLoading(true)
                    try {
                      const result = await mediaApi.generateMusic({ prompt: musicPrompt, duration_seconds: musicDuration })
                      setGeneratedAudioUrl(result.url)
                    } catch (e: unknown) {
                      setError(e instanceof Error ? e.message : 'Music generation failed')
                    } finally { setAudioLoading(false) }
                  }}
                >
                  {audioLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Music className="w-4 h-4 mr-2" />}
                  Generate Music
                </Button>
              </div>

              {/* Sound Effects */}
              <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
                <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2">
                  <Volume2 className="w-4 h-4 text-rose-400" />
                  Sound Effects
                </label>
                <input
                  type="text"
                  value={sfxText}
                  onChange={e => setSfxText(e.target.value)}
                  placeholder="e.g. phone ringing in a quiet office"
                  className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50 focus:ring-1 focus:ring-rose-500/20 transition-all"
                />
                <div className="flex items-center gap-3 mb-4">
                  <label className="text-xs text-gray-400 flex justify-between w-16">
                    <span>Duration</span>
                  </label>
                  <input
                    type="range" min={1} max={30} step={0.5} value={sfxDuration}
                    onChange={e => setSfxDuration(Number(e.target.value))}
                    className="flex-1 h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500"
                  />
                  <span className="text-xs text-rose-400 w-8 text-right font-medium">{sfxDuration}s</span>
                </div>
                <Button
                  className="w-full bg-gradient-to-r from-rose-500 to-pink-600 hover:from-rose-600 hover:to-pink-700 text-white font-semibold shadow-lg shadow-rose-500/20"
                  disabled={audioLoading || !sfxText.trim()}
                  onClick={async () => {
                    setAudioLoading(true)
                    try {
                      const result = await mediaApi.generateSoundEffect({ text: sfxText, duration_seconds: sfxDuration })
                      setGeneratedAudioUrl(result.url)
                    } catch (e: unknown) {
                      setError(e instanceof Error ? e.message : 'Sound effect generation failed')
                    } finally { setAudioLoading(false) }
                  }}
                >
                  {audioLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Volume2 className="w-4 h-4 mr-2" />}
                  Generate Sound Effect
                </Button>
              </div>

              {/* Audio Playback Result */}
              {generatedAudioUrl && (
                <div className="bg-navy-800/50 rounded-xl p-4 border border-rose-500/30 shadow-lg shadow-rose-500/5">
                  <div className="flex items-center justify-between mb-3">
                    <span className="text-sm font-medium text-rose-400 flex items-center gap-2">
                      <Check className="w-4 h-4" />
                      Generated Audio
                    </span>
                    <a
                      href={generatedAudioUrl}
                      download
                      className="inline-flex items-center gap-1.5 text-xs text-gray-400 hover:text-rose-400 transition-colors bg-navy-700 hover:bg-navy-600 px-3 py-1.5 rounded-lg"
                    >
                      <Download className="w-3.5 h-3.5" /> Download
                    </a>
                  </div>
                  <audio controls className="w-full rounded-lg" src={generatedAudioUrl} />
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
