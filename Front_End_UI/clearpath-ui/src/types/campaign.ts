/**
 * Campaign Detail Types
 * TypeScript interfaces matching the backend CampaignDetailResponse models
 */

export interface CampaignInfo {
  campaign_id: number
  campaign_name: string
  status: string
  campaign_type: string | null
  budget_amount: number | null
  bid_strategy_type: string | null
  start_date: string | null
  optimization_score: number | null
  serving_status: string | null
  advertising_channel_type: string | null
  target_roas: number | null
}

export interface CampaignKPIs {
  total_spend: number
  total_conversions: number
  total_clicks: number
  total_impressions: number
  avg_ctr: number
  avg_cpc: number
  avg_quality_score: number
  conversion_rate: number
  cost_per_conversion: number
  roas: number
  lead_count: number
  vob_count: number
  admission_count: number
  admission_rate: number
}

export interface KeywordPerformanceDetail {
  keyword_text: string
  match_type: string
  quality_score: number | null
  impressions: number
  clicks: number
  ctr: number
  conversions: number
  cost_per_conversion: number
  status: string
}

export interface MatchTypeMetrics {
  keyword_count: number
  total_conversions: number
  avg_ctr: number
  avg_cost_per_conversion: number
}

export interface KeywordAnalysis {
  total_keywords: number
  avg_quality_score: number
  top_performers: KeywordPerformanceDetail[]
  low_quality_keywords: KeywordPerformanceDetail[]
  quality_score_distribution: Record<string, number>
  match_type_breakdown: Record<string, MatchTypeMetrics>
}

export interface AdGroupPerformanceDetail {
  ad_group_id: number
  ad_group_name: string
  status: string
  impressions: number
  clicks: number
  ctr: number
  conversions: number
  cost: number
  cost_per_conversion: number
  roas: number
}

export interface AdGroupAnalysis {
  total_ad_groups: number
  top_performers: AdGroupPerformanceDetail[]
  low_performers: AdGroupPerformanceDetail[]
}

export interface LocationMetric {
  city: string
  state: string
  call_count: number
}

export interface HourlyCallMetric {
  hour: number
  call_count: number
  avg_duration: number
}

export interface CallSummary {
  call_id: number
  call_datetime: string
  duration_seconds: number
  outcome: string | null
  caller_gender: string | null
  caller_age: number | null
  transcript_preview: string | null
}

export interface CallDemographics {
  age_distribution: Record<string, number>
  gender_distribution: Record<string, number>
  top_locations: LocationMetric[]
}

export interface CallAnalysis {
  total_calls: number
  avg_duration_seconds: number
  outcome_breakdown: Record<string, number>
  demographics: CallDemographics
  hourly_distribution: HourlyCallMetric[]
  recent_calls: CallSummary[]
}

export interface LeadFunnelMetrics {
  impressions: number
  clicks: number
  leads: number
  vob_verified: number
  admissions: number
  impression_to_click_rate: number
  click_to_lead_rate: number
  lead_to_vob_rate: number
  vob_to_admission_rate: number
  overall_conversion_rate: number
}

export interface CampaignTimeSeriesPoint {
  date: string
  impressions: number
  clicks: number
  conversions: number
  cost: number
  cpc: number
  leads: number
  vob: number
  admissions: number
}

export interface OptimizationRecommendation {
  category: string
  priority: 'high' | 'medium' | 'low'
  title: string
  description: string
  expected_impact: string
  action_items: string[]
}

export interface CampaignDetailResponse {
  campaign_info: CampaignInfo
  kpis: CampaignKPIs
  keywords: KeywordAnalysis
  ad_groups: AdGroupAnalysis
  calls: CallAnalysis
  lead_funnel: LeadFunnelMetrics
  time_series: CampaignTimeSeriesPoint[]
  recommendations: OptimizationRecommendation[]
}
