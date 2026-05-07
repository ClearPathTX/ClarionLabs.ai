import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Phone, Copy, Check, RefreshCw, Plus, Trash2, GripVertical, Play,
  AlertCircle, CheckCircle2, Clock, Loader2, ChevronDown, ChevronUp,
  Search, X, Zap, ArrowRight, ArrowLeft, Shield,
} from 'lucide-react'
import { saasApi } from '../../services/saasApi'
import type {
  CTMWebhookConfig,
  CTMTrackingNumber,
  CTMTrackingNumberInput,
  CTMRoutingRule,
  CTMRoutingRuleInput,
  CTMDiscoveredNumber,
} from '../../services/saasApi'

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function timeAgo(isoStr: string | null): string {
  if (!isoStr) return 'Never'
  const ms = Date.now() - new Date(isoStr).getTime()
  const secs = Math.floor(ms / 1000)
  if (secs < 60) return `${secs}s ago`
  const mins = Math.floor(secs / 60)
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  return `${Math.floor(hrs / 24)}d ago`
}

function StatusBadge({ config }: { config: CTMWebhookConfig }) {
  if (!config.enabled) {
    return (
      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-(--surface-raised) text-(--ink-mute)">
        <span className="w-2 h-2 rounded-full bg-(--ink-mute)" /> Not configured
      </span>
    )
  }
  if (config.last_webhook_status === 'ok') {
    return (
      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400">
        <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" /> Connected &middot; {timeAgo(config.last_webhook_at)}
      </span>
    )
  }
  if (config.last_webhook_status === 'signature_failed') {
    return (
      <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-red-500/10 text-red-400">
        <span className="w-2 h-2 rounded-full bg-red-400" /> Signature Failed
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-400">
      <span className="w-2 h-2 rounded-full bg-amber-400" /> Configured &middot; No webhooks yet
    </span>
  )
}

// ---------------------------------------------------------------------------
// Section wrapper (matches MappingSection pattern)
// ---------------------------------------------------------------------------

function Section({
  icon: Icon,
  title,
  description,
  badge,
  isOpen,
  onToggle,
  children,
}: {
  icon: React.ComponentType<{ className?: string }>
  title: string
  description: string
  badge?: React.ReactNode
  isOpen: boolean
  onToggle: () => void
  children: React.ReactNode
}) {
  return (
    <div className="bg-(--surface) rounded-3xl backdrop-blur-sm overflow-hidden">
      <button
        type="button"
        onClick={onToggle}
        className="w-full flex items-center justify-between p-6 hover:bg-(--surface-raised)/50 transition-colors"
      >
        <div className="flex items-center gap-3">
          <div className="w-12 h-12 rounded-2xl bg-(--accent-soft) flex items-center justify-center">
            <Icon className="w-6 h-6 text-(--accent)" />
          </div>
          <div className="text-left">
            <div className="flex items-center gap-3">
              <h3 className="text-lg font-semibold text-(--ink)">{title}</h3>
              {badge}
            </div>
            <p className="text-sm text-(--ink-mute)">{description}</p>
          </div>
        </div>
        {isOpen ? <ChevronUp className="w-5 h-5 text-(--ink-mute)" /> : <ChevronDown className="w-5 h-5 text-(--ink-mute)" />}
      </button>
      {isOpen && <div className="px-6 pb-6 border-t border-(--line)/30">{children}</div>}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main Panel
// ---------------------------------------------------------------------------

export function CTMIntegrationPanel() {
  // ── State ─────────────────────────────────────────────────────────────
  const [config, setConfig] = useState<CTMWebhookConfig | null>(null)
  const [trackingNumbers, setTrackingNumbers] = useState<CTMTrackingNumber[]>([])
  const [routingRules, setRoutingRules] = useState<CTMRoutingRule[]>([])
  const [loading, setLoading] = useState(true)

  // Section open state
  const [openSections, setOpenSections] = useState({ webhook: true, tracking: false, routing: false })
  const toggle = (s: keyof typeof openSections) => setOpenSections(prev => ({ ...prev, [s]: !prev[s] }))

  // Webhook section state
  const [ctmAccountId, setCtmAccountId] = useState('')
  const [shownSecret, setShownSecret] = useState<string | null>(null)
  const [copied, setCopied] = useState<string | null>(null)
  const [enabling, setEnabling] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<{ ok: boolean; msg: string } | null>(null)
  const [regenerating, setRegenerating] = useState(false)
  const [showRegenerateConfirm, setShowRegenerateConfirm] = useState(false)

  // Tracking numbers state
  const [discoveredNumbers, setDiscoveredNumbers] = useState<CTMDiscoveredNumber[]>([])
  const [discovering, setDiscovering] = useState(false)
  const [editingNumber, setEditingNumber] = useState<Partial<CTMTrackingNumberInput> & { id?: string } | null>(null)
  const [savingNumber, setSavingNumber] = useState(false)

  // Routing rules state
  const [editingRule, setEditingRule] = useState<Partial<CTMRoutingRuleInput> & { id?: string } | null>(null)
  const [savingRule, setSavingRule] = useState(false)
  const [testingRule, setTestingRule] = useState(false)
  const [ruleTestResult, setRuleTestResult] = useState<{ matched_rule: string | null; assigned_to: string | null } | null>(null)

  const [error, setError] = useState<string | null>(null)

  // ── Data Loading ──────────────────────────────────────────────────────
  const loadAll = useCallback(async () => {
    setLoading(true)
    try {
      const [cfg, nums, rules] = await Promise.all([
        saasApi.getCTMWebhookConfig(),
        saasApi.getCTMTrackingNumbers(),
        saasApi.getCTMRoutingRules(),
      ])
      setConfig(cfg)
      setTrackingNumbers(nums)
      setRoutingRules(rules)
      if (cfg.ctm_account_id) setCtmAccountId(cfg.ctm_account_id)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load CTM config')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { loadAll() }, [loadAll])

  // ── Clipboard ─────────────────────────────────────────────────────────
  const copyToClipboard = (text: string, label: string) => {
    navigator.clipboard.writeText(text)
    setCopied(label)
    setTimeout(() => setCopied(null), 2000)
  }

  // ── Webhook Actions ───────────────────────────────────────────────────
  const handleEnable = async () => {
    if (!ctmAccountId.trim()) return
    setEnabling(true)
    setError(null)
    try {
      const result = await saasApi.enableCTMWebhook(ctmAccountId.trim())
      setShownSecret(result.signing_secret)
      await loadAll()
      setOpenSections(prev => ({ ...prev, tracking: true }))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to enable webhook')
    } finally {
      setEnabling(false)
    }
  }

  const handleRegenerate = async () => {
    setRegenerating(true)
    setShowRegenerateConfirm(false)
    try {
      const result = await saasApi.regenerateCTMSecret()
      setShownSecret(result.signing_secret)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to regenerate secret')
    } finally {
      setRegenerating(false)
    }
  }

  const handleTest = async () => {
    setTesting(true)
    setTestResult(null)
    try {
      const result = await saasApi.testCTMWebhook()
      setTestResult({
        ok: result.status === 'ok' && result.response_code === 200,
        msg: result.status === 'ok' ? 'Webhook verified successfully' : (result.message || 'Test failed'),
      })
      await loadAll()
    } catch (e) {
      setTestResult({ ok: false, msg: e instanceof Error ? e.message : 'Test failed' })
    } finally {
      setTesting(false)
    }
  }

  const handleDisable = async () => {
    try {
      await saasApi.disableCTMWebhook()
      await loadAll()
      setShownSecret(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to disable')
    }
  }

  // ── Tracking Number Actions ───────────────────────────────────────────
  const handleDiscover = async () => {
    setDiscovering(true)
    try {
      const nums = await saasApi.discoverCTMTrackingNumbers()
      setDiscoveredNumbers(nums)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Discovery failed')
    } finally {
      setDiscovering(false)
    }
  }

  const handleSaveNumber = async () => {
    if (!editingNumber?.ctm_tracking_number_id || !editingNumber?.phone_number || !editingNumber?.source_label) return
    setSavingNumber(true)
    try {
      const input: CTMTrackingNumberInput = {
        ctm_tracking_number_id: editingNumber.ctm_tracking_number_id,
        phone_number: editingNumber.phone_number,
        source_label: editingNumber.source_label,
        campaign_label: editingNumber.campaign_label,
        facility_id: editingNumber.facility_id,
        is_active: editingNumber.is_active ?? true,
      }
      if (editingNumber.id) {
        await saasApi.updateCTMTrackingNumber(editingNumber.id, input)
      } else {
        await saasApi.saveCTMTrackingNumber(input)
      }
      setEditingNumber(null)
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save')
    } finally {
      setSavingNumber(false)
    }
  }

  const handleDeleteNumber = async (id: string) => {
    try {
      await saasApi.deleteCTMTrackingNumber(id)
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to delete')
    }
  }

  // ── Routing Rule Actions ──────────────────────────────────────────────
  const handleSaveRule = async () => {
    if (!editingRule?.name || !editingRule?.match_type || !editingRule?.assignment_type) return
    setSavingRule(true)
    try {
      const input: CTMRoutingRuleInput = {
        name: editingRule.name,
        match_type: editingRule.match_type,
        match_value: editingRule.match_value,
        assignment_type: editingRule.assignment_type,
        assignment_target: editingRule.assignment_target,
        is_active: editingRule.is_active ?? true,
      }
      if (editingRule.id) {
        await saasApi.updateCTMRoutingRule(editingRule.id, input)
      } else {
        await saasApi.createCTMRoutingRule(input)
      }
      setEditingRule(null)
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save rule')
    } finally {
      setSavingRule(false)
    }
  }

  const handleDeleteRule = async (id: string) => {
    try {
      await saasApi.deleteCTMRoutingRule(id)
      await loadAll()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to delete rule')
    }
  }

  const handleTestRule = async () => {
    setTestingRule(true)
    setRuleTestResult(null)
    try {
      const result = await saasApi.testCTMRoutingRule({})
      setRuleTestResult(result)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Rule test failed')
    } finally {
      setTestingRule(false)
    }
  }

  // ── Render ────────────────────────────────────────────────────────────

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="w-8 h-8 animate-spin text-(--accent)" />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {error && (
        <div className="flex items-center gap-2 p-3 rounded-xl bg-red-500/10 text-red-400 text-sm">
          <AlertCircle className="w-4 h-4 shrink-0" />
          {error}
          <button onClick={() => setError(null)} className="ml-auto"><X className="w-4 h-4" /></button>
        </div>
      )}

      {/* ═══════════════ Section 1: Real-Time Lead Capture ═══════════════ */}
      <Section
        icon={Zap}
        title="Real-Time Lead Capture"
        description="Receive CTM calls and forms as CRM leads instantly"
        badge={config ? <StatusBadge config={config} /> : undefined}
        isOpen={openSections.webhook}
        onToggle={() => toggle('webhook')}
      >
        <div className="pt-5 space-y-5">
          {/* Webhook URL */}
          <div>
            <label className="block text-xs font-semibold tracking-wide uppercase text-(--ink-mute) mb-1.5">
              Webhook URL
            </label>
            <div className="flex items-center gap-2">
              <code className="flex-1 px-3 py-2 rounded-xl bg-(--surface-raised) text-sm font-mono text-(--ink) truncate">
                {config?.webhook_url || 'https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook'}
              </code>
              <button
                onClick={() => copyToClipboard(config?.webhook_url || 'https://api.clarionlabs.ai/crm/ctm-lead-sync/webhook', 'url')}
                className="p-2 rounded-xl hover:bg-(--surface-raised) transition-colors"
              >
                {copied === 'url' ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4 text-(--ink-mute)" />}
              </button>
            </div>
          </div>

          {/* CTM Account ID + Enable */}
          {!config?.enabled && (
            <div className="space-y-3">
              <div>
                <label className="block text-xs font-semibold tracking-wide uppercase text-(--ink-mute) mb-1.5">
                  CTM Account ID
                </label>
                <input
                  type="text"
                  value={ctmAccountId}
                  onChange={e => setCtmAccountId(e.target.value)}
                  placeholder="e.g. 389954"
                  className="w-full px-3 py-2 rounded-xl bg-(--surface-raised) border border-(--line)/30 text-(--ink) text-sm focus:outline-none focus:ring-2 focus:ring-(--accent)/50"
                />
              </div>
              <button
                onClick={handleEnable}
                disabled={enabling || !ctmAccountId.trim()}
                className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--accent) text-(--ink) text-sm font-semibold hover:brightness-110 disabled:opacity-50 transition"
              >
                {enabling ? <Loader2 className="w-4 h-4 animate-spin" /> : <Shield className="w-4 h-4" />}
                Enable Webhook
              </button>
            </div>
          )}

          {/* Signing Secret (shown once) */}
          {shownSecret && (
            <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/20 space-y-2">
              <div className="flex items-center gap-2 text-amber-400 text-xs font-semibold">
                <AlertCircle className="w-4 h-4" /> Signing Secret — copy now, it won't be shown again
              </div>
              <div className="flex items-center gap-2">
                <code className="flex-1 px-3 py-2 rounded-lg bg-(--bg)/50 text-sm font-mono text-(--ink) break-all">
                  {shownSecret}
                </code>
                <button
                  onClick={() => copyToClipboard(shownSecret, 'secret')}
                  className="p-2 rounded-lg hover:bg-(--surface-raised) transition-colors shrink-0"
                >
                  {copied === 'secret' ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4 text-(--ink-mute)" />}
                </button>
              </div>
            </div>
          )}

          {/* Status + Actions (when enabled) */}
          {config?.enabled && (
            <div className="space-y-4">
              {/* Health row */}
              <div className="grid grid-cols-3 gap-3">
                <div className="p-3 rounded-xl bg-(--surface-raised)">
                  <div className="text-xs text-(--ink-mute) mb-0.5">Today</div>
                  <div className="text-lg font-bold text-(--ink)">{config.webhooks_received_today}</div>
                  <div className="text-xs text-(--ink-mute)">webhooks</div>
                </div>
                <div className="p-3 rounded-xl bg-(--surface-raised)">
                  <div className="text-xs text-(--ink-mute) mb-0.5">Last Received</div>
                  <div className="text-sm font-semibold text-(--ink)">{timeAgo(config.last_webhook_at)}</div>
                </div>
                <div className="p-3 rounded-xl bg-(--surface-raised)">
                  <div className="text-xs text-(--ink-mute) mb-0.5">Account ID</div>
                  <div className="text-sm font-mono text-(--ink)">{config.ctm_account_id}</div>
                </div>
              </div>

              {/* Action buttons */}
              <div className="flex items-center gap-3 flex-wrap">
                <button
                  onClick={handleTest}
                  disabled={testing}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--accent) text-(--ink) text-sm font-semibold hover:brightness-110 disabled:opacity-50 transition"
                >
                  {testing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                  Test Webhook
                </button>
                <button
                  onClick={() => setShowRegenerateConfirm(true)}
                  disabled={regenerating}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--surface-raised) text-(--ink) text-sm font-medium hover:bg-(--line)/30 transition"
                >
                  <RefreshCw className={`w-4 h-4 ${regenerating ? 'animate-spin' : ''}`} />
                  Regenerate Secret
                </button>
                <button
                  onClick={handleDisable}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl text-red-400 text-sm font-medium hover:bg-red-500/10 transition ml-auto"
                >
                  Disable
                </button>
              </div>

              {/* Test result */}
              {testResult && (
                <div className={`flex items-center gap-2 p-3 rounded-xl text-sm ${testResult.ok ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'}`}>
                  {testResult.ok ? <CheckCircle2 className="w-4 h-4" /> : <AlertCircle className="w-4 h-4" />}
                  {testResult.msg}
                </div>
              )}

              {/* Regenerate confirm */}
              {showRegenerateConfirm && (
                <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/20 space-y-3">
                  <p className="text-sm text-amber-400">
                    Regenerating will invalidate the current secret. You'll need to update the secret in CTM's webhook settings.
                  </p>
                  <div className="flex gap-2">
                    <button onClick={handleRegenerate} className="px-4 py-2 rounded-xl bg-amber-500 text-black text-sm font-semibold hover:brightness-110">
                      Confirm Regenerate
                    </button>
                    <button onClick={() => setShowRegenerateConfirm(false)} className="px-4 py-2 rounded-xl bg-(--surface-raised) text-(--ink) text-sm">
                      Cancel
                    </button>
                  </div>
                </div>
              )}

              {/* Setup instructions */}
              <div className="p-4 rounded-xl bg-(--surface-raised)/50 border border-(--line)/20 text-sm text-(--ink-mute) space-y-2">
                <div className="font-semibold text-(--ink)">Setup in CTM Dashboard</div>
                <ol className="list-decimal list-inside space-y-1">
                  <li>Go to <strong>Settings &rarr; Integrations &rarr; Webhooks</strong></li>
                  <li>Create 4 webhooks pointing to the URL above:
                    <ul className="list-disc list-inside ml-4 mt-1 space-y-0.5">
                      <li>Call Started / Received</li>
                      <li>Call Completed</li>
                      <li>Post-Processing Complete</li>
                      <li>Form Submission / SMS Received</li>
                    </ul>
                  </li>
                  <li>Paste the signing secret into each webhook's authentication field</li>
                  <li>Click "Test Webhook" above to verify</li>
                </ol>
              </div>
            </div>
          )}
        </div>
      </Section>

      {/* ═══════════════ Section 2: Tracking Numbers ═══════════════ */}
      <Section
        icon={Phone}
        title="Tracking Number Management"
        description="Map CTM tracking numbers to sources, campaigns, and facilities"
        badge={
          trackingNumbers.length > 0 ? (
            <span className="text-xs font-medium text-(--ink-mute) bg-(--surface-raised) px-2 py-0.5 rounded-full">
              {trackingNumbers.length} mapped
            </span>
          ) : undefined
        }
        isOpen={openSections.tracking}
        onToggle={() => toggle('tracking')}
      >
        <div className="pt-5 space-y-4">
          {/* Discover + Add buttons */}
          <div className="flex items-center gap-3">
            <button
              onClick={handleDiscover}
              disabled={discovering}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--accent) text-(--ink) text-sm font-semibold hover:brightness-110 disabled:opacity-50 transition"
            >
              {discovering ? <Loader2 className="w-4 h-4 animate-spin" /> : <Search className="w-4 h-4" />}
              Discover from CTM
            </button>
            <button
              onClick={() => setEditingNumber({ ctm_tracking_number_id: '', phone_number: '', source_label: '', is_active: true })}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--surface-raised) text-(--ink) text-sm font-medium hover:bg-(--line)/30 transition"
            >
              <Plus className="w-4 h-4" /> Add Manually
            </button>
          </div>

          {/* Discovered numbers */}
          {discoveredNumbers.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-semibold tracking-wide uppercase text-(--ink-mute)">Discovered Numbers</div>
              <div className="space-y-1.5">
                {discoveredNumbers.filter(n => !n.already_mapped).map(n => (
                  <div key={n.ctm_tracking_number_id} className="flex items-center justify-between p-3 rounded-xl bg-(--surface-raised)/50">
                    <div>
                      <span className="font-mono text-sm text-(--ink)">{n.phone_number}</span>
                      <span className="text-xs text-(--ink-mute) ml-2">{n.name || n.source}</span>
                    </div>
                    <button
                      onClick={() => setEditingNumber({
                        ctm_tracking_number_id: n.ctm_tracking_number_id,
                        phone_number: n.phone_number,
                        source_label: n.source || n.name || '',
                        is_active: true,
                      })}
                      className="flex items-center gap-1 px-3 py-1.5 rounded-lg bg-(--accent)/20 text-(--accent) text-xs font-semibold hover:bg-(--accent)/30 transition"
                    >
                      <ArrowRight className="w-3 h-3" /> Map
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Edit/Add form */}
          {editingNumber && (
            <div className="p-4 rounded-xl bg-(--surface-raised) border border-(--line)/30 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Tracking Number ID</label>
                  <input
                    type="text"
                    value={editingNumber.ctm_tracking_number_id || ''}
                    onChange={e => setEditingNumber({ ...editingNumber, ctm_tracking_number_id: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                    placeholder="CTM number ID"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Phone Number</label>
                  <input
                    type="text"
                    value={editingNumber.phone_number || ''}
                    onChange={e => setEditingNumber({ ...editingNumber, phone_number: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                    placeholder="+15551234567"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Source Label</label>
                  <input
                    type="text"
                    value={editingNumber.source_label || ''}
                    onChange={e => setEditingNumber({ ...editingNumber, source_label: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                    placeholder="e.g. Google Ads - Brand"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Campaign Label</label>
                  <input
                    type="text"
                    value={editingNumber.campaign_label || ''}
                    onChange={e => setEditingNumber({ ...editingNumber, campaign_label: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                    placeholder="Optional"
                  />
                </div>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleSaveNumber}
                  disabled={savingNumber}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--accent) text-(--ink) text-sm font-semibold hover:brightness-110 disabled:opacity-50"
                >
                  {savingNumber ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                  Save
                </button>
                <button
                  onClick={() => setEditingNumber(null)}
                  className="px-4 py-2 rounded-xl text-(--ink-mute) text-sm hover:bg-(--surface-raised) transition"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {/* Existing mappings table */}
          {trackingNumbers.length > 0 && (
            <div className="overflow-hidden rounded-xl border border-(--line)/20">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-(--surface-raised)/50 text-xs font-semibold tracking-wide uppercase text-(--ink-mute)">
                    <th className="text-left px-4 py-2.5">Phone</th>
                    <th className="text-left px-4 py-2.5">Source</th>
                    <th className="text-left px-4 py-2.5">Campaign</th>
                    <th className="text-center px-4 py-2.5">Active</th>
                    <th className="text-right px-4 py-2.5">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-(--line)/10">
                  {trackingNumbers.map(n => (
                    <tr key={n.id} className="hover:bg-(--surface-raised)/30 transition-colors">
                      <td className="px-4 py-2.5 font-mono">{n.phone_number}</td>
                      <td className="px-4 py-2.5">{n.source_label}</td>
                      <td className="px-4 py-2.5 text-(--ink-mute)">{n.campaign_label || '—'}</td>
                      <td className="px-4 py-2.5 text-center">
                        {n.is_active ? (
                          <span className="inline-block w-2 h-2 rounded-full bg-emerald-400" />
                        ) : (
                          <span className="inline-block w-2 h-2 rounded-full bg-(--ink-mute)" />
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-right space-x-1">
                        <button
                          onClick={() => setEditingNumber({ ...n })}
                          className="p-1.5 rounded-lg hover:bg-(--surface-raised) transition-colors text-(--ink-mute) hover:text-(--ink)"
                        >
                          <RefreshCw className="w-3.5 h-3.5" />
                        </button>
                        <button
                          onClick={() => handleDeleteNumber(n.id)}
                          className="p-1.5 rounded-lg hover:bg-red-500/10 transition-colors text-(--ink-mute) hover:text-red-400"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {trackingNumbers.length === 0 && !editingNumber && (
            <p className="text-sm text-(--ink-mute) text-center py-6">
              No tracking numbers mapped yet. Discover from CTM or add manually.
            </p>
          )}
        </div>
      </Section>

      {/* ═══════════════ Section 3: Lead Routing Rules ═══════════════ */}
      <Section
        icon={ArrowRight}
        title="Lead Routing Rules"
        description="Assign incoming CTM leads to the right rep or queue"
        badge={
          routingRules.length > 0 ? (
            <span className="text-xs font-medium text-(--ink-mute) bg-(--surface-raised) px-2 py-0.5 rounded-full">
              {routingRules.length} rules
            </span>
          ) : undefined
        }
        isOpen={openSections.routing}
        onToggle={() => toggle('routing')}
      >
        <div className="pt-5 space-y-4">
          {/* Add rule button */}
          <div className="flex items-center gap-3">
            <button
              onClick={() => setEditingRule({ name: '', match_type: 'tracking_number', assignment_type: 'round_robin', is_active: true })}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--accent) text-(--ink) text-sm font-semibold hover:brightness-110 transition"
            >
              <Plus className="w-4 h-4" /> Add Rule
            </button>
            <button
              onClick={handleTestRule}
              disabled={testingRule}
              className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--surface-raised) text-(--ink) text-sm font-medium hover:bg-(--line)/30 transition"
            >
              {testingRule ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
              Test Rules
            </button>
          </div>

          {/* Rule test result */}
          {ruleTestResult && (
            <div className="p-3 rounded-xl bg-(--surface-raised) text-sm">
              <span className="text-(--ink-mute)">Matched:</span>{' '}
              <span className="text-(--ink) font-semibold">{ruleTestResult.matched_rule || 'None'}</span>
              {ruleTestResult.assigned_to && (
                <>
                  <span className="text-(--ink-mute) mx-2">&rarr;</span>
                  <span className="text-(--ink)">User {ruleTestResult.assigned_to}</span>
                </>
              )}
            </div>
          )}

          {/* Edit/Add rule form */}
          {editingRule && (
            <div className="p-4 rounded-xl bg-(--surface-raised) border border-(--line)/30 space-y-3">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Rule Name</label>
                  <input
                    type="text"
                    value={editingRule.name || ''}
                    onChange={e => setEditingRule({ ...editingRule, name: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                    placeholder="e.g. Brand Calls to Senior Rep"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Match Type</label>
                  <select
                    value={editingRule.match_type || 'any'}
                    onChange={e => setEditingRule({ ...editingRule, match_type: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                  >
                    <option value="tracking_number">Tracking Number</option>
                    <option value="source">Source</option>
                    <option value="facility">Facility</option>
                    <option value="time_of_day">Time of Day</option>
                    <option value="any">Any (Catch-all)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Match Value</label>
                  <input
                    type="text"
                    value={editingRule.match_value || ''}
                    onChange={e => setEditingRule({ ...editingRule, match_value: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                    placeholder={editingRule.match_type === 'time_of_day' ? '18:00-08:00' : 'Match value'}
                    disabled={editingRule.match_type === 'any'}
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">Assignment</label>
                  <select
                    value={editingRule.assignment_type || 'round_robin'}
                    onChange={e => setEditingRule({ ...editingRule, assignment_type: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                  >
                    <option value="round_robin">Round Robin</option>
                    <option value="specific_user">Specific User</option>
                    <option value="unassigned">Leave Unassigned</option>
                  </select>
                </div>
              </div>
              {editingRule.assignment_type === 'specific_user' && (
                <div>
                  <label className="block text-xs font-semibold text-(--ink-mute) mb-1">User ID</label>
                  <input
                    type="text"
                    value={editingRule.assignment_target || ''}
                    onChange={e => setEditingRule({ ...editingRule, assignment_target: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg bg-(--bg) border border-(--line)/30 text-sm text-(--ink)"
                    placeholder="User ID to assign to"
                  />
                </div>
              )}
              <div className="flex items-center gap-2">
                <button
                  onClick={handleSaveRule}
                  disabled={savingRule}
                  className="flex items-center gap-2 px-4 py-2 rounded-xl bg-(--accent) text-(--ink) text-sm font-semibold hover:brightness-110 disabled:opacity-50"
                >
                  {savingRule ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                  Save Rule
                </button>
                <button
                  onClick={() => setEditingRule(null)}
                  className="px-4 py-2 rounded-xl text-(--ink-mute) text-sm hover:bg-(--surface-raised) transition"
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          {/* Rules list */}
          {routingRules.length > 0 && (
            <div className="space-y-2">
              {routingRules.map((rule, i) => (
                <div
                  key={rule.id}
                  className="flex items-center gap-3 p-3 rounded-xl bg-(--surface-raised)/50 hover:bg-(--surface-raised) transition-colors"
                >
                  <GripVertical className="w-4 h-4 text-(--ink-mute)/40 shrink-0" />
                  <div className="min-w-[24px] h-6 rounded-full bg-(--accent)/20 flex items-center justify-center text-xs font-bold text-(--accent)">
                    {i + 1}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-semibold text-(--ink) truncate">{rule.name}</div>
                    <div className="text-xs text-(--ink-mute)">
                      {rule.match_type === 'any' ? 'All leads' : `${rule.match_type}: ${rule.match_value}`}
                      {' '}&rarr;{' '}
                      {rule.assignment_type === 'round_robin' ? 'Round Robin' :
                       rule.assignment_type === 'specific_user' ? `User ${rule.assignment_target}` :
                       rule.assignment_type}
                    </div>
                  </div>
                  {!rule.is_active && (
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-(--ink-mute)/10 text-(--ink-mute)">
                      Disabled
                    </span>
                  )}
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      onClick={() => setEditingRule(rule)}
                      className="p-1.5 rounded-lg hover:bg-(--surface-raised) text-(--ink-mute) hover:text-(--ink) transition-colors"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                    </button>
                    {!(rule.match_type === 'any' && rule.priority === 999) && (
                      <button
                        onClick={() => handleDeleteRule(rule.id)}
                        className="p-1.5 rounded-lg hover:bg-red-500/10 text-(--ink-mute) hover:text-red-400 transition-colors"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {routingRules.length === 0 && !editingRule && (
            <p className="text-sm text-(--ink-mute) text-center py-6">
              No routing rules configured. A default round-robin rule will be created with your first rule.
            </p>
          )}
        </div>
      </Section>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Standalone Page Wrapper
// ---------------------------------------------------------------------------

export function CTMIntegrationPage() {
  const navigate = useNavigate()

  return (
    <div className="min-h-screen bg-(--bg)">
      {/* Header */}
      <div className="sticky top-0 z-30 bg-(--bg)/80 backdrop-blur-xl border-b border-(--line)/20">
        <div className="max-w-4xl mx-auto px-6 py-4 flex items-center gap-4">
          <button
            onClick={() => navigate('/saas/settings?tab=connections')}
            className="p-2 rounded-xl hover:bg-(--surface-raised) transition-colors"
          >
            <ArrowLeft className="w-5 h-5 text-(--ink-mute)" />
          </button>
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-(--accent-soft) flex items-center justify-center">
              <Phone className="w-5 h-5 text-(--accent)" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-(--ink)">CTM Integration</h1>
              <p className="text-sm text-(--ink-mute)">Real-time lead capture from CallTrackingMetrics</p>
            </div>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-4xl mx-auto px-6 py-8">
        <CTMIntegrationPanel />
      </div>
    </div>
  )
}
