import type { LucideIcon } from 'lucide-react'

interface PlaceholderTabProps {
  icon: LucideIcon
  title: string
  description: string
}

export const PlaceholderTab = ({ icon: Icon, title, description }: PlaceholderTabProps) => {
  return (
    <div className="ma-panel" style={{ textAlign: 'center', padding: '64px 32px' }}>
      <div
        style={{
          width: 56,
          height: 56,
          borderRadius: 14,
          background: 'linear-gradient(135deg, rgba(0,128,255,0.2), rgba(0,230,230,0.15))',
          border: '1px solid rgba(0,230,230,0.35)',
          color: '#00e6e6',
          display: 'grid',
          placeItems: 'center',
          margin: '0 auto 16px',
        }}
      >
        <Icon size={24} />
      </div>
      <h3 style={{ margin: '0 0 8px', fontSize: 18, fontWeight: 600, color: '#fff' }}>
        {title}
      </h3>
      <p style={{ margin: 0, fontSize: 13, color: '#8b95a5', maxWidth: 420, marginInline: 'auto' }}>
        {description}
      </p>
    </div>
  )
}
