import { useState } from 'react'
import {
  Sparkles, Loader2, CheckCircle2, AlertTriangle, XCircle,
  Copy, ChevronDown, ChevronUp, ShieldCheck, Lightbulb, ImageIcon,
} from 'lucide-react'
import type {
  CopyVariation, ImageConcept, ComplianceIssue,
  GenerateCopyRequest, AdAngle,
} from '../../services/metaCampaignBuilderApi'
import { campaignBuilderApi } from '../../services/metaCampaignBuilderApi'

interface CopyGeneratorPanelProps {
  onApplyVariation: (variation: CopyVariation) => void
  onGenerateImage: (concept: string) => void
}

const AUDIENCE_OPTIONS = [
  { value: 'general', label: 'General (person struggling)' },
  { value: 'family_member', label: 'Concerned family member' },
  { value: 'spouse', label: 'Spouse or partner' },
  { value: 'parent', label: 'Parent' },
  { value: 'adult_child', label: 'Adult child' },
  { value: 'professional', label: 'High-functioning professional' },
]

const SUBSTANCE_OPTIONS = [
  { value: 'general', label: 'General / all substances' },
  { value: 'alcohol', label: 'Alcohol' },
  { value: 'opioids', label: 'Opioids' },
  { value: 'dual_diagnosis', label: 'Dual diagnosis (mental health + substance)' },
  { value: 'stimulants', label: 'Stimulants' },
  { value: 'benzos', label: 'Benzodiazepines' },
  { value: 'prescription', label: 'Prescription medications' },
]

export function CopyGeneratorPanel({ onApplyVariation, onGenerateImage }: CopyGeneratorPanelProps) {
  // Intake form state
  const [facilityName, setFacilityName] = useState('')
  const [facilityDescription, setFacilityDescription] = useState('')
  const [offerAngle, setOfferAngle] = useState('')
  const [targetAudience, setTargetAudience] = useState('general')
  const [landingPageUrl, setLandingPageUrl] = useState('')
  const [substanceFocus, setSubstanceFocus] = useState('general')
  const [toneGuardrails, setToneGuardrails] = useState('')
  const [ctaType, setCtaType] = useState('LEARN_MORE')

  // Angle selection
  const [angles, setAngles] = useState<Record<string, AdAngle>>({})
  const [selectedAngles, setSelectedAngles] = useState<string[]>([])
  const [showAngles, setShowAngles] = useState(false)

  // Generation state
  const [isGenerating, setIsGenerating] = useState(false)
  const [variations, setVariations] = useState<CopyVariation[]>([])
  const [imageConcepts, setImageConcepts] = useState<ImageConcept[]>([])
  const [complianceIssues, setComplianceIssues] = useState<ComplianceIssue[]>([])
  const [, setAnglesUsed] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)

  // UI state
  const [expandedVariation, setExpandedVariation] = useState<number | null>(null)
  const [showIntake, setShowIntake] = useState(true)
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null)

  const loadAngles = async () => {
    if (Object.keys(angles).length > 0) return
    try {
      const data = await campaignBuilderApi.getAngles()
      setAngles(data)
    } catch { /* angles are optional enhancement */ }
  }

  const toggleAngle = (key: string) => {
    setSelectedAngles(prev =>
      prev.includes(key) ? prev.filter(a => a !== key) : prev.length < 5 ? [...prev, key] : prev
    )
  }

  const handleGenerate = async () => {
    if (!facilityName.trim() || !offerAngle.trim()) return

    setIsGenerating(true)
    setError(null)

    const request: GenerateCopyRequest = {
      facility_name: facilityName,
      facility_description: facilityDescription,
      offer_angle: offerAngle,
      target_audience: targetAudience,
      landing_page_url: landingPageUrl,
      substance_focus: substanceFocus,
      tone_guardrails: toneGuardrails,
      cta_type: ctaType,
      selected_angles: selectedAngles,
    }

    try {
      const result = await campaignBuilderApi.generateCopy(request)
      setVariations(result.variations)
      setImageConcepts(result.image_concepts)
      setComplianceIssues(result.compliance_issues)
      setAnglesUsed(result.angles_used)
      setShowIntake(false)
      setExpandedVariation(0)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to generate copy')
    } finally {
      setIsGenerating(false)
    }
  }

  const handleCopyToClipboard = (variation: CopyVariation, idx: number) => {
    const text = `Primary Text:\n${variation.primary_text}\n\nHeadline: ${variation.headline}\nDescription: ${variation.description}`
    navigator.clipboard.writeText(text)
    setCopiedIndex(idx)
    setTimeout(() => setCopiedIndex(null), 2000)
  }

  return (
    <div className="bg-navy-800/40 rounded-xl border border-indigo-500/30 overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 bg-gradient-to-r from-indigo-500/10 to-purple-500/10 border-b border-indigo-500/20 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-indigo-400" />
          <span className="text-sm font-semibold text-white">AI Copy Generator</span>
          <span className="text-xs text-indigo-400/70">5 variations + compliance check</span>
        </div>
        {variations.length > 0 && (
          <button onClick={() => setShowIntake(!showIntake)} className="text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1">
            {showIntake ? 'Show Results' : 'Edit Intake'}
            {showIntake ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
          </button>
        )}
      </div>

      <div className="p-4 space-y-4">
        {/* INTAKE FORM */}
        {showIntake && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-medium text-gray-400 mb-1 block">Facility Name *</label>
                <input value={facilityName} onChange={e => setFacilityName(e.target.value)} placeholder="e.g., Des Moines Wellness"
                  className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500/50" />
              </div>
              <div>
                <label className="text-xs font-medium text-gray-400 mb-1 block">Facility Description</label>
                <input value={facilityDescription} onChange={e => setFacilityDescription(e.target.value)} placeholder="Iowa-based inpatient & outpatient recovery"
                  className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500/50" />
              </div>
            </div>

            <div>
              <label className="text-xs font-medium text-gray-400 mb-1 block">Offer / Angle * <span className="text-gray-500">(what should the reader do?)</span></label>
              <input value={offerAngle} onChange={e => setOfferAngle(e.target.value)} placeholder="e.g., Free insurance verification, Same-day admission, Family intervention support"
                className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500/50" />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-medium text-gray-400 mb-1 block">Target Audience</label>
                <select value={targetAudience} onChange={e => setTargetAudience(e.target.value)}
                  className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white">
                  {AUDIENCE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </div>
              <div>
                <label className="text-xs font-medium text-gray-400 mb-1 block">Substance Focus</label>
                <select value={substanceFocus} onChange={e => setSubstanceFocus(e.target.value)}
                  className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white">
                  {SUBSTANCE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-medium text-gray-400 mb-1 block">Landing Page URL</label>
                <input value={landingPageUrl} onChange={e => setLandingPageUrl(e.target.value)} placeholder="https://yourfacility.com"
                  className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500/50" />
              </div>
              <div>
                <label className="text-xs font-medium text-gray-400 mb-1 block">CTA Type</label>
                <select value={ctaType} onChange={e => setCtaType(e.target.value)}
                  className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white">
                  <option value="LEARN_MORE">Learn More</option>
                  <option value="GET_QUOTE">Get Quote (insurance)</option>
                  <option value="CONTACT_US">Contact Us</option>
                  <option value="CALL_NOW">Call Now</option>
                  <option value="APPLY_NOW">Apply Now</option>
                </select>
              </div>
            </div>

            <div>
              <label className="text-xs font-medium text-gray-400 mb-1 block">Tone Guardrails <span className="text-gray-500">(anything to avoid?)</span></label>
              <input value={toneGuardrails} onChange={e => setToneGuardrails(e.target.value)} placeholder="e.g., No fear-based language, avoid mentioning specific drugs"
                className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-indigo-500/50" />
            </div>

            {/* Angle selector (optional) */}
            <div>
              <button onClick={() => { setShowAngles(!showAngles); loadAngles() }}
                className="text-xs text-indigo-400 hover:text-indigo-300 flex items-center gap-1">
                <Lightbulb className="w-3 h-3" /> {showAngles ? 'Hide' : 'Choose'} ad angles {selectedAngles.length > 0 && `(${selectedAngles.length}/5 selected)`}
                {showAngles ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
              </button>

              {showAngles && (
                <div className="mt-2 space-y-1.5 max-h-48 overflow-y-auto pr-1">
                  {Object.entries(angles).map(([key, angle]) => (
                    <button key={key} onClick={() => toggleAngle(key)}
                      className={`w-full text-left p-2.5 rounded-lg border transition-all ${
                        selectedAngles.includes(key)
                          ? 'bg-indigo-500/15 border-indigo-500/40'
                          : 'bg-navy-700/20 border-navy-600/30 hover:border-navy-500/50'
                      }`}>
                      <p className="text-xs font-medium text-white">{angle.name}</p>
                      <p className="text-xs text-gray-500 mt-0.5">{angle.description}</p>
                    </button>
                  ))}
                  {Object.keys(angles).length === 0 && (
                    <p className="text-xs text-gray-500 text-center py-2">Loading angles...</p>
                  )}
                </div>
              )}
            </div>

            {error && (
              <div className="bg-red-900/20 border border-red-500/30 rounded-lg p-3 text-sm text-red-400">{error}</div>
            )}

            <button onClick={handleGenerate} disabled={isGenerating || !facilityName.trim() || !offerAngle.trim()}
              className="w-full py-3 bg-gradient-to-r from-indigo-500 to-purple-600 text-white rounded-xl font-semibold hover:shadow-lg hover:shadow-indigo-500/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50">
              {isGenerating ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
              {isGenerating ? 'Generating 5 variations...' : 'Generate Ad Copy (5 Variations)'}
            </button>
          </div>
        )}

        {/* RESULTS */}
        {!showIntake && variations.length > 0 && (
          <div className="space-y-4">
            {/* Compliance summary */}
            {complianceIssues.length > 0 ? (
              <div className="bg-amber-900/15 border border-amber-500/30 rounded-xl p-3">
                <p className="text-xs font-semibold text-amber-400 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5" /> {complianceIssues.length} compliance {complianceIssues.length === 1 ? 'issue' : 'issues'} found
                </p>
                <div className="mt-2 space-y-2">
                  {complianceIssues.map((issue, i) => (
                    <div key={i} className="text-xs space-y-0.5">
                      <p className="text-amber-300">
                        <span className={`inline-block w-14 ${issue.severity === 'error' ? 'text-red-400' : 'text-amber-400'}`}>
                          {issue.severity === 'error' ? <XCircle className="w-3 h-3 inline mr-1" /> : <AlertTriangle className="w-3 h-3 inline mr-1" />}
                          {issue.severity}
                        </span>
                        [{issue.field}] {issue.issue}
                      </p>
                      <p className="text-gray-500 pl-14">Fix: {issue.suggested_fix}</p>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              <div className="bg-emerald-900/15 border border-emerald-500/30 rounded-xl p-3">
                <p className="text-xs font-semibold text-emerald-400 flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5" /> All 5 variations passed compliance check
                </p>
              </div>
            )}

            {/* Variations */}
            <div className="space-y-2">
              <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider">5 Variations — A/B Test Ready</p>
              {variations.map((v, i) => (
                <div key={i} className="bg-navy-700/30 rounded-xl border border-navy-600/50 overflow-hidden">
                  {/* Collapsed header */}
                  <button onClick={() => setExpandedVariation(expandedVariation === i ? null : i)}
                    className="w-full text-left px-4 py-3 flex items-center justify-between hover:bg-navy-700/40 transition-colors">
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="text-xs font-bold text-indigo-400 bg-indigo-500/15 px-2 py-0.5 rounded-md flex-shrink-0">#{i + 1}</span>
                      <span className="text-xs text-gray-500 flex-shrink-0 capitalize">{v.angle.replace(/_/g, ' ')}</span>
                      <span className="text-sm text-white truncate">{v.headline}</span>
                    </div>
                    <div className="flex items-center gap-2 flex-shrink-0">
                      <button onClick={(e) => { e.stopPropagation(); handleCopyToClipboard(v, i) }}
                        className="p-1 text-gray-500 hover:text-white transition-colors" title="Copy to clipboard">
                        {copiedIndex === i ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      </button>
                      <button onClick={(e) => { e.stopPropagation(); onApplyVariation(v) }}
                        className="px-2.5 py-1 bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 text-xs font-medium rounded-lg border border-rose-500/20 transition-colors">
                        Use
                      </button>
                      {expandedVariation === i ? <ChevronUp className="w-4 h-4 text-gray-500" /> : <ChevronDown className="w-4 h-4 text-gray-500" />}
                    </div>
                  </button>

                  {/* Expanded content */}
                  {expandedVariation === i && (
                    <div className="px-4 pb-4 space-y-3 border-t border-navy-600/30 pt-3">
                      <div>
                        <p className="text-xs font-medium text-gray-500 mb-1">Primary Text <span className="text-gray-600">({v.primary_text.split(/\s+/).length} words)</span></p>
                        <div className="bg-navy-800/50 rounded-lg p-3 text-sm text-gray-200 whitespace-pre-line leading-relaxed">
                          {v.primary_text}
                        </div>
                      </div>
                      <div className="grid grid-cols-2 gap-3">
                        <div>
                          <p className="text-xs font-medium text-gray-500 mb-1">Headline <span className="text-gray-600">({v.headline.length} chars)</span></p>
                          <div className="bg-navy-800/50 rounded-lg p-2.5 text-sm text-white font-medium">{v.headline}</div>
                        </div>
                        <div>
                          <p className="text-xs font-medium text-gray-500 mb-1">Description <span className={`${v.description.length > 40 ? 'text-red-400' : 'text-gray-600'}`}>({v.description.length}/40 chars)</span></p>
                          <div className="bg-navy-800/50 rounded-lg p-2.5 text-sm text-gray-300">{v.description}</div>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>

            {/* Image concepts */}
            {imageConcepts.length > 0 && (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-gray-400 uppercase tracking-wider flex items-center gap-1.5">
                  <ImageIcon className="w-3.5 h-3.5" /> Image Concepts
                </p>
                {imageConcepts.map((ic, i) => (
                  <div key={i} className="bg-navy-700/30 rounded-xl border border-navy-600/50 p-3 flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-sm text-white">{ic.concept}</p>
                      <p className="text-xs text-gray-500 mt-1">{ic.reasoning}</p>
                    </div>
                    <button onClick={() => onGenerateImage(ic.concept)}
                      className="flex-shrink-0 px-3 py-1.5 bg-rose-500/20 hover:bg-rose-500/30 text-rose-300 text-xs font-medium rounded-lg border border-rose-500/20 transition-colors flex items-center gap-1.5">
                      <Sparkles className="w-3 h-3" /> Generate
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Regenerate button */}
            <button onClick={() => { setShowIntake(true) }}
              className="w-full py-2.5 bg-navy-700/30 hover:bg-navy-700/50 border border-navy-600/50 text-gray-400 rounded-xl text-sm font-medium transition-colors">
              Edit intake & regenerate
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
