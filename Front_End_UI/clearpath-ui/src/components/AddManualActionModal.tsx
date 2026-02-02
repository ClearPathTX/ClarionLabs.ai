import React, { useState, useEffect } from 'react';
import axios from 'axios';
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from './ui/Select';
import { API_URL } from '../config';

interface Campaign {
  id: number;
  name: string;
}

interface AddManualActionModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: () => void;
  campaigns: Campaign[];
}

const AddManualActionModal: React.FC<AddManualActionModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
  campaigns,
}) => {
  const [campaignId, setCampaignId] = useState<string>('');
  const [actionType, setActionType] = useState<string>('keyword_pause');
  const [description, setDescription] = useState<string>('');
  const [keywords, setKeywords] = useState<string>('');
  const [oldValue, setOldValue] = useState<string>('');
  const [newValue, setNewValue] = useState<string>('');
  const [measurementPeriod, setMeasurementPeriod] = useState<number>(7);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!isOpen) {
      // Reset form when modal closes
      setCampaignId('');
      setActionType('keyword_pause');
      setDescription('');
      setKeywords('');
      setOldValue('');
      setNewValue('');
      setMeasurementPeriod(7);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!campaignId || !description) {
      alert('Please fill in all required fields');
      return;
    }

    setLoading(true);
    try {
      const token = localStorage.getItem('auth_token');

      // Build action details based on type
      let actionDetails: any = {};
      if (keywords) {
        actionDetails.keywords = keywords.split(',').map(k => k.trim()).filter(k => k);
      }
      if (oldValue) {
        actionDetails.old_value = oldValue;
      }
      if (newValue) {
        actionDetails.new_value = newValue;
      }

      const selectedCampaign = campaigns.find(c => c.id === Number(campaignId));

      await axios.post(
        `${API_URL}/manual-actions/`,
        {
          campaign_id: Number(campaignId),
          campaign_name: selectedCampaign?.name,
          action_type: actionType,
          action_description: description,
          action_details: Object.keys(actionDetails).length > 0 ? actionDetails : null,
          measurement_period: measurementPeriod,
        },
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      alert(`Manual action recorded! We'll measure the outcome in ${measurementPeriod} days.`);
      onSuccess();
      onClose();
    } catch (error) {
      console.error('Error creating manual action:', error);
      alert('Failed to create manual action');
    } finally {
      setLoading(false);
    }
  };

  const getPlaceholderText = () => {
    switch (actionType) {
      case 'keyword_pause':
        return 'Paused underperforming keywords that were burning budget';
      case 'keyword_insert':
        return 'Added new keywords to increase reach and traffic';
      case 'bid_adjustment':
        return 'Increased bids on high-converting keywords';
      case 'budget_change':
        return 'Shifted budget from Display to Search campaign';
      case 'ad_copy_change':
        return 'Updated ad headlines to emphasize 24/7 availability';
      case 'landing_page_update':
        return 'Added testimonials and trust badges to landing page';
      default:
        return 'Describe what action you took...';
    }
  };

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
      <div className="bg-navy-900/95 backdrop-blur-xl rounded-lg shadow-2xl shadow-purple-500/20 border border-purple-500/30 max-w-2xl w-full max-h-[90vh] overflow-y-auto">
        <div className="p-6">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-2xl font-bold bg-gradient-to-r from-purple-400 via-purple-300 to-pink-300 bg-clip-text text-transparent">
              Record Manual Action
            </h2>
            <button
              onClick={onClose}
              className="text-cyan-500/70 hover:text-cyan-400 text-2xl font-bold"
            >
              ×
            </button>
          </div>

          <p className="text-cyan-500/70 mb-6">
            Track any action you took manually in Google Ads. We'll measure the outcome after 7 days to see if it improved performance.
          </p>

          <form onSubmit={handleSubmit}>
            {/* Campaign Selection */}
            <div className="mb-6">
              <label className="block text-sm font-medium text-purple-300 mb-2">
                Campaign *
              </label>
              <Select value={campaignId || '__none__'} onValueChange={(val: string) => setCampaignId(val === '__none__' ? '' : val)}>
                <SelectTrigger className="w-full px-4 py-2 border border-purple-500/30 rounded-lg focus:ring-2 focus:ring-purple-500 focus:border-purple-500 bg-navy-800/50 text-cyan-100 backdrop-blur-xl">
                  <SelectValue placeholder="Select a campaign" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">Select a campaign</SelectItem>
                  {campaigns.map((campaign) => (
                    <SelectItem key={campaign.id} value={campaign.id.toString()}>
                      {campaign.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {/* Action Type */}
            <div className="mb-6">
              <label className="block text-sm font-medium text-purple-300 mb-2">
                Action Type *
              </label>
              <Select value={actionType} onValueChange={setActionType}>
                <SelectTrigger className="w-full px-4 py-2 border border-purple-500/30 rounded-lg focus:ring-2 focus:ring-purple-500 focus:border-purple-500 bg-navy-800/50 text-cyan-100 backdrop-blur-xl">
                  <SelectValue placeholder="Select action type" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="keyword_pause">⏸️ Keyword Pause</SelectItem>
                  <SelectItem value="keyword_insert">➕ Add Keyword</SelectItem>
                  <SelectItem value="bid_adjustment">💰 Bid Adjustment</SelectItem>
                  <SelectItem value="budget_change">💸 Budget Change</SelectItem>
                  <SelectItem value="ad_copy_change">✍️ Ad Copy Change</SelectItem>
                  <SelectItem value="landing_page_update">🌐 Landing Page Update</SelectItem>
                  <SelectItem value="other">🔧 Other</SelectItem>
                </SelectContent>
              </Select>
            </div>

            {/* Description */}
            <div className="mb-6">
              <label className="block text-sm font-medium text-purple-300 mb-2">
                Description *
              </label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full px-4 py-2 border border-purple-500/30 rounded-lg focus:ring-2 focus:ring-purple-500 focus:border-purple-500 bg-navy-800/50 text-cyan-100 placeholder-cyan-500/50 backdrop-blur-xl"
                rows={3}
                placeholder={getPlaceholderText()}
                required
              />
            </div>

            {/* Measurement Period */}
            <div className="mb-6">
              <label className="block text-sm font-medium text-purple-300 mb-2">
                Measurement Period *
              </label>
              <Select value={measurementPeriod.toString()} onValueChange={(val: string) => setMeasurementPeriod(Number(val))}>
                <SelectTrigger className="w-full px-4 py-2 border border-purple-500/30 rounded-lg focus:ring-2 focus:ring-purple-500 focus:border-purple-500 bg-navy-800/50 text-cyan-100 backdrop-blur-xl">
                  <SelectValue placeholder="Select measurement period" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="7">📊 7 Days (Quick Assessment)</SelectItem>
                  <SelectItem value="30">📈 30 Days (Standard Period)</SelectItem>
                  <SelectItem value="90">📉 90 Days (Long-term Impact)</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-cyan-500/50 mt-1">
                How long to wait before measuring the outcome of your action
              </p>
            </div>

            {/* Optional Details */}
            <div className="bg-navy-800/30 rounded-lg p-4 mb-6 border border-purple-500/20">
              <p className="text-sm font-medium text-purple-300 mb-3">
                Optional Details
              </p>

              {(actionType === 'keyword_pause' || actionType === 'bid_adjustment') && (
                <div className="mb-4">
                  <label className="block text-xs font-medium text-cyan-500/70 mb-1">
                    Keywords Affected (comma-separated)
                  </label>
                  <input
                    type="text"
                    value={keywords}
                    onChange={(e) => setKeywords(e.target.value)}
                    className="w-full px-3 py-2 border border-cyan-500/20 rounded-lg bg-navy-900/50 text-cyan-100 placeholder-cyan-500/50 text-sm"
                    placeholder="keyword1, keyword2, keyword3"
                  />
                </div>
              )}

              {(actionType === 'bid_adjustment' || actionType === 'budget_change') && (
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-medium text-cyan-500/70 mb-1">
                      Old Value
                    </label>
                    <input
                      type="text"
                      value={oldValue}
                      onChange={(e) => setOldValue(e.target.value)}
                      className="w-full px-3 py-2 border border-cyan-500/20 rounded-lg bg-navy-900/50 text-cyan-100 placeholder-cyan-500/50 text-sm"
                      placeholder="$3.50"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-cyan-500/70 mb-1">
                      New Value
                    </label>
                    <input
                      type="text"
                      value={newValue}
                      onChange={(e) => setNewValue(e.target.value)}
                      className="w-full px-3 py-2 border border-cyan-500/20 rounded-lg bg-navy-900/50 text-cyan-100 placeholder-cyan-500/50 text-sm"
                      placeholder="$4.50"
                    />
                  </div>
                </div>
              )}
            </div>

            {/* Submit Buttons */}
            <div className="flex justify-end gap-3">
              <button
                type="button"
                onClick={onClose}
                className="px-6 py-2 text-sm font-medium text-cyan-100 bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 rounded-lg transition-all duration-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={loading}
                className="px-6 py-2 text-sm font-medium text-white bg-gradient-to-r from-purple-500 to-pink-500 hover:from-purple-400 hover:to-pink-400 rounded-lg transition-all duration-300 hover:shadow-lg hover:shadow-purple-400/40 disabled:opacity-50"
              >
                {loading ? 'Recording...' : 'Record Action'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
};

export default AddManualActionModal;