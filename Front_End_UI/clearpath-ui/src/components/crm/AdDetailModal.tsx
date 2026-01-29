import { useState, useEffect } from 'react'
import { X, Megaphone, Image as ImageIcon, ExternalLink, Copy, Check, Loader2 } from 'lucide-react'

interface AdDetails {
  ad_name: string | null
  ad_id: string | null
  campaign_name: string | null
  campaign_id: string | null
  adset_name: string | null
  adset_id: string | null
  form_name: string | null
  form_id: string | null
  ad_image_url?: string | null
}

interface AdDetailModalProps {
  isOpen: boolean
  onClose: () => void
  adDetails: AdDetails
  isLoading?: boolean
  debugMessage?: string | null
}

export function AdDetailModal({ isOpen, onClose, adDetails, isLoading = false, debugMessage }: AdDetailModalProps) {
  const [imageError, setImageError] = useState(false)
  const [copiedField, setCopiedField] = useState<string | null>(null)

  // Reset image state when ad changes or image URL updates
  useEffect(() => {
    setImageError(false)
  }, [adDetails.ad_id, adDetails.ad_image_url])

  if (!isOpen) return null

  // Use the presigned URL from the API (already tried multiple extensions)
  const imageUrl = adDetails.ad_image_url

  const handleCopy = (value: string, field: string) => {
    navigator.clipboard.writeText(value)
    setCopiedField(field)
    setTimeout(() => setCopiedField(null), 2000)
  }

  const DetailRow = ({ label, value, id, showCopy = false }: { label: string; value: string | null; id?: string | null; showCopy?: boolean }) => (
    <div className="flex items-center justify-between py-2 border-b border-navy-600/30 last:border-0">
      <span className="text-sm text-gray-400">{label}</span>
      <div className="flex items-center gap-2">
        <span className="text-sm text-white font-medium">{value || '—'}</span>
        {showCopy && value && (
          <button
            onClick={() => handleCopy(id || value, label)}
            className="p-1 hover:bg-navy-600/50 rounded transition-colors"
            title="Copy to clipboard"
          >
            {copiedField === label ? (
              <Check className="w-3.5 h-3.5 text-green-400" />
            ) : (
              <Copy className="w-3.5 h-3.5 text-gray-500 hover:text-gray-300" />
            )}
          </button>
        )}
      </div>
    </div>
  )

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/70 backdrop-blur-sm"
        onClick={onClose}
      />

      {/* Modal */}
      <div className="relative w-full max-w-2xl mx-4 max-h-[90vh] overflow-hidden rounded-2xl border-2 border-purple-500/30 bg-gradient-to-br from-navy-800 via-navy-850 to-navy-900 shadow-2xl shadow-purple-500/20">
        {/* Header */}
        <div className="px-6 py-4 border-b border-navy-600/50 bg-gradient-to-r from-purple-500/10 to-pink-500/10">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 rounded-lg bg-purple-500/20 border border-purple-500/30">
                <Megaphone className="w-5 h-5 text-purple-400" />
              </div>
              <div>
                <h2 className="text-lg font-bold text-white">Ad Details</h2>
                <p className="text-xs text-purple-400/70">{adDetails.ad_name || 'Unknown Ad'}</p>
              </div>
            </div>
            <button
              onClick={onClose}
              className="p-2 hover:bg-navy-700/50 rounded-lg transition-colors"
            >
              <X className="w-5 h-5 text-gray-400 hover:text-white" />
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto max-h-[calc(90vh-80px)]">
          {/* Ad Creative Image */}
          <div className="mb-6">
            <h3 className="text-sm font-semibold text-gray-300 mb-3 flex items-center gap-2">
              <ImageIcon className="w-4 h-4 text-purple-400" />
              Ad Creative
            </h3>
            <div className="rounded-xl border-2 border-navy-600/50 bg-navy-900/50 overflow-hidden">
              {isLoading ? (
                <div className="flex flex-col items-center justify-center py-12 text-gray-400">
                  <Loader2 className="w-8 h-8 mb-3 animate-spin text-purple-400" />
                  <p className="text-sm">Loading ad creative...</p>
                </div>
              ) : imageUrl && !imageError ? (
                <div className="relative group">
                  <img
                    src={imageUrl}
                    alt={adDetails.ad_name || 'Ad Creative'}
                    className="w-full h-auto max-h-80 object-contain bg-navy-950"
                    onError={() => setImageError(true)}
                  />
                  <a
                    href={imageUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="absolute top-2 right-2 p-2 bg-navy-900/80 rounded-lg opacity-0 group-hover:opacity-100 transition-opacity"
                    title="Open in new tab"
                  >
                    <ExternalLink className="w-4 h-4 text-white" />
                  </a>
                </div>
              ) : (
                <div className="flex flex-col items-center justify-center py-12 text-gray-500">
                  <ImageIcon className="w-12 h-12 mb-3 opacity-50" />
                  <p className="text-sm">No ad creative available</p>
                  {debugMessage && (
                    <p className="text-xs text-amber-500/80 mt-2 text-center px-4 bg-amber-500/10 py-1 rounded">
                      {debugMessage}
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Ad Information */}
          <div className="space-y-4">
            <div className="rounded-xl border border-navy-600/50 bg-navy-900/30 p-4">
              <h3 className="text-sm font-semibold text-purple-400 mb-3">Campaign Information</h3>
              <DetailRow label="Campaign" value={adDetails.campaign_name} id={adDetails.campaign_id} showCopy />
              <DetailRow label="Campaign ID" value={adDetails.campaign_id} showCopy />
            </div>

            <div className="rounded-xl border border-navy-600/50 bg-navy-900/30 p-4">
              <h3 className="text-sm font-semibold text-cyan-400 mb-3">Ad Set Information</h3>
              <DetailRow label="Ad Set" value={adDetails.adset_name} id={adDetails.adset_id} showCopy />
              <DetailRow label="Ad Set ID" value={adDetails.adset_id} showCopy />
            </div>

            <div className="rounded-xl border border-navy-600/50 bg-navy-900/30 p-4">
              <h3 className="text-sm font-semibold text-pink-400 mb-3">Ad Information</h3>
              <DetailRow label="Ad Name" value={adDetails.ad_name} showCopy />
              <DetailRow label="Ad ID" value={adDetails.ad_id} showCopy />
            </div>

            {(adDetails.form_name || adDetails.form_id) && (
              <div className="rounded-xl border border-navy-600/50 bg-navy-900/30 p-4">
                <h3 className="text-sm font-semibold text-amber-400 mb-3">Form Information</h3>
                <DetailRow label="Form Name" value={adDetails.form_name} showCopy />
                <DetailRow label="Form ID" value={adDetails.form_id} showCopy />
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

export default AdDetailModal
