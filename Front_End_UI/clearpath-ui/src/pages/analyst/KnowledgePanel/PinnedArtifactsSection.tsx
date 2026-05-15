import { useState } from 'react'
import {
  RefreshCw,
  X,
  Table2,
  TrendingUp,
  Sparkles,
  Layers,
  Activity,
  ShieldCheck,
  Quote,
  Info,
  Check,
} from 'lucide-react'
import type { PinnedArtifact } from '../../../services/projectsApi'
import { PinnedArtifactModal } from './PinnedArtifactModal'

// Verdict-style artifacts can't be refreshed — they're synthesized
// per-turn from the conversation context, not derived from a single
// tool output. Hide the refresh button for these.
const NON_REFRESHABLE_TYPES = new Set<PinnedArtifact['artifact_type']>([
  'takeaways',
  'conversational_opener',
  'conversational_bridge',
  'conversational_outro',
])

interface PinnedArtifactsSectionProps {
  artifacts: PinnedArtifact[]
  onRefresh: (artifactId: number) => void
  onUnpin: (artifactId: number) => void
  refreshingId: number | null
  refreshError: string | null
  /** Artifact that was just successfully refreshed — flashes a brief check
   *  badge so the user has confirmation even when the underlying numbers
   *  didn't visibly change. */
  recentlyRefreshedId?: number | null
  /** Optional ref-style hook to surface the section to scrollIntoView when a
   *  freshly pinned artifact lands. The parent KnowledgeCanvas wires this. */
  scrollAnchor?: React.RefObject<HTMLDivElement | null>
  /** Project id + name, used by BlockDispatcher when rendering the pinned
   *  block inside the detail modal. */
  projectId?: number | null
  projectName?: string | null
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
    case 'takeaways':
      return <Quote size={13} />
    case 'comparison_summary':
    case 'trend_summary':
      return <TrendingUp size={13} />
    case 'methodology_callout':
      return <Info size={13} />
    default:
      return <Layers size={13} />
  }
}

export function PinnedArtifactsSection({
  artifacts,
  onRefresh,
  onUnpin,
  refreshingId,
  refreshError,
  recentlyRefreshedId,
  scrollAnchor,
  projectId,
  projectName,
}: PinnedArtifactsSectionProps) {
  // Modal open state — single artifact at a time. Stores the artifact id
  // so we always read the freshest copy from `artifacts` (so refresh from
  // inside the modal picks up the new payload without remounting).
  const [openId, setOpenId] = useState<number | null>(null)
  const openArtifact = openId != null
    ? artifacts.find((a) => a.id === openId) ?? null
    : null

  return (
    <div className="cla-know-section" ref={scrollAnchor}>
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
          const justRefreshed = recentlyRefreshedId === a.id
          return (
            <div
              key={a.id}
              className={`cla-know-asset${justRefreshed ? ' cla-know-asset-flash' : ''}`}
              data-artifact-id={a.id}
            >
              <div className="cla-know-asset-ic">
                {iconForArtifactType(a.artifact_type)}
              </div>
              <button
                type="button"
                className="cla-know-asset-body cla-know-asset-bodybtn"
                onClick={() => setOpenId(a.id)}
                aria-label={`Open ${a.title}`}
              >
                <h5>{a.title}</h5>
                {a.subtitle ? <p>{a.subtitle}</p> : null}
              </button>
              {a.provenance && !NON_REFRESHABLE_TYPES.has(a.artifact_type) ? (
                <button
                  type="button"
                  className="cla-iconbtn cla-know-asset-unpin"
                  onClick={(e) => {
                    e.stopPropagation()
                    onRefresh(a.id)
                  }}
                  title={
                    isRefreshing
                      ? 'Refreshing…'
                      : justRefreshed
                        ? 'Refreshed'
                        : 'Refresh data'
                  }
                  aria-label="Refresh"
                  disabled={isRefreshing}
                  style={isRefreshing ? { opacity: 1 } : undefined}
                >
                  {justRefreshed ? (
                    <Check size={12} style={{ color: 'var(--accent)' }} />
                  ) : (
                    <RefreshCw
                      size={12}
                      style={
                        isRefreshing
                          ? { animation: 'cla-spin .9s linear infinite' }
                          : undefined
                      }
                    />
                  )}
                </button>
              ) : null}
              <button
                type="button"
                className="cla-iconbtn cla-know-asset-unpin"
                onClick={(e) => {
                  e.stopPropagation()
                  onUnpin(a.id)
                }}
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
            background: 'var(--crit-soft)',
            border: '1px solid var(--crit-line)',
            color: 'var(--crit)',
            fontSize: 11.5,
            lineHeight: 1.4,
          }}
        >
          {refreshError}
        </div>
      ) : null}

      {openArtifact ? (
        <PinnedArtifactModal
          artifact={openArtifact}
          projectId={projectId ?? null}
          projectName={projectName ?? null}
          onClose={() => setOpenId(null)}
          onRefresh={onRefresh}
          isRefreshing={refreshingId === openArtifact.id}
          justRefreshed={recentlyRefreshedId === openArtifact.id}
          refreshError={refreshError}
        />
      ) : null}
    </div>
  )
}
