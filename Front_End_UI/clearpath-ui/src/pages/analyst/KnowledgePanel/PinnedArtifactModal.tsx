import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { X, RefreshCw, Check, ExternalLink } from 'lucide-react'
import type { PinnedArtifact } from '../../../services/projectsApi'
import type { AnalystBlock } from '../../../types/analystBlocks'
import { BlockDispatcher } from '../blocks/BlockDispatcher'

// Verdict-style artifacts can't be refreshed — they're synthesized
// per-turn by Claude, not derived from a single tool output.
const NON_REFRESHABLE_TYPES = new Set<PinnedArtifact['artifact_type']>([
  'takeaways',
  'conversational_opener',
  'conversational_bridge',
  'conversational_outro',
])

/** Reconstruct an AnalystBlock from a pin row. The pin strips envelope
 *  fields (block_id / block_type / title / subtitle) into top-level columns
 *  and stores only the type-specific data in `payload`. Reverse that so
 *  BlockDispatcher can render it the same way it would in a chat bubble. */
function pinToBlock(a: PinnedArtifact): AnalystBlock {
  const payload = (a.payload || {}) as Record<string, unknown>
  return {
    ...payload,
    block_id: `pin-${a.id}`,
    block_type: a.artifact_type,
    title: a.title,
    subtitle: a.subtitle ?? undefined,
  } as unknown as AnalystBlock
}

interface PinnedArtifactModalProps {
  artifact: PinnedArtifact
  projectId: number | null
  projectName?: string | null
  onClose: () => void
  onRefresh: (id: number) => void
  isRefreshing: boolean
  justRefreshed: boolean
  refreshError?: string | null
}

export function PinnedArtifactModal({
  artifact,
  projectId,
  projectName,
  onClose,
  onRefresh,
  isRefreshing,
  justRefreshed,
  refreshError,
}: PinnedArtifactModalProps) {
  // Close on Escape key.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const canRefresh =
    !!artifact.provenance && !NON_REFRESHABLE_TYPES.has(artifact.artifact_type)

  return (
    <div
      className="cla-pin-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={`Pinned: ${artifact.title}`}
      onClick={onClose}
    >
      <div
        className="cla-pin-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cla-pin-modal-head">
          <div className="cla-pin-modal-head-l">
            <span className="cla-pin-modal-eyebrow">PINNED ARTIFACT</span>
            <h3 className="cla-pin-modal-title">{artifact.title}</h3>
            {artifact.subtitle ? (
              <p className="cla-pin-modal-sub">{artifact.subtitle}</p>
            ) : null}
          </div>
          <div className="cla-pin-modal-head-r">
            {canRefresh ? (
              <button
                type="button"
                className="cla-actbtn"
                onClick={() => onRefresh(artifact.id)}
                disabled={isRefreshing}
                title={
                  isRefreshing
                    ? 'Refreshing…'
                    : justRefreshed
                      ? 'Refreshed'
                      : 'Refresh data'
                }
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
                <span>
                  {isRefreshing
                    ? 'Refreshing…'
                    : justRefreshed
                      ? 'Refreshed'
                      : 'Refresh'}
                </span>
              </button>
            ) : null}
            <button
              type="button"
              className="cla-iconbtn"
              onClick={onClose}
              title="Close"
              aria-label="Close"
            >
              <X size={14} />
            </button>
          </div>
        </div>

        <div className="cla-pin-modal-body">
          <BlockDispatcher
            block={pinToBlock(artifact)}
            projectId={projectId ?? null}
            projectName={projectName ?? null}
            sourceMessageId={artifact.source_message_id ?? undefined}
            sourceConversationId={
              artifact.source_conversation_id ?? undefined
            }
          />
          {refreshError ? (
            <div className="cla-pin-modal-error">{refreshError}</div>
          ) : null}
        </div>

        {artifact.source_conversation_id ? (
          <div className="cla-pin-modal-foot">
            <Link
              to={`/analyst?conversation=${artifact.source_conversation_id}${artifact.source_message_id ? `&message=${artifact.source_message_id}` : ''}`}
              className="cla-pin-modal-jump"
              onClick={onClose}
            >
              <ExternalLink size={12} aria-hidden />
              <span>Open in source thread</span>
            </Link>
            {artifact.created_at ? (
              <span className="cla-pin-modal-stamp">
                Pinned{' '}
                {new Date(artifact.created_at).toLocaleDateString(undefined, {
                  month: 'short',
                  day: 'numeric',
                  year: 'numeric',
                })}
              </span>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  )
}
