import { ExternalLink, Repeat } from 'lucide-react'
import type { RecurringTopic } from '../../../services/projectsApi'

interface RecurringTopicsSectionProps {
  topics: RecurringTopic[]
  /** Click handler for the topic body. The parent (AnalystV3) seeds the
   *  current composer with a "Tell me more about ${topic}" query — this
   *  is the "stay in this thread" path. */
  onTopicClick?: (topic: RecurringTopic) => void
  /** Phase 5 Track C2 — click handler for the small "Open new thread"
   *  affordance next to each topic. The parent resolves the best-matching
   *  prior thread via projectsApi.getBestThreadForTopic, then navigates
   *  to a new analyst URL with context_thread_id + q params seeded so
   *  the new conversation is grounded in the prior thread. When omitted,
   *  the affordance is hidden — preserves the legacy single-action UI. */
  onOpenNewThread?: (topic: RecurringTopic) => void
}

function formatLastSeen(iso?: string | null): string | undefined {
  if (!iso) return undefined
  const ms = Date.now() - new Date(iso).getTime()
  if (Number.isNaN(ms)) return undefined
  const min = Math.round(ms / 60000)
  if (min < 1) return 'just now'
  if (min < 60) return `${min}m ago`
  const hr = Math.round(min / 60)
  if (hr < 24) return `${hr}h ago`
  const d = Math.round(hr / 24)
  if (d < 30) return `${d}d ago`
  const mo = Math.round(d / 30)
  return `${mo}mo ago`
}

/** Right-rail "Recurring topics" section. Renders auto-detected topic
 *  clusters from project_memory.recurring_topics (populated by the Track B
 *  nightly worker). Empty state covers two cases: no Track B yet, or Track B
 *  ran but found no recurring patterns yet.
 *
 *  Phase 5 Track C2 adds a hover-revealed "Open new thread" icon button next
 *  to each topic. Click → resolve best-matching prior thread → spawn a new
 *  thread grounded in that prior conversation. Falls back to the existing
 *  seed-composer click when no good match is found. */
export function RecurringTopicsSection({
  topics,
  onTopicClick,
  onOpenNewThread,
}: RecurringTopicsSectionProps) {
  return (
    <div className="cla-know-section">
      <div className="cla-know-section-label">
        Recurring topics
        <span className="cla-know-section-count">{topics.length}</span>
      </div>
      {topics.length === 0 ? (
        <div
          style={{
            padding: '10px 12px',
            border: '1px dashed var(--hairline)',
            borderRadius: 8,
            fontSize: 12,
            color: 'var(--ink-mute)',
            lineHeight: 1.45,
          }}
        >
          As you ask follow-ups across threads, Clarion surfaces patterns
          you've revisited here.
        </div>
      ) : (
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
          }}
        >
          {topics.map((t) => {
            const lastSeen = formatLastSeen(t.last_seen)
            const meta: string[] = []
            if (t.mention_count > 0) {
              meta.push(`${t.mention_count} mention${t.mention_count === 1 ? '' : 's'}`)
            }
            if (lastSeen) meta.push(lastSeen)
            const metaText = meta.join(' · ')
            return (
              <div
                key={t.topic}
                className="cla-know-asset cla-recurring-topic-row"
                style={{
                  // Custom row that hosts the seed-composer button (full
                  // width) AND the hover-revealed "Open new thread" icon.
                  // The .cla-recurring-topic-row class is the hover anchor
                  // so the icon child reveals on parent hover via CSS.
                  position: 'relative',
                  background: 'transparent',
                  padding: 0,
                  display: 'flex',
                  alignItems: 'stretch',
                  gap: 0,
                }}
              >
                <button
                  type="button"
                  onClick={() => onTopicClick?.(t)}
                  title={`Ask about ${t.topic}`}
                  style={{
                    background: 'transparent',
                    cursor: 'pointer',
                    flex: 1,
                    minWidth: 0,
                    textAlign: 'left',
                    font: 'inherit',
                    color: 'var(--ink)',
                    padding: '8px 10px',
                    border: 'none',
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                  }}
                >
                  <div
                    className="cla-know-asset-ic"
                    style={{ color: 'var(--accent)', flex: '0 0 auto' }}
                  >
                    <Repeat size={13} />
                  </div>
                  <div
                    className="cla-know-asset-body"
                    style={{ minWidth: 0 }}
                  >
                    <h5 style={{ color: 'var(--ink)' }}>{t.topic}</h5>
                    {metaText ? (
                      <p style={{ color: 'var(--ink-mute)' }}>{metaText}</p>
                    ) : null}
                  </div>
                </button>
                {onOpenNewThread ? (
                  <button
                    type="button"
                    aria-label={`Open new thread for ${t.topic}`}
                    title="Open in new thread"
                    onClick={(e) => {
                      // Stop propagation so the parent row's seed-composer
                      // click doesn't also fire.
                      e.stopPropagation()
                      onOpenNewThread(t)
                    }}
                    className="cla-recurring-topic-open"
                    style={{
                      // Hover-revealed via CSS rule on the parent row.
                      background: 'transparent',
                      border: 'none',
                      cursor: 'pointer',
                      padding: '0 10px',
                      display: 'flex',
                      alignItems: 'center',
                      color: 'var(--ink-mute)',
                      // Soft fade-in transition keeps the hover affordance
                      // unobtrusive when scanning the rail.
                      opacity: 0,
                      transition: 'opacity 120ms ease-in-out',
                    }}
                  >
                    <ExternalLink size={12} />
                  </button>
                ) : null}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
