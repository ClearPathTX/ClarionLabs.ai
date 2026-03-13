import React, { useState } from 'react';
import axios from 'axios';
import { DollarSign, Pause, Key, Lightbulb, BarChart3, CheckCircle2, XCircle, Clock } from 'lucide-react';
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from './ui/Select';
import { API_URL } from '../config';

interface Recommendation {
  id: number;
  campaign_id: number;
  campaign_name?: string;
  source_question?: string;
  recommendation_type: string;
  recommendation_text: string;
  recommendation_data?: any;
  feedback_status: string;
  implementation_date?: string;
  measurement_date?: string;
  calls_before?: number;
  calls_after?: number;
  impact_score?: number;
  success?: boolean;
  confidence_score?: number;
  user_rating?: number;
  user_decision?: string;
  decision_date?: string;
  decision_outcome?: string;
  created_at: string;
}

interface RecommendationCardProps {
  recommendation: Recommendation;
  onUpdate?: () => void;
}

const RecommendationCard: React.FC<RecommendationCardProps> = ({ recommendation, onUpdate }) => {
  const [loading, setLoading] = useState(false);
  const [showNotes, setShowNotes] = useState(false);
  const [implementationNotes, setImplementationNotes] = useState('');
  const [rejectionReason, setRejectionReason] = useState('');
  const [showDecisionInput, setShowDecisionInput] = useState(false);
  const [userDecision, setUserDecision] = useState(recommendation.user_decision || '');
  const [decisionOutcome, setDecisionOutcome] = useState(recommendation.decision_outcome || '');

  const handleSaveDecision = async () => {
    if (!userDecision.trim()) {
      alert('Please enter your decision');
      return;
    }

    setLoading(true);
    try {
      const token = localStorage.getItem('auth_token');
      await axios.put(
        `${API_URL}/recommendations/feedback/${recommendation.id}/decision`,
        {
          recommendation_id: recommendation.id,
          user_decision: userDecision,
          decision_outcome: decisionOutcome || null,
        },
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );
      alert('Decision saved! The system will learn from this feedback.');
      setShowDecisionInput(false);
      if (onUpdate) onUpdate();
    } catch (error) {
      console.error('Error saving decision:', error);
      alert('Failed to save decision');
    } finally {
      setLoading(false);
    }
  };

  const getStatusBadge = (status: string) => {
    const badges = {
      pending: 'bg-yellow-500/20 text-yellow-300 border border-yellow-500/30',
      measuring: 'bg-blue-500/20 text-blue-300 border border-blue-500/30',
      implemented: 'bg-green-500/20 text-green-300 border border-green-500/30',
      rejected: 'bg-red-500/20 text-red-300 border border-red-500/30',
    };
    return badges[status as keyof typeof badges] || 'bg-gray-500/20 text-gray-300 border border-gray-500/30';
  };

  const getTypeIcon = (type: string): React.ElementType => {
    const icons: Record<string, React.ElementType> = {
      bid_adjustment: DollarSign,
      keyword_pause: Pause,
      budget_shift: DollarSign,
      keyword_recommendation: Key,
      general: Lightbulb,
    };
    return icons[type] || BarChart3;
  };

  const handleMarkImplemented = async () => {
    // Implementation notes are optional now
    const notes = implementationNotes.trim() || 'Marked as implemented';

    setLoading(true);
    try {
      const token = localStorage.getItem('auth_token');
      await axios.post(
        `${API_URL}/recommendations/feedback/implemented`,
        {
          recommendation_id: recommendation.id,
          implementation_notes: notes,
        },
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );
      alert('Recommendation marked as implemented! We\'ll measure the outcome in 7 days.');
      setShowNotes(false);
      setImplementationNotes('');
      if (onUpdate) onUpdate();
    } catch (error) {
      console.error('Error marking as implemented:', error);
      alert('Failed to mark as implemented');
    } finally {
      setLoading(false);
    }
  };

  const handleReject = async () => {
    setLoading(true);
    try {
      const token = localStorage.getItem('auth_token');
      await axios.post(
        `${API_URL}/recommendations/feedback/rejected`,
        {
          recommendation_id: recommendation.id,
          rejection_reason: rejectionReason,
        },
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );
      alert('Recommendation rejected');
      setRejectionReason('');
      if (onUpdate) onUpdate();
    } catch (error) {
      console.error('Error rejecting:', error);
      alert('Failed to reject recommendation');
    } finally {
      setLoading(false);
    }
  };

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    });
  };

  const formatDateTime = (dateString: string) => {
    const date = new Date(dateString);
    return date.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
    }) + ' at ' + date.toLocaleTimeString('en-US', {
      hour: 'numeric',
      minute: '2-digit',
      hour12: true,
    });
  };

  const calculateImprovement = (before?: number, after?: number) => {
    if (!before || !after || before === 0) return null;
    const change = ((after - before) / before) * 100;
    return change.toFixed(1);
  };

  return (
    <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-cyan-500/10 border border-cyan-500/20 p-6 mb-4 hover:border-cyan-500/40 transition-all duration-300">
      {/* Header */}
      <div className="flex items-start justify-between mb-4">
        <div className="flex items-start gap-3 flex-1">
          <div className="p-2 rounded-lg bg-cyan-500/10 text-cyan-400">
            {React.createElement(getTypeIcon(recommendation.recommendation_type), { className: 'w-5 h-5' })}
          </div>
          <div className="flex-1">
            <div className="flex items-center gap-2 mb-1">
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${getStatusBadge(recommendation.feedback_status)}`}>
                {recommendation.feedback_status}
              </span>
              <span className="text-sm text-cyan-500/70">
                {recommendation.campaign_name || `Campaign ${recommendation.campaign_id}`}
              </span>
            </div>
            <p className="text-cyan-50 font-medium">{recommendation.recommendation_text}</p>
            {recommendation.source_question && (
              <p className="text-xs text-cyan-500/60 mt-2 italic">
                From: "{recommendation.source_question}"
              </p>
            )}
          </div>
        </div>
      </div>

      {/* Outcome Display (if measured) */}
      {recommendation.measurement_date && (
        <div className="bg-navy-800/50 rounded-lg p-4 mb-4 border border-cyan-500/20">
          <div className="flex items-center justify-between mb-3">
            <h4 className="font-semibold text-cyan-100">Outcome Measured</h4>
            {recommendation.success !== null && (
              <span className={`px-3 py-1 rounded-full text-sm font-medium ${
                recommendation.success ? 'bg-green-500/20 text-green-300 border border-green-500/30' : 'bg-red-500/20 text-red-300 border border-red-500/30'
              }`}>
                <span className="flex items-center gap-1">
                  {recommendation.success
                    ? <><CheckCircle2 className="w-3.5 h-3.5" /> Success</>
                    : <><XCircle className="w-3.5 h-3.5" /> Did Not Improve</>
                  }
                </span>
              </span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <p className="text-sm text-cyan-500/70">Calls</p>
              <p className="text-lg font-semibold text-cyan-50">
                {recommendation.calls_before || 0} → {recommendation.calls_after || 0}
                {calculateImprovement(recommendation.calls_before, recommendation.calls_after) && (
                  <span className={`ml-2 text-sm ${
                    Number(calculateImprovement(recommendation.calls_before, recommendation.calls_after)) > 0
                      ? 'text-green-400'
                      : 'text-red-400'
                  }`}>
                    ({calculateImprovement(recommendation.calls_before, recommendation.calls_after)}%)
                  </span>
                )}
              </p>
            </div>
            <div>
              <p className="text-sm text-cyan-500/70">Impact Score</p>
              <p className="text-lg font-semibold text-cyan-50">
                {recommendation.impact_score !== null && recommendation.impact_score !== undefined ? (recommendation.impact_score * 100).toFixed(1) : 'N/A'}%
              </p>
            </div>
          </div>
          <p className="text-xs text-cyan-500/70 mt-2">
            Measured on {formatDate(recommendation.measurement_date)}
          </p>
        </div>
      )}

      {/* Measuring Status */}
      {recommendation.feedback_status === 'measuring' && recommendation.implementation_date && (
        <div className="bg-blue-500/10 border border-blue-500/30 rounded-lg p-4 mb-4">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-blue-400 animate-pulse flex-shrink-0" />
            <div>
              <p className="text-sm font-medium text-blue-300">Measuring outcomes...</p>
              <p className="text-xs text-cyan-500/70">
                Implemented on {formatDate(recommendation.implementation_date)}.
                Results will be available in ~7 days.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* User Decision Section */}
      <div className="mt-4 border-t border-cyan-500/20 pt-4">
        {recommendation.user_decision && !showDecisionInput ? (
          <div className="bg-purple-500/10 border border-purple-500/30 rounded-lg p-4 mb-4">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-sm font-medium text-purple-300 mb-1">Your Decision</p>
                <p className="text-cyan-50 text-sm">{recommendation.user_decision}</p>
                {recommendation.decision_outcome && (
                  <span className={`inline-block mt-2 px-2 py-1 rounded text-xs font-medium ${
                    recommendation.decision_outcome === 'better' ? 'bg-green-500/20 text-green-300' :
                    recommendation.decision_outcome === 'worse' ? 'bg-red-500/20 text-red-300' :
                    'bg-gray-500/20 text-gray-300'
                  }`}>
                    Outcome: {recommendation.decision_outcome}
                  </span>
                )}
              </div>
              <button
                onClick={() => setShowDecisionInput(true)}
                className="text-xs text-cyan-400 hover:text-cyan-300"
              >
                Edit
              </button>
            </div>
          </div>
        ) : showDecisionInput ? (
          <div className="bg-navy-800/50 rounded-lg p-4 mb-4 border border-purple-500/30">
            <label className="block text-sm font-medium text-purple-300 mb-2">
              Record Your Decision (for ML learning)
            </label>
            <textarea
              value={userDecision}
              onChange={(e) => setUserDecision(e.target.value)}
              className="w-full px-3 py-2 border border-cyan-500/20 rounded-lg focus:ring-2 focus:ring-purple-500 focus:border-purple-500 bg-navy-900/50 text-cyan-100 placeholder-cyan-500/50 backdrop-blur-xl mb-3"
              rows={2}
              placeholder="What did you actually decide to do? (e.g., Followed AI advice, Modified budget differently, Decided to wait)"
            />
            <div className="flex items-center gap-3 mb-3">
              <label className="text-sm text-cyan-500/70">Result:</label>
              <Select value={decisionOutcome || '__none__'} onValueChange={(val) => setDecisionOutcome(val === '__none__' ? '' : val)}>
                <SelectTrigger className="px-3 py-1 border border-cyan-500/20 rounded-lg bg-navy-900/50 text-cyan-100 text-sm">
                  <SelectValue placeholder="Not yet known" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">Not yet known</SelectItem>
                  <SelectItem value="better">Better results</SelectItem>
                  <SelectItem value="same">Same results</SelectItem>
                  <SelectItem value="worse">Worse results</SelectItem>
                </SelectContent>
              </Select>
            </div>
            <div className="flex gap-2">
              <button
                onClick={handleSaveDecision}
                disabled={loading}
                className="bg-gradient-to-r from-purple-500 to-purple-600 hover:from-purple-400 hover:to-purple-500 text-white px-4 py-2 rounded-lg font-medium transition-all duration-300 shadow-lg shadow-purple-500/40 disabled:opacity-50 text-sm"
              >
                {loading ? 'Saving...' : 'Save Decision'}
              </button>
              <button
                onClick={() => {
                  setShowDecisionInput(false);
                  setUserDecision(recommendation.user_decision || '');
                  setDecisionOutcome(recommendation.decision_outcome || '');
                }}
                className="bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 text-cyan-100 px-4 py-2 rounded-lg font-medium transition-all duration-300 text-sm"
              >
                Cancel
              </button>
            </div>
          </div>
        ) : (
          <button
            onClick={() => setShowDecisionInput(true)}
            className="w-full bg-navy-800/50 hover:bg-navy-700/50 border border-purple-500/30 hover:border-purple-500/50 text-purple-300 px-4 py-2 rounded-lg font-medium transition-all duration-300 text-sm"
          >
            + Record Your Decision (helps ML learn)
          </button>
        )}
      </div>

      {/* Actions for Pending Recommendations */}
      {recommendation.feedback_status === 'pending' && (
        <div className="mt-4 space-y-3">
          {!showNotes ? (
            <div className="flex gap-2">
              <button
                onClick={() => setShowNotes(true)}
                className="flex-1 bg-gradient-to-r from-green-500 to-green-600 hover:from-green-400 hover:to-green-500 text-white px-4 py-2 rounded-lg font-medium transition-all duration-300 shadow-lg shadow-green-500/40 hover:shadow-green-400/50"
                disabled={loading}
              >
                ✓ Mark as Implemented
              </button>
              <button
                onClick={() => {
                  const reason = prompt('Why are you rejecting this recommendation?');
                  if (reason) {
                    setRejectionReason(reason);
                    handleReject();
                  }
                }}
                className="flex-1 bg-navy-800/50 hover:bg-navy-700/50 border border-red-500/30 hover:border-red-500/50 text-red-300 px-4 py-2 rounded-lg font-medium transition-all duration-300"
                disabled={loading}
              >
                ✗ Reject
              </button>
            </div>
          ) : (
            <div className="bg-navy-800/50 rounded-lg p-4 border border-cyan-500/20">
              <label className="block text-sm font-medium text-cyan-100 mb-2">
                Implementation Notes
              </label>
              <textarea
                value={implementationNotes}
                onChange={(e) => setImplementationNotes(e.target.value)}
                className="w-full px-3 py-2 border border-cyan-500/20 rounded-lg focus:ring-2 focus:ring-cyan-500 focus:border-cyan-500 bg-navy-900/50 text-cyan-100 placeholder-cyan-500/50 backdrop-blur-xl"
                rows={3}
                placeholder="Describe what you changed in Google Ads (e.g., Increased bid from $3.50 to $4.50)"
              />
              <div className="flex gap-2 mt-3">
                <button
                  onClick={handleMarkImplemented}
                  disabled={loading}
                  className="bg-gradient-to-r from-green-500 to-green-600 hover:from-green-400 hover:to-green-500 text-white px-4 py-2 rounded-lg font-medium transition-all duration-300 shadow-lg shadow-green-500/40 disabled:opacity-50"
                >
                  {loading ? 'Saving...' : 'Confirm Implementation'}
                </button>
                <button
                  onClick={() => setShowNotes(false)}
                  className="bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 text-cyan-100 px-4 py-2 rounded-lg font-medium transition-all duration-300"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Metadata */}
      <div className="mt-4 pt-4 border-t border-cyan-500/20">
        <div className="flex items-center justify-between text-xs text-cyan-500/70">
          <span>Created {formatDateTime(recommendation.created_at)}</span>
          {recommendation.confidence_score && (
            <span>Confidence: {(recommendation.confidence_score * 100).toFixed(0)}%</span>
          )}
        </div>
      </div>
    </div>
  );
};

export default RecommendationCard;
