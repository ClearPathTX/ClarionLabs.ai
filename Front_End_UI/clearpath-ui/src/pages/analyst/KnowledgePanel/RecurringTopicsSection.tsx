import { Repeat } from 'lucide-react'
import type { RecurringTopic } from '../../../services/projectsApi'

interface RecurringTopicsSectionProps {
  topics: RecurringTopic[]
  /** Click handler for a topic chip. The parent (AnalystV3) seeds the
   *  composer with a "Tell me more about ${topic}" query — Phase 5 will
   *  replace this with a deep-link spawn-new-thread flow. */
  onTopicClick?: (topic: RecurringTopic) => void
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
 *  ran but found no recurring patterns yet. */
export function RecurringTopicsSection({
  topics,
  onTopicClick,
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
              <button
                key={t.topic}
                type="button"
                onClick={() => onTopicClick?.(t)}
                className="cla-know-asset"
                title={`Ask about ${t.topic}`}
                style={{
                  // Override the .cla-know-asset default to feel clickable —
                  // a button rather than a row. Background, text, hairlines,
                  // hover border all use Clarion tokens.
                  background: 'transparent',
                  cursor: 'pointer',
                  width: '100%',
                  textAlign: 'left',
                  font: 'inherit',
                  color: 'var(--ink)',
                  padding: '8px 10px',
                }}
              >
                <div
                  className="cla-know-asset-ic"
                  style={{ color: 'var(--accent)' }}
                >
                  <Repeat size={13} />
                </div>
                <div className="cla-know-asset-body">
                  <h5 style={{ color: 'var(--ink)' }}>{t.topic}</h5>
                  {metaText ? (
                    <p style={{ color: 'var(--ink-mute)' }}>{metaText}</p>
                  ) : null}
                </div>
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
