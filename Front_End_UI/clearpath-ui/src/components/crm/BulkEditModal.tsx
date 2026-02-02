import React, { useState } from 'react'
import { X, Edit, AlertCircle } from 'lucide-react'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import { crmApi } from '../../services/crmApi'
import type { BulkUpdateRequest, BulkUpdateResponse } from '../../services/crmApi'

interface BulkEditModalProps {
  isOpen: boolean
  selectedLeadIds: number[]
  onClose: () => void
  onSuccess: (result: BulkUpdateResponse) => void
}

const BulkEditModal: React.FC<BulkEditModalProps> = ({
  isOpen,
  selectedLeadIds,
  onClose,
  onSuccess,
}) => {
  // Field enable toggles
  const [enableStatus, setEnableStatus] = useState(false)
  const [enableVobVerified, setEnableVobVerified] = useState(false)
  const [enableAdmitted, setEnableAdmitted] = useState(false)
  const [enableRate, setEnableRate] = useState(false)
  const [enableNote, setEnableNote] = useState(false)

  // Field values
  const [status, setStatus] = useState('new')
  const [vobVerified, setVobVerified] = useState(false)
  const [admitted, setAdmitted] = useState(false)
  const [rate, setRate] = useState('')
  const [addNote, setAddNote] = useState('')

  // UI state
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!isOpen) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)

    // Check if at least one field is enabled
    if (!enableStatus && !enableVobVerified && !enableAdmitted && !enableRate && !enableNote) {
      setError('Please select at least one field to update')
      return
    }

    setLoading(true)
    try {
      const updates: BulkUpdateRequest['updates'] = {}

      if (enableStatus) updates.status = status
      if (enableVobVerified) updates.vob_verified = vobVerified
      if (enableAdmitted) updates.admitted = admitted
      if (enableRate && rate) updates.rate = parseFloat(rate)
      if (enableNote && addNote) updates.add_note = addNote

      const result = await crmApi.bulkUpdate({
        lead_ids: selectedLeadIds,
        updates,
      })

      onSuccess(result)
      onClose()
    } catch (err) {
      console.error('Error in bulk update:', err)
      setError(err instanceof Error ? err.message : 'Failed to update leads')
    } finally {
      setLoading(false)
    }
  }

  const resetForm = () => {
    setEnableStatus(false)
    setEnableVobVerified(false)
    setEnableAdmitted(false)
    setEnableRate(false)
    setEnableNote(false)
    setStatus('new')
    setVobVerified(false)
    setAdmitted(false)
    setRate('')
    setAddNote('')
    setError(null)
  }

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 backdrop-blur-sm flex items-center justify-center z-50">
      <div className="bg-navy-900/95 backdrop-blur-xl rounded-lg border border-cyan-500/30 shadow-2xl shadow-cyan-500/20 w-full max-w-lg">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b border-navy-700/50">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-cyan-500/20 rounded-lg">
              <Edit className="h-5 w-5 text-cyan-400" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-white">Bulk Edit Leads</h2>
              <p className="text-sm text-gray-400">
                Updating {selectedLeadIds.length} lead{selectedLeadIds.length !== 1 ? 's' : ''}
              </p>
            </div>
          </div>
          <button
            onClick={() => {
              resetForm()
              onClose()
            }}
            className="p-2 hover:bg-navy-700/50 rounded-lg transition-colors"
          >
            <X className="h-5 w-5 text-gray-400" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {/* Error display */}
          {error && (
            <div className="p-4 bg-red-500/20 border border-red-500/50 rounded-lg flex items-start gap-3">
              <AlertCircle className="h-5 w-5 text-red-400 flex-shrink-0 mt-0.5" />
              <p className="text-red-400 text-sm">{error}</p>
            </div>
          )}

          <p className="text-sm text-gray-400 mb-4">
            Enable the fields you want to update. Only enabled fields will be changed.
          </p>

          {/* Status Field */}
          <div className="flex items-start gap-4">
            <input
              type="checkbox"
              id="enableStatus"
              checked={enableStatus}
              onChange={(e) => setEnableStatus(e.target.checked)}
              className="mt-3 h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500"
            />
            <div className="flex-1">
              <label htmlFor="enableStatus" className="block text-sm font-medium text-gray-300 mb-2">
                Status
              </label>
              <Select
                value={status}
                onValueChange={(val: string) => setStatus(val)}
                disabled={!enableStatus}
              >
                <SelectTrigger className="w-full bg-navy-800/50 border border-navy-600 rounded-lg px-4 py-2.5 text-white focus:outline-none focus:ring-2 focus:ring-cyan-500/50 disabled:opacity-50 disabled:cursor-not-allowed">
                  <SelectValue placeholder="Select status" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="new">New</SelectItem>
                  <SelectItem value="contacted">Contacted</SelectItem>
                  <SelectItem value="qualified">Qualified</SelectItem>
                  <SelectItem value="vob">VOB</SelectItem>
                  <SelectItem value="admitted">Admitted</SelectItem>
                  <SelectItem value="lost">Lost</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          {/* VOB Verified Field */}
          <div className="flex items-start gap-4">
            <input
              type="checkbox"
              id="enableVob"
              checked={enableVobVerified}
              onChange={(e) => setEnableVobVerified(e.target.checked)}
              className="mt-3 h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500"
            />
            <div className="flex-1">
              <label htmlFor="enableVob" className="block text-sm font-medium text-gray-300 mb-2">
                VOB Verified
              </label>
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="vobVerified"
                    checked={vobVerified === true}
                    onChange={() => setVobVerified(true)}
                    disabled={!enableVobVerified}
                    className="text-cyan-500 focus:ring-cyan-500 disabled:opacity-50"
                  />
                  <span className={enableVobVerified ? 'text-white' : 'text-gray-500'}>Yes</span>
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="vobVerified"
                    checked={vobVerified === false}
                    onChange={() => setVobVerified(false)}
                    disabled={!enableVobVerified}
                    className="text-cyan-500 focus:ring-cyan-500 disabled:opacity-50"
                  />
                  <span className={enableVobVerified ? 'text-white' : 'text-gray-500'}>No</span>
                </label>
              </div>
            </div>
          </div>

          {/* Admitted Field */}
          <div className="flex items-start gap-4">
            <input
              type="checkbox"
              id="enableAdmitted"
              checked={enableAdmitted}
              onChange={(e) => setEnableAdmitted(e.target.checked)}
              className="mt-3 h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500"
            />
            <div className="flex-1">
              <label htmlFor="enableAdmitted" className="block text-sm font-medium text-gray-300 mb-2">
                Admitted
              </label>
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="admitted"
                    checked={admitted === true}
                    onChange={() => setAdmitted(true)}
                    disabled={!enableAdmitted}
                    className="text-cyan-500 focus:ring-cyan-500 disabled:opacity-50"
                  />
                  <span className={enableAdmitted ? 'text-white' : 'text-gray-500'}>Yes</span>
                </label>
                <label className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="admitted"
                    checked={admitted === false}
                    onChange={() => setAdmitted(false)}
                    disabled={!enableAdmitted}
                    className="text-cyan-500 focus:ring-cyan-500 disabled:opacity-50"
                  />
                  <span className={enableAdmitted ? 'text-white' : 'text-gray-500'}>No</span>
                </label>
              </div>
            </div>
          </div>

          {/* Rate Field */}
          <div className="flex items-start gap-4">
            <input
              type="checkbox"
              id="enableRate"
              checked={enableRate}
              onChange={(e) => setEnableRate(e.target.checked)}
              className="mt-3 h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500"
            />
            <div className="flex-1">
              <label htmlFor="enableRate" className="block text-sm font-medium text-gray-300 mb-2">
                Rate ($)
              </label>
              <input
                type="number"
                value={rate}
                onChange={(e) => setRate(e.target.value)}
                disabled={!enableRate}
                placeholder="Enter rate"
                step="0.01"
                min="0"
                className="w-full bg-navy-800/50 border border-navy-600 rounded-lg px-4 py-2.5 text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/50 disabled:opacity-50 disabled:cursor-not-allowed"
              />
            </div>
          </div>

          {/* Add Note Field */}
          <div className="flex items-start gap-4">
            <input
              type="checkbox"
              id="enableNote"
              checked={enableNote}
              onChange={(e) => setEnableNote(e.target.checked)}
              className="mt-3 h-4 w-4 rounded border-gray-500 text-cyan-500 focus:ring-cyan-500"
            />
            <div className="flex-1">
              <label htmlFor="enableNote" className="block text-sm font-medium text-gray-300 mb-2">
                Add Note (appended to existing notes)
              </label>
              <textarea
                value={addNote}
                onChange={(e) => setAddNote(e.target.value)}
                disabled={!enableNote}
                placeholder="Enter note to add..."
                rows={2}
                className="w-full bg-navy-800/50 border border-navy-600 rounded-lg px-4 py-2.5 text-white placeholder-gray-500 focus:outline-none focus:ring-2 focus:ring-cyan-500/50 disabled:opacity-50 disabled:cursor-not-allowed resize-none"
              />
            </div>
          </div>

          {/* Actions */}
          <div className="flex justify-end gap-3 pt-4 border-t border-navy-700/50">
            <button
              type="button"
              onClick={() => {
                resetForm()
                onClose()
              }}
              disabled={loading}
              className="px-5 py-2.5 text-gray-300 hover:text-white hover:bg-navy-700/50 rounded-lg transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-5 py-2.5 bg-gradient-to-r from-cyan-500 to-blue-500 hover:from-cyan-400 hover:to-blue-400 text-white font-medium rounded-lg transition-all flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {loading ? (
                <>
                  <div className="h-4 w-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  Updating...
                </>
              ) : (
                <>
                  <Edit className="h-4 w-4" />
                  Update {selectedLeadIds.length} Lead{selectedLeadIds.length !== 1 ? 's' : ''}
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export default BulkEditModal
