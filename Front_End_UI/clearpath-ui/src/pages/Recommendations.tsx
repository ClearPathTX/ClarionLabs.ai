import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { API_URL } from '../config';
import { authApi } from '../services/authApi';
import RecommendationCard from '../components/RecommendationCard';
import ManualActionCard from '../components/ManualActionCard';
import AddManualActionModal from '../components/AddManualActionModal';
import { ProfileButton } from '../components/ProfileButton';
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select';
import { Lightbulb, Settings, BarChart3 } from 'lucide-react';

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

interface Campaign {
  id: number;
  name: string;
}

const Recommendations: React.FC = () => {
  const navigate = useNavigate();
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [manualActions, setManualActions] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<'pending' | 'measuring' | 'implemented' | 'all'>('pending');
  const [viewMode, setViewMode] = useState<'recommendations' | 'manual'>('recommendations');
  const [selectedCampaign, setSelectedCampaign] = useState<number | null>(null);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [sortBy, setSortBy] = useState<'date' | 'campaign'>('date');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [showAddManualAction, setShowAddManualAction] = useState(false);

  // Sort recommendations based on current sort settings
  const sortedRecommendations = [...recommendations].sort((a, b) => {
    let comparison = 0;
    if (sortBy === 'date') {
      comparison = new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
    } else if (sortBy === 'campaign') {
      comparison = (a.campaign_name || '').localeCompare(b.campaign_name || '');
    }
    return sortOrder === 'asc' ? comparison : -comparison;
  });

  useEffect(() => {
    console.log('[Recommendations] useEffect triggered. activeTab:', activeTab, 'selectedCampaign:', selectedCampaign);
    const token = authApi.getToken();
    console.log('[Recommendations] Token exists:', !!token);
    console.log('[Recommendations] All localStorage keys:', Object.keys(localStorage));

    if (!token) {
      console.error('[Recommendations] No authentication token found in localStorage!');
      console.error('[Recommendations] This should not happen if user is logged in');
      // Don't redirect immediately - let the API call fail and handle it there
    }

    if (viewMode === 'recommendations') {
      loadRecommendations();
    } else {
      loadManualActions();
    }
    loadCampaigns();
  }, [activeTab, selectedCampaign, viewMode]);

  const loadRecommendations = async () => {
    setLoading(true);
    try {
      const token = authApi.getToken();
      console.log('[Recommendations] Token from localStorage:', token ? `${token.substring(0, 20)}...` : 'NULL');
      console.log('[Recommendations] localStorage keys:', Object.keys(localStorage));
      console.log('[Recommendations] Full localStorage content:', JSON.stringify(localStorage));

      if (!token) {
        console.error('[Recommendations] No token found in localStorage!');
        console.error('[Recommendations] Setting error state instead of redirecting');
        setRecommendations([]);
        setLoading(false);
        return;
      }

      const params: any = {};

      if (activeTab !== 'all') {
        params.status = activeTab;
      }

      if (selectedCampaign) {
        params.campaign_id = selectedCampaign;
      }

      console.log('[Recommendations] Making request to /recommendations/feedback with params:', params);
      const response = await axios.get(`${API_URL}/recommendations/feedback`, {
        headers: {
          Authorization: `Bearer ${token}`,
        },
        params,
      });

      const recs = Array.isArray(response.data) ? response.data : [];
      console.log('[Recommendations] Received response:', recs.length, 'recommendations');
      setRecommendations(recs);
    } catch (err) {
      console.error('[Recommendations] Error loading recommendations:', err);
      const error = err as any;
      if (axios.isAxiosError(error)) {
        console.error('[Recommendations] Axios error details:', {
          status: error.response?.status,
          statusText: error.response?.statusText,
          data: error.response?.data
        });

        if (error.response?.status === 401) {
          console.error('[Recommendations] 401 Unauthorized - Token might be invalid or expired');
          // Don't redirect automatically - let user see the error
          alert('Authentication failed. Your session may have expired. Please log in again.');
          navigate('/login');
        }
      }
    } finally {
      setLoading(false);
    }
  };

  const loadManualActions = async () => {
    setLoading(true);
    try {
      const token = authApi.getToken();
      if (!token) {
        setManualActions([]);
        setLoading(false);
        return;
      }

      const params: any = {};
      if (selectedCampaign) {
        params.campaign_id = selectedCampaign;
      }
      if (activeTab !== 'all' && activeTab !== 'pending' && activeTab !== 'implemented') {
        params.status = activeTab === 'measuring' ? 'measuring' : 'completed';
      }

      const response = await axios.get(`${API_URL}/manual-actions/`, {
        headers: {
          Authorization: `Bearer ${token}`,
        },
        params,
      });

      const actions = Array.isArray(response.data) ? response.data : [];
      console.log('[ManualActions] Received response:', actions.length, 'manual actions');
      setManualActions(actions);
    } catch (err) {
      console.error('[ManualActions] Error loading manual actions:', err);
      setManualActions([]); // Ensure we set an empty array on error
      const error = err as any;
      if (axios.isAxiosError(error) && error.response?.status === 401) {
        alert('Authentication failed. Your session may have expired. Please log in again.');
        navigate('/login');
      }
    } finally {
      setLoading(false);
    }
  };

  const loadCampaigns = async () => {
    try {
      const token = authApi.getToken();
      // Get campaigns from analytics endpoint (supports user auth)
      const response = await axios.get(`${API_URL}/analytics/campaigns`, {
        headers: {
          Authorization: `Bearer ${token}`,
        },
        params: {
          days: 90
        }
      });

      // Transform to simple id/name format
      const data = Array.isArray(response.data) ? response.data : response.data?.campaigns || [];
      const campaignList = data.map((c: any) => ({
        id: c.campaign_id,
        name: c.campaign_name
      }));

      setCampaigns(campaignList);
    } catch (error) {
      console.error('Error loading campaigns:', error);
      // Fallback: use campaigns from recommendations
      const uniqueCampaigns = Array.from(
        new Set(recommendations.map(r => r.campaign_id))
      ).map(id => {
        const rec = recommendations.find(r => r.campaign_id === id);
        return {
          id,
          name: rec?.campaign_name || `Campaign ${id}`
        };
      });
      setCampaigns(uniqueCampaigns);
    }
  };

  const getTabCount = (tab: 'pending' | 'measuring' | 'implemented' | 'all') => {
    if (tab === 'all') return recommendations.length;
    return recommendations.filter(r => r.feedback_status === tab).length;
  };

  return (
    <div className="min-h-screen hexagon-bg">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-10 relative shadow-lg shadow-cyan-500/5">
        {/* Subtle top glow line */}
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div
              className="relative group cursor-pointer"
              onClick={() => navigate('/analyst')}
            >
              <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
              <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
            </div>
            <div>
              <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                AI Recommendations
              </h1>
              <p className="text-sm text-cyan-500/70 font-medium mt-1">
                Track and measure the impact of AI-powered marketing recommendations
              </p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={() => navigate('/analyst')}
              className="px-4 py-2 text-sm font-medium text-cyan-100 bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 rounded-lg transition-all duration-300 hover:shadow-lg hover:shadow-cyan-400/20"
            >
              ← Back to Chat
            </button>
            <button
              onClick={() => navigate('/outcomes')}
              className="px-4 py-2 text-sm font-medium text-white bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 rounded-lg transition-all duration-300 hover:shadow-lg hover:shadow-cyan-400/40"
            >
              View Outcomes
            </button>
            <ProfileButton />
          </div>
        </div>

        {/* Bottom subtle glow line */}
        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      <div className="max-w-7xl mx-auto px-6 py-6">
        {/* View Mode Toggle */}
        <div className="flex items-center justify-between mb-6">
          <div className="flex gap-2 bg-navy-900/50 backdrop-blur-xl rounded-lg p-1 border border-cyan-500/20">
            <button
              onClick={() => setViewMode('recommendations')}
              className={`px-6 py-2 rounded-lg font-medium transition-all duration-300 ${
                viewMode === 'recommendations'
                  ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                  : 'text-cyan-100 hover:bg-navy-800/50'
              }`}
            >
              <span className="flex items-center gap-1.5"><Lightbulb className="w-4 h-4" /> AI Recommendations</span>
            </button>
            <button
              onClick={() => setViewMode('manual')}
              className={`px-6 py-2 rounded-lg font-medium transition-all duration-300 ${
                viewMode === 'manual'
                  ? 'bg-gradient-to-r from-purple-500 to-pink-500 text-white shadow-lg shadow-purple-400/40'
                  : 'text-cyan-100 hover:bg-navy-800/50'
              }`}
            >
              <span className="flex items-center gap-1.5"><Settings className="w-4 h-4" /> Manual Actions</span>
            </button>
          </div>
          {viewMode === 'manual' && (
            <button
              onClick={() => setShowAddManualAction(true)}
              className="px-4 py-2 text-sm font-medium text-white bg-gradient-to-r from-purple-500 to-pink-500 hover:from-purple-400 hover:to-pink-400 rounded-lg transition-all duration-300 hover:shadow-lg hover:shadow-purple-400/40"
            >
              + Record Manual Action
            </button>
          )}
        </div>

        {/* Filters */}
        <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-cyan-500/10 border border-cyan-500/20 p-6 mb-6">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {/* Tab Filter */}
            <div>
              <label className="block text-sm font-medium text-cyan-100 mb-3">
                Status
              </label>
              <div className="flex flex-wrap gap-2">
                <button
                  onClick={() => setActiveTab('pending')}
                  className={`px-4 py-2 rounded-lg font-medium transition-all duration-300 ${
                    activeTab === 'pending'
                      ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                      : 'bg-navy-800/50 text-cyan-100 border border-cyan-500/20 hover:border-cyan-500/40 hover:bg-navy-700/50'
                  }`}
                >
                  Pending
                  <span className={`ml-2 px-2 py-0.5 rounded-full text-xs ${
                    activeTab === 'pending' ? 'bg-white bg-opacity-30' : 'bg-navy-700/70'
                  }`}>
                    {getTabCount('pending')}
                  </span>
                </button>
                <button
                  onClick={() => setActiveTab('measuring')}
                  className={`px-4 py-2 rounded-lg font-medium transition-all duration-300 ${
                    activeTab === 'measuring'
                      ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                      : 'bg-navy-800/50 text-cyan-100 border border-cyan-500/20 hover:border-cyan-500/40 hover:bg-navy-700/50'
                  }`}
                >
                  Measuring
                  <span className={`ml-2 px-2 py-0.5 rounded-full text-xs ${
                    activeTab === 'measuring' ? 'bg-white bg-opacity-30' : 'bg-navy-700/70'
                  }`}>
                    {getTabCount('measuring')}
                  </span>
                </button>
                <button
                  onClick={() => setActiveTab('implemented')}
                  className={`px-4 py-2 rounded-lg font-medium transition-all duration-300 ${
                    activeTab === 'implemented'
                      ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                      : 'bg-navy-800/50 text-cyan-100 border border-cyan-500/20 hover:border-cyan-500/40 hover:bg-navy-700/50'
                  }`}
                >
                  Completed
                  <span className={`ml-2 px-2 py-0.5 rounded-full text-xs ${
                    activeTab === 'implemented' ? 'bg-white bg-opacity-30' : 'bg-navy-700/70'
                  }`}>
                    {getTabCount('implemented')}
                  </span>
                </button>
                <button
                  onClick={() => setActiveTab('all')}
                  className={`px-4 py-2 rounded-lg font-medium transition-all duration-300 ${
                    activeTab === 'all'
                      ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                      : 'bg-navy-800/50 text-cyan-100 border border-cyan-500/20 hover:border-cyan-500/40 hover:bg-navy-700/50'
                  }`}
                >
                  All
                </button>
              </div>
            </div>

            {/* Campaign Filter */}
            <div>
              <label className="block text-sm font-medium text-cyan-100 mb-3">
                Campaign
              </label>
              <Select value={selectedCampaign?.toString() || '__all__'} onValueChange={(val) => setSelectedCampaign(val === '__all__' ? null : Number(val))}>
                <SelectTrigger className="w-full px-4 py-2 border border-cyan-500/20 rounded-lg focus:ring-2 focus:ring-cyan-500 focus:border-cyan-500 bg-navy-800/50 text-cyan-100 backdrop-blur-xl transition-all duration-300 hover:border-cyan-500/40">
                  <SelectValue placeholder="All Campaigns" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__all__">All Campaigns</SelectItem>
                  {campaigns.map((campaign) => (
                    <SelectItem key={campaign.id} value={campaign.id.toString()}>
                      {campaign.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            {/* Sort Options */}
            <div>
              <label className="block text-sm font-medium text-cyan-100 mb-3">
                Sort By
              </label>
              <div className="flex gap-2">
                <Select value={sortBy} onValueChange={(val) => setSortBy(val as 'date' | 'campaign')}>
                  <SelectTrigger className="flex-1 px-4 py-2 border border-cyan-500/20 rounded-lg focus:ring-2 focus:ring-cyan-500 focus:border-cyan-500 bg-navy-800/50 text-cyan-100 backdrop-blur-xl transition-all duration-300 hover:border-cyan-500/40">
                    <SelectValue placeholder="Sort by" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="date">Date</SelectItem>
                    <SelectItem value="campaign">Campaign</SelectItem>
                  </SelectContent>
                </Select>
                <button
                  onClick={() => setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')}
                  className="px-3 py-2 border border-cyan-500/20 rounded-lg bg-navy-800/50 text-cyan-100 hover:border-cyan-500/40 transition-all duration-300"
                  title={sortOrder === 'asc' ? 'Ascending' : 'Descending'}
                >
                  {sortOrder === 'asc' ? '↑' : '↓'}
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Content Area */}
        <div>
          {loading ? (
            <div className="flex items-center justify-center py-20">
              <div className="text-center">
                <div className="animate-spin rounded-full h-16 w-16 border-b-2 border-cyan-500 mx-auto mb-4"></div>
                <p className="text-cyan-100 font-medium">
                  Loading {viewMode === 'manual' ? 'manual actions' : 'recommendations'}...
                </p>
              </div>
            </div>
          ) : viewMode === 'recommendations' ? (
            recommendations.length === 0 ? (
              <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-cyan-500/10 border border-cyan-500/20 p-12 text-center">
                <div className="flex justify-center mb-4"><Lightbulb className="w-16 h-16 text-cyan-500/30" /></div>
                <h3 className="text-2xl font-semibold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent mb-3">
                  No recommendations yet
                </h3>
                <p className="text-cyan-500/70 mb-6 max-w-md mx-auto">
                  Ask the AI analyst for recommendations to increase calls and improve campaign performance.
                </p>
                <a
                  href="/analyst"
                  className="inline-block bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white px-6 py-3 rounded-lg font-medium transition-all duration-300 hover:shadow-lg hover:shadow-cyan-400/40"
                >
                  Go to Analyst Chat
                </a>
              </div>
            ) : (
              <div className="space-y-4">
                {sortedRecommendations.map((recommendation) => (
                  <RecommendationCard
                    key={recommendation.id}
                    recommendation={recommendation}
                    onUpdate={loadRecommendations}
                  />
                ))}
              </div>
            )
          ) : (
            manualActions.length === 0 ? (
              <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-purple-500/10 border border-purple-500/20 p-12 text-center">
                <div className="flex justify-center mb-4"><BarChart3 className="w-16 h-16 text-purple-500/30" /></div>
                <h3 className="text-2xl font-semibold bg-gradient-to-r from-purple-400 via-purple-300 to-pink-300 bg-clip-text text-transparent mb-3">
                  No manual actions yet
                </h3>
                <p className="text-purple-400/70 mb-6 max-w-md mx-auto">
                  Track any actions you take manually in Google Ads and measure their outcomes.
                </p>
                <button
                  onClick={() => setShowAddManualAction(true)}
                  className="inline-block bg-gradient-to-r from-purple-500 to-pink-500 hover:from-purple-400 hover:to-pink-400 text-white px-6 py-3 rounded-lg font-medium transition-all duration-300 hover:shadow-lg hover:shadow-purple-400/40"
                >
                  Record Your First Action
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                {manualActions.map((action) => (
                  <ManualActionCard
                    key={action.id}
                    action={action}
                    onUpdate={loadManualActions}
                  />
                ))}
              </div>
            )
          )}
        </div>

        {/* Add Manual Action Modal */}
        <AddManualActionModal
          isOpen={showAddManualAction}
          onClose={() => setShowAddManualAction(false)}
          onSuccess={loadManualActions}
          campaigns={campaigns}
        />
      </div>
    </div>
  );
};

export default Recommendations;
