import { Link, useNavigate } from 'react-router-dom'
import { ArrowLeft, ChevronRight } from 'lucide-react'

export interface DrillCrumb {
  label: string
  to?: string
}

interface Props {
  breadcrumb: DrillCrumb[]
  title: string
  subtitle?: string
  backTo?: string
}

export const GADrillHeader = ({ breadcrumb, title, subtitle, backTo }: Props) => {
  const navigate = useNavigate()
  return (
    <div style={{ marginBottom: 24 }}>
      {backTo && (
        <button
          type="button"
          className="gads-linkbtn"
          onClick={() => navigate(backTo)}
          style={{ marginBottom: 12 }}
        >
          <ArrowLeft size={12} />
          Back
        </button>
      )}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          fontSize: 12,
          color: 'var(--ink-mute)',
          marginBottom: 6,
        }}
      >
        {breadcrumb.map((c, i) => (
          <span
            key={`${c.label}-${i}`}
            style={{ display: 'flex', alignItems: 'center', gap: 6 }}
          >
            {c.to ? (
              <Link
                to={c.to}
                style={{ color: 'var(--accent)', textDecoration: 'none' }}
              >
                {c.label}
              </Link>
            ) : (
              <span style={{ color: 'var(--ink)' }}>{c.label}</span>
            )}
            {i < breadcrumb.length - 1 && <ChevronRight size={12} opacity={0.5} />}
          </span>
        ))}
      </div>
      <h1
        style={{
          margin: 0,
          fontSize: 28,
          fontWeight: 600,
          color: 'var(--ink)',
          letterSpacing: '-0.02em',
        }}
      >
        {title}
      </h1>
      {subtitle && (
        <p
          style={{
            margin: '6px 0 0',
            fontSize: 13,
            color: 'var(--ink-soft)',
          }}
        >
          {subtitle}
        </p>
      )}
    </div>
  )
}
