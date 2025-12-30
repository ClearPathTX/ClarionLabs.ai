import React, { useState } from 'react'
import { Check, X, Lightbulb, Target, DollarSign, Pause, TrendingUp, AlertTriangle } from 'lucide-react'
import axios from 'axios'
import { API_URL } from '../config'

interface ChatRecommendationCardProps {
  recommendation: {
    id?: number
    text: string
    type: string
    campaignId?: number
    campaignName?: string
    status?: 'pending' | 'implemented' | 'rejected'
  }
  onStatusChange?: () => void
}

export const ChatRecommendationCard: React.FC<ChatRecommendationCardProps> = ({
  recommendation,
  onStatusChange
}) => {
  const [status, setStatus] = useState(recommendation.status || 'pending')
  const [loading, setLoading] = useState(false)

  const getTypeIcon = (type: string) => {
    switch (type) {
      case 'scale_budget':
        return <TrendingUp className="w-4 h-4 text-green-400" />
      case 'reduce_budget':
        return <TrendingUp className="w-4 h-4 text-red-400 rotate-180" />
      case 'pause_keyword':
        return <Pause className="w-4 h-4 text-yellow-400" />
      case 'bid_adjustment':
        return <DollarSign className="w-4 h-4 text-blue-400" />
      case 'investigation':
        return <AlertTriangle className="w-4 h-4 text-orange-400" />
      case 'keyword_optimization':
        return <Target className="w-4 h-4 text-purple-400" />
      default:
        return <Lightbulb className="w-4 h-4 text-cyan-400" />
    }
  }

  const getTypeLabel = (type: string) => {
    const labels: Record<string, string> = {
      'scale_budget': 'Scale Budget',
      'reduce_budget': 'Reduce Budget',
      'pause_keyword': 'Pause Keyword',
      'bid_adjustment': 'Bid Adjustment',
      'investigation': 'Investigate',
      'keyword_optimization': 'Keyword Optimization',
      'budget_reallocation': 'Reallocate Budget',
      'creative_optimization': 'Creative Optimization',
      'general': 'General'
    }
    return labels[type] || 'Recommendation'
  }

  const handleImplement = async () => {
    setLoading(true)
    try {
      const token = localStorage.getItem('auth_token')

      if (recommendation.id) {
        await axios.post(
          `${API_URL}/recommendations/feedback/implemented`,
          {
            recommendation_id: recommendation.id,
            implementation_notes: 'Marked as implemented from chat'
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
        setStatus('implemented')
        if (onStatusChange) onStatusChange()
      }
    } catch (error) {
      console.error('Error implementing recommendation:', error)
    }
    setLoading(false)
  }

  const handleReject = async () => {
    setLoading(true)
    try {
      const token = localStorage.getItem('auth_token')

      if (recommendation.id) {
        await axios.post(
          `${API_URL}/recommendations/feedback/rejected`,
          {
            recommendation_id: recommendation.id,
            rejection_reason: 'Rejected from chat'
          },
          {
            headers: { Authorization: `Bearer ${token}` }
          }
        )
        setStatus('rejected')
        if (onStatusChange) onStatusChange()
      }
    } catch (error) {
      console.error('Error rejecting recommendation:', error)
    }
    setLoading(false)
  }

  return (
    <div className="bg-gradient-to-r from-navy-800/50 via-navy-700/50 to-navy-800/50 rounded-lg p-4 border border-cyan-500/20 hover:border-cyan-500/40 transition-all">
      <div className="flex items-start gap-3">
        <div className="flex-shrink-0 mt-1">
          {getTypeIcon(recommendation.type)}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="text-xs font-medium text-cyan-400">
              {getTypeLabel(recommendation.type)}
            </span>
            {recommendation.campaignName && (
              <span className="text-xs text-gray-500">
                • {recommendation.campaignName}
              </span>
            )}
          </div>
          <p className="text-sm text-gray-200 leading-relaxed">
            {recommendation.text}
          </p>

          {/* Action Buttons */}
          {status === 'pending' && recommendation.id && (
            <div className="flex gap-2 mt-3">
              <button
                onClick={handleImplement}
                disabled={loading}
                className="flex items-center gap-1 px-3 py-1.5 bg-green-500/10 hover:bg-green-500/20 text-green-400 rounded text-xs font-medium transition-all disabled:opacity-50"
              >
                {loading ? (
                  <div className="w-3 h-3 border-2 border-green-400/30 border-t-green-400 rounded-full animate-spin" />
                ) : (
                  <Check className="w-3 h-3" />
                )}
                Implement
              </button>
              <button
                onClick={handleReject}
                disabled={loading}
                className="flex items-center gap-1 px-3 py-1.5 bg-red-500/10 hover:bg-red-500/20 text-red-400 rounded text-xs font-medium transition-all disabled:opacity-50"
              >
                {loading ? (
                  <div className="w-3 h-3 border-2 border-red-400/30 border-t-red-400 rounded-full animate-spin" />
                ) : (
                  <X className="w-3 h-3" />
                )}
                Reject
              </button>
            </div>
          )}

          {/* Status Badge */}
          {status === 'implemented' && (
            <div className="flex items-center gap-1 mt-3 text-xs text-green-400">
              <Check className="w-3 h-3" />
              <span>Implemented - Measuring impact...</span>
            </div>
          )}
          {status === 'rejected' && (
            <div className="flex items-center gap-1 mt-3 text-xs text-red-400">
              <X className="w-3 h-3" />
              <span>Rejected</span>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}