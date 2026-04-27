import React, { useState } from 'react'
import {
  campaignBuilderApi,
  type MetaAdAccount,
  type AccountInfo,
  type VerifyResult,
  type CreatedObject,
  type GeoLocation,
  type CarouselCard,
  type ExistingCampaign,
  type CopyVariation,
} from '../services/metaCampaignBuilderApi'
import { mediaApi } from '../services/mediaApi'
import { API_URL } from '../config'
import type { GeneratedMedia } from './useMediaGeneration'

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

export type WizardStep = 'verify' | 'campaign' | 'adsets' | 'forms' | 'ads' | 'summary'

export interface AdImage {
  id: string
  localUrl: string
  imageHash?: string
  isUploading: boolean
  isEditing: boolean
  cardHeadline?: string
}

// ---------------------------------------------------------------------------
// Hook
// ---------------------------------------------------------------------------

export function useCampaignBuilder(
  /** Shared state from useMediaGeneration that the builder needs to read/write */
  deps: {
    effectiveImageSize: string
    resolveMediaUrl: (url: string) => string
    generatedMedia: GeneratedMedia[]
    setGeneratedMedia: React.Dispatch<React.SetStateAction<GeneratedMedia[]>>
  }
) {
  const { effectiveImageSize, resolveMediaUrl, setGeneratedMedia } = deps

  // --- Wizard navigation ---
  const [wizardStep, setWizardStep] = useState<WizardStep>('verify')
  const [publishLoading, setPublishLoading] = useState(false)
  const [publishError, setPublishError] = useState<string | null>(null)

  // --- Account selection (multi-tenant) ---
  const [adAccounts, setAdAccounts] = useState<MetaAdAccount[]>([])
  const [selectedAdAccountId, setSelectedAdAccountId] = useState<string>('')

  // --- Verify step ---
  const [builderAccountInfo, setBuilderAccountInfo] = useState<AccountInfo | null>(null)
  const [verifyResult, setVerifyResult] = useState<VerifyResult | null>(null)
  const [selectedPageId, setSelectedPageId] = useState<string>('')

  // --- Campaign step ---
  const [campaignName, setCampaignName] = useState('')
  const [campaignObjective, setCampaignObjective] = useState('OUTCOME_LEADS')
  const [createdCampaign, setCreatedCampaign] = useState<CreatedObject | null>(null)
  const [campaignMode, setCampaignMode] = useState<'create' | 'existing'>('create')
  const [existingCampaigns, setExistingCampaigns] = useState<ExistingCampaign[]>([])
  const [isLoadingCampaigns, setIsLoadingCampaigns] = useState(false)
  const [selectedExistingCampaignId, setSelectedExistingCampaignId] = useState('')

  // --- Ad Sets step ---
  const [adSetName, setAdSetName] = useState('')
  const [adSetBudget, setAdSetBudget] = useState('300')
  const [ageMin, setAgeMin] = useState(25)
  const [ageMax, setAgeMax] = useState(65)
  const [geoQuery, setGeoQuery] = useState('')
  const [geoResults, setGeoResults] = useState<GeoLocation[]>([])
  const [selectedGeos, setSelectedGeos] = useState<GeoLocation[]>([])
  const [geoSearchType, setGeoSearchType] = useState<string>('region')
  const [createdAdSets, setCreatedAdSets] = useState<CreatedObject[]>([])
  const [genderMale, setGenderMale] = useState(true)
  const [genderFemale, setGenderFemale] = useState(true)
  const [fbFeed, setFbFeed] = useState(true)
  const [fbStory, setFbStory] = useState(true)
  const [fbVideoFeeds, setFbVideoFeeds] = useState(false)
  const [igStream, setIgStream] = useState(true)
  const [igStory, setIgStory] = useState(true)
  const [igReels, setIgReels] = useState(true)
  const [igExplore, setIgExplore] = useState(true)
  const [adSetStartTime, setAdSetStartTime] = useState('')
  const [cityRadius, setCityRadius] = useState(40)

  // --- Forms step ---
  const [formName, setFormName] = useState('')
  const [formHeadline, setFormHeadline] = useState('')
  const [formPrivacyUrl, setFormPrivacyUrl] = useState('')
  const [formThankYouTitle, setFormThankYouTitle] = useState("Thanks \u2014 we'll call you shortly.")
  const [formThankYouBody, setFormThankYouBody] = useState('')
  const [formThankYouButtonType, setFormThankYouButtonType] = useState<string>('')
  const [formThankYouPhone, setFormThankYouPhone] = useState('')
  const [customQuestions, setCustomQuestions] = useState<Array<{ key: string; label: string; options: string[] }>>([])
  const [createdForms, setCreatedForms] = useState<CreatedObject[]>([])

  // --- Ads step ---
  const [adName, setAdName] = useState('')
  const [adPrimaryText, setAdPrimaryText] = useState('')
  const [adHeadline, setAdHeadline] = useState('')
  const [adDescription, setAdDescription] = useState('')
  const [adLinkUrl, setAdLinkUrl] = useState('')
  const [adCtaType, setAdCtaType] = useState('LEARN_MORE')
  const [adAdSetId, setAdAdSetId] = useState('')
  const [adFormId, setAdFormId] = useState('')
  const [adImages, setAdImages] = useState<AdImage[]>([])
  const [adIsCarousel, setAdIsCarousel] = useState(false)
  const [inlinePrompt, setInlinePrompt] = useState('')
  const [isInlineGenerating, setIsInlineGenerating] = useState(false)

  // Edit modal state
  const [editingAdImage, setEditingAdImage] = useState<AdImage | null>(null)
  const [editAction, setEditAction] = useState<'upscale' | 'relight' | 'style' | null>(null)
  const [editUpscaleFactor, setEditUpscaleFactor] = useState<'2x' | '4x'>('2x')
  const [editRelightPrompt, setEditRelightPrompt] = useState('')
  const [editStyleRefUrl, setEditStyleRefUrl] = useState('')
  const [isEditProcessing, setIsEditProcessing] = useState(false)
  const [createdAds, setCreatedAds] = useState<CreatedObject[]>([])

  // ---------------------------------------------------------------------------
  // Handlers
  // ---------------------------------------------------------------------------

  const handleLoadAccounts = async () => {
    setPublishLoading(true)
    setPublishError(null)
    try {
      const accounts = await campaignBuilderApi.listAccounts()
      setAdAccounts(accounts)
      // Auto-select first account if none selected
      if (accounts.length > 0 && !selectedAdAccountId) {
        setSelectedAdAccountId(accounts[0].ad_account_id)
      }
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Failed to load ad accounts')
    } finally {
      setPublishLoading(false)
    }
  }

  const handleAdAccountChange = (accountId: string) => {
    setSelectedAdAccountId(accountId)
    // Reset all downstream state when switching accounts
    setBuilderAccountInfo(null)
    setVerifyResult(null)
    setSelectedPageId('')
    setCreatedCampaign(null)
    setCreatedAdSets([])
    setCreatedForms([])
    setCreatedAds([])
    setExistingCampaigns([])
    setSelectedExistingCampaignId('')
    setAdImages([])
    setWizardStep('verify')
    setPublishError(null)
  }

  const handleLoadAccountInfo = async () => {
    setPublishLoading(true)
    setPublishError(null)
    try {
      const info = await campaignBuilderApi.getAccountInfo(selectedAdAccountId || undefined)
      setBuilderAccountInfo(info)
      if (info.pages.length > 0 && !selectedPageId) setSelectedPageId(info.pages[0].page_id)
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Failed to load account info')
    } finally {
      setPublishLoading(false)
    }
  }

  const handleVerify = async () => {
    setPublishLoading(true)
    setPublishError(null)
    try {
      const result = await campaignBuilderApi.verify(selectedPageId || undefined, selectedAdAccountId || undefined)
      setVerifyResult(result)
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Verification failed')
    } finally {
      setPublishLoading(false)
    }
  }

  const handleCreateCampaign = async () => {
    if (!campaignName.trim()) {
      setPublishError('Campaign name is required')
      return
    }
    setPublishLoading(true)
    setPublishError(null)
    try {
      const result = await campaignBuilderApi.createCampaign({
        name: campaignName,
        objective: campaignObjective,
        special_ad_categories: (verifyResult?.ad_account?.special_ad_categories as string[]) || [],
        ad_account_id: selectedAdAccountId || undefined,
      })
      setCreatedCampaign(result)
      setWizardStep('adsets')
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Failed to create campaign')
    } finally {
      setPublishLoading(false)
    }
  }

  const handleCreateAdSet = async () => {
    if (!adSetName.trim() || !createdCampaign) {
      setPublishError('Ad set name and campaign are required')
      return
    }
    setPublishLoading(true)
    setPublishError(null)
    try {
      const genders = [...(genderMale ? [1] : []), ...(genderFemale ? [2] : [])]
      const fbPositions = [...(fbFeed ? ['feed'] : []), ...(fbStory ? ['story'] : []), ...(fbVideoFeeds ? ['video_feeds'] : [])]
      const igPositions = [...(igStream ? ['stream'] : []), ...(igStory ? ['story'] : []), ...(igReels ? ['reels'] : []), ...(igExplore ? ['explore'] : [])]
      const platforms = [...(fbPositions.length > 0 ? ['facebook'] : []), ...(igPositions.length > 0 ? ['instagram'] : [])]

      const targeting: Record<string, unknown> = {
        age_min: ageMin,
        age_max: ageMax,
        genders,
        locales: [6],
        publisher_platforms: platforms,
        ...(fbPositions.length > 0 ? { facebook_positions: fbPositions } : {}),
        ...(igPositions.length > 0 ? { instagram_positions: igPositions } : {}),
        targeting_automation: { advantage_audience: 1 },
      }
      if (selectedGeos.length > 0) {
        const countries = selectedGeos.filter(g => g.type === 'country').map(g => g.country_code || g.key)
        const regions = selectedGeos.filter(g => g.type === 'region').map(g => ({ key: g.key }))
        const cities = selectedGeos.filter(g => g.type === 'city').map(g => ({ key: g.key, radius: cityRadius, distance_unit: 'mile' }))
        targeting.geo_locations = {
          ...(countries.length > 0 ? { countries } : {}),
          ...(regions.length > 0 ? { regions } : {}),
          ...(cities.length > 0 ? { cities } : {}),
          location_types: ['home'],
        }
      } else {
        // Default to US if no geos selected
        targeting.geo_locations = { countries: ['US'] }
      }
      const startTimeISO = adSetStartTime ? new Date(adSetStartTime).toISOString() : undefined
      const result = await campaignBuilderApi.createAdSet({
        name: adSetName,
        campaign_id: createdCampaign.id,
        daily_budget: parseInt(adSetBudget) * 100,
        page_id: selectedPageId || undefined,
        targeting,
        start_time: startTimeISO,
        ad_account_id: selectedAdAccountId || undefined,
      })
      setCreatedAdSets(prev => [...prev, result])
      setAdSetName('')
      setAdSetBudget('300')
      setSelectedGeos([])
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Failed to create ad set')
    } finally {
      setPublishLoading(false)
    }
  }

  const handleGeoSearch = async () => {
    if (!geoQuery.trim()) return
    try {
      const results = await campaignBuilderApi.geoSearch(geoQuery, geoSearchType, selectedAdAccountId || undefined)
      setGeoResults(results)
    } catch {
      // ignore
    }
  }

  const handleCreateForm = async () => {
    if (!formName.trim() || !formHeadline.trim() || !formPrivacyUrl.trim()) {
      setPublishError('Form name, headline, and privacy URL are required')
      return
    }
    setPublishLoading(true)
    setPublishError(null)
    try {
      const questions: Record<string, unknown>[] = [{ type: 'FULL_NAME' }, { type: 'PHONE' }, { type: 'EMAIL' }]
      for (const cq of customQuestions) {
        if (cq.key && cq.label && cq.options.some(o => o.trim())) {
          questions.push({
            type: 'CUSTOM',
            key: cq.key,
            label: cq.label,
            options: cq.options.filter(o => o.trim()).map(o => ({ value: o })),
          })
        }
      }
      const thankYouPage: Record<string, string> = { title: formThankYouTitle }
      if (formThankYouBody) thankYouPage.body = formThankYouBody
      if (formThankYouButtonType) {
        thankYouPage.button_type = formThankYouButtonType
        if (formThankYouButtonType === 'CALL_BUSINESS' && formThankYouPhone) {
          thankYouPage.business_phone_number = formThankYouPhone
          thankYouPage.button_text = 'Call Now'
        }
      }
      const result = await campaignBuilderApi.createForm({
        name: formName,
        page_id: selectedPageId,
        headline: formHeadline,
        questions,
        privacy_policy_url: formPrivacyUrl,
        thank_you_page: thankYouPage,
      })
      setCreatedForms(prev => [...prev, result])
      setFormName('')
      setFormHeadline('')
      setCustomQuestions([])
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Failed to create form')
    } finally {
      setPublishLoading(false)
    }
  }

  const handleCreateAd = async () => {
    if (!adName.trim() || !adAdSetId || !adPrimaryText.trim() || !adHeadline.trim() || !adLinkUrl.trim()) {
      setPublishError('Ad name, ad set, primary text, headline, and link URL are required')
      return
    }
    setPublishLoading(true)
    setPublishError(null)
    try {
      const uploadedImages = adImages.filter(im => im.imageHash)
      let carouselCards: CarouselCard[] | undefined
      let singleHash: string | undefined

      if (adIsCarousel && uploadedImages.length >= 2) {
        carouselCards = uploadedImages.map(im => ({
          image_hash: im.imageHash!,
          name: im.cardHeadline || undefined,
        }))
      } else if (uploadedImages.length > 0) {
        singleHash = uploadedImages[0].imageHash
      }

      const result = await campaignBuilderApi.createAd({
        name: adName,
        adset_id: adAdSetId,
        page_id: selectedPageId,
        primary_text: adPrimaryText,
        headline: adHeadline,
        description: adDescription || undefined,
        link_url: adLinkUrl,
        cta_type: adCtaType,
        lead_gen_form_id: adFormId || undefined,
        image_hash: singleHash,
        carousel_cards: carouselCards,
        ad_account_id: selectedAdAccountId || undefined,
      })
      setCreatedAds(prev => [...prev, result])
      setAdName('')
      setAdPrimaryText('')
      setAdHeadline('')
      setAdDescription('')
      setAdImages([])
      setAdIsCarousel(false)
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Failed to create ad')
    } finally {
      setPublishLoading(false)
    }
  }

  const handleUploadImage = async (index: number) => {
    setAdImages(prev => prev.map((im, i) => i === index ? { ...im, isUploading: true } : im))
    try {
      const result = await campaignBuilderApi.uploadImage(adImages[index].localUrl, selectedAdAccountId || undefined)
      setAdImages(prev => prev.map((im, i) => i === index ? { ...im, imageHash: result.image_hash, isUploading: false } : im))
    } catch {
      setAdImages(prev => prev.map((im, i) => i === index ? { ...im, isUploading: false } : im))
    }
  }

  const handleUploadAllImages = async () => {
    const toUpload = adImages.map((im, i) => ({ im, i })).filter(({ im }) => !im.imageHash && !im.isUploading)
    setAdImages(prev => prev.map(im => !im.imageHash ? { ...im, isUploading: true } : im))
    for (const { i } of toUpload) {
      try {
        const result = await campaignBuilderApi.uploadImage(adImages[i].localUrl, selectedAdAccountId || undefined)
        setAdImages(prev => prev.map((im, idx) => idx === i ? { ...im, imageHash: result.image_hash, isUploading: false } : im))
      } catch {
        setAdImages(prev => prev.map((im, idx) => idx === i ? { ...im, isUploading: false } : im))
      }
    }
  }

  const handleInlineGenerate = async (prompt: string) => {
    if (!prompt.trim()) return
    setIsInlineGenerating(true)
    setPublishError(null)
    try {
      const response = await fetch(`${API_URL}/media/generate`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${localStorage.getItem('auth_token')}`
        },
        body: JSON.stringify({
          media_type: 'image',
          prompt,
          image_size: effectiveImageSize,
          style_preset: 'corporate',
          mood_tone: 'hopeful',
        }),
      })
      if (!response.ok) throw new Error('Generation failed')
      const data = await response.json()
      if (data.url) {
        setAdImages(prev => [...prev, { id: data.id || `img-${Date.now()}`, localUrl: data.url, isUploading: false, isEditing: false }])
        setGeneratedMedia(prev => [{ id: data.id, type: 'image', url: data.url, prompt, timestamp: new Date(), status: 'complete' }, ...prev])
        setInlinePrompt('')
      }
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : 'Failed to generate image')
    } finally {
      setIsInlineGenerating(false)
    }
  }

  const handleEditAdImage = async () => {
    if (!editingAdImage || !editAction) return
    setIsEditProcessing(true)
    setPublishError(null)
    try {
      const imageUrl = resolveMediaUrl(editingAdImage.localUrl)
      let result: { url: string }
      if (editAction === 'upscale') {
        result = await mediaApi.upscaleImage({ image_url: imageUrl, scale_factor: editUpscaleFactor })
      } else if (editAction === 'relight') {
        result = await mediaApi.relightImage({ image_url: imageUrl, prompt: editRelightPrompt })
      } else {
        result = await mediaApi.styleTransfer({ image_url: imageUrl, reference_image_url: editStyleRefUrl })
      }
      if (result.url) {
        setAdImages(prev => prev.map(im => im.id === editingAdImage.id ? { ...im, localUrl: result.url, imageHash: undefined } : im))
        setGeneratedMedia(prev => [{ id: `edited-${Date.now()}`, type: 'image', url: result.url, prompt: `Edited: ${editAction}`, timestamp: new Date(), status: 'complete' }, ...prev])
      }
      setEditingAdImage(null)
      setEditAction(null)
    } catch (e: unknown) {
      setPublishError(e instanceof Error ? e.message : `${editAction} failed`)
    } finally {
      setIsEditProcessing(false)
    }
  }

  // --- Existing campaign handlers ---

  const handleLoadExistingCampaigns = async () => {
    setIsLoadingCampaigns(true)
    try {
      const campaigns = await campaignBuilderApi.listCampaigns(false, selectedAdAccountId || undefined)
      setExistingCampaigns(campaigns)
    } catch {
      setPublishError('Failed to load existing campaigns')
    } finally {
      setIsLoadingCampaigns(false)
    }
  }

  const handleUseExistingCampaign = () => {
    const campaign = existingCampaigns.find(c => c.id === selectedExistingCampaignId)
    if (campaign) {
      setCreatedCampaign({ id: campaign.id, name: campaign.name })
      setWizardStep('adsets')
    }
  }

  // --- Copy generation handlers ---

  const handleApplyCopyVariation = (variation: CopyVariation) => {
    setAdPrimaryText(variation.primary_text)
    setAdHeadline(variation.headline)
    setAdDescription(variation.description)
  }

  const handleGenerateImageFromConcept = async (concept: string) => {
    // Reuse the inline generate handler
    await handleInlineGenerate(concept)
  }

  const handleCopySummary = () => {
    const lines: string[] = []
    if (createdCampaign) lines.push(`Campaign: ${createdCampaign.name} (${createdCampaign.id})`)
    createdAdSets.forEach(a => lines.push(`Ad Set: ${a.name} (${a.id})`))
    createdForms.forEach(f => lines.push(`Form: ${f.name} (${f.id})`))
    createdAds.forEach(ad => lines.push(`Ad: ${ad.name} (${ad.id})`))
    navigator.clipboard.writeText(lines.join('\n'))
  }

  // ---------------------------------------------------------------------------
  // Return
  // ---------------------------------------------------------------------------

  return {
    // Wizard navigation
    wizardStep, setWizardStep,
    publishLoading,
    publishError, setPublishError,

    // Account selection (multi-tenant)
    adAccounts,
    selectedAdAccountId, handleAdAccountChange,

    // Verify step
    builderAccountInfo,
    verifyResult,
    selectedPageId, setSelectedPageId,

    // Campaign step
    campaignName, setCampaignName,
    campaignObjective, setCampaignObjective,
    createdCampaign,
    campaignMode, setCampaignMode,
    existingCampaigns,
    isLoadingCampaigns,
    selectedExistingCampaignId, setSelectedExistingCampaignId,

    // Ad Sets step
    adSetName, setAdSetName,
    adSetBudget, setAdSetBudget,
    ageMin, setAgeMin,
    ageMax, setAgeMax,
    geoQuery, setGeoQuery,
    geoResults, setGeoResults,
    selectedGeos, setSelectedGeos,
    geoSearchType, setGeoSearchType,
    createdAdSets,
    genderMale, setGenderMale,
    genderFemale, setGenderFemale,
    fbFeed, setFbFeed,
    fbStory, setFbStory,
    fbVideoFeeds, setFbVideoFeeds,
    igStream, setIgStream,
    igStory, setIgStory,
    igReels, setIgReels,
    igExplore, setIgExplore,
    adSetStartTime, setAdSetStartTime,
    cityRadius, setCityRadius,

    // Forms step
    formName, setFormName,
    formHeadline, setFormHeadline,
    formPrivacyUrl, setFormPrivacyUrl,
    formThankYouTitle, setFormThankYouTitle,
    formThankYouBody, setFormThankYouBody,
    formThankYouButtonType, setFormThankYouButtonType,
    formThankYouPhone, setFormThankYouPhone,
    customQuestions, setCustomQuestions,
    createdForms,

    // Ads step
    adName, setAdName,
    adPrimaryText, setAdPrimaryText,
    adHeadline, setAdHeadline,
    adDescription, setAdDescription,
    adLinkUrl, setAdLinkUrl,
    adCtaType, setAdCtaType,
    adAdSetId, setAdAdSetId,
    adFormId, setAdFormId,
    adImages, setAdImages,
    adIsCarousel, setAdIsCarousel,
    inlinePrompt, setInlinePrompt,
    isInlineGenerating,

    // Edit modal state
    editingAdImage, setEditingAdImage,
    editAction, setEditAction,
    editUpscaleFactor, setEditUpscaleFactor,
    editRelightPrompt, setEditRelightPrompt,
    editStyleRefUrl, setEditStyleRefUrl,
    isEditProcessing,
    createdAds,

    // Handlers
    handleLoadAccounts,
    handleLoadAccountInfo,
    handleVerify,
    handleCreateCampaign,
    handleCreateAdSet,
    handleGeoSearch,
    handleCreateForm,
    handleCreateAd,
    handleUploadImage,
    handleUploadAllImages,
    handleInlineGenerate,
    handleEditAdImage,
    handleCopySummary,
    handleLoadExistingCampaigns,
    handleUseExistingCampaign,
    handleApplyCopyVariation,
    handleGenerateImageFromConcept,
  }
}
