import {
  ImageIcon, Loader2, Plus, X, CheckCircle2, ChevronRight,
  Upload, Sparkles, ArrowUpCircle, Lamp, Paintbrush, Wand2,
} from 'lucide-react'
import type { CreatedObject, CopyVariation } from '../../services/metaCampaignBuilderApi'
import { CopyGeneratorPanel } from './CopyGeneratorPanel'

export interface AdImage {
  id: string
  localUrl: string
  imageHash?: string
  isUploading: boolean
  isEditing: boolean
  cardHeadline?: string
}

interface GeneratedMediaItem {
  id: string
  url: string
  type: string
  status: string
}

interface AdsStepProps {
  publishLoading: boolean
  publishError: string | null
  adName: string
  adPrimaryText: string
  adHeadline: string
  adDescription: string
  adLinkUrl: string
  adCtaType: string
  adAdSetId: string
  adFormId: string
  createdAdSets: CreatedObject[]
  createdForms: CreatedObject[]
  createdAds: CreatedObject[]
  adImages: AdImage[]
  adIsCarousel: boolean
  inlinePrompt: string
  isInlineGenerating: boolean
  editingAdImage: AdImage | null
  editAction: 'upscale' | 'relight' | 'style' | null
  editUpscaleFactor: '2x' | '4x'
  editRelightPrompt: string
  editStyleRefUrl: string
  isEditProcessing: boolean
  generatedMedia: GeneratedMediaItem[]
  onAdNameChange: (v: string) => void
  onPrimaryTextChange: (v: string) => void
  onHeadlineChange: (v: string) => void
  onDescriptionChange: (v: string) => void
  onLinkUrlChange: (v: string) => void
  onCtaTypeChange: (v: string) => void
  onAdSetIdChange: (v: string) => void
  onFormIdChange: (v: string) => void
  onAdImagesChange: (imgs: AdImage[]) => void
  onIsCarouselChange: (v: boolean) => void
  onInlinePromptChange: (v: string) => void
  onInlineGenerate: () => void
  onUploadImage: (index: number) => void
  onUploadAllImages: () => void
  onEditAdImage: (img: AdImage, action: 'upscale' | 'relight' | 'style') => void
  onEditActionChange: (action: 'upscale' | 'relight' | 'style' | null) => void
  onEditUpscaleFactorChange: (f: '2x' | '4x') => void
  onEditRelightPromptChange: (v: string) => void
  onEditStyleRefUrlChange: (v: string) => void
  onApplyEdit: () => void
  onCancelEdit: () => void
  onCreateAd: () => void
  onNext: () => void
  resolveMediaUrl: (url: string) => string
  setPublishError: (e: string | null) => void
  onApplyCopyVariation: (v: CopyVariation) => void
  onGenerateImageFromConcept: (concept: string) => void
}

export function AdsStep({
  publishLoading,
  adName,
  adPrimaryText,
  adHeadline,
  adDescription,
  adLinkUrl,
  adCtaType,
  adAdSetId,
  adFormId,
  createdAdSets,
  createdForms,
  createdAds,
  adImages,
  adIsCarousel,
  inlinePrompt,
  isInlineGenerating,
  editingAdImage,
  editAction,
  editUpscaleFactor,
  editRelightPrompt,
  editStyleRefUrl,
  isEditProcessing,
  generatedMedia,
  onAdNameChange,
  onPrimaryTextChange,
  onHeadlineChange,
  onDescriptionChange,
  onLinkUrlChange,
  onCtaTypeChange,
  onAdSetIdChange,
  onFormIdChange,
  onAdImagesChange,
  onIsCarouselChange,
  onInlinePromptChange,
  onInlineGenerate,
  onUploadImage,
  onUploadAllImages,
  onEditAdImage,
  onEditActionChange: _onEditActionChange,
  onEditUpscaleFactorChange,
  onEditRelightPromptChange,
  onEditStyleRefUrlChange,
  onApplyEdit,
  onCancelEdit,
  onCreateAd,
  onNext,
  resolveMediaUrl,
  onApplyCopyVariation,
  onGenerateImageFromConcept,
}: AdsStepProps) {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2"><ImageIcon className="w-5 h-5 text-rose-400" /> Create Ads</h2>
        <p className="text-sm text-gray-400 mt-1">Create ads with copy, images, and link them to ad sets and forms.</p>
      </div>

      {/* AI Copy Generator */}
      <CopyGeneratorPanel
        onApplyVariation={onApplyCopyVariation}
        onGenerateImage={onGenerateImageFromConcept}
      />

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Ad Set</label>
          <select value={adAdSetId} onChange={(e) => onAdSetIdChange(e.target.value)}
            className="w-full px-3 py-2.5 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white text-sm">
            <option value="">Select ad set...</option>
            {createdAdSets.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </div>
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Instant Form</label>
          <select value={adFormId} onChange={(e) => onFormIdChange(e.target.value)}
            className="w-full px-3 py-2.5 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white text-sm">
            <option value="">None</option>
            {createdForms.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
        </div>
      </div>

      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Ad Name</label>
        <input value={adName} onChange={(e) => onAdNameChange(e.target.value)} placeholder="e.g., DMW_IP_Pickup_v1"
          className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
      </div>

      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Primary Text (Body Copy)</label>
        <textarea value={adPrimaryText} onChange={(e) => onPrimaryTextChange(e.target.value)} placeholder="Write your ad body copy..."
          className="w-full h-32 px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50 resize-none" />
      </div>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Headline</label>
          <input value={adHeadline} onChange={(e) => onHeadlineChange(e.target.value)} placeholder="Short attention-grabbing headline"
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
        </div>
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Description</label>
          <input value={adDescription} onChange={(e) => onDescriptionChange(e.target.value)} placeholder="Link description text"
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">Link URL</label>
          <input value={adLinkUrl} onChange={(e) => onLinkUrlChange(e.target.value)} placeholder="https://yoursite.com"
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
        </div>
        <div>
          <label className="text-sm font-medium text-gray-300 mb-2 block">CTA Type</label>
          <select value={adCtaType} onChange={(e) => onCtaTypeChange(e.target.value)}
            className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white">
            <option value="LEARN_MORE">Learn More</option>
            <option value="CALL_NOW">Call Now</option>
            <option value="SIGN_UP">Sign Up</option>
            <option value="GET_QUOTE">Get Quote</option>
            <option value="CONTACT_US">Contact Us</option>
            <option value="APPLY_NOW">Apply Now</option>
          </select>
        </div>
      </div>

      {/* ---- IMAGE MANAGER ---- */}
      <div className="bg-navy-800/40 rounded-xl border border-navy-700/50 p-4 space-y-4">
        <div className="flex items-center justify-between">
          <label className="text-sm font-medium text-gray-300 flex items-center gap-2">
            <ImageIcon className="w-4 h-4 text-rose-400" /> Ad Images
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={adIsCarousel} onChange={(e) => onIsCarouselChange(e.target.checked)}
              className="w-4 h-4 rounded border-navy-500 bg-navy-700 text-rose-500 focus:ring-rose-500/30" />
            <span className="text-xs text-gray-400">Carousel (multi-card)</span>
          </label>
        </div>

        {/* Current images */}
        {adImages.length > 0 && (
          <div className="space-y-3">
            {adImages.map((img, idx) => (
              <div key={img.id} className="bg-navy-700/30 rounded-xl p-3 border border-navy-600/50 space-y-2">
                <div className="flex items-start gap-3">
                  <img src={resolveMediaUrl(img.localUrl)} alt="" className="w-20 h-20 rounded-lg object-cover flex-shrink-0" />
                  <div className="flex-1 min-w-0 space-y-2">
                    {adIsCarousel && (
                      <input value={img.cardHeadline || ''} onChange={(e) => onAdImagesChange(adImages.map((im, i) => i === idx ? { ...im, cardHeadline: e.target.value } : im))}
                        placeholder={`Card ${idx + 1} headline`} className="w-full px-3 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
                    )}
                    {/* Status badge */}
                    {img.imageHash ? (
                      <div className="flex items-center gap-2">
                        <span className="inline-flex items-center gap-1 text-xs bg-emerald-500/20 text-emerald-400 px-2.5 py-1 rounded-lg border border-emerald-500/30">
                          <CheckCircle2 className="w-3.5 h-3.5" /> Uploaded to Meta
                        </span>
                        <span className="text-xs text-gray-500 font-mono">{img.imageHash.substring(0, 12)}...</span>
                      </div>
                    ) : (
                      <button onClick={() => onUploadImage(idx)} disabled={img.isUploading}
                        className="inline-flex items-center gap-2 px-3 py-1.5 bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold rounded-lg transition-colors disabled:opacity-50">
                        {img.isUploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
                        {img.isUploading ? 'Uploading...' : 'Upload to Meta'}
                      </button>
                    )}
                  </div>
                  <button onClick={() => onAdImagesChange(adImages.filter((_, i) => i !== idx))} className="text-gray-500 hover:text-red-400 flex-shrink-0 p-1"><X className="w-4 h-4" /></button>
                </div>
                {/* AI Edit actions */}
                <div className="flex items-center gap-2 pl-1">
                  <span className="text-xs text-gray-500">Edit:</span>
                  <button onClick={() => onEditAdImage(img, 'upscale')}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs bg-purple-500/20 text-purple-300 rounded-lg hover:bg-purple-500/30 border border-purple-500/20 transition-colors">
                    <ArrowUpCircle className="w-3 h-3" /> Upscale
                  </button>
                  <button onClick={() => onEditAdImage(img, 'relight')}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs bg-amber-500/20 text-amber-300 rounded-lg hover:bg-amber-500/30 border border-amber-500/20 transition-colors">
                    <Lamp className="w-3 h-3" /> Relight
                  </button>
                  <button onClick={() => onEditAdImage(img, 'style')}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs bg-cyan-500/20 text-cyan-300 rounded-lg hover:bg-cyan-500/30 border border-cyan-500/20 transition-colors">
                    <Paintbrush className="w-3 h-3" /> Style
                  </button>
                </div>
              </div>
            ))}

            {/* Bulk upload all */}
            {adImages.some(im => !im.imageHash && !im.isUploading) && (
              <button onClick={onUploadAllImages}
                className="w-full py-2.5 bg-blue-600/20 hover:bg-blue-600/30 border border-blue-500/30 text-blue-300 rounded-xl text-sm font-medium flex items-center justify-center gap-2 transition-colors">
                <Upload className="w-4 h-4" /> Upload All to Meta ({adImages.filter(im => !im.imageHash).length} pending)
              </button>
            )}
          </div>
        )}

        {/* Add images section */}
        <div className="space-y-3 pt-2 border-t border-navy-700/50">
          <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider">Add Images</p>

          {/* From gallery */}
          {generatedMedia.filter(m => m.status === 'complete' && m.type === 'image').length > 0 && (
            <div>
              <p className="text-xs text-gray-500 mb-2">From generated media:</p>
              <div className="grid grid-cols-6 gap-1.5 max-h-24 overflow-y-auto">
                {generatedMedia.filter(m => m.status === 'complete' && m.type === 'image').slice(0, 12).map((media) => (
                  <button key={media.id}
                    onClick={() => onAdImagesChange([...adImages, { id: `img-${Date.now()}-${Math.random()}`, localUrl: media.url, isUploading: false, isEditing: false }])}
                    className="aspect-square rounded-lg overflow-hidden border-2 border-navy-600 hover:border-rose-500 transition-all group relative">
                    <img src={resolveMediaUrl(media.url)} alt="" className="w-full h-full object-cover" />
                    <div className="absolute inset-0 bg-black/0 group-hover:bg-black/40 transition-all flex items-center justify-center">
                      <Plus className="w-4 h-4 text-white opacity-0 group-hover:opacity-100 transition-opacity" />
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Upload from computer */}
          <div>
            <p className="text-xs text-gray-500 mb-2">Upload from computer:</p>
            <label className="flex items-center justify-center gap-2 w-full py-3 bg-navy-700/30 border-2 border-dashed border-navy-600 rounded-xl text-sm text-gray-400 hover:border-rose-500/50 hover:text-gray-300 cursor-pointer transition-colors">
              <Upload className="w-4 h-4" /> Choose image file
              <input type="file" accept="image/*" className="hidden" onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) {
                  const reader = new FileReader()
                  reader.onloadend = () => {
                    const dataUrl = reader.result as string
                    onAdImagesChange([...adImages, { id: `file-${Date.now()}`, localUrl: dataUrl, isUploading: false, isEditing: false }])
                  }
                  reader.readAsDataURL(file)
                }
                e.target.value = ''
              }} />
            </label>
          </div>

          {/* Generate new inline */}
          <div>
            <p className="text-xs text-gray-500 mb-2">Or generate with AI:</p>
            <div className="flex gap-2">
              <input value={inlinePrompt} onChange={(e) => onInlinePromptChange(e.target.value)} placeholder="Describe your ad image..."
                className="flex-1 px-3 py-2.5 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
              <button onClick={onInlineGenerate} disabled={isInlineGenerating || !inlinePrompt.trim()}
                className="px-4 py-2.5 bg-gradient-to-r from-rose-500 to-pink-600 text-white rounded-lg text-sm font-medium disabled:opacity-50 flex items-center gap-2">
                {isInlineGenerating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />} Generate
              </button>
            </div>
          </div>
        </div>

        <p className="text-xs text-gray-500">{adIsCarousel ? 'Carousel: 2-10 cards. Each card needs an uploaded image.' : 'Single image ad. Upload is optional for PAUSED ads.'}</p>
      </div>

      {/* AI Edit Modal */}
      {editingAdImage && editAction && (
        <div className="bg-navy-800/60 rounded-xl border border-purple-500/30 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-purple-300 flex items-center gap-2">
              {editAction === 'upscale' && <><ArrowUpCircle className="w-4 h-4" /> Upscale Image</>}
              {editAction === 'relight' && <><Lamp className="w-4 h-4" /> Relight Image</>}
              {editAction === 'style' && <><Paintbrush className="w-4 h-4" /> Style Transfer</>}
            </p>
            <button onClick={onCancelEdit} className="text-gray-400 hover:text-white"><X className="w-4 h-4" /></button>
          </div>

          {editAction === 'upscale' && (
            <div className="flex gap-2">
              {(['2x', '4x'] as const).map(f => (
                <button key={f} onClick={() => onEditUpscaleFactorChange(f)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${editUpscaleFactor === f ? 'border-purple-500 bg-purple-500/20 text-white' : 'border-navy-600 text-gray-400'}`}>{f}</button>
              ))}
            </div>
          )}
          {editAction === 'relight' && (
            <input value={editRelightPrompt} onChange={(e) => onEditRelightPromptChange(e.target.value)} placeholder="Describe the lighting..."
              className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-purple-500/50" />
          )}
          {editAction === 'style' && (
            <input value={editStyleRefUrl} onChange={(e) => onEditStyleRefUrlChange(e.target.value)} placeholder="Reference image URL..."
              className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-purple-500/50" />
          )}

          <button onClick={onApplyEdit} disabled={isEditProcessing}
            className="w-full py-2 bg-purple-600 text-white rounded-lg text-sm font-medium hover:bg-purple-500 disabled:opacity-50 flex items-center justify-center gap-2">
            {isEditProcessing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Wand2 className="w-3.5 h-3.5" />}
            Apply {editAction === 'upscale' ? `Upscale (${editUpscaleFactor})` : editAction === 'relight' ? 'Relight' : 'Style Transfer'}
          </button>
        </div>
      )}

      {/* Create Ad Button */}
      <button
        onClick={onCreateAd}
        disabled={publishLoading || !adName.trim() || !adAdSetId}
        className="w-full py-3 bg-gradient-to-r from-rose-500 to-pink-600 text-white rounded-xl font-semibold hover:shadow-lg hover:shadow-rose-500/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50"
      >
        {publishLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
        Create {adIsCarousel && adImages.length >= 2 ? 'Carousel' : ''} Ad (Paused)
      </button>

      {createdAds.length > 0 && (
        <div className="space-y-2">
          {createdAds.map((ad, i) => (
            <div key={i} className="bg-emerald-900/20 border border-emerald-500/30 rounded-xl p-3 flex items-center justify-between">
              <div><p className="text-sm text-emerald-400 font-medium">{ad.name}</p><p className="text-xs text-gray-400">ID: {ad.id}</p></div>
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            </div>
          ))}
          <button onClick={onNext} className="flex items-center gap-1 text-sm text-rose-400 hover:text-rose-300 font-medium mt-2">
            View Summary <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  )
}
