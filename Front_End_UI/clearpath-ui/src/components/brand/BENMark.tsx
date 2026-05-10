/**
 * B.E.N. Logo Mark — Shielded Aperture (Final)
 *
 * Shield silhouette with 4-arc aperture + rose pupil at center.
 * The active arc is teal; the pupil is the rose period from B.E.N.
 * Auto-detects theme. Pass `contained` for a teal-tinted background box.
 */

const TEAL = '#00C3B4'
const TEAL_DEEP = '#008B82'
const ROSE = '#FF4789'
const ROSE_DEEP = '#E01766'

interface BENMarkProps {
  size?: number
  tone?: 'dark' | 'light' | 'auto'
  contained?: boolean
}

function detectTone(): 'dark' | 'light' {
  if (typeof document === 'undefined') return 'dark'
  return document.documentElement.classList.contains('mode-light') ? 'light' : 'dark'
}

export const BENMark = ({ size = 40, tone = 'auto', contained = false }: BENMarkProps) => {
  const resolved = tone === 'auto' ? detectTone() : tone
  const teal = resolved === 'light' ? TEAL_DEEP : TEAL
  const ink = resolved === 'light' ? '#0C1A2A' : '#FFFFFF'
  const rose = resolved === 'light' ? ROSE_DEEP : ROSE

  const svg = (
    <svg width={size} height={size} viewBox="0 0 64 64" fill="none" aria-label="B.E.N.">
      {/* shield silhouette */}
      <path
        d="M32 4 L56 12 V30 C56 44 46 54 32 60 C18 54 8 44 8 30 V12 Z"
        stroke={ink} strokeWidth="2" fill="none" strokeLinejoin="round"
        opacity="0.5"
      />
      {/* outer ring */}
      <circle cx="32" cy="32" r="16" stroke={ink} strokeWidth="1.5" opacity="0.55" />
      {/* active arc — teal */}
      <path
        d="M32 16 a16 16 0 0 1 16 16"
        stroke={teal} strokeWidth="2.5" strokeLinecap="round"
      />
      {/* trailing arc */}
      <path
        d="M48 32 a16 16 0 0 1 -16 16"
        stroke={ink} strokeWidth="2" strokeLinecap="round" opacity="0.7"
      />
      {/* pupil — rose */}
      <circle cx="32" cy="32" r="3.4" fill={rose} />
    </svg>
  )

  if (!contained) return svg

  const pad = Math.round(size * 0.3)
  const boxSize = size + pad
  return (
    <div
      className="rounded-xl flex items-center justify-center shrink-0"
      style={{
        width: boxSize,
        height: boxSize,
        background: resolved === 'light'
          ? 'rgba(0,139,130,0.10)'
          : 'rgba(0,195,180,0.14)',
      }}
    >
      {svg}
    </div>
  )
}
