import { useState } from 'react'
import {
  Sliders, MessageSquare, Rocket, PenTool,
  Trash2, Loader2, X, Check,
  Scissors, Wand2, ArrowUpCircle, Lamp, Paintbrush,
  Music, Volume2, Download, Upload,
  Shield, Target, Layers, LayoutTemplate, ImageIcon, CheckCircle2, AlertCircle,
} from 'lucide-react'
import { useMediaGeneration } from '../hooks/useMediaGeneration'
import { useCampaignBuilder } from '../hooks/useCampaignBuilder'
import { GuidedMode } from '../components/media/GuidedMode'
import { ChatMode } from '../components/media/ChatMode'
import { MediaGallery } from '../components/media/MediaGallery'
import { EditorMode } from '../components/canvas-editor'
import { VerifyStep } from '../components/campaign-builder/VerifyStep'
import { CampaignStep } from '../components/campaign-builder/CampaignStep'
import { AdSetsStep } from '../components/campaign-builder/AdSetsStep'
import { FormsStep } from '../components/campaign-builder/FormsStep'
import { AdsStep } from '../components/campaign-builder/AdsStep'
import { SummaryStep } from '../components/campaign-builder/SummaryStep'
import { Button } from '../components/ui/Button'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select'
import { ProfileButton } from '../components/ProfileButton'
import { BackButton } from '../components/navigation/BackButton'
import { HomeLogo } from '../components/navigation/HomeLogo'
import { mediaApi } from '../services/mediaApi'
import { API_URL } from '../config'
import type { CreationMode } from '../hooks/useMediaGeneration'
import type { LogoPosition } from '../components/media/types'

export const MediaGenerator = () => {
  const [creationMode, setCreationMode] = useState<CreationMode>('guided')
  const media = useMediaGeneration()
  const campaign = useCampaignBuilder({
    effectiveImageSize: media.effectiveImageSize,
    resolveMediaUrl: media.resolveMediaUrl,
    generatedMedia: media.generatedMedia,
    setGeneratedMedia: media.setGeneratedMedia,
  })

  return (
    <div className="h-screen flex flex-col hexagon-bg">
      {/* Header */}
      <header className="relative flex-shrink-0">
        {/* Animated top accent */}
        <div className="absolute top-0 left-0 right-0 h-[2px] bg-gradient-to-r from-transparent via-rose-500 to-transparent opacity-50" />

        <div className="bg-navy-900/80 backdrop-blur-2xl border-b border-white/[0.06] px-6 py-3">
          <div className="max-w-full flex items-center justify-between">
            <div className="flex items-center gap-3 min-w-0">
              <BackButton />
              <HomeLogo size="sm" />
              <div className="hidden sm:block">
                <h1 className="text-sm font-bold gradient-text tracking-tight">Meta Ad Creator</h1>
              </div>
            </div>

            {/* Mode Toggle — modern segmented control */}
            <div className="flex items-center bg-white/[0.04] rounded-full p-1 border border-white/[0.08]">
              {([
                { id: 'guided' as CreationMode, label: 'Guided', icon: <Sliders className="w-3.5 h-3.5" /> },
                { id: 'chat' as CreationMode, label: 'Chat', icon: <MessageSquare className="w-3.5 h-3.5" /> },
                { id: 'editor' as CreationMode, label: 'Editor', icon: <PenTool className="w-3.5 h-3.5" /> },
                { id: 'publish' as CreationMode, label: 'Publish', icon: <Rocket className="w-3.5 h-3.5" /> },
              ]).map((mode) => (
                <button
                  key={mode.id}
                  onClick={() => setCreationMode(mode.id)}
                  className={`relative flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold tracking-wide transition-all duration-300 ${
                    creationMode === mode.id
                      ? 'bg-gradient-to-r from-rose-500 to-pink-600 text-white shadow-lg shadow-rose-500/25'
                      : 'text-gray-500 hover:text-gray-300'
                  }`}
                >
                  {mode.icon}
                  {mode.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              {creationMode === 'chat' && (
                <Button
                  variant="tertiary"
                  size="sm"
                  onClick={media.handleClearChat}
                  className="rounded-full hover:shadow-lg hover:shadow-red-500/40 hover:scale-105 active:scale-95 transition-all duration-200"
                >
                  <Trash2 className="w-4 h-4 mr-2" />
                  Clear
                </Button>
              )}
              <ProfileButton />
            </div>
          </div>
        </div>
      </header>

      <main className="flex-1 flex overflow-hidden">
        {/* Editor mode takes full width — no right panel */}
        {creationMode === 'editor' && (
          <EditorMode
            generatedMedia={media.generatedMedia}
            resolveMediaUrl={media.resolveMediaUrl}
            onExportComplete={async (dataUrl) => {
              try {
                const result = await mediaApi.exportCanvas(dataUrl, 'Canvas export', media.placement)
                media.setGeneratedMedia(prev => [{
                  id: result.id,
                  type: 'image' as const,
                  url: result.url,
                  prompt: 'Canvas export',
                  timestamp: new Date(),
                  status: 'complete' as const,
                  placement: result.placement,
                  primary_text: result.primary_text,
                }, ...prev])
              } catch (e) {
                console.error('Failed to persist canvas export:', e)
              }
            }}
          />
        )}

        {/* Left Panel - Controls or Chat */}
        {creationMode !== 'editor' && (<>
        <div className="flex-1 flex flex-col overflow-hidden">
          {creationMode === 'guided' && (
            <GuidedMode
              mediaType={media.mediaType}
              videoLength={media.videoLength}
              includeAudio={media.includeAudio}
              promptText={media.promptText}
              overlayText={media.overlayText}
              ctaText={media.ctaText}
              logoPreview={media.logoPreview}
              stylePreset={media.stylePreset}
              moodTone={media.moodTone}
              colorPalette={media.colorPalette}
              customColor={media.customColor}
              textPosition={media.textPosition}
              textAlignment={media.textAlignment}
              textAnimation={media.textAnimation}
              showAdvanced={media.showAdvanced}
              headlineColor={media.headlineColor}
              ctaTextColor={media.ctaTextColor}
              ctaBgColor={media.ctaBgColor}
              ctaPadding={media.ctaPadding}
              headlineFontSize={media.headlineFontSize}
              ctaFontSize={media.ctaFontSize}
              fontFamily={media.fontFamily}
              textShadow={media.textShadow}
              textOutline={media.textOutline}
              textOutlineColor={media.textOutlineColor}
              logoPosition={media.logoPosition}
              logoScale={media.logoScale}
              logoOpacity={media.logoOpacity}
              placement={media.placement}
              primaryText={media.primaryText}
              selectedModel={media.selectedModel}
              capabilities={media.capabilities}
              selectedAccount={media.selectedAccount}
              accounts={media.accounts}
              aiRecommendations={media.aiRecommendations}
              isLoadingRecommendations={media.isLoadingRecommendations}
              showAiInsights={media.showAiInsights}
              isGenerating={media.isGenerating}
              error={media.error}
              fileInputRef={media.fileInputRef}
              onMediaTypeChange={media.setMediaType}
              onMediaTypeVideoWithPlacementReset={() => { media.setMediaType('video'); media.setPlacement('feed') }}
              onVideoLengthChange={media.setVideoLength}
              onIncludeAudioChange={media.setIncludeAudio}
              onPromptTextChange={media.setPromptText}
              onOverlayTextChange={media.setOverlayText}
              onCtaTextChange={media.setCtaText}
              onStyleChange={media.setStylePreset}
              onMoodChange={media.setMoodTone}
              onPaletteChange={media.setColorPalette}
              onCustomColorChange={media.handleCustomColorChange}
              onTextPositionChange={media.setTextPosition}
              onTextAlignmentChange={media.setTextAlignment}
              onTextAnimationChange={media.setTextAnimation}
              onToggleAdvanced={() => media.setShowAdvanced(!media.showAdvanced)}
              onHeadlineColorChange={media.setHeadlineColor}
              onCtaTextColorChange={media.setCtaTextColor}
              onCtaBgColorChange={media.setCtaBgColor}
              onCtaPaddingChange={media.setCtaPadding}
              onHeadlineFontSizeChange={media.setHeadlineFontSize}
              onCtaFontSizeChange={media.setCtaFontSize}
              onFontFamilyChange={media.setFontFamily}
              onTextShadowChange={media.setTextShadow}
              onTextOutlineChange={media.setTextOutline}
              onTextOutlineColorChange={media.setTextOutlineColor}
              onLogoUpload={media.handleLogoUpload}
              onRemoveLogo={() => { media.setLogoFile(null); media.setLogoPreview(null) }}
              onLogoPositionChange={media.setLogoPosition}
              onLogoScaleChange={media.setLogoScale}
              onLogoOpacityChange={media.setLogoOpacity}
              onPlacementChange={media.setPlacement}
              onPrimaryTextChange={media.setPrimaryText}
              onModelChange={media.setSelectedModel}
              onAccountChange={media.handleAccountChange}
              onToggleInsights={() => media.setShowAiInsights(!media.showAiInsights)}
              onGenerate={media.handleGenerate}
            />
          )}

          {creationMode === 'chat' && (
            <ChatMode
              messages={media.messages}
              chatInput={media.chatInput}
              isGenerating={media.isGenerating}
              selectedAccount={media.selectedAccount}
              accounts={media.accounts}
              logoPreview={media.logoPreview}
              chatEndRef={media.chatEndRef}
              chatLogoInputRef={media.chatLogoInputRef}
              onSendMessage={media.handleSendMessage}
              onChatInputChange={media.setChatInput}
              onAccountChange={media.handleAccountChange}
              onChatLogoUpload={media.handleChatLogoUpload}
              onRemoveLogo={() => { media.setLogoFile(null); media.setLogoPreview(null) }}
              resolveMediaUrl={media.resolveMediaUrl}
            />
          )}

          {creationMode === 'publish' && (
            <PublishMode media={media} campaign={campaign} />
          )}
        </div>

        {/* Right Panel - Ad Preview + Gallery */}
        <MediaGallery
          generatedMedia={media.generatedMedia}
          rightPanelTab={media.rightPanelTab}
          previewMode={media.previewMode}
          placement={media.placement}
          capabilities={media.capabilities}
          primaryText={media.primaryText}
          overlayText={media.overlayText}
          ctaText={media.ctaText}
          audioOpen={media.audioOpen}
          generationStep={media.generationStep}
          onRightPanelTabChange={media.setRightPanelTab}
          onPreviewModeChange={media.setPreviewMode}
          onDownload={media.handleDownload}
          onRetry={(m) => { media.setPromptText(m.prompt); media.setError(null); media.setGeneratedMedia(prev => prev.filter(x => x.id !== m.id)); media.handleGenerate() }}
          onClearGallery={() => { media.setGeneratedMedia([]); localStorage.removeItem('generatedMedia') }}
          onEditVideo={(m) => { media.setEditingMedia(m); media.setTrimStart(0); media.setTrimEnd(8) }}
          onEditImage={(m) => { media.setEditTargetMedia(m); media.setEditToolsOpen(true) }}
          onDelete={async (m) => {
            try {
              await mediaApi.deleteMedia(m.id)
            } catch {
              // Best-effort backend delete — remove from UI regardless
            }
            media.setGeneratedMedia(prev => prev.filter(x => x.id !== m.id))
          }}
          onAudioOpen={() => media.setAudioOpen(true)}
          resolveMediaUrl={media.resolveMediaUrl}
        />
        </>)}
      </main>

      {/* Success Toast */}
      {media.successMessage && (
        <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 animate-fadeIn">
          <div className="flex items-center gap-2.5 px-5 py-3 bg-emerald-600/90 backdrop-blur-md text-white text-sm font-medium rounded-full shadow-xl shadow-emerald-500/30 border border-emerald-400/30">
            <Check className="w-4 h-4" />
            {media.successMessage}
          </div>
        </div>
      )}

      {/* Video Editing Modal */}
      {media.editingMedia && (
        <VideoEditModal
          editingMedia={media.editingMedia}
          trimStart={media.trimStart}
          trimEnd={media.trimEnd}
          videoDuration={media.videoDuration}
          isApplyingEdits={media.isApplyingEdits}
          logoPreview={media.logoPreview}
          logoPosition={media.logoPosition}
          logoScale={media.logoScale}
          logoOpacity={media.logoOpacity}
          onClose={() => media.setEditingMedia(null)}
          onTrimStartChange={media.setTrimStart}
          onTrimEndChange={media.setTrimEnd}
          onVideoDurationChange={media.setVideoDuration}
          onLogoUpload={media.handleLogoUpload}
          onRemoveLogo={() => { media.setLogoFile(null); media.setLogoPreview(null) }}
          onLogoPositionChange={media.setLogoPosition}
          onLogoScaleChange={media.setLogoScale}
          onApply={async () => {
            if (!media.editingMedia) return
            media.setIsApplyingEdits(true)
            try {
              const response = await fetch(`${API_URL}/media/edit-video`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${localStorage.getItem('auth_token')}` },
                body: JSON.stringify({
                  media_id: media.editingMedia.id, media_url: media.editingMedia.url,
                  trim_start: media.trimStart, trim_end: media.trimEnd,
                  logo_base64: media.logoPreview, logo_position: media.logoPosition,
                  logo_scale: media.logoScale / 100, logo_opacity: media.logoOpacity / 100,
                }),
              })
              if (!response.ok) { const err = await response.json().catch(() => ({ detail: 'Failed' })); throw new Error(err.detail) }
              const result = await response.json()
              media.setGeneratedMedia(prev => prev.map(m => m.id === media.editingMedia!.id ? { ...m, url: result.url } : m))
              media.setEditingMedia(null)
            } catch (err) { media.setError(err instanceof Error ? err.message : 'Video editing failed') }
            finally { media.setIsApplyingEdits(false) }
          }}
          resolveMediaUrl={media.resolveMediaUrl}
        />
      )}

      {/* AI Editing Tools Modal */}
      {media.editToolsOpen && media.editTargetMedia && (
        <EditToolsModal
          editTargetMedia={media.editTargetMedia}
          editToolLoading={media.editToolLoading}
          upscaleFactor={media.upscaleFactor}
          relightPrompt={media.relightPrompt}
          styleRefUrl={media.styleRefUrl}
          onClose={() => { media.setEditToolsOpen(false); media.setEditTargetMedia(null) }}
          onUpscaleFactorChange={media.setUpscaleFactor}
          onRelightPromptChange={media.setRelightPrompt}
          onStyleRefUrlChange={media.setStyleRefUrl}
          onUpscale={async () => {
            media.setEditToolLoading(true)
            try {
              const result = await mediaApi.upscaleImage({ image_url: media.editTargetMedia!.url, scale_factor: media.upscaleFactor })
              media.setGeneratedMedia(prev => [{ id: result.id, type: 'image', url: result.url, prompt: `Upscaled ${media.upscaleFactor}`, timestamp: new Date(), status: 'complete' as const }, ...prev])
              media.setEditToolsOpen(false); media.setEditTargetMedia(null)
            } catch (e) { media.setError(e instanceof Error ? e.message : 'Upscale failed') }
            finally { media.setEditToolLoading(false) }
          }}
          onRelight={async () => {
            media.setEditToolLoading(true)
            try {
              const result = await mediaApi.relightImage({ image_url: media.editTargetMedia!.url, prompt: media.relightPrompt })
              media.setGeneratedMedia(prev => [{ id: result.id, type: 'image', url: result.url, prompt: `Relight: ${media.relightPrompt}`, timestamp: new Date(), status: 'complete' as const }, ...prev])
              media.setEditToolsOpen(false); media.setEditTargetMedia(null); media.setRelightPrompt('')
            } catch (e) { media.setError(e instanceof Error ? e.message : 'Relight failed') }
            finally { media.setEditToolLoading(false) }
          }}
          onStyleTransfer={async () => {
            media.setEditToolLoading(true)
            try {
              const result = await mediaApi.styleTransfer({ image_url: media.editTargetMedia!.url, reference_image_url: media.styleRefUrl })
              media.setGeneratedMedia(prev => [{ id: result.id, type: 'image', url: result.url, prompt: 'Style transfer', timestamp: new Date(), status: 'complete' as const }, ...prev])
              media.setEditToolsOpen(false); media.setEditTargetMedia(null); media.setStyleRefUrl('')
            } catch (e) { media.setError(e instanceof Error ? e.message : 'Style transfer failed') }
            finally { media.setEditToolLoading(false) }
          }}
        />
      )}

      {/* Audio Generation Modal */}
      {media.audioOpen && (
        <AudioModal
          audioLoading={media.audioLoading}
          musicPrompt={media.musicPrompt}
          musicDuration={media.musicDuration}
          sfxText={media.sfxText}
          sfxDuration={media.sfxDuration}
          generatedAudioUrl={media.generatedAudioUrl}
          onClose={() => { media.setAudioOpen(false); media.setGeneratedAudioUrl(null) }}
          onMusicPromptChange={media.setMusicPrompt}
          onMusicDurationChange={media.setMusicDuration}
          onSfxTextChange={media.setSfxText}
          onSfxDurationChange={media.setSfxDuration}
          onGenerateMusic={async () => {
            media.setAudioLoading(true)
            try { const result = await mediaApi.generateMusic({ prompt: media.musicPrompt, duration_seconds: media.musicDuration }); media.setGeneratedAudioUrl(result.url) }
            catch (e) { media.setError(e instanceof Error ? e.message : 'Music generation failed') }
            finally { media.setAudioLoading(false) }
          }}
          onGenerateSoundEffect={async () => {
            media.setAudioLoading(true)
            try { const result = await mediaApi.generateSoundEffect({ text: media.sfxText, duration_seconds: media.sfxDuration }); media.setGeneratedAudioUrl(result.url) }
            catch (e) { media.setError(e instanceof Error ? e.message : 'Sound effect generation failed') }
            finally { media.setAudioLoading(false) }
          }}
        />
      )}
    </div>
  )
}


// ─── Publish Mode ────────────────────────────────────────────────────────────

const PublishMode = ({ media, campaign }: { media: ReturnType<typeof useMediaGeneration>; campaign: ReturnType<typeof useCampaignBuilder> }) => {
  // Icons imported at top of file (Shield, Target, Layers, LayoutTemplate, ImageIcon, CheckCircle2, Check, AlertCircle, X)

  const WIZARD_STEPS = [
    { id: 'verify' as const, label: '1. Verify', icon: <Shield className="w-4 h-4" /> },
    { id: 'campaign' as const, label: '2. Campaign', icon: <Target className="w-4 h-4" /> },
    { id: 'adsets' as const, label: '3. Ad Sets', icon: <Layers className="w-4 h-4" /> },
    { id: 'forms' as const, label: '4. Forms', icon: <LayoutTemplate className="w-4 h-4" /> },
    { id: 'ads' as const, label: '5. Ads', icon: <ImageIcon className="w-4 h-4" /> },
    { id: 'summary' as const, label: '6. Summary', icon: <CheckCircle2 className="w-4 h-4" /> },
  ]

  const stepOrder = ['verify', 'campaign', 'adsets', 'forms', 'ads', 'summary']
  const currentIdx = stepOrder.indexOf(campaign.wizardStep)

  return (
    <div className="flex-1 flex overflow-hidden">
      {/* Wizard Steps Sidebar */}
      <div className="w-56 bg-navy-900/60 border-r border-navy-700/50 p-4 flex-shrink-0 overflow-y-auto">
        <h3 className="text-xs font-bold text-gray-400 uppercase tracking-wider mb-4">Campaign Builder</h3>
        {WIZARD_STEPS.map((step) => {
          const isActive = campaign.wizardStep === step.id
          const stepIdx = stepOrder.indexOf(step.id)
          const isCompleted = stepIdx < currentIdx
          return (
            <button
              key={step.id}
              onClick={() => campaign.setWizardStep(step.id)}
              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg mb-1 text-sm font-medium transition-all ${
                isActive ? 'bg-rose-500/20 text-white border border-rose-500/30'
                : isCompleted ? 'text-emerald-400 hover:bg-navy-700/50'
                : 'text-gray-500 hover:bg-navy-700/50 hover:text-gray-300'
              }`}
            >
              <span className={isCompleted ? 'text-emerald-400' : isActive ? 'text-rose-400' : ''}>{step.icon}</span>
              {step.label}
              {isCompleted && <Check className="w-3.5 h-3.5 ml-auto text-emerald-400" />}
            </button>
          )
        })}

        {(campaign.createdCampaign || campaign.createdAdSets.length > 0 || campaign.createdForms.length > 0 || campaign.createdAds.length > 0) && (
          <div className="mt-6 pt-4 border-t border-navy-700/50">
            <h4 className="text-xs font-bold text-gray-400 uppercase tracking-wider mb-2">Created</h4>
            {campaign.createdCampaign && <p className="text-xs text-emerald-400 mb-1">Campaign: {campaign.createdCampaign.name}</p>}
            {campaign.createdAdSets.map((a, i) => <p key={i} className="text-xs text-blue-400 mb-1">Ad Set: {a.name}</p>)}
            {campaign.createdForms.map((f, i) => <p key={i} className="text-xs text-purple-400 mb-1">Form: {f.name}</p>)}
            {campaign.createdAds.map((ad, i) => <p key={i} className="text-xs text-amber-400 mb-1">Ad: {ad.name}</p>)}
          </div>
        )}
      </div>

      {/* Wizard Content */}
      <div className="flex-1 overflow-y-auto px-8 py-6">
        <div className="max-w-2xl mx-auto space-y-6">
          {campaign.publishError && (
            <div className="bg-red-900/30 border border-red-500/30 rounded-xl p-4 flex items-start gap-3">
              <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
              <div>
                <p className="text-sm text-red-300 font-medium">Error</p>
                <p className="text-xs text-red-400/80 mt-1">{campaign.publishError}</p>
              </div>
              <button onClick={() => campaign.setPublishError(null)} className="ml-auto text-red-400 hover:text-red-300"><X className="w-4 h-4" /></button>
            </div>
          )}

          {campaign.wizardStep === 'verify' && (
            <VerifyStep
              publishLoading={campaign.publishLoading}
              publishError={campaign.publishError}
              adAccounts={campaign.adAccounts}
              selectedAdAccountId={campaign.selectedAdAccountId}
              builderAccountInfo={campaign.builderAccountInfo}
              verifyResult={campaign.verifyResult}
              selectedPageId={campaign.selectedPageId}
              onLoadAccounts={campaign.handleLoadAccounts}
              onAdAccountChange={campaign.handleAdAccountChange}
              onLoadAccountInfo={campaign.handleLoadAccountInfo}
              onVerify={campaign.handleVerify}
              onPageChange={campaign.setSelectedPageId}
              onNext={() => campaign.setWizardStep('campaign')}
            />
          )}
          {campaign.wizardStep === 'campaign' && (
            <CampaignStep
              publishLoading={campaign.publishLoading}
              campaignName={campaign.campaignName}
              campaignObjective={campaign.campaignObjective}
              createdCampaign={campaign.createdCampaign}
              campaignMode={campaign.campaignMode}
              existingCampaigns={campaign.existingCampaigns}
              isLoadingCampaigns={campaign.isLoadingCampaigns}
              selectedExistingCampaignId={campaign.selectedExistingCampaignId}
              onCampaignNameChange={campaign.setCampaignName}
              onObjectiveChange={campaign.setCampaignObjective}
              onCreateCampaign={campaign.handleCreateCampaign}
              onCampaignModeChange={campaign.setCampaignMode}
              onLoadExistingCampaigns={campaign.handleLoadExistingCampaigns}
              onSelectExistingCampaign={campaign.setSelectedExistingCampaignId}
              onUseExistingCampaign={campaign.handleUseExistingCampaign}
            />
          )}
          {campaign.wizardStep === 'adsets' && (
            <AdSetsStep
              publishLoading={campaign.publishLoading}
              adSetName={campaign.adSetName}
              adSetBudget={campaign.adSetBudget}
              ageMin={campaign.ageMin}
              ageMax={campaign.ageMax}
              geoQuery={campaign.geoQuery}
              geoResults={campaign.geoResults}
              selectedGeos={campaign.selectedGeos}
              geoSearchType={campaign.geoSearchType}
              createdAdSets={campaign.createdAdSets}
              genderMale={campaign.genderMale}
              genderFemale={campaign.genderFemale}
              fbFeed={campaign.fbFeed}
              fbStory={campaign.fbStory}
              fbVideoFeeds={campaign.fbVideoFeeds}
              igStream={campaign.igStream}
              igStory={campaign.igStory}
              igReels={campaign.igReels}
              igExplore={campaign.igExplore}
              adSetStartTime={campaign.adSetStartTime}
              cityRadius={campaign.cityRadius}
              onAdSetNameChange={campaign.setAdSetName}
              onBudgetChange={campaign.setAdSetBudget}
              onAgeMinChange={campaign.setAgeMin}
              onAgeMaxChange={campaign.setAgeMax}
              onGeoQueryChange={campaign.setGeoQuery}
              onGeoSearch={campaign.handleGeoSearch}
              onAddGeo={(geo) => campaign.setSelectedGeos(prev => prev.some(g => g.key === geo.key) ? prev : [...prev, geo])}
              onRemoveGeo={(key) => campaign.setSelectedGeos(prev => prev.filter(g => g.key !== key))}
              onGeoSearchTypeChange={campaign.setGeoSearchType}
              onGenderMaleChange={campaign.setGenderMale}
              onGenderFemaleChange={campaign.setGenderFemale}
              onFbFeedChange={campaign.setFbFeed}
              onFbStoryChange={campaign.setFbStory}
              onFbVideoFeedsChange={campaign.setFbVideoFeeds}
              onIgStreamChange={campaign.setIgStream}
              onIgStoryChange={campaign.setIgStory}
              onIgReelsChange={campaign.setIgReels}
              onIgExploreChange={campaign.setIgExplore}
              onStartTimeChange={campaign.setAdSetStartTime}
              onCityRadiusChange={campaign.setCityRadius}
              onCreateAdSet={campaign.handleCreateAdSet}
              onNext={() => campaign.setWizardStep('forms')}
            />
          )}
          {campaign.wizardStep === 'forms' && (
            <FormsStep
              publishLoading={campaign.publishLoading}
              formName={campaign.formName}
              formHeadline={campaign.formHeadline}
              formPrivacyUrl={campaign.formPrivacyUrl}
              formThankYouTitle={campaign.formThankYouTitle}
              formThankYouBody={campaign.formThankYouBody}
              formThankYouButtonType={campaign.formThankYouButtonType}
              formThankYouPhone={campaign.formThankYouPhone}
              customQuestions={campaign.customQuestions}
              createdForms={campaign.createdForms}
              onFormNameChange={campaign.setFormName}
              onHeadlineChange={campaign.setFormHeadline}
              onPrivacyUrlChange={campaign.setFormPrivacyUrl}
              onThankYouTitleChange={campaign.setFormThankYouTitle}
              onThankYouBodyChange={campaign.setFormThankYouBody}
              onThankYouButtonTypeChange={campaign.setFormThankYouButtonType}
              onThankYouPhoneChange={campaign.setFormThankYouPhone}
              onCustomQuestionsChange={campaign.setCustomQuestions}
              onCreateForm={campaign.handleCreateForm}
              onNext={() => campaign.setWizardStep('ads')}
            />
          )}
          {campaign.wizardStep === 'ads' && (
            <AdsStep
              publishLoading={campaign.publishLoading}
              publishError={campaign.publishError}
              adName={campaign.adName}
              adPrimaryText={campaign.adPrimaryText}
              adHeadline={campaign.adHeadline}
              adDescription={campaign.adDescription}
              adLinkUrl={campaign.adLinkUrl}
              adCtaType={campaign.adCtaType}
              adAdSetId={campaign.adAdSetId}
              adFormId={campaign.adFormId}
              createdAdSets={campaign.createdAdSets}
              createdForms={campaign.createdForms}
              createdAds={campaign.createdAds}
              adImages={campaign.adImages}
              adIsCarousel={campaign.adIsCarousel}
              inlinePrompt={campaign.inlinePrompt}
              isInlineGenerating={campaign.isInlineGenerating}
              editingAdImage={campaign.editingAdImage}
              editAction={campaign.editAction}
              editUpscaleFactor={campaign.editUpscaleFactor}
              editRelightPrompt={campaign.editRelightPrompt}
              editStyleRefUrl={campaign.editStyleRefUrl}
              isEditProcessing={campaign.isEditProcessing}
              generatedMedia={media.generatedMedia.filter(m => m.status === 'complete' && m.type === 'image').map(m => ({ id: m.id, url: m.url, type: m.type, status: m.status }))}
              onAdNameChange={campaign.setAdName}
              onPrimaryTextChange={campaign.setAdPrimaryText}
              onHeadlineChange={campaign.setAdHeadline}
              onDescriptionChange={campaign.setAdDescription}
              onLinkUrlChange={campaign.setAdLinkUrl}
              onCtaTypeChange={campaign.setAdCtaType}
              onAdSetIdChange={campaign.setAdAdSetId}
              onFormIdChange={campaign.setAdFormId}
              onAdImagesChange={campaign.setAdImages}
              onIsCarouselChange={campaign.setAdIsCarousel}
              onInlinePromptChange={campaign.setInlinePrompt}
              onInlineGenerate={() => campaign.handleInlineGenerate(campaign.inlinePrompt)}
              onUploadImage={campaign.handleUploadImage}
              onUploadAllImages={campaign.handleUploadAllImages}
              onEditAdImage={campaign.handleEditAdImage}
              onEditActionChange={campaign.setEditAction}
              onEditUpscaleFactorChange={campaign.setEditUpscaleFactor}
              onEditRelightPromptChange={campaign.setEditRelightPrompt}
              onEditStyleRefUrlChange={campaign.setEditStyleRefUrl}
              onApplyEdit={campaign.handleEditAdImage}
              onCancelEdit={() => { campaign.setEditingAdImage(null); campaign.setEditAction(null) }}
              onCreateAd={campaign.handleCreateAd}
              onNext={() => campaign.setWizardStep('summary')}
              resolveMediaUrl={media.resolveMediaUrl}
              setPublishError={campaign.setPublishError}
              onApplyCopyVariation={campaign.handleApplyCopyVariation}
              onGenerateImageFromConcept={campaign.handleGenerateImageFromConcept}
            />
          )}
          {campaign.wizardStep === 'summary' && (
            <SummaryStep
              createdCampaign={campaign.createdCampaign}
              createdAdSets={campaign.createdAdSets}
              createdForms={campaign.createdForms}
              createdAds={campaign.createdAds}
              builderAccountInfo={campaign.builderAccountInfo}
              onCopySummary={campaign.handleCopySummary}
            />
          )}
        </div>
      </div>
    </div>
  )
}


// ─── Modals (kept inline since they're simple wrappers) ─────────────────────

interface VideoEditModalProps {
  editingMedia: { id: string; url: string }
  trimStart: number; trimEnd: number; videoDuration: number; isApplyingEdits: boolean
  logoPreview: string | null; logoPosition: string; logoScale: number; logoOpacity: number
  onClose: () => void; onTrimStartChange: (v: number) => void; onTrimEndChange: (v: number) => void
  onVideoDurationChange: (v: number) => void; onLogoUpload: (e: React.ChangeEvent<HTMLInputElement>) => void
  onRemoveLogo: () => void; onLogoPositionChange: (p: LogoPosition) => void; onLogoScaleChange: (v: number) => void
  onApply: () => void; resolveMediaUrl: (url: string) => string
}

const LOGO_POSITIONS: LogoPosition[] = [
  'top-left', 'top-center', 'top-right', 'middle-left', 'middle-center', 'middle-right',
  'bottom-left', 'bottom-center', 'bottom-right',
]

const VideoEditModal = (props: VideoEditModalProps) => (
  <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div className="bg-navy-900 border border-navy-700 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl">
      <div className="flex items-center justify-between p-4 border-b border-navy-700">
        <div className="flex items-center gap-3"><Scissors className="w-5 h-5 text-rose-400" /><h3 className="text-lg font-semibold text-white">Edit Video</h3></div>
        <button onClick={props.onClose} className="p-2 hover:bg-navy-700 rounded-lg transition-colors"><X className="w-5 h-5 text-gray-400" /></button>
      </div>
      <div className="p-4">
        <video src={props.resolveMediaUrl(props.editingMedia.url)} controls className="w-full rounded-xl bg-black"
          onLoadedMetadata={(e) => { const v = e.target as HTMLVideoElement; props.onVideoDurationChange(v.duration); props.onTrimEndChange(v.duration) }} />
      </div>
      <div className="px-4 pb-4 space-y-4">
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
          <label className="text-sm font-medium text-gray-300 mb-3 block">Trim Video</label>
          <div className="relative h-8 bg-navy-700 rounded-lg mb-4 overflow-hidden">
            <div className="absolute h-full bg-rose-500/30 border-x-2 border-rose-500"
              style={{ left: `${(props.trimStart / props.videoDuration) * 100}%`, width: `${((props.trimEnd - props.trimStart) / props.videoDuration) * 100}%` }} />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="text-xs text-gray-400 flex justify-between mb-1"><span>Start</span><span className="text-rose-400">{props.trimStart.toFixed(1)}s</span></label>
              <input type="range" min="0" max={props.videoDuration} step="0.1" value={props.trimStart}
                onChange={(e) => { const val = Number(e.target.value); if (val < props.trimEnd - 0.5) props.onTrimStartChange(val) }}
                className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
            </div>
            <div>
              <label className="text-xs text-gray-400 flex justify-between mb-1"><span>End</span><span className="text-rose-400">{props.trimEnd.toFixed(1)}s</span></label>
              <input type="range" min="0" max={props.videoDuration} step="0.1" value={props.trimEnd}
                onChange={(e) => { const val = Number(e.target.value); if (val > props.trimStart + 0.5) props.onTrimEndChange(val) }}
                className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
            </div>
          </div>
          <p className="text-xs text-gray-500 mt-2">Duration: {(props.trimEnd - props.trimStart).toFixed(1)}s</p>
        </div>

        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
          <label className="text-sm font-medium text-gray-300 mb-3 block">Add Logo</label>
          {props.logoPreview ? (
            <>
              <div className="flex items-center gap-3 mb-4 p-2 bg-navy-700/50 rounded-lg">
                <img src={props.logoPreview} alt="Logo" className="w-12 h-12 object-contain rounded" />
                <span className="text-sm text-gray-300 flex-1">Logo uploaded</span>
                <button onClick={props.onRemoveLogo} className="p-1 hover:bg-navy-600 rounded text-gray-400 hover:text-red-400 transition-colors"><X className="w-4 h-4" /></button>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="text-xs text-gray-400 mb-1 block">Position</label>
                  <Select value={props.logoPosition} onValueChange={(val) => props.onLogoPositionChange(val as LogoPosition)}>
                    <SelectTrigger className="w-full px-3 py-2 bg-navy-700 border border-navy-600 rounded-lg text-white text-sm"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {LOGO_POSITIONS.map((pos) => <SelectItem key={pos} value={pos}>{pos.replace('-', ' ').replace(/\b\w/g, c => c.toUpperCase())}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <label className="text-xs text-gray-400 flex justify-between mb-1"><span>Size</span><span>{props.logoScale}%</span></label>
                  <input type="range" min="5" max="40" value={props.logoScale} onChange={(e) => props.onLogoScaleChange(Number(e.target.value))}
                    className="w-full h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
                </div>
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center justify-center py-4 border-2 border-dashed border-navy-600 rounded-lg">
              <Upload className="w-8 h-8 text-gray-500 mb-2" />
              <label className="cursor-pointer px-4 py-2 bg-rose-500/20 hover:bg-rose-500/30 text-rose-400 rounded-lg text-sm font-medium transition-colors">
                Upload Logo
                <input type="file" accept="image/*" className="hidden" onChange={props.onLogoUpload} />
              </label>
            </div>
          )}
        </div>
      </div>
      <div className="flex items-center justify-end gap-3 p-4 border-t border-navy-700 bg-navy-800/50">
        <Button variant="secondary" onClick={props.onClose}>Cancel</Button>
        <Button variant="glow" className="!bg-gradient-to-r !from-rose-500 !to-pink-600" onClick={props.onApply} disabled={props.isApplyingEdits}>
          {props.isApplyingEdits ? <><Loader2 className="w-4 h-4 mr-2 animate-spin" />Applying...</> : <><Check className="w-4 h-4 mr-2" />Apply Changes</>}
        </Button>
      </div>
    </div>
  </div>
)

interface EditToolsModalProps {
  editTargetMedia: { url: string }; editToolLoading: boolean
  upscaleFactor: '2x' | '4x' | '8x' | '16x'; relightPrompt: string; styleRefUrl: string
  onClose: () => void; onUpscaleFactorChange: (f: '2x' | '4x' | '8x' | '16x') => void
  onRelightPromptChange: (v: string) => void; onStyleRefUrlChange: (v: string) => void
  onUpscale: () => void; onRelight: () => void; onStyleTransfer: () => void
}

const EditToolsModal = (props: EditToolsModalProps) => (
  <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div className="bg-navy-900 border border-navy-700 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl">
      <div className="flex items-center justify-between p-4 border-b border-navy-700">
        <div className="flex items-center gap-3"><Wand2 className="w-5 h-5 text-rose-400" /><h3 className="text-lg font-semibold text-white">AI Editing Tools</h3></div>
        <button onClick={props.onClose} className="p-2 hover:bg-navy-700 rounded-lg transition-colors"><X className="w-5 h-5 text-gray-400" /></button>
      </div>
      <div className="p-4 overflow-y-auto max-h-[75vh] space-y-4">
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
          <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2"><ArrowUpCircle className="w-4 h-4 text-rose-400" />AI Upscale</label>
          <div className="flex gap-2 mb-3">
            {(['2x', '4x', '8x', '16x'] as const).map(f => (
              <button key={f} onClick={() => props.onUpscaleFactorChange(f)} className={`flex-1 py-2.5 rounded-xl text-sm font-bold transition-all ${props.upscaleFactor === f ? 'bg-gradient-to-br from-rose-500 to-pink-600 text-white shadow-lg' : 'bg-navy-700 text-gray-400 hover:bg-navy-600'}`}>{f}</button>
            ))}
          </div>
          <Button className="w-full bg-gradient-to-r from-rose-500 to-pink-600 text-white font-semibold" disabled={props.editToolLoading} onClick={props.onUpscale}>
            {props.editToolLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <ArrowUpCircle className="w-4 h-4 mr-2" />}Upscale {props.upscaleFactor}
          </Button>
        </div>
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
          <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2"><Lamp className="w-4 h-4 text-rose-400" />AI Relight</label>
          <input type="text" value={props.relightPrompt} onChange={e => props.onRelightPromptChange(e.target.value)} placeholder="e.g. warm golden hour sunset lighting"
            className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50" />
          <Button className="w-full bg-gradient-to-r from-rose-500 to-pink-600 text-white font-semibold" disabled={props.editToolLoading || !props.relightPrompt.trim()} onClick={props.onRelight}>
            {props.editToolLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Lamp className="w-4 h-4 mr-2" />}Apply Lighting
          </Button>
        </div>
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
          <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2"><Paintbrush className="w-4 h-4 text-rose-400" />Style Transfer</label>
          <input type="text" value={props.styleRefUrl} onChange={e => props.onStyleRefUrlChange(e.target.value)} placeholder="Reference image URL (https://...)"
            className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50" />
          <Button className="w-full bg-gradient-to-r from-rose-500 to-pink-600 text-white font-semibold" disabled={props.editToolLoading || !props.styleRefUrl.trim()} onClick={props.onStyleTransfer}>
            {props.editToolLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Paintbrush className="w-4 h-4 mr-2" />}Apply Style
          </Button>
        </div>
      </div>
    </div>
  </div>
)

interface AudioModalProps {
  audioLoading: boolean; musicPrompt: string; musicDuration: number; sfxText: string; sfxDuration: number; generatedAudioUrl: string | null
  onClose: () => void; onMusicPromptChange: (v: string) => void; onMusicDurationChange: (v: number) => void
  onSfxTextChange: (v: string) => void; onSfxDurationChange: (v: number) => void
  onGenerateMusic: () => void; onGenerateSoundEffect: () => void
}

const AudioModal = (props: AudioModalProps) => (
  <div className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div className="bg-navy-900 border border-navy-700 rounded-2xl w-full max-w-2xl overflow-hidden shadow-2xl">
      <div className="flex items-center justify-between p-4 border-b border-navy-700">
        <div className="flex items-center gap-3"><Music className="w-5 h-5 text-rose-400" /><h3 className="text-lg font-semibold text-white">AI Audio Generator</h3></div>
        <button onClick={props.onClose} className="p-2 hover:bg-navy-700 rounded-lg transition-colors"><X className="w-5 h-5 text-gray-400" /></button>
      </div>
      <div className="p-4 overflow-y-auto max-h-[75vh] space-y-4">
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
          <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2"><Music className="w-4 h-4 text-rose-400" />Background Music</label>
          <input type="text" value={props.musicPrompt} onChange={e => props.onMusicPromptChange(e.target.value)} placeholder="e.g. uplifting corporate piano"
            className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50" />
          <div className="flex items-center gap-3 mb-4">
            <label className="text-xs text-gray-400 w-16">Duration</label>
            <input type="range" min={5} max={60} value={props.musicDuration} onChange={e => props.onMusicDurationChange(Number(e.target.value))}
              className="flex-1 h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
            <span className="text-xs text-rose-400 w-8 text-right font-medium">{props.musicDuration}s</span>
          </div>
          <Button className="w-full bg-gradient-to-r from-rose-500 to-pink-600 text-white font-semibold" disabled={props.audioLoading || !props.musicPrompt.trim()} onClick={props.onGenerateMusic}>
            {props.audioLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Music className="w-4 h-4 mr-2" />}Generate Music
          </Button>
        </div>
        <div className="bg-navy-800/50 rounded-xl p-4 border border-navy-700/50">
          <label className="text-sm font-medium text-gray-300 mb-3 flex items-center gap-2"><Volume2 className="w-4 h-4 text-rose-400" />Sound Effects</label>
          <input type="text" value={props.sfxText} onChange={e => props.onSfxTextChange(e.target.value)} placeholder="e.g. phone ringing in a quiet office"
            className="w-full bg-navy-700/50 border border-navy-600 rounded-xl px-4 py-3 text-sm text-gray-200 placeholder-gray-500 mb-3 focus:outline-none focus:border-rose-500/50" />
          <div className="flex items-center gap-3 mb-4">
            <label className="text-xs text-gray-400 w-16">Duration</label>
            <input type="range" min={1} max={30} step={0.5} value={props.sfxDuration} onChange={e => props.onSfxDurationChange(Number(e.target.value))}
              className="flex-1 h-2 bg-navy-600 rounded-lg appearance-none cursor-pointer accent-rose-500" />
            <span className="text-xs text-rose-400 w-8 text-right font-medium">{props.sfxDuration}s</span>
          </div>
          <Button className="w-full bg-gradient-to-r from-rose-500 to-pink-600 text-white font-semibold" disabled={props.audioLoading || !props.sfxText.trim()} onClick={props.onGenerateSoundEffect}>
            {props.audioLoading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Volume2 className="w-4 h-4 mr-2" />}Generate Sound Effect
          </Button>
        </div>
        {props.generatedAudioUrl && (
          <div className="bg-navy-800/50 rounded-xl p-4 border border-rose-500/30">
            <div className="flex items-center justify-between mb-3">
              <span className="text-sm font-medium text-rose-400 flex items-center gap-2"><Check className="w-4 h-4" />Generated Audio</span>
              <a href={props.generatedAudioUrl} download className="inline-flex items-center gap-1.5 text-xs text-gray-400 hover:text-rose-400 bg-navy-700 px-3 py-1.5 rounded-lg">
                <Download className="w-3.5 h-3.5" /> Download
              </a>
            </div>
            <audio controls className="w-full rounded-lg" src={props.generatedAudioUrl} />
          </div>
        )}
      </div>
    </div>
  </div>
)
