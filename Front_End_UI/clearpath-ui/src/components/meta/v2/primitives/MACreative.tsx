import { Play } from 'lucide-react'
import { useId, useState } from 'react'

/* Placeholder gradient palettes — these are intentionally token-driven so
 * the fallback art flips alongside the theme. Each entry is a triple of
 * CSS custom-property references (resolved at render time inside the
 * <stop> elements), kept varied so adjacent thumbs don't all read alike. */
const PALETTES: [string, string, string][] = [
  ['var(--surface-3)', 'var(--accent)', 'var(--accent-2)'],
  ['var(--surface-2)', 'var(--accent-2)', 'var(--accent)'],
  ['var(--surface-3)', 'var(--ok)', 'var(--accent)'],
  ['var(--surface-2)', 'var(--warn)', 'var(--accent-2)'],
  ['var(--surface-3)', 'var(--accent)', 'var(--accent-2)'],
  ['var(--surface-2)', 'var(--crit)', 'var(--warn)'],
  ['var(--surface-3)', 'var(--accent-2)', 'var(--ok)'],
]

interface MACreativeProps {
  imageUrl?: string | null
  seed?: number
  isVideo?: boolean
  size?: number
}

export const MACreative = ({
  imageUrl,
  seed = 1,
  isVideo = false,
  size = 52,
}: MACreativeProps) => {
  const uid = useId()
  const [failed, setFailed] = useState(false)
  const showImage = !!imageUrl && !failed
  const p = PALETTES[Math.abs(seed) % PALETTES.length]
  const gid = `cg-${uid.replace(/[^a-z0-9]/gi, '')}`
  return (
    <div className="ma-thumb" style={{ width: size, height: size }}>
      {showImage ? (
        <img src={imageUrl!} alt="" onError={() => setFailed(true)} />
      ) : (
        <svg width={size} height={size} viewBox="0 0 52 52">
          <defs>
            <linearGradient id={gid} x1="0" x2="1" y1="0" y2="1">
              <stop offset="0%" stopColor={p[0]} />
              <stop offset="50%" stopColor={p[1]} />
              <stop offset="100%" stopColor={p[2]} />
            </linearGradient>
          </defs>
          <rect width="52" height="52" fill={`url(#${gid})`} />
          <circle
            cx={10 + (seed % 3) * 12}
            cy={15 + (seed % 2) * 10}
            r="8"
            fill="#fff"
            opacity="0.2"
          />
          <rect x={20} y={28} width="24" height="3" fill="#fff" opacity="0.55" rx="1.5" />
          <rect x={20} y={34} width="16" height="2" fill="#fff" opacity="0.35" rx="1" />
        </svg>
      )}
      {isVideo && (
        <div className="ma-thumb-play">
          <Play size={10} />
        </div>
      )}
    </div>
  )
}
