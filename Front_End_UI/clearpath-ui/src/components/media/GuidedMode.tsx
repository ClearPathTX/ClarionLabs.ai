import {
  Wand2, Sparkles, Loader2, ImageIcon, Film,
  Zap, Clock, Type,
} from 'lucide-react'
import { Button } from '../ui/Button'
import { Badge } from '../ui/Badge'
import { AiLearningPanel } from './AiLearningPanel'
import { ModelSelector } from './ModelSelector'
import { PlacementPicker } from './PlacementPicker'
import { StyleMoodPicker } from './StyleMoodPicker'
import { ColorPalettePicker } from './ColorPalettePicker'
import { TextOverlayControls } from './TextOverlayControls'
import { LogoControls } from './LogoControls'
import type {
  MediaType,
  VideoLength,
  StylePreset,
  MoodTone,
  Placement,
  TextPosition,
  TextAlignment,
  TextAnimation,
  FontFamily,
  LogoPosition,
  ColorPalette,
  Capabilities,
  VisualPatternRecommendation,
  MetaAccount,
} from './types'

export interface GuidedModeProps {
  // AI Learning
  selectedAccount: string | null
  accounts: MetaAccount[]
  aiRecommendations: VisualPatternRecommendation | null
  isLoadingRecommendations: boolean
  showAiInsights: boolean
  onAccountChange: (accountId: string) => void
  onToggleInsights: () => void

  // Media type
  mediaType: MediaType
  onMediaTypeChange: (type: MediaType) => void
  onMediaTypeVideoWithPlacementReset: () => void

  // Model
  selectedModel: string
  capabilities: Capabilities | null
  onModelChange: (model: string) => void

  // Video
  videoLength: VideoLength
  onVideoLengthChange: (v: VideoLength) => void
  includeAudio: boolean
  onIncludeAudioChange: (v: boolean) => void

  // Placement
  placement: Placement
  onPlacementChange: (p: Placement) => void

  // Style / Mood
  stylePreset: StylePreset
  moodTone: MoodTone
  onStyleChange: (s: StylePreset) => void
  onMoodChange: (m: MoodTone) => void

  // Color
  colorPalette: ColorPalette
  customColor: string
  onPaletteChange: (p: ColorPalette) => void
  onCustomColorChange: (color: string) => void

  // Prompt
  promptText: string
  onPromptTextChange: (v: string) => void

  // Primary text
  primaryText: string
  onPrimaryTextChange: (v: string) => void

  // Text overlays
  overlayText: string
  ctaText: string
  textPosition: TextPosition
  textAlignment: TextAlignment
  textAnimation: TextAnimation
  showAdvanced: boolean
  headlineColor: string
  ctaTextColor: string
  ctaBgColor: string
  ctaPadding: number
  headlineFontSize: number
  ctaFontSize: number
  fontFamily: FontFamily
  textShadow: boolean
  textOutline: boolean
  textOutlineColor: string
  onOverlayTextChange: (v: string) => void
  onCtaTextChange: (v: string) => void
  onTextPositionChange: (v: TextPosition) => void
  onTextAlignmentChange: (v: TextAlignment) => void
  onTextAnimationChange: (v: TextAnimation) => void
  onToggleAdvanced: () => void
  onHeadlineColorChange: (v: string) => void
  onCtaTextColorChange: (v: string) => void
  onCtaBgColorChange: (v: string) => void
  onCtaPaddingChange: (v: number) => void
  onHeadlineFontSizeChange: (v: number) => void
  onCtaFontSizeChange: (v: number) => void
  onFontFamilyChange: (v: FontFamily) => void
  onTextShadowChange: (v: boolean) => void
  onTextOutlineChange: (v: boolean) => void
  onTextOutlineColorChange: (v: string) => void

  // Logo
  logoPreview: string | null
  logoPosition: LogoPosition
  logoScale: number
  logoOpacity: number
  fileInputRef: React.RefObject<HTMLInputElement | null>
  onLogoUpload: (e: React.ChangeEvent<HTMLInputElement>) => void
  onRemoveLogo: () => void
  onLogoPositionChange: (p: LogoPosition) => void
  onLogoScaleChange: (v: number) => void
  onLogoOpacityChange: (v: number) => void

  // Generation
  isGenerating: boolean
  error: string | null
  onGenerate: () => void
}

export const GuidedMode = (props: GuidedModeProps) => {
  const {
    // AI Learning
    selectedAccount,
    accounts,
    aiRecommendations,
    isLoadingRecommendations,
    showAiInsights,
    onAccountChange,
    onToggleInsights,

    // Media type
    mediaType,
    onMediaTypeChange,
    onMediaTypeVideoWithPlacementReset,

    // Model
    selectedModel,
    capabilities,
    onModelChange,

    // Video
    videoLength,
    onVideoLengthChange,
    includeAudio,
    onIncludeAudioChange,

    // Placement
    placement,
    onPlacementChange,

    // Style / Mood
    stylePreset,
    moodTone,
    onStyleChange,
    onMoodChange,

    // Color
    colorPalette,
    customColor,
    onPaletteChange,
    onCustomColorChange,

    // Prompt
    promptText,
    onPromptTextChange,

    // Primary text
    primaryText,
    onPrimaryTextChange,

    // Text overlays
    overlayText,
    ctaText,
    textPosition,
    textAlignment,
    textAnimation,
    showAdvanced,
    headlineColor,
    ctaTextColor,
    ctaBgColor,
    ctaPadding,
    headlineFontSize,
    ctaFontSize,
    fontFamily,
    textShadow,
    textOutline,
    textOutlineColor,
    onOverlayTextChange,
    onCtaTextChange,
    onTextPositionChange,
    onTextAlignmentChange,
    onTextAnimationChange,
    onToggleAdvanced,
    onHeadlineColorChange,
    onCtaTextColorChange,
    onCtaBgColorChange,
    onCtaPaddingChange,
    onHeadlineFontSizeChange,
    onCtaFontSizeChange,
    onFontFamilyChange,
    onTextShadowChange,
    onTextOutlineChange,
    onTextOutlineColorChange,

    // Logo
    logoPreview,
    logoPosition,
    logoScale,
    logoOpacity,
    fileInputRef,
    onLogoUpload,
    onRemoveLogo,
    onLogoPositionChange,
    onLogoScaleChange,
    onLogoOpacityChange,

    // Generation
    isGenerating,
    error,
    onGenerate,
  } = props

  const StepSection = ({ num, title, icon, children }: { num: number; title: string; icon: React.ReactNode; children: React.ReactNode }) => (
    <div className="relative group animate-fadeIn">
      {/* Vertical connector line */}
      <div className="absolute left-[18px] top-14 bottom-0 w-px bg-gradient-to-b from-rose-500/20 to-transparent pointer-events-none" />
      <div className="flex gap-5">
        {/* Step number pill */}
        <div className="flex-shrink-0 w-9 h-9 rounded-full bg-gradient-to-br from-rose-500 to-pink-600 flex items-center justify-center text-xs font-bold text-white shadow-lg shadow-rose-500/30 group-hover:shadow-rose-500/40 transition-shadow ring-4 ring-navy-900/80">
          {num}
        </div>
        <div className="flex-1 min-w-0 pt-1">
          <div className="flex items-center gap-2 mb-4">
            <span className="text-rose-400/80">{icon}</span>
            <h3 className="text-[11px] font-bold text-gray-400 tracking-[0.15em] uppercase">{title}</h3>
          </div>
          {children}
        </div>
      </div>
    </div>
  )

  return (
    <div className="flex-1 overflow-y-auto px-6 py-6 sleek-scrollbar">
      <div className="max-w-3xl mx-auto space-y-10">
        {/* AI Learning Panel */}
        <AiLearningPanel
          selectedAccount={selectedAccount}
          accounts={accounts}
          aiRecommendations={aiRecommendations}
          isLoadingRecommendations={isLoadingRecommendations}
          showAiInsights={showAiInsights}
          onAccountChange={onAccountChange}
          onToggleInsights={onToggleInsights}
        />

        {/* ─── STEP 1: Media Type ─── */}
        <StepSection num={1} title="MEDIA TYPE" icon={<Zap className="w-4 h-4" />}>
          <div className="grid grid-cols-2 gap-4">
            <button
              onClick={() => onMediaTypeChange('image')}
              className={`group/btn relative p-5 rounded-xl border-2 transition-all duration-300 ${
                mediaType === 'image'
                  ? 'border-rose-500 bg-gradient-to-br from-rose-500/15 to-pink-500/10 shadow-lg shadow-rose-500/20'
                  : 'border-navy-600/60 bg-navy-800/40 hover:border-rose-500/50 hover:bg-navy-700/50'
              }`}
            >
              <div className={`absolute inset-0 rounded-xl bg-gradient-to-br from-rose-500/20 to-pink-500/20 opacity-0 group-hover/btn:opacity-100 transition-opacity duration-300 ${mediaType === 'image' ? 'opacity-100' : ''}`}></div>
              <ImageIcon className={`w-10 h-10 mx-auto mb-3 transition-colors ${mediaType === 'image' ? 'text-rose-400' : 'text-gray-400 group-hover/btn:text-rose-400'}`} />
              <p className={`text-sm font-bold text-center ${mediaType === 'image' ? 'text-white' : 'text-gray-300'}`}>Image</p>
              <p className="text-xs text-gray-500 mt-1 text-center">GPT Image 1.5</p>
            </button>
            <button
              onClick={onMediaTypeVideoWithPlacementReset}
              className={`group/btn relative p-5 rounded-xl border-2 transition-all duration-300 ${
                mediaType === 'video'
                  ? 'border-rose-500 bg-gradient-to-br from-rose-500/15 to-pink-500/10 shadow-lg shadow-rose-500/20'
                  : 'border-navy-600/60 bg-navy-800/40 hover:border-rose-500/50 hover:bg-navy-700/50'
              }`}
            >
              <div className={`absolute inset-0 rounded-xl bg-gradient-to-br from-rose-500/20 to-pink-500/20 opacity-0 group-hover/btn:opacity-100 transition-opacity duration-300 ${mediaType === 'video' ? 'opacity-100' : ''}`}></div>
              <Film className={`w-10 h-10 mx-auto mb-3 transition-colors ${mediaType === 'video' ? 'text-rose-400' : 'text-gray-400 group-hover/btn:text-rose-400'}`} />
              <p className={`text-sm font-bold text-center ${mediaType === 'video' ? 'text-white' : 'text-gray-300'}`}>Video</p>
              <p className="text-xs text-gray-500 mt-1 text-center">Google Veo 3</p>
            </button>
          </div>
        </StepSection>

        {/* ─── STEP 2: AI Model ─── */}
        <StepSection num={2} title="AI MODEL" icon={<Wand2 className="w-4 h-4" />}>
            <ModelSelector
              mediaType={mediaType}
              selectedModel={selectedModel}
              capabilities={capabilities}
              onModelChange={onModelChange}
            />

        </StepSection>

            {/* Video Length (only for video) */}
            {mediaType === 'video' && (
        <StepSection num={3} title="VIDEO SETTINGS" icon={<Clock className="w-4 h-4" />}>
                <div className="space-y-4">
                <div className="flex gap-3">
                  {([
                    { value: '5' as VideoLength, label: '5 sec', description: 'Quick hook' },
                    { value: '10' as VideoLength, label: '10 sec', description: 'Standard ad' },
                    { value: '15' as VideoLength, label: '15 sec', description: 'Full story' },
                  ]).map((opt) => (
                    <button
                      key={opt.value}
                      onClick={() => onVideoLengthChange(opt.value)}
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
                  Powered by Google Veo 3 — actual duration may vary slightly
                </p>

                {/* Audio Toggle */}
                <div className="mt-4 p-3 bg-navy-700/30 rounded-xl border border-navy-600/50 focus-within:ring-2 focus-within:ring-rose-500/20 transition-all">
                  <label className="flex items-center justify-between cursor-pointer">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-gray-300">AI-Generated Audio</span>
                      <span className="text-xs text-gray-500">(may include speech)</span>
                    </div>
                    <div className="relative">
                      <input
                        type="checkbox"
                        checked={includeAudio}
                        onChange={(e) => onIncludeAudioChange(e.target.checked)}
                        className="sr-only peer"
                      />
                      <div className="w-11 h-6 bg-navy-600 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-rose-500"></div>
                    </div>
                  </label>
                </div>
                </div>
        </StepSection>
            )}

        {/* ─── STEP: Placement & Style ─── */}
        <StepSection num={mediaType === 'video' ? 4 : 3} title="PLACEMENT & STYLE" icon={<Sparkles className="w-4 h-4" />}>
            <div className="space-y-6">
            <PlacementPicker
              placement={placement}
              mediaType={mediaType}
              onPlacementChange={onPlacementChange}
            />

            <StyleMoodPicker
              stylePreset={stylePreset}
              moodTone={moodTone}
              recommendedStyle={aiRecommendations?.style_preset}
              recommendedMood={aiRecommendations?.mood_tone}
              onStyleChange={onStyleChange}
              onMoodChange={onMoodChange}
            />

            <ColorPalettePicker
              colorPalette={colorPalette}
              customColor={customColor}
              onPaletteChange={onPaletteChange}
              onCustomColorChange={onCustomColorChange}
            />
            </div>
        </StepSection>

        {/* ─── STEP: Creative Content ─── */}
        <StepSection num={mediaType === 'video' ? 5 : 4} title="CREATIVE CONTENT" icon={<Type className="w-4 h-4" />}>
            <div className="space-y-6">
            <div>
              <label className="block text-sm font-semibold text-gray-200 mb-3 flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-rose-400" />
                Creative Description
              </label>
              <textarea
                value={promptText}
                onChange={(e) => onPromptTextChange(e.target.value.slice(0, 5000))}
                onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && promptText.trim() && !isGenerating) { e.preventDefault(); onGenerate() } }}
                placeholder="Describe your ad creative... e.g., 'A serene sunrise over mountains with a person meditating, conveying hope and new beginnings for recovery journey'"
                className="w-full h-32 px-5 py-4 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 focus:ring-2 focus:ring-rose-500/20 resize-none transition-all duration-300 hover:border-navy-500"
              />
              <div className="flex items-center justify-between mt-1">
                <p className="text-xs text-gray-600">{navigator.platform.includes('Mac') ? '\u2318' : 'Ctrl'}+Enter to generate</p>
                <p className={`text-xs ${promptText.length > 4000 ? 'text-amber-400' : 'text-gray-600'}`}>{promptText.length}/5,000</p>
              </div>
            </div>

            {/* Primary Text (Body Copy) */}
            <div>
              <label className="block text-sm font-semibold text-gray-200 mb-2 flex items-center gap-2">
                <Type className="w-4 h-4 text-rose-400" />
                Primary Text (Body Copy)
              </label>
              <p className="text-xs text-gray-500 mb-3">
                The body text that appears above your ad image in the Facebook Feed.
              </p>
              <textarea
                value={primaryText}
                onChange={(e) => onPrimaryTextChange(e.target.value.slice(0, 500))}
                placeholder="Write compelling body text... e.g., 'Take the first step toward a new beginning. Our compassionate team is here for you 24/7. Call today for a free, confidential assessment.'"
                className="w-full h-24 px-5 py-4 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 focus:ring-2 focus:ring-rose-500/20 resize-none transition-all duration-300 hover:border-navy-500"
              />
              <p className="text-xs text-gray-500 mt-1 text-right">{primaryText.length}/500</p>
            </div>

            {/* Text Overlays */}
            <TextOverlayControls
              overlayText={overlayText}
              ctaText={ctaText}
              textPosition={textPosition}
              textAlignment={textAlignment}
              textAnimation={textAnimation}
              showAdvanced={showAdvanced}
              headlineColor={headlineColor}
              ctaTextColor={ctaTextColor}
              ctaBgColor={ctaBgColor}
              ctaPadding={ctaPadding}
              headlineFontSize={headlineFontSize}
              ctaFontSize={ctaFontSize}
              fontFamily={fontFamily}
              textShadow={textShadow}
              textOutline={textOutline}
              textOutlineColor={textOutlineColor}
              onOverlayTextChange={onOverlayTextChange}
              onCtaTextChange={onCtaTextChange}
              onTextPositionChange={onTextPositionChange}
              onTextAlignmentChange={onTextAlignmentChange}
              onTextAnimationChange={onTextAnimationChange}
              onToggleAdvanced={onToggleAdvanced}
              onHeadlineColorChange={onHeadlineColorChange}
              onCtaTextColorChange={onCtaTextColorChange}
              onCtaBgColorChange={onCtaBgColorChange}
              onCtaPaddingChange={onCtaPaddingChange}
              onHeadlineFontSizeChange={onHeadlineFontSizeChange}
              onCtaFontSizeChange={onCtaFontSizeChange}
              onFontFamilyChange={onFontFamilyChange}
              onTextShadowChange={onTextShadowChange}
              onTextOutlineChange={onTextOutlineChange}
              onTextOutlineColorChange={onTextOutlineColorChange}
            />

            {/* Logo Upload */}
            <LogoControls
              logoPreview={logoPreview}
              logoPosition={logoPosition}
              logoScale={logoScale}
              logoOpacity={logoOpacity}
              fileInputRef={fileInputRef}
              onLogoUpload={onLogoUpload}
              onRemoveLogo={onRemoveLogo}
              onPositionChange={onLogoPositionChange}
              onScaleChange={onLogoScaleChange}
              onOpacityChange={onLogoOpacityChange}
            />
            </div>
        </StepSection>

        {/* ─── GENERATE ─── */}
        <div className="relative">
          {/* Glow background */}
          <div className="absolute -inset-3 bg-gradient-to-r from-rose-500/20 via-pink-500/10 to-rose-500/20 rounded-3xl blur-xl opacity-60 pointer-events-none" />

          <div className="relative bg-gradient-to-br from-navy-800/95 to-navy-900/95 border border-rose-500/30 backdrop-blur-md rounded-2xl p-6 space-y-4">
            {/* Error Display */}
            {error && (
              <div className="p-4 bg-red-500/10 border border-red-500/30 rounded-xl text-sm animate-fadeIn">
                <div className="flex items-start gap-3">
                  <div className="w-2 h-2 bg-red-400 rounded-full animate-pulse mt-1.5 flex-shrink-0"></div>
                  <div>
                    <p className="text-red-400 font-medium">{error}</p>
                    <p className="text-red-400/60 text-xs mt-1">
                      {error.toLowerCase().includes('rate limit')
                        ? 'Wait a moment and try again — generation limits reset every minute.'
                        : error.toLowerCase().includes('invalid') || error.toLowerCase().includes('prompt')
                        ? 'Try adjusting your prompt — keep it descriptive but avoid special characters.'
                        : error.toLowerCase().includes('timeout') || error.toLowerCase().includes('504')
                        ? 'The AI model took too long. Try a shorter prompt or switch to a faster model.'
                        : 'Check your settings and try again. If the issue persists, try a different AI model.'}
                    </p>
                  </div>
                </div>
              </div>
            )}

            {/* Settings Summary */}
            <div className="flex flex-wrap gap-1.5">
              <Badge className="bg-rose-500/20 text-rose-300 border-rose-500/30 capitalize text-[10px]">{stylePreset}</Badge>
              <Badge className="bg-purple-500/20 text-purple-300 border-purple-500/30 capitalize text-[10px]">{moodTone}</Badge>
              <Badge className="bg-cyan-500/20 text-cyan-300 border-cyan-500/30 text-[10px]">{colorPalette.name}</Badge>
              <Badge className="bg-indigo-500/20 text-indigo-300 border-indigo-500/30 capitalize text-[10px]">{placement === 'stories_reels' ? 'Stories' : placement === 'right_column' ? 'Right Col' : placement}</Badge>
              {overlayText && <Badge className="bg-amber-500/20 text-amber-300 border-amber-500/30 text-[10px]">Headline</Badge>}
              {ctaText && <Badge className="bg-green-500/20 text-green-300 border-green-500/30 text-[10px]">CTA</Badge>}
              {primaryText && <Badge className="bg-teal-500/20 text-teal-300 border-teal-500/30 text-[10px]">Body</Badge>}
              {logoPreview && <Badge className="bg-pink-500/20 text-pink-300 border-pink-500/30 text-[10px]">Logo</Badge>}
              {mediaType === 'video' && <Badge className="bg-blue-500/20 text-blue-300 border-blue-500/30 text-[10px]">{videoLength}s</Badge>}
            </div>

            {/* Generate Button */}
            <Button
              onClick={onGenerate}
              disabled={isGenerating || !promptText.trim()}
              variant="glow"
              className="w-full py-5 text-lg font-bold !bg-gradient-to-r !from-rose-500 !to-pink-600 hover:!from-rose-600 hover:!to-pink-700 !shadow-[0_0_40px_rgba(244,63,94,0.5)] hover:!shadow-[0_0_60px_rgba(244,63,94,0.7)] !border-rose-400/60 hover:scale-[1.02] active:scale-[0.98] transition-all duration-200"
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
            {!promptText.trim() && !isGenerating && (
              <p className="text-xs text-gray-500 text-center">Enter a creative description above to generate</p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
