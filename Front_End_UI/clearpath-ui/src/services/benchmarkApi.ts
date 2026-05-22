/**
 * Typed wrapper for the cross-facility benchmark endpoint (Epic 12 Phase 5.1).
 *
 * Backend: app/routes/benchmark_api.py — GET /benchmark/facilities
 * Service: app/services/benchmark_service.py
 */
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'


export type BenchmarkMetric =
  | 'spend'
  | 'leads'
  | 'cpl'
  | 'admit_rate'
  | 'conversion_rate'

export interface BenchmarkMetricCell {
  value: number | null
  rank: number | null
  percentile: number | null
  winner: boolean
}

export interface BenchmarkFacility {
  id: string
  name: string
  slug: string
  is_active: boolean
  is_default: boolean
  metrics: Record<BenchmarkMetric, BenchmarkMetricCell>
  delta_vs_org_total: Record<BenchmarkMetric, number | null>
}

export interface BenchmarkAlert {
  facility_id: string
  facility_name: string
  metric: BenchmarkMetric
  z_score: number
  severity: 'warn' | 'info'
  message: string
}

export interface BenchmarkResponse {
  date_range: { start: string; end: string }
  facilities: BenchmarkFacility[]
  org_aggregate: Record<BenchmarkMetric, number | null>
  alerts: BenchmarkAlert[]
  supported_metrics: BenchmarkMetric[]
  metrics_returned: BenchmarkMetric[]
}

export interface BenchmarkParams {
  start_date: string  // YYYY-MM-DD
  end_date: string
  metrics?: BenchmarkMetric[]
}

export async function fetchFacilityBenchmark(
  params: BenchmarkParams,
): Promise<BenchmarkResponse> {
  const qs = new URLSearchParams({
    start_date: params.start_date,
    end_date: params.end_date,
  })
  if (params.metrics?.length) {
    qs.set('metrics', params.metrics.join(','))
  }
  const response = await apiFetch(`${API_URL}/benchmark/facilities?${qs}`)
  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Benchmark load failed' }))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Benchmark load failed')
  }
  return response.json()
}
