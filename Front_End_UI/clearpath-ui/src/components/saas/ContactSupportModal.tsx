import { useState, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { X, Send, CheckCircle, AlertCircle } from 'lucide-react'
import { saasApi } from '../../services/saasApi'

interface ContactSupportModalProps {
  onClose: () => void
  initialSubject?: string
  initialCategory?: string
}

const CATEGORIES = [
  'General Question',
  'Bug Report',
  'Account Issue',
  'Data / Sync Issue',
  'Billing Question',
  'Other',
]

export const ContactSupportModal = ({ onClose, initialSubject, initialCategory }: ContactSupportModalProps) => {
  const [subject, setSubject] = useState(initialSubject || '')
  const [category, setCategory] = useState(initialCategory || CATEGORIES[0])
  const [description, setDescription] = useState('')
  const [screenshotUrl, setScreenshotUrl] = useState('')
  const [status, setStatus] = useState<'idle' | 'submitting' | 'success' | 'error'>('idle')
  const [errorMsg, setErrorMsg] = useState('')
  const backdropRef = useRef<HTMLDivElement>(null)

  const isDemo = saasApi.isDemoUser()

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handleEsc)
    return () => window.removeEventListener('keydown', handleEsc)
  }, [onClose])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!subject.trim() || !description.trim() || description.trim().length < 20) return

    setStatus('submitting')
    setErrorMsg('')

    try {
      await saasApi.submitContactForm({
        subject: subject.trim(),
        category,
        description: description.trim(),
        screenshot_url: screenshotUrl.trim() || undefined,
      })
      setStatus('success')
      setTimeout(onClose, 3000)
    } catch (err: any) {
      setErrorMsg(err.message || 'Something went wrong. Please try again.')
      setStatus('error')
    }
  }

  const modal = (
    <div
      ref={backdropRef}
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 backdrop-blur-sm"
      onClick={(e) => e.target === backdropRef.current && onClose()}
    >
      <div className="w-full max-w-lg mx-4 bg-navy-900 border border-navy-600/50 rounded-2xl shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-navy-600/30">
          <h2 className="text-lg font-bold text-white">Contact Support</h2>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="px-6 py-5">
          {isDemo ? (
            <div className="text-center py-8">
              <AlertCircle className="w-12 h-12 text-amber-400 mx-auto mb-3" />
              <p className="text-white font-medium mb-1">Demo Mode</p>
              <p className="text-sm text-gray-400">
                Sign up for an account to contact our support team.
              </p>
            </div>
          ) : status === 'success' ? (
            <div className="text-center py-8">
              <CheckCircle className="w-12 h-12 text-emerald-400 mx-auto mb-3" />
              <p className="text-white font-medium mb-1">Request Submitted</p>
              <p className="text-sm text-gray-400">
                We'll respond within 24 hours. Check your email for updates.
              </p>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              {/* Subject */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">Subject</label>
                <input
                  type="text"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Brief summary of your issue"
                  required
                  className="w-full px-3 py-2.5 bg-navy-800/60 border border-navy-600/40 rounded-xl text-sm text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors"
                />
              </div>

              {/* Category */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">Category</label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full px-3 py-2.5 bg-navy-800/60 border border-navy-600/40 rounded-xl text-sm text-white focus:outline-none focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors"
                >
                  {CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>{cat}</option>
                  ))}
                </select>
              </div>

              {/* Description */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">Description</label>
                <textarea
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Please describe the issue in detail (min 20 characters)"
                  required
                  rows={5}
                  className="w-full px-3 py-2.5 bg-navy-800/60 border border-navy-600/40 rounded-xl text-sm text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors resize-none"
                />
                {description.length > 0 && description.length < 20 && (
                  <p className="text-xs text-amber-400 mt-1">
                    Please provide at least 20 characters ({20 - description.length} more needed)
                  </p>
                )}
              </div>

              {/* Screenshot URL */}
              <div>
                <label className="block text-xs font-medium text-gray-400 mb-1.5">
                  Screenshot URL <span className="text-gray-600">(optional)</span>
                </label>
                <input
                  type="url"
                  value={screenshotUrl}
                  onChange={(e) => setScreenshotUrl(e.target.value)}
                  placeholder="https://..."
                  className="w-full px-3 py-2.5 bg-navy-800/60 border border-navy-600/40 rounded-xl text-sm text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 focus:ring-1 focus:ring-cyan-500/20 transition-colors"
                />
              </div>

              {/* Error */}
              {status === 'error' && (
                <div className="flex items-center gap-2 px-3 py-2 bg-red-500/10 border border-red-500/30 rounded-lg">
                  <AlertCircle className="w-4 h-4 text-red-400 shrink-0" />
                  <p className="text-xs text-red-400">{errorMsg}</p>
                </div>
              )}

              {/* Actions */}
              <div className="flex items-center justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="px-4 py-2 text-sm text-gray-400 hover:text-white rounded-lg hover:bg-navy-700/50 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={status === 'submitting' || !subject.trim() || description.trim().length < 20}
                  className="flex items-center gap-2 px-5 py-2 text-sm font-medium text-white bg-gradient-to-r from-cyan-500 to-blue-500 hover:from-cyan-400 hover:to-blue-400 rounded-lg shadow-lg shadow-cyan-500/20 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
                >
                  <Send className="w-4 h-4" />
                  {status === 'submitting' ? 'Sending...' : 'Send Request'}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  )

  return createPortal(modal, document.body)
}
