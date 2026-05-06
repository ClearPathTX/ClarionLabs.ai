import { Activity } from 'lucide-react'
import { useNavigate } from 'react-router-dom'

interface Props {
  /** Optional alternate copy when the panel is one of many; the full-tab variant uses the default. */
  compact?: boolean
  title?: string
  description?: string
}

export const GA4ConnectPrompt = ({ compact = false, title, description }: Props) => {
  const navigate = useNavigate()

  const heading =
    title ??
    (compact
      ? 'GA4 not connected'
      : 'Connect Google Analytics 4 to unlock deeper insights')
  const desc =
    description ??
    'Landing page performance, scroll depth, traffic sources, and on-site search all live in GA4. Connect a property to enrich every panel here.'

  return (
    <div className="gads-ga4-prompt" role="status">
      <div className="gads-ga4-prompt-icon">
        <Activity size={24} />
      </div>
      <h3>{heading}</h3>
      <p>{desc}</p>
      <button
        className="gads-btn gads-btn-primary"
        type="button"
        onClick={() => navigate('/saas/integrations')}
      >
        Connect GA4
      </button>
    </div>
  )
}
