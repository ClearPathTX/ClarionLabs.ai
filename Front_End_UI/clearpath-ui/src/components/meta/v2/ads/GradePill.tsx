import type { AdGradeLetter } from '../../../../services/metaAdsApi'

const GRADE_COLOR: Record<AdGradeLetter, { bg: string; fg: string }> = {
  A: { bg: '#6B9D3E', fg: '#0a1a05' },
  B: { bg: '#00e6e6', fg: '#04282a' },
  C: { bg: '#f5c85d', fg: '#2c1f00' },
  D: { bg: '#ff8c42', fg: '#2a0d00' },
  F: { bg: '#ff6b6b', fg: '#2a0303' },
}

interface Props {
  grade: AdGradeLetter
  /** Optional overall score 0-100 for the tooltip / aria-label. */
  score?: number | null
  /** Compact = 22px square pill for thumbnail overlays; default = 28px for headers. */
  size?: 'compact' | 'default'
}

export const GradePill = ({ grade, score, size = 'compact' }: Props) => {
  const { bg, fg } = GRADE_COLOR[grade]
  const px = size === 'compact' ? 22 : 28
  const fontSize = size === 'compact' ? 13 : 16
  return (
    <span
      title={
        score != null
          ? `Grade ${grade} · ${score.toFixed(0)}/100`
          : `Grade ${grade}`
      }
      aria-label={`Ad grade ${grade}`}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        justifyContent: 'center',
        width: px,
        height: px,
        borderRadius: 6,
        background: bg,
        color: fg,
        fontSize,
        fontWeight: 700,
        letterSpacing: '-0.01em',
        lineHeight: 1,
        boxShadow: '0 1px 3px rgba(0,0,0,0.35)',
      }}
    >
      {grade}
    </span>
  )
}
