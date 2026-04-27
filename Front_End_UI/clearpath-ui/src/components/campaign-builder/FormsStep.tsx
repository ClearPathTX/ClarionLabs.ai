import { LayoutTemplate, Loader2, Plus, X, CheckCircle2, ChevronRight } from 'lucide-react'
import type { CreatedObject } from '../../services/metaCampaignBuilderApi'

interface FormsStepProps {
  publishLoading: boolean
  formName: string
  formHeadline: string
  formPrivacyUrl: string
  formThankYouTitle: string
  formThankYouBody: string
  formThankYouButtonType: string
  formThankYouPhone: string
  customQuestions: Array<{ key: string; label: string; options: string[] }>
  createdForms: CreatedObject[]
  onFormNameChange: (v: string) => void
  onHeadlineChange: (v: string) => void
  onPrivacyUrlChange: (v: string) => void
  onThankYouTitleChange: (v: string) => void
  onThankYouBodyChange: (v: string) => void
  onThankYouButtonTypeChange: (v: string) => void
  onThankYouPhoneChange: (v: string) => void
  onCustomQuestionsChange: (q: Array<{ key: string; label: string; options: string[] }>) => void
  onCreateForm: () => void
  onNext: () => void
}

export function FormsStep({
  publishLoading,
  formName,
  formHeadline,
  formPrivacyUrl,
  formThankYouTitle,
  formThankYouBody,
  formThankYouButtonType,
  formThankYouPhone,
  customQuestions,
  createdForms,
  onFormNameChange,
  onHeadlineChange,
  onPrivacyUrlChange,
  onThankYouTitleChange,
  onThankYouBodyChange,
  onThankYouButtonTypeChange,
  onThankYouPhoneChange,
  onCustomQuestionsChange,
  onCreateForm,
  onNext,
}: FormsStepProps) {
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-bold text-white flex items-center gap-2"><LayoutTemplate className="w-5 h-5 text-rose-400" /> Create Instant Form</h2>
        <p className="text-sm text-gray-400 mt-1">Lead gen forms with custom questions. Standard fields (Name, Phone, Email) are included automatically.</p>
      </div>

      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Form Name</label>
        <input value={formName} onChange={(e) => onFormNameChange(e.target.value)} placeholder="e.g., DMW_Inpatient_IF_v1"
          className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
      </div>

      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Form Headline</label>
        <input value={formHeadline} onChange={(e) => onHeadlineChange(e.target.value)} placeholder="e.g., Help is closer than you think."
          className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
      </div>

      <div>
        <label className="text-sm font-medium text-gray-300 mb-2 block">Privacy Policy URL</label>
        <input value={formPrivacyUrl} onChange={(e) => onPrivacyUrlChange(e.target.value)} placeholder="https://yoursite.com/privacy-policy"
          className="w-full px-4 py-3 bg-navy-700/40 border border-navy-600/50 rounded-xl text-white placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
      </div>

      {/* Custom Multiple-Choice Questions */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <label className="text-sm font-medium text-gray-300">Custom Questions</label>
          <button onClick={() => onCustomQuestionsChange([...customQuestions, { key: '', label: '', options: [''] }])}
            className="text-xs text-rose-400 hover:text-rose-300 flex items-center gap-1"><Plus className="w-3.5 h-3.5" /> Add Question</button>
        </div>
        <p className="text-xs text-gray-500 mb-3">Name, Phone, and Email are included automatically. Add custom multiple-choice questions below.</p>

        {customQuestions.map((q, qi) => (
          <div key={qi} className="bg-navy-800/40 rounded-xl p-4 border border-navy-700/50 mb-3 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs text-gray-400 font-medium">Question {qi + 1}</span>
              <button onClick={() => onCustomQuestionsChange(customQuestions.filter((_, i) => i !== qi))} className="text-xs text-red-400 hover:text-red-300"><X className="w-3.5 h-3.5" /></button>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-gray-400 mb-1 block">Field Key</label>
                <input value={q.key} onChange={(e) => { const updated = [...customQuestions]; updated[qi].key = e.target.value.replace(/\s/g, '_').toLowerCase(); onCustomQuestionsChange(updated) }}
                  placeholder="e.g., seeking_help_for" className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
              </div>
              <div>
                <label className="text-xs text-gray-400 mb-1 block">Question Label</label>
                <input value={q.label} onChange={(e) => { const updated = [...customQuestions]; updated[qi].label = e.target.value; onCustomQuestionsChange(updated) }}
                  placeholder="e.g., Who are you seeking help for?" className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
              </div>
            </div>
            <div>
              <label className="text-xs text-gray-400 mb-1 block">Answer Options</label>
              {q.options.map((opt, oi) => (
                <div key={oi} className="flex gap-2 mb-1.5">
                  <input value={opt} onChange={(e) => { const updated = [...customQuestions]; updated[qi].options[oi] = e.target.value; onCustomQuestionsChange(updated) }}
                    placeholder={`Option ${oi + 1}`} className="flex-1 px-3 py-1.5 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
                  {q.options.length > 1 && (
                    <button onClick={() => { const updated = [...customQuestions]; updated[qi].options = updated[qi].options.filter((_, i) => i !== oi); onCustomQuestionsChange(updated) }}
                      className="text-red-400 hover:text-red-300 px-1"><X className="w-3.5 h-3.5" /></button>
                  )}
                </div>
              ))}
              <button onClick={() => { const updated = [...customQuestions]; updated[qi].options.push(''); onCustomQuestionsChange(updated) }}
                className="text-xs text-rose-400 hover:text-rose-300 flex items-center gap-1 mt-1"><Plus className="w-3 h-3" /> Add Option</button>
            </div>
          </div>
        ))}
      </div>

      {/* Thank-You Page */}
      <div className="bg-navy-800/40 rounded-xl p-4 border border-navy-700/50 space-y-3">
        <p className="text-sm font-medium text-gray-300">Thank-You Page</p>
        <div>
          <label className="text-xs text-gray-400 mb-1 block">Title</label>
          <input value={formThankYouTitle} onChange={(e) => onThankYouTitleChange(e.target.value)}
            className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm focus:outline-none focus:border-rose-500/50" />
        </div>
        <div>
          <label className="text-xs text-gray-400 mb-1 block">Body</label>
          <textarea value={formThankYouBody} onChange={(e) => onThankYouBodyChange(e.target.value)} placeholder="A specialist will reach out within 15 minutes..."
            className="w-full h-16 px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:border-rose-500/50 resize-none" />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="text-xs text-gray-400 mb-1 block">Button Type</label>
            <select value={formThankYouButtonType} onChange={(e) => onThankYouButtonTypeChange(e.target.value)}
              className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm">
              <option value="">None</option>
              <option value="CALL_BUSINESS">Call Business</option>
              <option value="VIEW_WEBSITE">View Website</option>
              <option value="DOWNLOAD">Download</option>
            </select>
          </div>
          {formThankYouButtonType === 'CALL_BUSINESS' && (
            <div>
              <label className="text-xs text-gray-400 mb-1 block">Business Phone</label>
              <input value={formThankYouPhone} onChange={(e) => onThankYouPhoneChange(e.target.value)} placeholder="+15551234567"
                className="w-full px-3 py-2 bg-navy-700/40 border border-navy-600/50 rounded-lg text-white text-sm placeholder-gray-500 focus:outline-none focus:border-rose-500/50" />
            </div>
          )}
        </div>
      </div>

      <button
        onClick={onCreateForm}
        disabled={publishLoading || !formName.trim()}
        className="w-full py-3 bg-gradient-to-r from-rose-500 to-pink-600 text-white rounded-xl font-semibold hover:shadow-lg hover:shadow-rose-500/30 transition-all flex items-center justify-center gap-2 disabled:opacity-50"
      >
        {publishLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
        Create Form
      </button>

      {createdForms.length > 0 && (
        <div className="space-y-2">
          {createdForms.map((f, i) => (
            <div key={i} className="bg-emerald-900/20 border border-emerald-500/30 rounded-xl p-3 flex items-center justify-between">
              <div><p className="text-sm text-emerald-400 font-medium">{f.name}</p><p className="text-xs text-gray-400">ID: {f.id}</p></div>
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            </div>
          ))}
          <button onClick={onNext} className="flex items-center gap-1 text-sm text-rose-400 hover:text-rose-300 font-medium mt-2">
            Next: Create Ads <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  )
}
