import {
  RefreshCw,
  X,
  Table2,
  TrendingUp,
  Sparkles,
  Layers,
  Activity,
  ShieldCheck,
} from 'lucide-react'
import type { PinnedArtifact } from '../../../services/projectsApi'

interface PinnedArtifactsSectionProps {
  artifacts: PinnedArtifact[]
  onRefresh: (artifactId: number) => void
  onUnpin: (artifactId: number) => void
  refreshingId: number | null
  refreshError: string | null
  /** Optional ref-style hook to surface the section to scrollIntoView when a
   *  freshly pinned artifact lands. The parent KnowledgeCanvas wires this. */
  scrollAnchor?: React.RefObject<HTMLDivElement | null>
}

/** Map block type → icon. Extracted from KnowledgeCanvas so the orchestrator
 *  doesn't need to re-import lucide-react for every section. */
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

/** Right-rail "Pinned artifacts" section. Visually identical to the original
 *  KnowledgeCanvas inline implementation — extracted into its own component
 *  so the canvas can compose three sections from a single composite fetch. */
export function PinnedArtifactsSection({
  artifacts,
  onRefresh,
  onUnpin,
  refreshingId,
  refreshError,
  scrollAnchor,
}: PinnedArtifactsSectionProps) {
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
          return (
            <div key={a.id} className="cla-know-asset" data-artifact-id={a.id}>
              <div className="cla-know-asset-ic">{iconForArtifactType(a.artifact_type)}</div>
              <div className="cla-know-asset-body">
                <h5>{a.title}</h5>
                {a.subtitle ? <p>{a.subtitle}</p> : null}
              </div>
              {a.provenance ? (
                <button
                  type="button"
                  className="cla-iconbtn cla-know-asset-unpin"
                  onClick={() => onRefresh(a.id)}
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
                onClick={() => onUnpin(a.id)}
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
    </div>
  )
}
