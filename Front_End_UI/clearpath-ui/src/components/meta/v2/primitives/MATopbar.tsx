import type { LucideIcon } from 'lucide-react'

export interface MATabDef {
  id: string
  label: string
  icon: LucideIcon
}

interface MATopbarProps {
  title?: string
  subtitle?: string
  tabs?: MATabDef[]
  activeTab?: string
  onTab?: (id: string) => void
  accountInitials?: string
  accountName?: string
  accountSubtitle?: string
  right?: React.ReactNode
}

export const MATopbar = ({
  title = 'Meta Ads',
  subtitle = 'FACEBOOK · INSTAGRAM · MESSENGER · AUDIENCE NETWORK',
  tabs,
  activeTab,
  onTab,
  accountInitials = 'CL',
  accountName = 'ClarionLabs',
  accountSubtitle = 'Meta Business',
  right,
}: MATopbarProps) => {
  return (
    <div className="ma-top">
      <div className="ma-top-row">
        <div className="ma-top-brand">
          <div className="ma-top-mark">
            <img src="/clearpath-logo.png" alt="" />
          </div>
          <div>
            <h1 className="ma-top-title">{title}</h1>
            <p className="ma-top-sub">{subtitle}</p>
          </div>
        </div>
        <div className="ma-top-right">
          {right}
          <button className="ma-top-profile" type="button">
            <div className="ma-top-av">{accountInitials}</div>
            <div className="ma-top-meta">
              <b>{accountName}</b>
              <span>{accountSubtitle}</span>
            </div>
          </button>
        </div>
      </div>
      {tabs && tabs.length > 0 && (
        <div className="ma-tabs">
          {tabs.map(t => {
            const Icon = t.icon
            return (
              <button
                key={t.id}
                type="button"
                className={`ma-tab ${activeTab === t.id ? 'ma-tab-active' : ''}`}
                onClick={() => onTab?.(t.id)}
              >
                <Icon size={14} />
                {t.label}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}
