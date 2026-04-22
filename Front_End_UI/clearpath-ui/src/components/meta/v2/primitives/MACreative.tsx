import { Play } from 'lucide-react'
import { useId, useState } from 'react'

const PALETTES: [string, string, string][] = [
  ['#1e3a5f', '#0080ff', '#00e6e6'],
  ['#2d1b4e', '#a855f7', '#ec4899'],
  ['#1e4e3a', '#6B9D3E', '#00e6e6'],
  ['#4e2d1b', '#f5c85d', '#ec4899'],
  ['#1e2a4e', '#0080ff', '#a855f7'],
  ['#4e1b2d', '#ff6b6b', '#f5c85d'],
  ['#1b3e4e', '#00e6e6', '#6B9D3E'],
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
