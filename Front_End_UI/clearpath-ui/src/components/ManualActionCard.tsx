import React, { useState } from 'react';
import axios from 'axios';
import { Pause, Plus, DollarSign, Edit2, Globe, Settings, BarChart3, CheckCircle2, XCircle, Clock, RefreshCw } from 'lucide-react';
import { API_URL } from '../config';

interface ManualAction {
  id: number;
  campaign_id: number;
  campaign_name?: string;
  action_type: string;
  action_description: string;
  action_details?: any;
  implementation_date: string;
  measurement_period: number;
  measurement_date?: string;
  feedback_status: string;
  calls_before?: number;
  calls_after?: number;
  conversions_before?: number;
  conversions_after?: number;
  cost_before?: number;
  cost_after?: number;
  impact_score?: number;
  success?: boolean;
  outcome_notes?: string;
  created_at: string;
}

interface ManualActionCardProps {
  action: ManualAction;
  onUpdate?: () => void;
}

const ManualActionCard: React.FC<ManualActionCardProps> = ({ action, onUpdate }) => {
  const [loading, setLoading] = useState(false);
  const [showNotes, setShowNotes] = useState(false);
  const [outcomeNotes, setOutcomeNotes] = useState(action.outcome_notes || '');

  const getActionIcon = (type: string): React.ElementType => {
    const icons: Record<string, React.ElementType> = {
      keyword_pause: Pause,
      keyword_insert: Plus,
      bid_adjustment: DollarSign,
      budget_change: DollarSign,
      ad_copy_change: Edit2,
      landing_page_update: Globe,
      other: Settings,
    };
    return icons[type] || BarChart3;
  };

  const getStatusBadge = (status: string) => {
    const badges: Record<string, string> = {
      measuring: 'bg-blue-500/20 text-blue-300 border border-blue-500/30',
      completed: 'bg-green-500/20 text-green-300 border border-green-500/30',
    };
    return badges[status] || 'bg-gray-500/20 text-gray-300 border border-gray-500/30';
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

  const handleMeasureOutcome = async () => {
    setLoading(true);
    try {
      const token = localStorage.getItem('auth_token');
      const response = await axios.post(
        `${API_URL}/manual-actions/${action.id}/measure`,
        {},
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      if (response.data.status === 'too_early') {
        alert(response.data.message);
      } else {
        alert('Outcome measured successfully!');
        if (onUpdate) onUpdate();
      }
    } catch (error) {
      console.error('Error measuring outcome:', error);
      alert('Failed to measure outcome');
    } finally {
      setLoading(false);
    }
  };

  const handleSaveNotes = async () => {
    setLoading(true);
    try {
      const token = localStorage.getItem('auth_token');
      await axios.put(
        `${API_URL}/manual-actions/${action.id}`,
        {
          outcome_notes: outcomeNotes,
        },
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );
      alert('Notes saved!');
      setShowNotes(false);
      if (onUpdate) onUpdate();
    } catch (error) {
      console.error('Error saving notes:', error);
      alert('Failed to save notes');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-purple-500/10 border border-purple-500/20 p-6 mb-4 hover:border-purple-500/40 transition-all duration-300">
      {/* Header */}
      <div className="flex items-start justify-between mb-4">
        <div className="flex items-start gap-3 flex-1">
          <div className="p-2 rounded-lg bg-purple-500/10 text-purple-400">
            {React.createElement(getActionIcon(action.action_type), { className: 'w-5 h-5' })}
          </div>
          <div className="flex-1">
            <div className="flex items-center gap-2 mb-1">
              <span className="text-xs text-purple-400 font-medium">MANUAL ACTION</span>
              <span className={`px-2 py-1 rounded-full text-xs font-medium ${getStatusBadge(action.feedback_status)}`}>
                {action.feedback_status}
              </span>
              <span className="text-sm text-cyan-500/70">
                {action.campaign_name || `Campaign ${action.campaign_id}`}
              </span>
            </div>
            <p className="text-cyan-50 font-medium">{action.action_description}</p>
            <p className="text-sm text-purple-400/70 mt-1">
              Type: {action.action_type.replace(/_/g, ' ')}
            </p>
            {action.action_details && Object.keys(action.action_details).length > 0 && (
              <div className="mt-2 text-xs text-cyan-500/60">
                {Object.entries(action.action_details).map(([key, value]) => (
                  <span key={key} className="inline-block mr-3">
                    {key}: {Array.isArray(value) ? value.join(', ') : String(value)}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Outcome Display (if measured) */}
      {action.measurement_date && (
        <div className="bg-navy-800/50 rounded-lg p-4 mb-4 border border-purple-500/20">
          <div className="flex items-center justify-between mb-3">
            <h4 className="font-semibold text-purple-300">Outcome Measured</h4>
            {action.success !== null && (
              <span className={`px-3 py-1 rounded-full text-sm font-medium ${
                action.success ? 'bg-green-500/20 text-green-300 border border-green-500/30' : 'bg-red-500/20 text-red-300 border border-red-500/30'
              }`}>
                <span className="flex items-center gap-1">
                  {action.success
                    ? <><CheckCircle2 className="w-3.5 h-3.5" /> Success</>
                    : <><XCircle className="w-3.5 h-3.5" /> Did Not Improve</>
                  }
                </span>
              </span>
            )}
          </div>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            {action.calls_before !== null && (
              <div>
                <p className="text-sm text-cyan-500/70">Calls</p>
                <p className="text-lg font-semibold text-cyan-50">
                  {action.calls_before || 0} → {action.calls_after || 0}
                  {calculateImprovement(action.calls_before, action.calls_after) && (
                    <span className={`ml-2 text-sm ${
                      Number(calculateImprovement(action.calls_before, action.calls_after)) > 0
                        ? 'text-green-400'
                        : 'text-red-400'
                    }`}>
                      ({calculateImprovement(action.calls_before, action.calls_after)}%)
                    </span>
                  )}
                </p>
              </div>
            )}
            {action.conversions_before !== null && (
              <div>
                <p className="text-sm text-cyan-500/70">Conversions</p>
                <p className="text-lg font-semibold text-cyan-50">
                  {action.conversions_before || 0} → {action.conversions_after || 0}
                </p>
              </div>
            )}
            {action.impact_score !== null && (
              <div>
                <p className="text-sm text-cyan-500/70">Impact Score</p>
                <p className="text-lg font-semibold text-cyan-50">
                  {action.impact_score ? (action.impact_score * 100).toFixed(1) : '0.0'}%
                </p>
              </div>
            )}
          </div>
          {action.outcome_notes && (
            <p className="text-sm text-cyan-500/70 mt-3 italic">
              Notes: {action.outcome_notes}
            </p>
          )}
          <p className="text-xs text-cyan-500/70 mt-2">
            Measured on {formatDate(action.measurement_date)}
          </p>
        </div>
      )}

      {/* Measuring Status */}
      {action.feedback_status === 'measuring' && action.implementation_date && (
        <div className="bg-purple-500/10 border border-purple-500/30 rounded-lg p-4 mb-4">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-purple-400 animate-pulse flex-shrink-0" />
            <div className="flex-1">
              <p className="text-sm font-medium text-purple-300">Measuring outcomes...</p>
              <p className="text-xs text-cyan-500/70">
                Implemented on {formatDate(action.implementation_date)}.
                Results will be available after ~{action.measurement_period} days.
              </p>
            </div>
            <button
              onClick={handleMeasureOutcome}
              disabled={loading}
              className="bg-gradient-to-r from-purple-500 to-purple-600 hover:from-purple-400 hover:to-purple-500 text-white px-4 py-2 rounded-lg text-sm font-medium transition-all duration-300 shadow-lg shadow-purple-500/40 disabled:opacity-50"
            >
              {loading ? 'Measuring...' : 'Measure Now'}
            </button>
          </div>
        </div>
      )}

      {/* Re-measure Button (for completed actions) */}
      {action.feedback_status === 'completed' && (
        <div className="flex gap-2 mb-4">
          <button
            onClick={handleMeasureOutcome}
            disabled={loading}
            className="flex-1 bg-gradient-to-r from-cyan-500 to-cyan-600 hover:from-cyan-400 hover:to-cyan-500 text-white px-4 py-2 rounded-lg text-sm font-medium transition-all duration-300 shadow-lg shadow-cyan-500/40 disabled:opacity-50"
          >
            <span className="flex items-center justify-center gap-1.5">
              <RefreshCw className="w-4 h-4" />
              {loading ? 'Re-measuring...' : 'Re-measure Impact'}
            </span>
          </button>
        </div>
      )}

      {/* Add/Edit Notes */}
      {!showNotes ? (
        <button
          onClick={() => setShowNotes(true)}
          className="w-full bg-navy-800/50 hover:bg-navy-700/50 border border-purple-500/30 hover:border-purple-500/50 text-purple-300 px-4 py-2 rounded-lg font-medium transition-all duration-300 text-sm mb-4"
        >
          {action.outcome_notes ? 'Edit Notes' : '+ Add Notes'}
        </button>
      ) : (
        <div className="bg-navy-800/50 rounded-lg p-4 border border-purple-500/20 mb-4">
          <label className="block text-sm font-medium text-purple-300 mb-2">
            Outcome Notes
          </label>
          <textarea
            value={outcomeNotes}
            onChange={(e) => setOutcomeNotes(e.target.value)}
            className="w-full px-3 py-2 border border-cyan-500/20 rounded-lg focus:ring-2 focus:ring-purple-500 focus:border-purple-500 bg-navy-900/50 text-cyan-100 placeholder-cyan-500/50 backdrop-blur-xl"
            rows={3}
            placeholder="Describe the outcome or any observations..."
          />
          <div className="flex gap-2 mt-3">
            <button
              onClick={handleSaveNotes}
              disabled={loading}
              className="bg-gradient-to-r from-purple-500 to-purple-600 hover:from-purple-400 hover:to-purple-500 text-white px-4 py-2 rounded-lg font-medium transition-all duration-300 shadow-lg shadow-purple-500/40 disabled:opacity-50"
            >
              {loading ? 'Saving...' : 'Save Notes'}
            </button>
            <button
              onClick={() => {
                setShowNotes(false);
                setOutcomeNotes(action.outcome_notes || '');
              }}
              className="bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 text-cyan-100 px-4 py-2 rounded-lg font-medium transition-all duration-300"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Metadata */}
      <div className="pt-4 border-t border-purple-500/20">
        <div className="flex items-center justify-between text-xs text-cyan-500/70">
          <span>Created {formatDateTime(action.created_at)}</span>
          <span>Manual Action #{action.id}</span>
        </div>
      </div>
    </div>
  );
};

export default ManualActionCard;