import { authApi } from './authApi'
import { API_URL } from '../config'
import { apiFetch } from './apiFetch'

const BASE = `${API_URL}/meta-ml`

async function authHeaders(): Promise<Record<string, string>> {
  const token = authApi.getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

// ─── Types ───────────────────────────────────────────────────────────────────

export interface ModelVersion {
  id: number
  version_string: string
  status: string
  is_active: boolean
  metrics: Record<string, unknown> | null
  training_completed_at: string | null
  training_duration_seconds: number | null
  feedback_source: string | null
  notes: string | null
  created_at: string | null
}

export interface ABTest {
  id: number
  test_name: string
  model_type: string
  status: string
  control_version_id: number
  treatment_version_id: number
  treatment_split_pct: number
  primary_metric: string
  started_at: string | null
  ended_at: string | null
  p_value: number | null
  is_statistically_significant: boolean | null
  improvement_pct: number | null
  created_at: string | null
}

export interface ABTestResults {
  test_id: number
  test_name: string
  model_type: string
  status: string
  control: {
    version_id: number
    n_total: number
    n_with_actuals: number
    mae: number | null
    rmse: number | null
    mean_prediction: number | null
    mean_actual: number | null
  }
  treatment: {
    version_id: number
    n_total: number
    n_with_actuals: number
    mae: number | null
    rmse: number | null
    mean_prediction: number | null
    mean_actual: number | null
  }
  improvement_pct: number | null
  p_value: number | null
  is_statistically_significant: boolean | null
  meets_min_sample_size: boolean
  recommendation: string
}

export interface CreateABTestPayload {
  model_type: string
  test_name: string
  control_version_id: number
  treatment_version_id: number
  split_pct?: number
  split_rule?: string
  primary_metric?: string
  min_sample_size?: number
  description?: string
  notes?: string
}

// ─── Versions ────────────────────────────────────────────────────────────────

export const mlVersioningApi = {
  async listVersions(modelType: string, status?: string): Promise<{ versions: ModelVersion[]; count: number }> {
    const headers = await authHeaders()
    const qs = status ? `?status=${status}` : ''
    const res = await apiFetch(`${BASE}/versions/${modelType}${qs}`, { headers })
    if (!res.ok) throw new Error(`Failed to list versions: ${res.status}`)
    return res.json()
  },

  async activateVersion(modelType: string, versionId: number): Promise<{ status: string; version_string: string }> {
    const headers = await authHeaders()
    const res = await apiFetch(`${BASE}/versions/${modelType}/${versionId}/activate`, {
      method: 'POST',
      headers,
    })
    if (!res.ok) throw new Error(`Failed to activate version: ${res.status}`)
    return res.json()
  },

  async compareVersions(versionIdA: number, versionIdB: number): Promise<Record<string, unknown>> {
    const headers = await authHeaders()
    const res = await apiFetch(`${BASE}/versions/compare`, {
      method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ version_id_a: versionIdA, version_id_b: versionIdB }),
    })
    if (!res.ok) throw new Error(`Failed to compare versions: ${res.status}`)
    return res.json()
  },

  // ─── A/B Tests ─────────────────────────────────────────────────────────────

  async listTests(modelType?: string, status?: string): Promise<{ tests: ABTest[]; count: number }> {
    const headers = await authHeaders()
    const params = new URLSearchParams()
    if (modelType) params.set('model_type', modelType)
    if (status) params.set('status', status)
    const qs = params.toString() ? `?${params}` : ''
    const res = await apiFetch(`${BASE}/ab-tests${qs}`, { headers })
    if (!res.ok) throw new Error(`Failed to list A/B tests: ${res.status}`)
    return res.json()
  },

  async createTest(payload: CreateABTestPayload): Promise<{ test_id: number; status: string }> {
    const headers = await authHeaders()
    const res = await apiFetch(`${BASE}/ab-tests`, {
      method: 'POST',
      headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!res.ok) throw new Error(`Failed to create A/B test: ${res.status}`)
    return res.json()
  },

  async startTest(testId: number): Promise<{ test_id: number; status: string }> {
    const headers = await authHeaders()
    const res = await apiFetch(`${BASE}/ab-tests/${testId}/start`, { method: 'POST', headers })
    if (!res.ok) throw new Error(`Failed to start test: ${res.status}`)
    return res.json()
  },

  async stopTest(testId: number): Promise<{ test_id: number; status: string }> {
    const headers = await authHeaders()
    const res = await apiFetch(`${BASE}/ab-tests/${testId}/stop`, { method: 'POST', headers })
    if (!res.ok) throw new Error(`Failed to stop test: ${res.status}`)
    return res.json()
  },

  async cancelTest(testId: number): Promise<{ test_id: number; status: string }> {
    const headers = await authHeaders()
    const res = await apiFetch(`${BASE}/ab-tests/${testId}/cancel`, { method: 'POST', headers })
    if (!res.ok) throw new Error(`Failed to cancel test: ${res.status}`)
    return res.json()
  },

  async getTestResults(testId: number): Promise<ABTestResults> {
    const headers = await authHeaders()
    const res = await apiFetch(`${BASE}/ab-tests/${testId}/results`, { headers })
    if (!res.ok) throw new Error(`Failed to get test results: ${res.status}`)
    return res.json()
  },
}
