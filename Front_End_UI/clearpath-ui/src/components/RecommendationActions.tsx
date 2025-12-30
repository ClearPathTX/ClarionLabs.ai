import React, { useState } from 'react'
import { Check, X, Clock } from 'lucide-react'
import axios from 'axios'
import { API_URL } from '../config'

interface RecommendationActionsProps {
  recommendationId?: number
  recommendationText: string
  campaignId?: number
  campaignName?: string
  onAction?: () => void
}

export const RecommendationActions: React.FC<RecommendationActionsProps> = ({
  recommendationId,
  recommendationText,
  campaignId,
  campaignName,
  onAction
}) => {
  const [status, setStatus] = useState<'pending' | 'implemented' | 'rejected' | 'measuring'>('pending')
  const [loading, setLoading] = useState(false)
  const [localRecId, setLocalRecId] = useState(recommendationId)

  const handleImplement = async () => {
    setLoading(true)
    try {
      const token = localStorage.getItem('auth_token')

      // If no recommendation ID, create one first
      if (!localRecId) {
        const createResponse = await axios.post(
          `${API_URL}/recommendations/feedback`,
          {
            campaign_id: campaignId || 7301077866,
            campaign_name: campaignName || 'ForwardRecovery',
            recommendation_type: 'general',
            recommendation_text: recommendationText,
            confidence_score: 0.85,
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
        setLocalRecId(createResponse.data.id)

        // Now mark it as implemented
        await axios.post(
          `${API_URL}/recommendations/feedback/implemented`,
          {
            recommendation_id: createResponse.data.id,
            implementation_notes: 'Marked as implemented from chat'
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
      } else {
        // Mark existing recommendation as implemented
        await axios.post(
          `${API_URL}/recommendations/feedback/implemented`,
          {
            recommendation_id: localRecId,
            implementation_notes: 'Marked as implemented from chat'
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
      }

      setStatus('measuring')
      if (onAction) onAction()
    } catch (error) {
      console.error('Error implementing recommendation:', error)
    }
    setLoading(false)
  }

  const handleReject = async () => {
    setLoading(true)
    try {
      const token = localStorage.getItem('auth_token')

      if (!localRecId) {
        // Create and immediately reject
        const createResponse = await axios.post(
          `${API_URL}/recommendations/feedback`,
          {
            campaign_id: campaignId || 7301077866,
            campaign_name: campaignName || 'ForwardRecovery',
            recommendation_type: 'general',
            recommendation_text: recommendationText,
            confidence_score: 0.85,
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
        setLocalRecId(createResponse.data.id)

        await axios.post(
          `${API_URL}/recommendations/feedback/rejected`,
          {
            recommendation_id: createResponse.data.id,
            rejection_reason: 'Rejected from chat'
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
      } else {
        await axios.post(
          `${API_URL}/recommendations/feedback/rejected`,
          {
            recommendation_id: localRecId,
            rejection_reason: 'Rejected from chat'
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
      }

      setStatus('rejected')
      if (onAction) onAction()
    } catch (error) {
      console.error('Error rejecting recommendation:', error)
    }
    setLoading(false)
  }

  if (status === 'measuring') {
    return (
      <div className="inline-flex items-center gap-2 px-3 py-1 bg-blue-500/10 text-blue-400 rounded-lg text-sm">
        <Clock className="w-4 h-4 animate-pulse" />
        <span>Measuring Impact...</span>
      </div>
    )
  }

  if (status === 'implemented') {
    return (
      <div className="inline-flex items-center gap-2 px-3 py-1 bg-green-500/10 text-green-400 rounded-lg text-sm">
        <Check className="w-4 h-4" />
        <span>Implemented</span>
      </div>
    )
  }

  if (status === 'rejected') {
    return (
      <div className="inline-flex items-center gap-2 px-3 py-1 bg-red-500/10 text-red-400 rounded-lg text-sm">
        <X className="w-4 h-4" />
        <span>Rejected</span>
      </div>
    )
  }

  return (
    <div className="inline-flex gap-2">
      <button
        onClick={handleImplement}
        disabled={loading}
        className="inline-flex items-center gap-1 px-3 py-1 bg-green-500/10 hover:bg-green-500/20 text-green-400 rounded-lg text-sm transition-all disabled:opacity-50"
      >
        {loading ? (
          <div className="w-4 h-4 border-2 border-green-400/30 border-t-green-400 rounded-full animate-spin" />
        ) : (
          <Check className="w-4 h-4" />
        )}
        <span>Implement</span>
      </button>
      <button
        onClick={handleReject}
        disabled={loading}
        className="inline-flex items-center gap-1 px-3 py-1 bg-red-500/10 hover:bg-red-500/20 text-red-400 rounded-lg text-sm transition-all disabled:opacity-50"
      >
        {loading ? (
          <div className="w-4 h-4 border-2 border-red-400/30 border-t-red-400 rounded-full animate-spin" />
        ) : (
          <X className="w-4 h-4" />
        )}
        <span>Reject</span>
      </button>
    </div>
  )
}