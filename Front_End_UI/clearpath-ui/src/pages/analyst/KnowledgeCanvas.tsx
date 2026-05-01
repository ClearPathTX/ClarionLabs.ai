import { useEffect, useState } from 'react'
import {
  Library,
  CircleCheck,
  CircleAlert,
  CircleDashed,
  Pencil,
  RefreshCw,
  X,
  Table2,
  TrendingUp,
  Sparkles,
  Layers,
  Activity,
  ShieldCheck,
  PanelRightClose,
  PanelRightOpen,
} from 'lucide-react'
import { projectsApi, type Project, type PinnedArtifact } from '../../services/projectsApi'
import { apiFetch } from '../../services/apiFetch'
import { authApi } from '../../services/authApi'
import { API_URL } from '../../config'

interface KnowledgeCanvasProps {
  project: Project | null
  refreshToken?: number
  onProjectUpdated?: (project: Project) => void
  /** Mirror of ProjectSidebar's collapsed contract — owner state lives in
   *  AnalystV3 and persists per-user via localStorage. */
  collapsed?: boolean
  onToggleCollapsed?: () => void
}

/** CSS class on the platform-dot logo. Maps to colors in analyst-v3.css:
 *   g → Google Ads (--mod-gads), m → Meta (--mod-meta),
 *   s → Salesforce (--syn-purple), a → GA4 (--syn-blue),
 *   c → CTM (--accent). */
type SourceCssClass = 'g' | 'm' | 's' | 'a' | 'c'

interface ConnectedSource {
  label: string
  platform: string
  identifier: string
  last_sync?: string
  status: 'healthy' | 'warning' | 'failing' | 'unknown'
  cssClass: SourceCssClass
}

interface AccountsApiResponse {
  id: string
  platform: string
  account_id: string
  account_name?: string | null
  is_active: boolean
  sync_enabled: boolean
  last_sync_at?: string | null
  last_sync_status?: string | null
  last_sync_error?: string | null
  consecutive_failures?: number
}

const PLATFORM_LABELS: Record<string, { label: string; pretty: string; cssClass: SourceCssClass }> = {
  google_ads: { label: 'GA', pretty: 'Google Ads', cssClass: 'g' },
  meta_ads: { label: 'FB', pretty: 'Meta Business', cssClass: 'm' },
  ga4: { label: 'A4', pretty: 'Google Analytics 4', cssClass: 'a' },
  salesforce: { label: 'SF', pretty: 'Salesforce CRM', cssClass: 's' },
  ctm: { label: 'CT', pretty: 'CallTrackingMetrics', cssClass: 'c' },
}

function formatRelativeTime(iso?: string | null): string | undefined {
  if (!iso) return undefined
  const ms = Date.now() - new Date(iso).getTime()
  if (Number.isNaN(ms)) return undefined
  const min = Math.round(ms / 60000)
  if (min < 1) return 'just now'
  if (min < 60) return `${min}m ago`
  const hr = Math.round(min / 60)
  if (hr < 24) return `${hr}h ago`
  const d = Math.round(hr / 24)
  return `${d}d ago`
}

function deriveStatus(a: AccountsApiResponse): ConnectedSource['status'] {
  if (!a.is_active || !a.sync_enabled) return 'unknown'
  if ((a.consecutive_failures ?? 0) >= 3) return 'failing'
  if (a.last_sync_status === 'failed') return 'failing'
  if (!a.last_sync_at) return 'warning'
  // Consider stale > 48h as warning. Mirrors the backend's _evaluate_account_health threshold.
  const stale = Date.now() - new Date(a.last_sync_at).getTime() > 48 * 60 * 60 * 1000
  if (stale) return 'warning'
  return 'healthy'
}

function iconForArtifactType(t: PinnedArtifact['artifact_type']) {
  switch (t) {
    case 'table':
      return <Table2 size={13} />
    case 'chart':
      return <TrendingUp size={13} />
    case 'recommendations':
      return <Sparkles size={13} />
    case 'kpi':
      return <Activity size={13} />
    case 'data_summary':
      return <ShieldCheck size={13} />
    case 'headline':
      return <Layers size={13} />
  }
}

export function KnowledgeCanvas({
  project,
  refreshToken,
  onProjectUpdated,
  collapsed = false,
  onToggleCollapsed,
}: KnowledgeCanvasProps) {
  const [artifacts, setArtifacts] = useState<PinnedArtifact[]>([])
  const [editing, setEditing] = useState(false)
  const [contextDraft, setContextDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [sources, setSources] = useState<ConnectedSource[]>([])
  const [refreshingId, setRefreshingId] = useState<number | null>(null)
  const [refreshError, setRefreshError] = useState<string | null>(null)

  // Load pinned artifacts for the active project.
  useEffect(() => {
    if (!project) {
      setArtifacts([])
      return
    }
    let cancelled = false
    projectsApi
      .listArtifacts(project.id)
      .then((list) => {
        if (!cancelled) setArtifacts(list)
      })
      .catch((err) => {
        // eslint-disable-next-line no-console
        console.error('Artifact load failed:', err)
      })
    return () => {
      cancelled = true
    }
  }, [project?.id, refreshToken])

  // Real connected-source health from /saas/sync/accounts. This endpoint is
  // tenant-scoped and only returns 200 for SaaS-authed sessions; internal-
  // user sessions on /analyst will get a 4xx and we just hide the section.
  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const token = authApi.getToken()
        if (!token) return
        const res = await apiFetch(`${API_URL}/saas/sync/accounts`, {
          method: 'GET',
          headers: { Authorization: `Bearer ${token}` },
        })
        if (!res.ok) {
          if (!cancelled) setSources([])
          return
        }
        const accounts = (await res.json()) as AccountsApiResponse[]
        if (cancelled) return
        const mapped: ConnectedSource[] = accounts
          .filter((a) => a.is_active)
          .slice(0, 6)
          .map((a) => {
            const platMeta: { label: string; pretty: string; cssClass: SourceCssClass } =
              PLATFORM_LABELS[a.platform] ?? {
                label: a.platform.slice(0, 2).toUpperCase(),
                pretty: a.platform,
                cssClass: 's',
              }
            return {
              label: platMeta.label,
              platform: platMeta.pretty,
              identifier: a.account_name || a.account_id,
              last_sync: formatRelativeTime(a.last_sync_at),
              status: deriveStatus(a),
              cssClass: platMeta.cssClass,
            }
          })
        setSources(mapped)
      } catch {
        if (!cancelled) setSources([])
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [project?.id])

  const handleEditOpen = () => {
    setContextDraft(project?.context_instructions ?? '')
    setEditing(true)
  }

  const handleEditSave = async () => {
    if (!project) return
    setSaving(true)
    try {
      const updated = await projectsApi.update(project.id, {
        context_instructions: contextDraft,
      })
      onProjectUpdated?.(updated)
      setEditing(false)
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('Save context failed:', err)
    } finally {
      setSaving(false)
    }
  }

  const handleUnpin = async (artifactId: number) => {
    if (!project) return
    try {
      await projectsApi.unpinArtifact(project.id, artifactId)
      setArtifacts((prev) => prev.filter((a) => a.id !== artifactId))
    } catch (err) {
      // eslint-disable-next-line no-console
      console.error('Unpin failed:', err)
    }
  }

  const handleRefresh = async (artifactId: number) => {
    if (!project || refreshingId != null) return
    setRefreshingId(artifactId)
    setRefreshError(null)
    try {
      const updated = await projectsApi.refreshArtifact(project.id, artifactId)
      setArtifacts((prev) => prev.map((a) => (a.id === artifactId ? updated : a)))
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Refresh failed.'
      setRefreshError(msg)
      // Auto-clear after a moment so the user can try again.
      setTimeout(() => setRefreshError(null), 4500)
    } finally {
      setRefreshingId(null)
    }
  }

  // Mini-rail render path: when the canvas is collapsed, show only the
  // expand toggle. Pinned artifacts and connected-source health are
  // out-of-flow until the user re-expands; the chat thread takes over
  // the freed horizontal space.
  if (collapsed) {
    return (
      <aside className="cla-canvas cla-canvas-collapsed">
        <button
          type="button"
          className="cla-rail-toggle"
          onClick={onToggleCollapsed}
          aria-label="Expand knowledge panel"
          title="Expand knowledge panel"
        >
          <PanelRightOpen size={16} />
        </button>
        <button
          type="button"
          className="cla-rail-action"
          aria-label="Knowledge panel"
          title="Knowledge"
          onClick={onToggleCollapsed}
        >
          <Library size={16} />
        </button>
      </aside>
    )
  }

  if (!project) {
    return (
      <aside className="cla-canvas">
        <div className="cla-knowledge-head">
          <h3>
            <span className="cla-canvas-title-icon">
              <Library size={12} />
            </span>
            Knowledge
          </h3>
          <button
            type="button"
            className="cla-iconbtn"
            onClick={onToggleCollapsed}
            aria-label="Collapse knowledge panel"
            title="Collapse knowledge panel"
            style={{ marginLeft: 'auto' }}
          >
            <PanelRightClose size={14} />
          </button>
        </div>
        <div className="cla-canvas-body">
          <div
            style={{
              padding: 28,
              textAlign: 'center',
              color: 'var(--ink-mute)',
              fontSize: 13,
              lineHeight: 1.5,
            }}
          >
            Select a project to see its context, pinned artifacts, and connected sources.
          </div>
        </div>
      </aside>
    )
  }

  return (
    <aside className="cla-canvas">
      <div className="cla-knowledge-head">
        <h3>
          <span className="cla-canvas-title-icon">
            <Library size={12} />
          </span>
          Knowledge
          <small> · {project.name}</small>
        </h3>
        <button
          type="button"
          className="cla-iconbtn"
          onClick={onToggleCollapsed}
          aria-label="Collapse knowledge panel"
          title="Collapse knowledge panel"
        >
          <PanelRightClose size={14} />
        </button>
      </div>

      <div className="cla-canvas-body">
        <div className="cla-know-section">
          <div className="cla-know-section-label">
            Project context
            <span className="cla-know-section-count">applied to every thread</span>
          </div>
          <div className="cla-know-context">
            {editing ? (
              <>
                <textarea
                  autoFocus
                  value={contextDraft}
                  onChange={(e) => setContextDraft(e.target.value)}
                  placeholder="E.g. Focus on CPL under $150, weight Meta view-through 50%, flag creative fatigue past freq 3.5."
                />
                <div className="cla-know-context-edit">
                  <button
                    type="button"
                    className="cla-actbtn cla-actbtn-primary"
                    onClick={handleEditSave}
                    disabled={saving}
                  >
                    {saving ? 'Saving…' : 'Save'}
                  </button>
                  <button
                    type="button"
                    className="cla-actbtn"
                    onClick={() => setEditing(false)}
                    disabled={saving}
                  >
                    Cancel
                  </button>
                </div>
              </>
            ) : (
              <>
                <p>
                  {project.context_instructions ? (
                    project.context_instructions
                  ) : (
                    <span style={{ color: 'var(--ink-mute)' }}>
                      No project context yet. Add it here and Clarion will apply it to every thread
                      in this project.
                    </span>
                  )}
                </p>
                <div className="cla-know-context-edit">
                  <button type="button" className="cla-actbtn" onClick={handleEditOpen}>
                    <Pencil size={11} /> Edit context
                  </button>
                </div>
              </>
            )}
          </div>
        </div>

        <div className="cla-know-section">
          <div className="cla-know-section-label">
            Pinned artifacts
            <span className="cla-know-section-count">{artifacts.length}</span>
          </div>
          {artifacts.length === 0 ? (
            <div
              style={{
                padding: '10px 12px',
                border: '1px dashed var(--hairline)',
                borderRadius: 8,
                fontSize: 12,
                color: 'var(--ink-mute)',
              }}
            >
              Pin a chart, table, or recommendation from a thread to keep it here.
            </div>
          ) : (
            artifacts.map((a) => {
              const isRefreshing = refreshingId === a.id
              return (
                <div key={a.id} className="cla-know-asset">
                  <div className="cla-know-asset-ic">{iconForArtifactType(a.artifact_type)}</div>
                  <div className="cla-know-asset-body">
                    <h5>{a.title}</h5>
                    {a.subtitle ? <p>{a.subtitle}</p> : null}
                  </div>
                  {a.provenance ? (
                    <button
                      type="button"
                      className="cla-iconbtn cla-know-asset-unpin"
                      onClick={() => handleRefresh(a.id)}
                      title={isRefreshing ? 'Refreshing…' : 'Refresh'}
                      aria-label="Refresh"
                      disabled={isRefreshing}
                      style={isRefreshing ? { opacity: 1 } : undefined}
                    >
                      <RefreshCw
                        size={12}
                        style={
                          isRefreshing
                            ? { animation: 'cla-spin .9s linear infinite' }
                            : undefined
                        }
                      />
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="cla-iconbtn cla-know-asset-unpin"
                    onClick={() => handleUnpin(a.id)}
                    title="Unpin"
                    aria-label="Unpin"
                  >
                    <X size={12} />
                  </button>
                </div>
              )
            })
          )}
          {refreshError ? (
            <div
              style={{
                marginTop: 8,
                padding: '6px 10px',
                borderRadius: 6,
                background: 'var(--syn-red-soft)',
                border: '1px solid var(--syn-red-line)',
                color: 'var(--syn-red)',
                fontSize: 11.5,
                lineHeight: 1.4,
              }}
            >
              {refreshError}
            </div>
          ) : null}
        </div>

        <div className="cla-know-section">
          <div className="cla-know-section-label">
            Connected sources
            <span className="cla-know-section-count">
              {sources.filter((s) => s.status === 'healthy').length} live
            </span>
          </div>
          {sources.length === 0 ? (
            <div
              style={{
                padding: '10px 12px',
                border: '1px dashed var(--hairline)',
                borderRadius: 8,
                fontSize: 12,
                color: 'var(--ink-mute)',
              }}
            >
              No connected sources visible for this session.
            </div>
          ) : (
            sources.map((s, i) => {
              const statusMeta = {
                healthy: { Icon: CircleCheck, color: 'var(--syn-green)', label: 'Healthy' },
                warning: { Icon: CircleAlert, color: 'var(--syn-amber)', label: 'Stale' },
                failing: { Icon: CircleAlert, color: 'var(--syn-red)', label: 'Failing' },
                unknown: { Icon: CircleDashed, color: 'var(--ink-mute)', label: 'Disabled' },
              }[s.status]
              const StatusIcon = statusMeta.Icon
              return (
                <div key={i} className="cla-know-src">
                  <div className={`cla-know-src-logo ${s.cssClass}`}>{s.label}</div>
                  <div className="cla-know-src-body">
                    {s.platform}
                    <small>
                      {s.identifier}
                      {s.last_sync ? ` · ${s.last_sync}` : ''}
                    </small>
                  </div>
                  <span
                    className="cla-know-src-status"
                    style={{ color: statusMeta.color }}
                  >
                    <StatusIcon size={11} /> {statusMeta.label}
                  </span>
                </div>
              )
            })
          )}
        </div>
      </div>
    </aside>
  )
}
