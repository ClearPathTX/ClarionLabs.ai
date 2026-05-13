import { AlertCircle } from 'lucide-react'
import type { DataSummaryBlock } from '../../../types/analystBlocks'
import { PinButton } from '../PinButton'
import { SectionHeader } from './SectionHeader'

type FreshnessEntry = { last_synced_at?: string; days_stale?: number; data_through?: string }

// Strip a known platform prefix from a warning string. Returns the body without
// prefix and the matched platform name, or null if no prefix matched.
const PLATFORM_PREFIX_PATTERNS: Array<{ regex: RegExp; key: string }> = [
  { regex: /^google ads\s*:\s*/i, key: 'google' },
  { regex: /^\[google\]\s*/i, key: 'google' },
  { regex: /^meta\s*:\s*/i, key: 'meta' },
  { regex: /^\[meta\]\s*/i, key: 'meta' },
  { regex: /^ga4\s*:\s*/i, key: 'ga4' },
  { regex: /^\[ga4\]\s*/i, key: 'ga4' },
  { regex: /^salesforce\s*:\s*/i, key: 'salesforce' },
  { regex: /^\[salesforce\]\s*/i, key: 'salesforce' },
  { regex: /^ctm\s*:\s*/i, key: 'ctm' },
  { regex: /^\[ctm\]\s*/i, key: 'ctm' },
]

function attributeWarning(
  warning: string,
  platforms: string[],
): { platform: string | null; body: string } {
  for (const { regex, key } of PLATFORM_PREFIX_PATTERNS) {
    if (regex.test(warning)) {
      const body = warning.replace(regex, '').trim()
      const matched = platforms.find((p) => p.toLowerCase().includes(key))
      if (matched) {
        return { platform: matched, body }
      }
    }
  }
  return { platform: null, body: warning }
}

// Tiny relative-time formatter — avoids pulling date-fns into the bundle.
function formatRelative(iso: string): string {
  const ts = Date.parse(iso)
  if (Number.isNaN(ts)) return ''
  const diffMs = Date.now() - ts
  const minutes = Math.round(diffMs / 60_000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return `${days}d ago`
  const weeks = Math.round(days / 7)
  if (weeks < 5) return `${weeks}w ago`
  const months = Math.round(days / 30)
  if (months < 12) return `${months}mo ago`
  const years = Math.round(days / 365)
  return `${years}y ago`
}

function freshnessLabel(entry: FreshnessEntry): string {
  if (entry.last_synced_at) {
    return `synced ${formatRelative(entry.last_synced_at)}`
  }
  if (typeof entry.days_stale === 'number') {
    if (entry.days_stale <= 0) return 'fresh'
    if (entry.days_stale === 1) return '1d stale'
    return `${entry.days_stale}d stale`
  }
  if (entry.data_through) {
    return `through ${entry.data_through}`
  }
  return ''
}

function freshnessIsStale(entry: FreshnessEntry): boolean {
  if (typeof entry.days_stale === 'number') return entry.days_stale > 1
  return false
}

export function DataSummaryBlockView({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onViewPinned,
}: {
  block: DataSummaryBlock
  projectId: number | null
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onViewPinned?: () => void
}) {
  const freshness = (block.freshness ?? {}) as Record<string, FreshnessEntry>
  const warnings = block.warnings ?? []

  // Bucket warnings by attributed platform.
  const warningsByPlatform = new Map<string, string[]>()
  const globalWarnings: string[] = []
  for (const w of warnings) {
    const { platform, body } = attributeWarning(w, block.platforms_queried)
    if (platform) {
      const list = warningsByPlatform.get(platform) ?? []
      list.push(body)
      warningsByPlatform.set(platform, list)
    } else {
      globalWarnings.push(w)
    }
  }
  const hasGlobalWarnings = globalWarnings.length > 0

  return (
    <div className="cla-block" data-block-id={block.block_id}>
      <SectionHeader
        eyebrow="DATA SOURCES"
        title={block.title}
        subtitle={block.subtitle}
        rightSlot={
          <PinButton
            block={block}
            projectId={projectId}
            projectName={projectName}
            sourceMessageId={sourceMessageId}
            sourceConversationId={sourceConversationId}
            onViewPinned={onViewPinned}
          />
        }
      />
      <div className="cla-block-body">
        {hasGlobalWarnings ? (
          <div
            className="cla-pill-status"
            data-tone="warn"
            style={{
              alignSelf: 'flex-start',
              padding: '8px 10px',
              fontSize: 11,
              letterSpacing: '0.04em',
              textTransform: 'none',
              fontFamily: "'Inter', sans-serif",
              fontWeight: 500,
              display: 'flex',
              alignItems: 'flex-start',
              gap: 8,
              maxWidth: '100%',
            }}
          >
            <AlertCircle size={13} style={{ marginTop: 2, flexShrink: 0 }} />
            <ul style={{ margin: 0, paddingLeft: 16 }}>
              {globalWarnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, alignItems: 'center' }}>
            {block.platforms_queried.map((p) => {
              const entry = freshness[p]
              const label = entry ? freshnessLabel(entry) : ''
              const stale = entry ? freshnessIsStale(entry) : false
              const platformWarnings = warningsByPlatform.get(p) ?? []
              return (
                <span
                  key={p}
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
                >
                  <span className="cla-rec-meta-chip">{p}</span>
                  {label ? (
                    <span
                      style={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: 9.5,
                        letterSpacing: '0.08em',
                        textTransform: 'uppercase',
                        color: stale ? 'var(--syn-amber)' : 'var(--ink-mute)',
                      }}
                    >
                      {label}
                    </span>
                  ) : null}
                  {platformWarnings.map((w, i) => (
                    <span
                      key={`${p}-warn-${i}`}
                      className="cla-pill-status"
                      data-tone="warn"
                      style={{
                        padding: '2px 6px',
                        fontSize: 9.5,
                        letterSpacing: '0.04em',
                        textTransform: 'none',
                        fontFamily: "'Inter', sans-serif",
                        fontWeight: 500,
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                      }}
                    >
                      <AlertCircle size={11} />
                      {w}
                    </span>
                  ))}
                </span>
              )
            })}
            {block.date_ranges.length > 0 ? (
              <span className="cla-rec-meta-chip">
                {(block.date_ranges[0] as { start?: string; end?: string }).start} →{' '}
                {(block.date_ranges[0] as { start?: string; end?: string }).end}
              </span>
            ) : null}
            {block.facilities.map((f) => (
              <span key={f} className="cla-rec-meta-chip">
                {f}
              </span>
            ))}
          </div>
        </div>

        {block.tools_executed.length > 0 ? (
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 6,
              alignItems: 'center',
            }}
          >
            <span
              style={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: 10.5,
                color: 'var(--ink-soft)',
                letterSpacing: '0.04em',
              }}
            >
              Sources:
            </span>
            {block.tools_executed.map((t, i) => (
              <span key={`${t}-${i}`} className="cla-rec-meta-chip">
                {t}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  )
}
