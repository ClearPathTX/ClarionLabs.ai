import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import axios from 'axios';
import { API_URL } from '../config';
import { authApi } from '../services/authApi';
import { ProfileButton } from '../components/ProfileButton';
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../components/ui/Select';
import { TrendingUp, TrendingDown, Award, History, Filter, ChevronDown, ChevronUp, ChevronLeft, ChevronRight, Calendar, User, Settings, ArrowUpRight, ArrowDownRight, Minus, BarChart3, X, Loader2, DollarSign, Pause, Key, Lightbulb, Target, FolderOpen, FileText, CheckCircle, AlertTriangle, Star } from 'lucide-react';

interface OutcomesSummary {
  total_recommendations: number;
  total_implemented: number;
  total_measured: number;
  total_successful: number;
  success_rate: number;
  average_calls_improvement: number;
  average_impact_score: number;
}

interface TopRecommendation {
  id: number;
  recommendation_type: string;
  recommendation_text: string;
  campaign_name: string;
  impact_score: number;
  calls_improvement: number;
  implementation_date: string;
  measurement_date: string;
}

interface ChangeEvent {
  id: number;
  resource_name: string;
  change_date_time: string;
  user_email: string | null;
  client_type: string | null;
  change_resource_type: string | null;
  change_resource_name: string | null;
  operation: string | null;
  customer_id: string | null;
  account_name: string | null;
  changes: Array<{field: string; old: string | null; new: string | null}>;
  created_at: string;
  // Context names from database
  campaign_id?: string | null;
  campaign_name?: string | null;
  ad_group_id?: string | null;
  ad_group_name?: string | null;
  // Performance metrics
  impressions_before?: number;
  impressions_after?: number;
  clicks_before?: number;
  clicks_after?: number;
  cost_before?: number;
  cost_after?: number;
  conversions_before?: number;
  conversions_after?: number;
  // Change percentages
  impressions_change_pct?: number;
  clicks_change_pct?: number;
  cost_change_pct?: number;
  conversions_change_pct?: number;
  outcome_score?: 'positive' | 'negative' | 'neutral';
}

interface ChangeHistoryStats {
  total_changes: number;
  changes_by_type: Record<string, number>;
  changes_by_user: Record<string, number>;
  changes_by_operation: Record<string, number>;
}

interface MeasureImpactData {
  change_id: number;
  measurement_period_days: number;
  change_date: string;
  change_type: string;
  operation: string;
  account_name: string;
  user_email: string;
  changes_made: Array<{field: string; old: string | null; new: string | null}>;
  before_period: {
    start: string;
    end: string;
    metrics: {
      impressions: number;
      clicks: number;
      cost: number;
      conversions: number;
      ctr: number;
      cpc: number;
      cost_per_conversion: number;
    };
  };
  after_period: {
    start: string;
    end: string;
    metrics: {
      impressions: number;
      clicks: number;
      cost: number;
      conversions: number;
      ctr: number;
      cpc: number;
      cost_per_conversion: number;
    };
  };
  metrics_comparison: Record<string, {before: number; after: number; change: number; change_pct: number}>;
  outcome_score: string;
  analysis: string;
}

type TabType = 'recommendations' | 'changes';

const OutcomesDashboard: React.FC = () => {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState<TabType>('recommendations');

  // Recommendations state
  const [summary, setSummary] = useState<OutcomesSummary | null>(null);
  const [topPerformers, setTopPerformers] = useState<TopRecommendation[]>([]);
  const [loading, setLoading] = useState(true);
  const [days, setDays] = useState(30);

  // Change History state
  const [changeEvents, setChangeEvents] = useState<ChangeEvent[]>([]);
  const [changeStats, setChangeStats] = useState<ChangeHistoryStats | null>(null);
  const [changesLoading, setChangesLoading] = useState(false);
  const [accounts, setAccounts] = useState<{customer_id: string; account_name: string}[]>([]);
  const [changeUsers, setChangeUsers] = useState<string[]>([]);
  const [changeTypes, setChangeTypes] = useState<string[]>([]);

  // Pagination state
  const [currentPage, setCurrentPage] = useState(1);
  const [totalChanges, setTotalChanges] = useState(0);
  const [pageSize] = useState(50);

  // Filters
  const [showFilters, setShowFilters] = useState(false);
  const [selectedAccount, setSelectedAccount] = useState<string>('');
  const [selectedUser, setSelectedUser] = useState<string>('');
  const [selectedChangeType, setSelectedChangeType] = useState<string>('');
  const [selectedOperation, setSelectedOperation] = useState<string>('');
  const [selectedOutcome, setSelectedOutcome] = useState<string>('');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [sortBy, setSortBy] = useState<string>('change_date_time');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [expandedChange, setExpandedChange] = useState<number | null>(null);

  // Measure Impact Modal state
  const [measureModalOpen, setMeasureModalOpen] = useState(false);
  const [measureChangeId, setMeasureChangeId] = useState<number | null>(null);
  const [measurePeriod, setMeasurePeriod] = useState<number>(7);
  const [measureLoading, setMeasureLoading] = useState(false);
  const [measureData, setMeasureData] = useState<MeasureImpactData | null>(null);

  useEffect(() => {
    if (activeTab === 'recommendations') {
      loadRecommendationsData();
    } else {
      loadChangeHistoryData();
    }
  }, [days, activeTab]);

  useEffect(() => {
    if (activeTab === 'changes') {
      loadChangeHistoryData();
    }
  }, [selectedAccount, selectedUser, selectedChangeType, selectedOperation, selectedOutcome, startDate, endDate, sortBy, sortOrder, currentPage]);

  // Reset to page 1 when filters change
  useEffect(() => {
    setCurrentPage(1);
  }, [selectedAccount, selectedUser, selectedChangeType, selectedOperation, selectedOutcome, startDate, endDate]);

  const loadRecommendationsData = async () => {
    setLoading(true);
    try {
      const token = authApi.getToken();

      const summaryResponse = await axios.get(`${API_URL}/recommendations/outcomes/summary`, {
        headers: { Authorization: `Bearer ${token}` },
        params: { days },
      });
      setSummary(summaryResponse.data);

      const topResponse = await axios.get(`${API_URL}/recommendations/outcomes/top-performers`, {
        headers: { Authorization: `Bearer ${token}` },
        params: { limit: 10 },
      });
      setTopPerformers(topResponse.data.top_recommendations);
    } catch (error) {
      console.error('Error loading outcomes:', error);
    } finally {
      setLoading(false);
    }
  };

  const loadChangeHistoryData = async () => {
    setChangesLoading(true);
    try {
      const token = authApi.getToken();

      // Load filter options if not loaded
      if (accounts.length === 0) {
        const [accountsRes, usersRes, typesRes] = await Promise.all([
          axios.get(`${API_URL}/change-history/accounts`, { headers: { Authorization: `Bearer ${token}` } }),
          axios.get(`${API_URL}/change-history/users`, { headers: { Authorization: `Bearer ${token}` } }),
          axios.get(`${API_URL}/change-history/change-types`, { headers: { Authorization: `Bearer ${token}` } }),
        ]);
        setAccounts(accountsRes.data);
        setChangeUsers(usersRes.data);
        setChangeTypes(typesRes.data);
      }

      // Load change events
      const params: Record<string, string> = {
        page: String(currentPage),
        page_size: String(pageSize),
        sort_by: sortBy,
        sort_order: sortOrder,
      };
      if (selectedAccount) params.customer_id = selectedAccount;
      if (selectedUser) params.user_email = selectedUser;
      if (selectedChangeType) params.change_type = selectedChangeType;
      if (selectedOperation) params.operation = selectedOperation;
      if (selectedOutcome) params.outcome = selectedOutcome;
      if (startDate) params.start_date = startDate;
      if (endDate) params.end_date = endDate;

      const eventsRes = await axios.get(`${API_URL}/change-history/events`, {
        headers: { Authorization: `Bearer ${token}` },
        params,
      });
      setChangeEvents(eventsRes.data.changes);
      setTotalChanges(eventsRes.data.total);

      // Load stats
      const statsRes = await axios.get(`${API_URL}/change-history/stats`, {
        headers: { Authorization: `Bearer ${token}` },
        params: {
          customer_id: selectedAccount || undefined,
          start_date: startDate || undefined,
          end_date: endDate || undefined,
        },
      });
      setChangeStats(statsRes.data);

    } catch (error) {
      console.error('Error loading change history:', error);
    } finally {
      setChangesLoading(false);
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
    return new Date(dateString).toLocaleString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    });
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

  const getChangeTypeIcon = (type: string | null): React.ElementType => {
    if (!type) return FileText;
    const icons: Record<string, React.ElementType> = {
      'Campaign Budget': DollarSign,
      'Ad Group Criterion': Target,
      'Campaign': BarChart3,
      'Ad Group': FolderOpen,
      'Ad': FileText,
      'Keyword': Key,
    };
    return icons[type] || Settings;
  };

  const getOperationColor = (operation: string | null) => {
    switch (operation) {
      case 'CREATE': return 'text-green-400 bg-green-500/20 border-green-500/30';
      case 'UPDATE': return 'text-yellow-400 bg-yellow-500/20 border-yellow-500/30';
      case 'DELETE': return 'text-red-400 bg-red-500/20 border-red-500/30';
      default: return 'text-gray-400 bg-gray-500/20 border-gray-500/30';
    }
  };

  const getOutcomeIcon = (outcome: string | undefined) => {
    switch (outcome) {
      case 'positive': return <ArrowUpRight className="w-4 h-4 text-green-400" />;
      case 'negative': return <ArrowDownRight className="w-4 h-4 text-red-400" />;
      default: return <Minus className="w-4 h-4 text-gray-400" />;
    }
  };

  const getOutcomeColor = (outcome: string | undefined) => {
    switch (outcome) {
      case 'positive': return 'border-green-500/30 bg-green-500/10';
      case 'negative': return 'border-red-500/30 bg-red-500/10';
      default: return 'border-gray-500/30 bg-gray-500/10';
    }
  };

  const formatPercentChange = (value: number | undefined) => {
    if (value === undefined || value === null) return '-';
    const sign = value > 0 ? '+' : '';
    return `${sign}${value.toFixed(1)}%`;
  };

  // Format Google Ads field names to human-readable
  const formatFieldName = (field: string): string => {
    const fieldMappings: Record<string, string> = {
      'ad_group': 'Ad Group',
      'criterion_id': 'Criterion ID',
      'resource_name': 'Resource',
      'status': 'Status',
      'negative': 'Negative Keyword',
      'bid_modifier': 'Bid Modifier',
      'cpc_bid_micros': 'CPC Bid',
      'campaign': 'Campaign',
      'campaign_budget': 'Campaign Budget',
      'amount_micros': 'Budget Amount',
      'delivery_method': 'Delivery Method',
      'explicitly_shared': 'Shared Budget',
      'final_urls': 'Landing Page URL',
      'type': 'Match Type',
      'keyword': 'Keyword',
      'text': 'Text',
      // Ad-specific fields
      'responsive_search_ad.path1': 'Display Path 1',
      'responsive_search_ad.path2': 'Display Path 2',
      'added_by_google_ads': 'Added by Google',
      'final_url_suffix': 'URL Suffix',
      'tracking_url_template': 'Tracking Template',
    };
    return fieldMappings[field] || field.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
  };

  // Format Google Ads values to human-readable
  const formatFieldValue = (field: string, value: string | null): string => {
    if (value === null || value === undefined || value === '') return '(empty)';

    // Parse resource paths like "customers/3362544966/adGroups/186405175103"
    if (value.includes('customers/') && value.includes('/')) {
      const parts = value.split('/');
      // Extract the meaningful part - last segment usually has the ID
      if (parts.length >= 4) {
        const resourceType = parts[parts.length - 2];
        const resourceId = parts[parts.length - 1];
        // Also handle composite IDs like "186405175103~510002"
        const displayId = resourceId.includes('~') ? resourceId.split('~')[1] : resourceId;
        const typeMap: Record<string, string> = {
          'adGroups': 'Ad Group',
          'campaigns': 'Campaign',
          'adGroupCriteria': 'Criterion',
          'campaignBudgets': 'Budget',
          'ads': 'Ad',
        };
        return `${typeMap[resourceType] || resourceType} #${displayId}`;
      }
    }

    // Format micros values (divide by 1,000,000)
    if (field.includes('micros') && !isNaN(Number(value))) {
      const dollars = Number(value) / 1000000;
      return `$${dollars.toFixed(2)}`;
    }

    // Format status values
    if (field === 'status') {
      const statusMap: Record<string, string> = {
        'ENABLED': 'Enabled',
        'PAUSED': 'Paused',
        'REMOVED': 'Removed',
      };
      return statusMap[value] || value;
    }

    // Format negative keyword
    if (field === 'negative') {
      return value === 'true' ? 'Yes' : value === 'false' ? 'No' : value;
    }

    // Format match type
    if (field === 'type' && ['EXACT', 'PHRASE', 'BROAD'].includes(value)) {
      const typeMap: Record<string, string> = {
        'EXACT': '[exact]',
        'PHRASE': '"phrase"',
        'BROAD': 'broad',
      };
      return typeMap[value] || value;
    }

    return value;
  };

  // Check if a change entry should be shown (filter out technical metadata)
  const shouldShowChange = (change: {field: string; old: string | null; new: string | null} | null | undefined): boolean => {
    if (!change || !change.field) return false;
    const hiddenFields = ['resource_name', 'ad_group', 'criterion_id'];
    return !hiddenFields.includes(change.field);
  };

  // Safely filter changes array to remove null/undefined entries
  const safeFilterChanges = (changes: Array<{field: string; old: string | null; new: string | null}> | null | undefined): Array<{field: string; old: string | null; new: string | null}> => {
    if (!changes || !Array.isArray(changes)) return [];
    return changes.filter((c): c is {field: string; old: string | null; new: string | null} =>
      c != null && typeof c === 'object' && 'field' in c
    );
  };

  // Helper to format dollar amounts from micros
  const formatMicros = (micros: string | null): string | null => {
    if (!micros) return null;
    const num = Number(micros);
    if (isNaN(num)) return null;
    return `$${(num / 1000000).toFixed(2)}`;
  };

  // Helper to get match type label
  const getMatchTypeLabel = (matchType: string | null): string => {
    if (!matchType) return '';
    switch (matchType.toUpperCase()) {
      case 'EXACT': return '[exact]';
      case 'PHRASE': return '[phrase]';
      case 'BROAD': return '[broad]';
      default: return `[${matchType.toLowerCase()}]`;
    }
  };

  // Generate a human-readable summary of what changed
  const getChangeSummary = (
    changeType: string | null,
    operation: string | null,
    changes: Array<{field: string; old: string | null; new: string | null}> | null,
    _resourceName: string | null,
    context?: { ad_group_name?: string | null; campaign_name?: string | null }
  ): string => {
    if (!changeType) return 'Unknown change';

    // Normalize change type: "AD_GROUP_CRITERION" -> "ad_group_criterion"
    const normalizedType = changeType.toLowerCase().replace(/ /g, '_');

    // Parse all changes into a map for easy lookup
    const changesMap: Record<string, { old: string | null; new: string | null }> = {};
    const safeChanges = safeFilterChanges(changes);
    safeChanges.forEach(c => {
      changesMap[c.field] = { old: c.old, new: c.new };
    });

    // Get context names from the event metadata
    const adGroupNameFromContext = context?.ad_group_name;
    const campaignNameFromContext = context?.campaign_name;

    // Helper to get value (prefer new, fallback to old)
    const getValue = (field: string): string | null => {
      const change = changesMap[field];
      return change ? (change.new || change.old) : null;
    };

    // Helper to check if value changed
    const hasChange = (field: string): boolean => {
      const change = changesMap[field];
      return change ? (change.old !== null || change.new !== null) : false;
    };

    // Extract common fields
    const status = getValue('status');
    const negativeVal = getValue('negative');
    const isNegative = negativeVal === 'true' || negativeVal === 'True' || negativeVal === '1';
    const keyword = getValue('keyword') || getValue('text');
    const matchType = getValue('type') || getValue('match_type');
    const cpcBid = getValue('cpc_bid_micros');
    const budget = getValue('amount_micros');
    const name = getValue('name');

    // Build action verb based on operation
    const getAction = (create: string, update: string, remove: string): string => {
      switch (operation) {
        case 'CREATE': return create;
        case 'UPDATE': return update;
        case 'REMOVE':
        case 'DELETE': return remove;
        default: return update;
      }
    };

    // Helper to format bid modifier as percentage
    const formatBidModifier = (modifier: string | null): string | null => {
      if (!modifier) return null;
      const num = parseFloat(modifier);
      if (isNaN(num)) return null;
      const pct = Math.round((num - 1) * 100);
      return pct >= 0 ? `+${pct}%` : `${pct}%`;
    };

    // Get bid modifier value
    const bidModifier = getValue('bid_modifier');
    const bidModifierPct = formatBidModifier(bidModifier);

    // Get location/geo target info
    const locationName = getValue('location') || getValue('geo_target_constant') || getValue('location_name');

    // Get IP address for exclusions
    const ipAddress = getValue('ip_block') || getValue('ip_address');

    // Get demographic targeting info
    const ageRangeType = getValue('age_range') || getValue('type_');
    const incomeRangeType = getValue('income_range') || getValue('type_');

    // Get asset-related fields
    const fieldType = getValue('field_type');
    const linkText = getValue('link_text');
    const finalUrls = getValue('final_urls') || getValue('final_url');

    // Get target CPA for bidding changes
    const targetCpaMicros = getValue('target_cpa_micros') || getValue('maximize_conversions');

    // Helper to format age range type
    const formatAgeRange = (ageType: string | null): string | null => {
      if (!ageType) return null;
      const ageMap: Record<string, string> = {
        'AGE_RANGE_18_24': '18-24',
        'AGE_RANGE_25_34': '25-34',
        'AGE_RANGE_35_44': '35-44',
        'AGE_RANGE_45_54': '45-54',
        'AGE_RANGE_55_64': '55-64',
        'AGE_RANGE_65_UP': '65+',
        'AGE_RANGE_UNDETERMINED': 'undetermined',
      };
      return ageMap[ageType] || ageType.replace('AGE_RANGE_', '').replace(/_/g, '-');
    };

    // Helper to format income range type
    const formatIncomeRange = (incomeType: string | null): string | null => {
      if (!incomeType) return null;
      const incomeMap: Record<string, string> = {
        'INCOME_RANGE_0_50': 'lower 50%',
        'INCOME_RANGE_50_60': 'top 50%',
        'INCOME_RANGE_60_70': 'top 40%',
        'INCOME_RANGE_70_80': 'top 30%',
        'INCOME_RANGE_80_90': 'top 20%',
        'INCOME_RANGE_90_100': 'top 10%',
        'INCOME_RANGE_90_UP': 'top 10%',
        'INCOME_RANGE_UNDETERMINED': 'undetermined',
      };
      return incomeMap[incomeType] || incomeType.replace('INCOME_RANGE_', '').replace(/_/g, '-');
    };

    // Helper to format field type (SITELINK, CALLOUT, etc.)
    const formatFieldType = (type: string | null): string => {
      if (!type) return 'asset';
      const typeMap: Record<string, string> = {
        'SITELINK': 'sitelink',
        'CALLOUT': 'callout',
        'STRUCTURED_SNIPPET': 'structured snippet',
        'CALL': 'call extension',
        'MOBILE_APP': 'mobile app',
        'HOTEL_CALLOUT': 'hotel callout',
        'PROMOTION': 'promotion',
        'PRICE': 'price',
        'IMAGE': 'image',
        'LEAD_FORM': 'lead form',
        'BUSINESS_LOGO': 'business logo',
        'BUSINESS_NAME': 'business name',
      };
      return typeMap[type] || type.toLowerCase().replace(/_/g, ' ');
    };

    switch (normalizedType) {
      // ===== KEYWORDS & TARGETING =====
      case 'ad_group_criterion':
      case 'campaign_criterion': {
        const keywordType = isNegative ? 'negative keyword' : 'keyword';
        const matchLabel = getMatchTypeLabel(matchType);

        // Check for IP address exclusion first
        if (ipAddress) {
          return `${getAction('Added', 'Updated', 'Removed')} IP exclusion: ${ipAddress}`;
        }

        // Check for age range targeting
        if (hasChange('age_range') || (ageRangeType && ageRangeType.includes('AGE_RANGE'))) {
          const ageLabel = formatAgeRange(ageRangeType);
          if (isNegative) {
            return `${getAction('Excluded', 'Updated', 'Removed exclusion for')} age group: ${ageLabel}`;
          }
          return `${getAction('Added', 'Updated', 'Removed')} age targeting: ${ageLabel}`;
        }

        // Check for income range targeting
        if (hasChange('income_range') || (incomeRangeType && incomeRangeType.includes('INCOME_RANGE'))) {
          const incomeLabel = formatIncomeRange(incomeRangeType);
          if (isNegative) {
            return `${getAction('Excluded', 'Updated', 'Removed exclusion for')} income group: ${incomeLabel}`;
          }
          return `${getAction('Added', 'Updated', 'Removed')} income targeting: ${incomeLabel}`;
        }

        if (operation === 'CREATE') {
          // Has keyword text - it's a keyword
          if (keyword) {
            return `Added ${keywordType}: "${keyword}" ${matchLabel}`.trim();
          }
          // Has bid modifier - it's a location/device/audience bid adjustment
          if (bidModifierPct) {
            const targetDesc = locationName || 'targeting';
            return `Added ${targetDesc} with ${bidModifierPct} bid adjustment`;
          }
          // Has location name - it's a location target
          if (locationName) {
            return `Added ${isNegative ? 'negative ' : ''}location targeting: ${locationName}`;
          }
          return `Added new ${isNegative ? 'negative ' : ''}targeting criterion`;
        }
        if (operation === 'UPDATE') {
          if (status === 'PAUSED') {
            return keyword ? `Paused ${keywordType}: "${keyword}"` : 'Paused targeting';
          }
          if (status === 'ENABLED') {
            return keyword ? `Enabled ${keywordType}: "${keyword}"` : 'Enabled targeting';
          }
          // Bid modifier change
          if (bidModifierPct) {
            const targetDesc = keyword || locationName || 'targeting';
            return `Changed bid adjustment for ${targetDesc} to ${bidModifierPct}`;
          }
          if (cpcBid) {
            const bid = formatMicros(cpcBid);
            return keyword ? `Changed bid for "${keyword}" to ${bid}` : `Changed bid to ${bid}`;
          }
          return keyword ? `Updated ${keywordType}: "${keyword}"` : 'Updated targeting settings';
        }
        if (operation === 'REMOVE' || operation === 'DELETE') {
          if (keyword) {
            return `Removed ${keywordType}: "${keyword}"`;
          }
          if (bidModifierPct) {
            const targetDesc = locationName || 'targeting';
            return `Removed ${targetDesc} bid adjustment`;
          }
          if (locationName) {
            return `Removed ${isNegative ? 'negative ' : ''}location targeting: ${locationName}`;
          }
          return `Removed ${isNegative ? 'negative ' : ''}targeting criterion`;
        }
        return keyword ? `Modified ${keywordType}: "${keyword}"` : 'Modified targeting';
      }

      // ===== CAMPAIGN BUDGET =====
      case 'campaign_budget': {
        const budgetAmount = formatMicros(budget);
        const oldBudget = changesMap['amount_micros']?.old;
        const newBudget = changesMap['amount_micros']?.new;

        if (oldBudget && newBudget) {
          const oldAmount = formatMicros(oldBudget);
          const newAmount = formatMicros(newBudget);
          return `Changed daily budget: ${oldAmount} → ${newAmount}`;
        }
        if (budgetAmount) {
          return `${getAction('Set', 'Updated', 'Removed')} daily budget to ${budgetAmount}`;
        }
        return `${getAction('Created', 'Updated', 'Removed')} campaign budget`;
      }

      // ===== CAMPAIGN =====
      case 'campaign': {
        // Use campaign name from context (database field) or from changes array
        const campaignName = name || campaignNameFromContext;

        if (status === 'PAUSED') return campaignName ? `Paused campaign: "${campaignName}"` : 'Paused campaign';
        if (status === 'ENABLED') return campaignName ? `Enabled campaign: "${campaignName}"` : 'Enabled campaign';
        if (operation === 'CREATE') return campaignName ? `Created campaign: "${campaignName}"` : 'Created new campaign';
        if (operation === 'REMOVE') return campaignName ? `Removed campaign: "${campaignName}"` : 'Removed campaign';

        // Check for specific setting changes
        const changedSettings: string[] = [];
        if (hasChange('bidding_strategy_type')) changedSettings.push('bidding strategy');
        if (hasChange('target_cpa') || hasChange('target_cpa_micros') || targetCpaMicros) changedSettings.push('target CPA');
        if (hasChange('target_roas')) changedSettings.push('target ROAS');
        if (hasChange('start_date') || hasChange('end_date')) changedSettings.push('schedule');
        if (hasChange('geo_target_type_setting')) changedSettings.push('location targeting');
        if (hasChange('maximize_conversions')) changedSettings.push('bidding strategy');

        if (changedSettings.length > 0) {
          return campaignName ? `Updated "${campaignName}" ${changedSettings.join(', ')}` : `Updated campaign ${changedSettings.join(', ')}`;
        }
        return campaignName ? `Updated campaign: "${campaignName}"` : 'Updated campaign settings';
      }

      // ===== AD GROUP =====
      case 'ad_group': {
        // Use ad group name from context (database field) or from changes array
        const adGroupName = name || adGroupNameFromContext;

        if (status === 'PAUSED') return adGroupName ? `Paused ad group: "${adGroupName}"` : 'Paused ad group';
        if (status === 'ENABLED') return adGroupName ? `Enabled ad group: "${adGroupName}"` : 'Enabled ad group';
        if (operation === 'CREATE') return adGroupName ? `Created ad group: "${adGroupName}"` : 'Created new ad group';
        if (operation === 'REMOVE') return adGroupName ? `Removed ad group: "${adGroupName}"` : 'Removed ad group';

        if (cpcBid) {
          const bid = formatMicros(cpcBid);
          return adGroupName ? `Changed bid for ad group "${adGroupName}" to ${bid}` : `Changed ad group bid to ${bid}`;
        }
        return adGroupName ? `Updated ad group: "${adGroupName}"` : 'Updated ad group settings';
      }

      // ===== ADS =====
      case 'ad':
      case 'ad_group_ad': {
        // Include ad group name from context for better clarity
        const adGroupName = adGroupNameFromContext;
        const inAdGroup = adGroupName ? ` in "${adGroupName}"` : '';

        if (status === 'PAUSED') return `Paused ad${inAdGroup}`;
        if (status === 'ENABLED') return `Enabled ad${inAdGroup}`;
        if (operation === 'CREATE') return `Created new responsive search ad${inAdGroup}`;
        if (operation === 'REMOVE') return `Removed ad${inAdGroup}`;

        // Describe what changed in the ad
        const adChanges: string[] = [];

        // Check for headline/description changes
        const headlineFields = Object.keys(changesMap).filter(k => k.includes('headline'));
        const descFields = Object.keys(changesMap).filter(k => k.includes('description'));
        if (headlineFields.length > 0) adChanges.push('headlines');
        if (descFields.length > 0) adChanges.push('descriptions');

        // Check for URL changes
        if (hasChange('final_urls') || hasChange('final_url') || finalUrls) adChanges.push('landing page');
        if (hasChange('path1') || hasChange('path2') ||
            hasChange('responsive_search_ad.path1') || hasChange('responsive_search_ad.path2')) {
          adChanges.push('display path');
        }

        // Check for tracking template changes
        if (hasChange('tracking_url_template') || hasChange('final_url_suffix')) {
          adChanges.push('tracking');
        }

        // Check for Google auto-recommendations
        if (hasChange('added_by_google_ads')) {
          adChanges.push('Google auto-apply');
        }

        if (adChanges.length > 0) {
          return `Updated ad${inAdGroup}: ${adChanges.join(', ')}`;
        }
        return `Updated ad copy${inAdGroup}`;
      }

      // ===== ASSETS =====
      case 'asset': {
        // For standalone assets, show what type and any meaningful info
        const assetType = getValue('asset_type') || getValue('type');

        // Check if it's a sitelink asset
        if (linkText || hasChange('link_text') || hasChange('sitelink_asset')) {
          if (linkText) {
            return `${getAction('Created', 'Updated', 'Removed')} sitelink: "${linkText}"`;
          }
          return `${getAction('Created', 'Updated', 'Removed')} sitelink`;
        }

        // Check for URL changes
        if (finalUrls && operation === 'UPDATE') {
          return `Updated asset landing page URL`;
        }

        const assetDesc = assetType ? assetType.toLowerCase().replace(/_/g, ' ') : 'asset';
        return `${getAction('Created', 'Updated', 'Removed')} ${assetDesc}`;
      }

      case 'campaign_asset':
      case 'customer_asset':
      case 'ad_group_asset': {
        // For campaign/ad group assets, show the field type (SITELINK, CALLOUT, etc.)
        const assetFieldType = fieldType || getValue('asset_type') || getValue('type');
        const formattedType = formatFieldType(assetFieldType);

        // Try to get more specific info
        if (linkText) {
          return `${getAction('Added', 'Updated', 'Removed')} ${formattedType}: "${linkText}"`;
        }

        return `${getAction('Added', 'Updated', 'Removed')} ${formattedType}`;
      }

      // ===== EXTENSIONS =====
      case 'extension_feed_item':
      case 'feed_item': {
        const extensionType = getValue('extension_type');
        const extDesc = extensionType ? extensionType.toLowerCase().replace(/_/g, ' ') : 'extension';
        return `${getAction('Added', 'Updated', 'Removed')} ${extDesc}`;
      }

      // ===== BIDDING =====
      case 'bidding_strategy': {
        const strategyType = getValue('type');
        if (strategyType) {
          const typeDesc = strategyType.toLowerCase().replace(/_/g, ' ');
          return `${getAction('Created', 'Updated', 'Removed')} bidding strategy: ${typeDesc}`;
        }
        return `${getAction('Created', 'Updated', 'Removed')} bidding strategy`;
      }

      // ===== AUDIENCES =====
      case 'audience':
      case 'customer_audience':
      case 'remarketing_action': {
        return `${getAction('Created', 'Updated', 'Removed')} audience`;
      }

      // ===== CONVERSIONS =====
      case 'conversion_action': {
        const convName = getValue('name');
        if (convName) {
          return `${getAction('Created', 'Updated', 'Removed')} conversion: "${convName}"`;
        }
        return `${getAction('Created', 'Updated', 'Removed')} conversion action`;
      }

      // ===== DEFAULT - Make it readable =====
      default: {
        // Format type nicely: "AD_GROUP_CRITERION" -> "ad group criterion"
        const formattedType = changeType.toLowerCase().replace(/_/g, ' ');

        // Try to include any meaningful value from changes
        const meaningfulValue = keyword || name || getValue('display_name');
        if (meaningfulValue) {
          return `${getAction('Created', 'Updated', 'Removed')} ${formattedType}: "${meaningfulValue}"`;
        }

        return `${getAction('Created', 'Updated', 'Removed')} ${formattedType}`;
      }
    }
  };

  const clearFilters = () => {
    setSelectedAccount('');
    setSelectedUser('');
    setSelectedChangeType('');
    setSelectedOperation('');
    setSelectedOutcome('');
    setStartDate('');
    setEndDate('');
  };

  const openMeasureModal = (changeId: number) => {
    setMeasureChangeId(changeId);
    setMeasureData(null);
    setMeasurePeriod(7);
    setMeasureModalOpen(true);
  };

  const closeMeasureModal = () => {
    setMeasureModalOpen(false);
    setMeasureChangeId(null);
    setMeasureData(null);
  };

  const loadMeasureImpact = async (days: number) => {
    if (!measureChangeId) return;

    setMeasureLoading(true);
    setMeasurePeriod(days);

    try {
      const token = authApi.getToken();
      const response = await axios.get(`${API_URL}/change-history/measure/${measureChangeId}`, {
        headers: { Authorization: `Bearer ${token}` },
        params: { days },
      });
      setMeasureData(response.data);
    } catch (error) {
      console.error('Error measuring impact:', error);
    } finally {
      setMeasureLoading(false);
    }
  };

  // Load impact data when modal opens
  useEffect(() => {
    if (measureModalOpen && measureChangeId) {
      loadMeasureImpact(measurePeriod);
    }
  }, [measureModalOpen, measureChangeId]);

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-10 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div
              className="relative group cursor-pointer"
              onClick={() => navigate('/home')}
            >
              <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
              <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
            </div>
            <div>
              <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                Outcomes Dashboard
              </h1>
              <p className="text-sm text-cyan-500/70 font-medium mt-1">
                Track changes and their impact over time
              </p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={() => navigate('/home')}
              className="px-4 py-2 text-sm font-medium text-cyan-100 bg-navy-800/50 hover:bg-navy-700/50 border border-cyan-500/20 hover:border-cyan-500/40 rounded-lg transition-all duration-300 hover:shadow-lg hover:shadow-cyan-400/20"
            >
              ← Back to Home
            </button>
            <ProfileButton />
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      <div className="max-w-7xl mx-auto px-6 py-6">
        {/* Tabs */}
        <div className="flex gap-4 mb-6">
          <button
            onClick={() => setActiveTab('recommendations')}
            className={`px-6 py-3 rounded-lg font-medium transition-all duration-300 flex items-center gap-2 ${
              activeTab === 'recommendations'
                ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                : 'bg-navy-900/50 text-cyan-100 hover:bg-navy-700/50 border border-cyan-500/20'
            }`}
          >
            <Award className="w-5 h-5" />
            AI Recommendations
          </button>
          <button
            onClick={() => setActiveTab('changes')}
            className={`px-6 py-3 rounded-lg font-medium transition-all duration-300 flex items-center gap-2 ${
              activeTab === 'changes'
                ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                : 'bg-navy-900/50 text-cyan-100 hover:bg-navy-700/50 border border-cyan-500/20'
            }`}
          >
            <History className="w-5 h-5" />
            Change History
          </button>
        </div>

        {/* Recommendations Tab */}
        {activeTab === 'recommendations' && (
          <>
            {/* Time Range Selector */}
            <div className="mb-6">
              <div className="inline-flex gap-2 bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-cyan-500/10 border border-cyan-500/20 p-1">
                {[7, 30, 90].map((d) => (
                  <button
                    key={d}
                    onClick={() => setDays(d)}
                    className={`px-4 py-2 rounded-md font-medium transition-all duration-300 ${
                      days === d
                        ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                        : 'text-cyan-100 hover:bg-navy-700/50'
                    }`}
                  >
                    {d} days
                  </button>
                ))}
              </div>
            </div>

            {loading ? (
              <div className="flex items-center justify-center py-20">
                <div className="text-center">
                  <div className="animate-spin rounded-full h-16 w-16 border-b-2 border-cyan-500 mx-auto mb-4"></div>
                  <p className="text-cyan-100 font-medium">Loading outcomes data...</p>
                </div>
              </div>
            ) : (
              <>
                {/* Summary Cards */}
                {summary && (
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mb-8">
                    <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-green-500/10 border border-green-500/20 p-6 hover:border-green-500/40 transition-all duration-300">
                      <div className="flex items-center justify-between mb-2">
                        <h3 className="text-sm font-medium text-cyan-100">Success Rate</h3>
                        <Award className="h-5 w-5 text-green-500" />
                      </div>
                      <div className="text-3xl font-bold bg-gradient-to-r from-green-400 to-green-600 bg-clip-text text-transparent mb-1">
                        {summary.success_rate.toFixed(1)}%
                      </div>
                      <p className="text-sm text-cyan-500/70">
                        {summary.total_successful} of {summary.total_measured} measured
                      </p>
                    </div>

                    <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-cyan-500/10 border border-cyan-500/20 p-6 hover:border-cyan-500/40 transition-all duration-300">
                      <div className="flex items-center justify-between mb-2">
                        <h3 className="text-sm font-medium text-cyan-100">Total Given</h3>
                        <Lightbulb className="w-5 h-5 text-cyan-400" />
                      </div>
                      <div className="text-3xl font-bold bg-gradient-to-r from-cyan-400 to-blue-600 bg-clip-text text-transparent mb-1">
                        {summary.total_recommendations}
                      </div>
                      <p className="text-sm text-cyan-500/70">
                        {summary.total_implemented} implemented
                      </p>
                    </div>

                    <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-cyan-500/10 border border-cyan-500/20 p-6 hover:border-cyan-500/40 transition-all duration-300">
                      <div className="flex items-center justify-between mb-2">
                        <h3 className="text-sm font-medium text-cyan-100">Avg Call Increase</h3>
                        {summary.average_calls_improvement > 0 ? (
                          <TrendingUp className="h-5 w-5 text-green-500" />
                        ) : (
                          <TrendingDown className="h-5 w-5 text-red-500" />
                        )}
                      </div>
                      <div className={`text-3xl font-bold mb-1 ${
                        summary.average_calls_improvement > 0
                          ? 'bg-gradient-to-r from-green-400 to-green-600 bg-clip-text text-transparent'
                          : 'bg-gradient-to-r from-red-400 to-red-600 bg-clip-text text-transparent'
                      }`}>
                        {summary.average_calls_improvement > 0 ? '+' : ''}
                        {summary.average_calls_improvement.toFixed(1)}%
                      </div>
                      <p className="text-sm text-cyan-500/70">Per recommendation</p>
                    </div>

                    <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-yellow-500/10 border border-yellow-500/20 p-6 hover:border-yellow-500/40 transition-all duration-300">
                      <div className="flex items-center justify-between mb-2">
                        <h3 className="text-sm font-medium text-cyan-100">Avg Impact Score</h3>
                        <Star className="w-5 h-5 text-yellow-400" />
                      </div>
                      <div className="text-3xl font-bold bg-gradient-to-r from-yellow-400 to-orange-600 bg-clip-text text-transparent mb-1">
                        {(summary.average_impact_score * 100).toFixed(1)}%
                      </div>
                      <p className="text-sm text-cyan-500/70">Overall improvement</p>
                    </div>
                  </div>
                )}

                {/* Top Performers */}
                <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg shadow-lg shadow-cyan-500/10 border border-cyan-500/20">
                  <div className="px-6 py-4 border-b border-cyan-500/20">
                    <h2 className="text-xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                      Top Performing Recommendations
                    </h2>
                    <p className="text-sm text-cyan-500/70 mt-1">
                      Recommendations with the highest impact scores
                    </p>
                  </div>

                  {topPerformers.length === 0 ? (
                    <div className="p-12 text-center">
                      <div className="flex justify-center mb-4"><BarChart3 className="w-16 h-16 text-cyan-500/30" /></div>
                      <h3 className="text-xl font-semibold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent mb-2">
                        No measured outcomes yet
                      </h3>
                      <p className="text-cyan-500/70">
                        Implement recommendations and wait 7 days for outcome measurement
                      </p>
                    </div>
                  ) : (
                    <div className="divide-y divide-cyan-500/10">
                      {topPerformers.map((rec, index) => (
                        <div key={rec.id} className="p-6 hover:bg-navy-800/30 transition-all duration-300">
                          <div className="flex items-start gap-4">
                            <div className="flex-shrink-0">
                              <div className={`w-10 h-10 rounded-full flex items-center justify-center font-bold text-lg ${
                                index === 0 ? 'bg-gradient-to-r from-yellow-400 to-yellow-600 text-white shadow-lg shadow-yellow-500/40' :
                                index === 1 ? 'bg-gradient-to-r from-gray-400 to-gray-600 text-white shadow-lg shadow-gray-500/40' :
                                index === 2 ? 'bg-gradient-to-r from-orange-400 to-orange-600 text-white shadow-lg shadow-orange-500/40' :
                                'bg-gradient-to-r from-cyan-400 to-blue-600 text-white shadow-lg shadow-cyan-500/30'
                              }`}>
                                {index + 1}
                              </div>
                            </div>

                            <div className="flex-1">
                              <div className="flex items-start justify-between gap-4">
                                <div className="flex-1">
                                  <div className="flex items-center gap-2 mb-2">
                                    <span className="p-1.5 rounded-lg bg-cyan-500/10 text-cyan-400 flex-shrink-0">
                                      {React.createElement(getTypeIcon(rec.recommendation_type), { className: 'w-4 h-4' })}
                                    </span>
                                    <span className="text-sm font-medium text-cyan-100">
                                      {rec.campaign_name}
                                    </span>
                                  </div>
                                  <p className="text-cyan-50 font-medium mb-2">
                                    {rec.recommendation_text}
                                  </p>
                                  <div className="flex items-center gap-4 text-sm text-cyan-500/70">
                                    <span>Implemented: {formatDate(rec.implementation_date)}</span>
                                    <span>•</span>
                                    <span>Measured: {formatDate(rec.measurement_date)}</span>
                                  </div>
                                </div>

                                <div className="flex-shrink-0 text-right">
                                  <div className="mb-2">
                                    <div className="text-2xl font-bold bg-gradient-to-r from-green-400 to-green-600 bg-clip-text text-transparent">
                                      +{rec.calls_improvement}
                                    </div>
                                    <div className="text-xs text-cyan-500/70">calls</div>
                                  </div>
                                  <div>
                                    <div className="text-lg font-semibold bg-gradient-to-r from-cyan-400 to-blue-600 bg-clip-text text-transparent">
                                      {(rec.impact_score * 100).toFixed(1)}%
                                    </div>
                                    <div className="text-xs text-cyan-500/70">impact</div>
                                  </div>
                                </div>
                              </div>
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </>
        )}

        {/* Change History Tab */}
        {activeTab === 'changes' && (
          <>
            {/* Stats Overview */}
            {changeStats && (
              <div className="grid grid-cols-1 md:grid-cols-4 gap-4 mb-6">
                <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg border border-cyan-500/20 p-4">
                  <div className="text-sm text-cyan-500/70 mb-1">Total Changes</div>
                  <div className="text-2xl font-bold text-white">{changeStats.total_changes.toLocaleString()}</div>
                </div>
                <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg border border-cyan-500/20 p-4">
                  <div className="text-sm text-cyan-500/70 mb-1">Top Change Type</div>
                  <div className="text-lg font-bold text-white">
                    {Object.keys(changeStats.changes_by_type)[0] || 'N/A'}
                  </div>
                </div>
                <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg border border-cyan-500/20 p-4">
                  <div className="text-sm text-cyan-500/70 mb-1">Most Active User</div>
                  <div className="text-lg font-bold text-white truncate">
                    {Object.keys(changeStats.changes_by_user)[0] || 'N/A'}
                  </div>
                </div>
                <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg border border-cyan-500/20 p-4">
                  <div className="text-sm text-cyan-500/70 mb-1">Top Operation</div>
                  <div className="text-lg font-bold text-white">
                    {Object.keys(changeStats.changes_by_operation)[0] || 'N/A'}
                  </div>
                </div>
              </div>
            )}

            {/* Filters */}
            <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg border border-cyan-500/20 mb-6">
              <button
                onClick={() => setShowFilters(!showFilters)}
                className="w-full px-6 py-4 flex items-center justify-between text-left"
              >
                <div className="flex items-center gap-2">
                  <Filter className="w-5 h-5 text-cyan-400" />
                  <span className="font-medium text-white">Filters</span>
                  {(selectedAccount || selectedUser || selectedChangeType || selectedOperation || selectedOutcome || startDate || endDate) && (
                    <span className="px-2 py-0.5 bg-cyan-500/20 text-cyan-400 text-xs rounded-full">Active</span>
                  )}
                </div>
                {showFilters ? <ChevronUp className="w-5 h-5 text-gray-400" /> : <ChevronDown className="w-5 h-5 text-gray-400" />}
              </button>

              {showFilters && (
                <div className="px-6 pb-6 border-t border-cyan-500/20 pt-4">
                  <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-4 gap-4">
                    {/* Account Filter */}
                    <div>
                      <label className="block text-sm text-cyan-500/70 mb-1">Account</label>
                      <Select value={selectedAccount || '__all__'} onValueChange={(val) => setSelectedAccount(val === '__all__' ? '' : val)}>
                        <SelectTrigger className="w-full px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none">
                          <SelectValue placeholder="All Accounts" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__all__">All Accounts</SelectItem>
                          {accounts.map((acc) => (
                            <SelectItem key={acc.customer_id} value={acc.customer_id}>{acc.account_name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>

                    {/* User Filter */}
                    <div>
                      <label className="block text-sm text-cyan-500/70 mb-1">User</label>
                      <Select value={selectedUser || '__all__'} onValueChange={(val) => setSelectedUser(val === '__all__' ? '' : val)}>
                        <SelectTrigger className="w-full px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none">
                          <SelectValue placeholder="All Users" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__all__">All Users</SelectItem>
                          {changeUsers.map((user) => (
                            <SelectItem key={user} value={user}>{user}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>

                    {/* Change Type Filter */}
                    <div>
                      <label className="block text-sm text-cyan-500/70 mb-1">Change Type</label>
                      <Select value={selectedChangeType || '__all__'} onValueChange={(val) => setSelectedChangeType(val === '__all__' ? '' : val)}>
                        <SelectTrigger className="w-full px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none">
                          <SelectValue placeholder="All Types" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__all__">All Types</SelectItem>
                          {changeTypes.map((type) => (
                            <SelectItem key={type} value={type}>{type}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>

                    {/* Operation Filter */}
                    <div>
                      <label className="block text-sm text-cyan-500/70 mb-1">Operation</label>
                      <Select value={selectedOperation || '__all__'} onValueChange={(val) => setSelectedOperation(val === '__all__' ? '' : val)}>
                        <SelectTrigger className="w-full px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none">
                          <SelectValue placeholder="All Operations" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__all__">All Operations</SelectItem>
                          <SelectItem value="CREATE">Create</SelectItem>
                          <SelectItem value="UPDATE">Update</SelectItem>
                          <SelectItem value="DELETE">Delete</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>

                    {/* Outcome Filter */}
                    <div>
                      <label className="block text-sm text-cyan-500/70 mb-1">Outcome</label>
                      <Select value={selectedOutcome || '__all__'} onValueChange={(val) => setSelectedOutcome(val === '__all__' ? '' : val)}>
                        <SelectTrigger className="w-full px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none">
                          <SelectValue placeholder="All Outcomes" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__all__">All Outcomes</SelectItem>
                          <SelectItem value="positive">Positive</SelectItem>
                          <SelectItem value="negative">Negative</SelectItem>
                          <SelectItem value="neutral">Neutral</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>

                    {/* Start Date */}
                    <div>
                      <label className="block text-sm text-cyan-500/70 mb-1">Start Date</label>
                      <input
                        type="date"
                        value={startDate}
                        onChange={(e) => setStartDate(e.target.value)}
                        className="w-full px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none"
                      />
                    </div>

                    {/* End Date */}
                    <div>
                      <label className="block text-sm text-cyan-500/70 mb-1">End Date</label>
                      <input
                        type="date"
                        value={endDate}
                        onChange={(e) => setEndDate(e.target.value)}
                        className="w-full px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none"
                      />
                    </div>

                    {/* Clear Filters */}
                    <div className="flex items-end">
                      <button
                        onClick={clearFilters}
                        className="px-4 py-2 text-sm text-cyan-400 hover:text-cyan-300 transition-colors"
                      >
                        Clear Filters
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Sort Controls */}
            <div className="flex items-center justify-between mb-4">
              <div className="text-sm text-cyan-500/70">
                Showing {((currentPage - 1) * pageSize) + 1}-{Math.min(currentPage * pageSize, totalChanges)} of {totalChanges} changes
              </div>
              <div className="flex items-center gap-2">
                <span className="text-sm text-cyan-500/70">Sort by:</span>
                <Select value={sortBy} onValueChange={setSortBy}>
                  <SelectTrigger className="px-3 py-1.5 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm focus:border-cyan-500 focus:outline-none">
                    <SelectValue placeholder="Sort by" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="change_date_time">Date</SelectItem>
                    <SelectItem value="user_email">User</SelectItem>
                    <SelectItem value="change_resource_type">Type</SelectItem>
                    <SelectItem value="operation">Operation</SelectItem>
                  </SelectContent>
                </Select>
                <button
                  onClick={() => setSortOrder(sortOrder === 'desc' ? 'asc' : 'desc')}
                  className="p-1.5 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white hover:border-cyan-500/40 transition-colors"
                >
                  {sortOrder === 'desc' ? <ChevronDown className="w-4 h-4" /> : <ChevronUp className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {/* Change Events List */}
            {changesLoading ? (
              <div className="flex items-center justify-center py-20">
                <div className="text-center">
                  <div className="animate-spin rounded-full h-16 w-16 border-b-2 border-cyan-500 mx-auto mb-4"></div>
                  <p className="text-cyan-100 font-medium">Loading change history...</p>
                </div>
              </div>
            ) : changeEvents.length === 0 ? (
              <div className="bg-navy-900/50 backdrop-blur-xl rounded-lg border border-cyan-500/20 p-12 text-center">
                <History className="w-16 h-16 text-cyan-500/30 mx-auto mb-4" />
                <h3 className="text-xl font-semibold text-white mb-2">No changes found</h3>
                <p className="text-cyan-500/70">Try adjusting your filters</p>
              </div>
            ) : (
              <div className="space-y-3">
                {changeEvents.map((change) => (
                  <div
                    key={change.id}
                    className={`bg-navy-900/50 backdrop-blur-xl rounded-lg border ${getOutcomeColor(change.outcome_score)} transition-all duration-300 hover:border-cyan-500/40`}
                  >
                    <div
                      className="p-4 cursor-pointer"
                      onClick={() => setExpandedChange(expandedChange === change.id ? null : change.id)}
                    >
                      <div className="flex items-start justify-between gap-4">
                        <div className="flex items-start gap-3 flex-1 min-w-0">
                          <span className="p-1.5 rounded-lg bg-purple-500/10 text-purple-400 flex-shrink-0">
                            {React.createElement(getChangeTypeIcon(change.change_resource_type), { className: 'w-4 h-4' })}
                          </span>
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2 flex-wrap mb-1">
                              <span className={`px-2 py-0.5 text-xs font-medium rounded border ${getOperationColor(change.operation)}`}>
                                {change.operation}
                              </span>
                              <span className="text-sm font-medium text-white">
                                {change.change_resource_type || 'Unknown Type'}
                              </span>
                              {change.account_name && (
                                <span className="text-sm text-cyan-500/70">• {change.account_name}</span>
                              )}
                            </div>
                            <div className="flex items-center gap-3 text-sm text-cyan-500/70">
                              <span className="flex items-center gap-1">
                                <Calendar className="w-3.5 h-3.5" />
                                {formatDateTime(change.change_date_time)}
                              </span>
                              {change.user_email && (
                                <span className="flex items-center gap-1">
                                  <User className="w-3.5 h-3.5" />
                                  {change.user_email}
                                </span>
                              )}
                              {change.client_type && (
                                <span className="flex items-center gap-1">
                                  <Settings className="w-3.5 h-3.5" />
                                  {change.client_type}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center gap-4 flex-shrink-0">
                          {/* Outcome indicator */}
                          <div className="flex items-center gap-1">
                            {getOutcomeIcon(change.outcome_score)}
                            <span className={`text-sm font-medium ${
                              change.outcome_score === 'positive' ? 'text-green-400' :
                              change.outcome_score === 'negative' ? 'text-red-400' : 'text-gray-400'
                            }`}>
                              {change.outcome_score ? change.outcome_score.charAt(0).toUpperCase() + change.outcome_score.slice(1) : 'Pending'}
                            </span>
                          </div>
                          {expandedChange === change.id ? <ChevronUp className="w-5 h-5 text-gray-400" /> : <ChevronDown className="w-5 h-5 text-gray-400" />}
                        </div>
                      </div>
                    </div>

                    {/* Expanded Details */}
                    {expandedChange === change.id && (
                      <div className="px-4 pb-4 border-t border-cyan-500/10 pt-4">
                        {/* Change Summary - Human readable description */}
                        <div className="mb-4 p-3 bg-navy-800/70 rounded-lg border border-cyan-500/10">
                          <div className="text-base font-medium text-white">
                            {getChangeSummary(change.change_resource_type, change.operation, change.changes, change.change_resource_name, { ad_group_name: change.ad_group_name, campaign_name: change.campaign_name })}
                          </div>
                        </div>

                        {/* Technical Details (collapsible) */}
                        {safeFilterChanges(change.changes).filter(c => shouldShowChange(c)).length > 0 && (
                          <div className="mb-4">
                            <h4 className="text-sm font-medium text-cyan-500/70 mb-2">Technical Details</h4>
                            <div className="space-y-2 text-xs">
                              {safeFilterChanges(change.changes).filter(c => shouldShowChange(c)).map((c, idx) => (
                                <div key={idx} className="flex items-center gap-2 flex-wrap">
                                  <span className="text-cyan-500/50 font-medium">{formatFieldName(c.field)}:</span>
                                  {c.old && <span className="text-red-400/70 line-through">{formatFieldValue(c.field, c.old)}</span>}
                                  {c.old && c.new && <span className="text-gray-500">→</span>}
                                  {c.new && <span className="text-green-400/70">{formatFieldValue(c.field, c.new)}</span>}
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Performance Impact */}
                        {(change.impressions_before !== undefined || change.clicks_before !== undefined) && (
                          <div>
                            <h4 className="text-sm font-medium text-cyan-100 mb-2">Performance Impact (7 days before vs after)</h4>
                            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                              <div className="bg-navy-800/50 rounded-lg p-3">
                                <div className="text-xs text-cyan-500/70 mb-1">Impressions</div>
                                <div className="text-sm text-white">
                                  {change.impressions_before?.toLocaleString() || '-'} → {change.impressions_after?.toLocaleString() || '-'}
                                </div>
                                <div className={`text-xs ${(change.impressions_change_pct || 0) > 0 ? 'text-green-400' : (change.impressions_change_pct || 0) < 0 ? 'text-red-400' : 'text-gray-400'}`}>
                                  {formatPercentChange(change.impressions_change_pct)}
                                </div>
                              </div>
                              <div className="bg-navy-800/50 rounded-lg p-3">
                                <div className="text-xs text-cyan-500/70 mb-1">Clicks</div>
                                <div className="text-sm text-white">
                                  {change.clicks_before?.toLocaleString() || '-'} → {change.clicks_after?.toLocaleString() || '-'}
                                </div>
                                <div className={`text-xs ${(change.clicks_change_pct || 0) > 0 ? 'text-green-400' : (change.clicks_change_pct || 0) < 0 ? 'text-red-400' : 'text-gray-400'}`}>
                                  {formatPercentChange(change.clicks_change_pct)}
                                </div>
                              </div>
                              <div className="bg-navy-800/50 rounded-lg p-3">
                                <div className="text-xs text-cyan-500/70 mb-1">Cost</div>
                                <div className="text-sm text-white">
                                  ${change.cost_before?.toFixed(2) || '-'} → ${change.cost_after?.toFixed(2) || '-'}
                                </div>
                                <div className={`text-xs ${(change.cost_change_pct || 0) < 0 ? 'text-green-400' : (change.cost_change_pct || 0) > 0 ? 'text-red-400' : 'text-gray-400'}`}>
                                  {formatPercentChange(change.cost_change_pct)}
                                </div>
                              </div>
                              <div className="bg-navy-800/50 rounded-lg p-3">
                                <div className="text-xs text-cyan-500/70 mb-1">Conversions</div>
                                <div className="text-sm text-white">
                                  {change.conversions_before?.toFixed(1) || '-'} → {change.conversions_after?.toFixed(1) || '-'}
                                </div>
                                <div className={`text-xs ${(change.conversions_change_pct || 0) > 0 ? 'text-green-400' : (change.conversions_change_pct || 0) < 0 ? 'text-red-400' : 'text-gray-400'}`}>
                                  {formatPercentChange(change.conversions_change_pct)}
                                </div>
                              </div>
                            </div>
                          </div>
                        )}

                        {/* Measure Impact Button */}
                        <div className="mt-4 pt-4 border-t border-cyan-500/10">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              openMeasureModal(change.id);
                            }}
                            className="px-4 py-2 bg-gradient-to-r from-cyan-500 to-blue-600 text-white text-sm font-medium rounded-lg hover:from-cyan-400 hover:to-blue-500 transition-all duration-300 flex items-center gap-2 shadow-lg shadow-cyan-500/20"
                          >
                            <BarChart3 className="w-4 h-4" />
                            Measure Impact
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Pagination Controls */}
            {totalChanges > pageSize && (
              <div className="flex items-center justify-center gap-2 mt-6">
                <button
                  onClick={() => setCurrentPage(1)}
                  disabled={currentPage === 1}
                  className="px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm hover:border-cyan-500/40 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  First
                </button>
                <button
                  onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                  disabled={currentPage === 1}
                  className="px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm hover:border-cyan-500/40 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <ChevronLeft className="w-4 h-4" />
                </button>

                {/* Page numbers */}
                {(() => {
                  const totalPages = Math.ceil(totalChanges / pageSize);
                  const pages: number[] = [];
                  const startPage = Math.max(1, currentPage - 2);
                  const endPage = Math.min(totalPages, currentPage + 2);

                  for (let i = startPage; i <= endPage; i++) {
                    pages.push(i);
                  }

                  return pages.map(page => (
                    <button
                      key={page}
                      onClick={() => setCurrentPage(page)}
                      className={`px-3 py-2 rounded-lg text-sm transition-colors ${
                        page === currentPage
                          ? 'bg-cyan-500 text-white'
                          : 'bg-navy-800/50 border border-cyan-500/20 text-white hover:border-cyan-500/40'
                      }`}
                    >
                      {page}
                    </button>
                  ));
                })()}

                <button
                  onClick={() => setCurrentPage(p => Math.min(Math.ceil(totalChanges / pageSize), p + 1))}
                  disabled={currentPage >= Math.ceil(totalChanges / pageSize)}
                  className="px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm hover:border-cyan-500/40 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <ChevronRight className="w-4 h-4" />
                </button>
                <button
                  onClick={() => setCurrentPage(Math.ceil(totalChanges / pageSize))}
                  disabled={currentPage >= Math.ceil(totalChanges / pageSize)}
                  className="px-3 py-2 bg-navy-800/50 border border-cyan-500/20 rounded-lg text-white text-sm hover:border-cyan-500/40 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Last
                </button>

                <span className="text-sm text-cyan-500/70 ml-4">
                  Page {currentPage} of {Math.ceil(totalChanges / pageSize)}
                </span>
              </div>
            )}
          </>
        )}
      </div>

      {/* Measure Impact Modal */}
      {measureModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          {/* Backdrop */}
          <div
            className="absolute inset-0 bg-black/70 backdrop-blur-sm"
            onClick={closeMeasureModal}
          />

          {/* Modal */}
          <div className="relative bg-navy-900 border border-cyan-500/30 rounded-xl shadow-2xl shadow-cyan-500/20 w-full max-w-4xl max-h-[90vh] overflow-hidden">
            {/* Header */}
            <div className="flex items-center justify-between px-6 py-4 border-b border-cyan-500/20">
              <div>
                <h2 className="text-xl font-bold text-white">Measure Change Impact</h2>
                <p className="text-sm text-cyan-500/70">Analyze performance before and after this change</p>
              </div>
              <button
                onClick={closeMeasureModal}
                className="p-2 hover:bg-navy-800 rounded-lg transition-colors"
              >
                <X className="w-5 h-5 text-gray-400" />
              </button>
            </div>

            {/* Period Selector */}
            <div className="px-6 py-4 border-b border-cyan-500/10 bg-navy-800/30">
              <div className="flex items-center gap-4">
                <span className="text-sm text-cyan-100">Measurement Period:</span>
                <div className="inline-flex gap-2 bg-navy-900/50 rounded-lg p-1">
                  {[7, 30, 90].map((d) => (
                    <button
                      key={d}
                      onClick={() => loadMeasureImpact(d)}
                      disabled={measureLoading}
                      className={`px-4 py-2 rounded-md font-medium transition-all duration-300 text-sm ${
                        measurePeriod === d
                          ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-400/40'
                          : 'text-cyan-100 hover:bg-navy-700/50'
                      }`}
                    >
                      {d} days
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Content */}
            <div className="p-6 overflow-y-auto max-h-[60vh]">
              {measureLoading ? (
                <div className="flex items-center justify-center py-12">
                  <div className="text-center">
                    <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
                    <p className="text-cyan-100">Analyzing impact over {measurePeriod} days...</p>
                  </div>
                </div>
              ) : measureData ? (
                <div className="space-y-6">
                  {/* Change Info */}
                  <div className="bg-navy-800/50 rounded-lg p-4">
                    <div className="flex items-center gap-3 mb-3">
                      <span className="p-1.5 rounded-lg bg-purple-500/10 text-purple-400">
                        {React.createElement(getChangeTypeIcon(measureData.change_type), { className: 'w-4 h-4' })}
                      </span>
                      <div>
                        <div className="font-medium text-white">{measureData.change_type}</div>
                        <div className="text-sm text-cyan-500/70">
                          {measureData.operation} on {formatDate(measureData.change_date)} by {measureData.user_email}
                        </div>
                      </div>
                    </div>
                    {measureData.account_name && (
                      <div className="text-sm text-cyan-400">Account: {measureData.account_name}</div>
                    )}
                  </div>

                  {/* What Changed - Summary */}
                  <div>
                    <h3 className="text-sm font-medium text-cyan-100 mb-3">What Changed</h3>
                    <div className="bg-navy-800/50 rounded-lg p-4">
                      <div className="text-base font-medium text-white mb-3">
                        {getChangeSummary(measureData.change_type, measureData.operation, measureData.changes_made, null)}
                      </div>
                      {safeFilterChanges(measureData.changes_made).filter(c => shouldShowChange(c)).length > 0 && (
                        <div className="border-t border-cyan-500/10 pt-3 mt-3">
                          <div className="text-xs text-cyan-500/50 mb-2">Technical Details:</div>
                          <div className="space-y-1">
                            {safeFilterChanges(measureData.changes_made).filter(c => shouldShowChange(c)).slice(0, 5).map((c, idx) => (
                              <div key={idx} className="flex items-center gap-2 text-xs flex-wrap">
                                <span className="text-cyan-500/50">{formatFieldName(c.field)}:</span>
                                {c.old && <span className="text-red-400/60 line-through">{formatFieldValue(c.field, String(c.old))}</span>}
                                {c.old && c.new && <span className="text-gray-600">→</span>}
                                {c.new && <span className="text-green-400/60">{formatFieldValue(c.field, String(c.new))}</span>}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Metrics Comparison */}
                  <div>
                    <h3 className="text-sm font-medium text-cyan-100 mb-3">
                      Performance Comparison ({measurePeriod} days before vs after)
                    </h3>
                    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                      {['impressions', 'clicks', 'cost', 'conversions', 'ctr', 'cpc'].map((metric) => {
                        const data = measureData.metrics_comparison[metric];
                        if (!data) return null;
                        const isPositiveGood = metric !== 'cost' && metric !== 'cpc' && metric !== 'cost_per_conversion';
                        const isPositive = isPositiveGood ? data.change_pct > 0 : data.change_pct < 0;
                        const isNegative = isPositiveGood ? data.change_pct < 0 : data.change_pct > 0;

                        return (
                          <div key={metric} className="bg-navy-800/50 rounded-lg p-4">
                            <div className="text-xs text-cyan-500/70 mb-1 capitalize">{metric.replace('_', ' ')}</div>
                            <div className="text-lg font-bold text-white mb-1">
                              {metric === 'cost' || metric === 'cpc' || metric === 'cost_per_conversion'
                                ? `$${data.after.toFixed(2)}`
                                : metric === 'ctr'
                                ? `${data.after.toFixed(2)}%`
                                : data.after.toLocaleString()}
                            </div>
                            <div className="flex items-center justify-between">
                              <span className="text-xs text-gray-400">
                                was {metric === 'cost' || metric === 'cpc' || metric === 'cost_per_conversion'
                                  ? `$${data.before.toFixed(2)}`
                                  : metric === 'ctr'
                                  ? `${data.before.toFixed(2)}%`
                                  : data.before.toLocaleString()}
                              </span>
                              <span className={`text-sm font-medium ${
                                isPositive ? 'text-green-400' : isNegative ? 'text-red-400' : 'text-gray-400'
                              }`}>
                                {data.change_pct > 0 ? '+' : ''}{data.change_pct.toFixed(1)}%
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {/* Conversion Breakdown by Type */}
                  {measureData.metrics_comparison?.conversion_breakdown &&
                   typeof measureData.metrics_comparison.conversion_breakdown === 'object' &&
                   Object.keys(measureData.metrics_comparison.conversion_breakdown).length > 0 && (
                    <div>
                      <h3 className="text-sm font-medium text-cyan-100 mb-3">
                        Conversion Breakdown by Type
                      </h3>
                      <div className="bg-navy-800/50 rounded-lg p-4">
                        <div className="space-y-3">
                          {(() => {
                            const breakdown = measureData.metrics_comparison.conversion_breakdown as unknown as Record<string, {before: number; after: number; change: number; category: string}>;
                            return Object.entries(breakdown)
                              .sort((a, b) => Math.abs(b[1].change) - Math.abs(a[1].change))
                              .map(([convName, data]) => {
                                const changeColor = data.change > 0 ? 'text-green-400' : data.change < 0 ? 'text-red-400' : 'text-gray-400';
                                const categoryLabel = data.category?.replace(/_/g, ' ').toLowerCase() || '';
                                return (
                                  <div key={convName} className="flex items-center justify-between py-2 border-b border-cyan-500/10 last:border-0">
                                    <div className="flex-1">
                                      <div className="text-sm font-medium text-white">{convName}</div>
                                      {categoryLabel && (
                                        <div className="text-xs text-cyan-500/50 capitalize">{categoryLabel}</div>
                                      )}
                                    </div>
                                    <div className="flex items-center gap-4 text-right">
                                      <div className="text-xs text-gray-400">
                                        {data.before.toFixed(1)} → {data.after.toFixed(1)}
                                      </div>
                                      <div className={`text-sm font-medium w-20 text-right ${changeColor}`}>
                                        {data.change > 0 ? '+' : ''}{data.change.toFixed(1)}
                                      </div>
                                    </div>
                                  </div>
                                );
                              });
                          })()}
                        </div>
                        <div className="mt-4 pt-3 border-t border-cyan-500/20">
                          <div className="flex items-center justify-between">
                            <span className="text-sm font-medium text-cyan-100">Total Conversions</span>
                            <div className="flex items-center gap-4">
                              <span className="text-sm text-gray-400">
                                {measureData.metrics_comparison.conversions?.before.toFixed(1)} → {measureData.metrics_comparison.conversions?.after.toFixed(1)}
                              </span>
                              <span className={`text-sm font-medium w-20 text-right ${
                                (measureData.metrics_comparison.conversions?.change || 0) > 0 ? 'text-green-400' :
                                (measureData.metrics_comparison.conversions?.change || 0) < 0 ? 'text-red-400' : 'text-gray-400'
                              }`}>
                                {(measureData.metrics_comparison.conversions?.change || 0) > 0 ? '+' : ''}
                                {measureData.metrics_comparison.conversions?.change.toFixed(1)}
                              </span>
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Overall Outcome */}
                  <div className={`rounded-lg p-4 ${
                    measureData.outcome_score === 'positive' ? 'bg-green-500/10 border border-green-500/30' :
                    measureData.outcome_score === 'negative' ? 'bg-red-500/10 border border-red-500/30' :
                    measureData.outcome_score === 'no_data' ? 'bg-gray-500/10 border border-gray-500/30' :
                    'bg-yellow-500/10 border border-yellow-500/30'
                  }`}>
                    <div className="flex items-center gap-3 mb-2">
                      <span className="flex-shrink-0">
                        {measureData.outcome_score === 'positive' ? <CheckCircle className="w-6 h-6 text-green-400" /> :
                         measureData.outcome_score === 'negative' ? <AlertTriangle className="w-6 h-6 text-red-400" /> :
                         measureData.outcome_score === 'no_data' ? <BarChart3 className="w-6 h-6 text-gray-400" /> :
                         <Minus className="w-6 h-6 text-yellow-400" />}
                      </span>
                      <span className={`text-lg font-bold ${
                        measureData.outcome_score === 'positive' ? 'text-green-400' :
                        measureData.outcome_score === 'negative' ? 'text-red-400' :
                        measureData.outcome_score === 'no_data' ? 'text-gray-400' :
                        'text-yellow-400'
                      }`}>
                        {measureData.outcome_score === 'positive' ? 'Positive Impact' :
                         measureData.outcome_score === 'negative' ? 'Negative Impact' :
                         measureData.outcome_score === 'no_data' ? 'Insufficient Data' :
                         'Neutral Impact'}
                      </span>
                    </div>
                  </div>

                  {/* Analysis Text */}
                  <div>
                    <h3 className="text-sm font-medium text-cyan-100 mb-3">Analysis</h3>
                    <div className="bg-navy-800/50 rounded-lg p-4 prose prose-sm prose-invert max-w-none">
                      <div className="text-sm text-cyan-100 whitespace-pre-line">
                        {measureData.analysis.split('**').map((part, idx) =>
                          idx % 2 === 1 ? <strong key={idx}>{part}</strong> : part
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Time Periods */}
                  <div className="grid grid-cols-2 gap-4 text-sm">
                    <div className="bg-navy-800/30 rounded-lg p-3">
                      <div className="text-cyan-500/70 mb-1">Before Period</div>
                      <div className="text-white">{measureData.before_period.start} to {measureData.before_period.end}</div>
                    </div>
                    <div className="bg-navy-800/30 rounded-lg p-3">
                      <div className="text-cyan-500/70 mb-1">After Period</div>
                      <div className="text-white">{measureData.after_period.start} to {measureData.after_period.end}</div>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="text-center py-12 text-cyan-500/70">
                  Unable to load impact data
                </div>
              )}
            </div>

            {/* Footer */}
            <div className="px-6 py-4 border-t border-cyan-500/20 flex justify-end">
              <button
                onClick={closeMeasureModal}
                className="px-4 py-2 bg-navy-800 hover:bg-navy-700 text-cyan-100 rounded-lg transition-colors"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default OutcomesDashboard;
