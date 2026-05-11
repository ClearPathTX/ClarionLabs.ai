import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { ConnectionsPanel } from '../../saas/SaaSConnections'

interface Props {
  /** % completion shown in the SF hero card (0-100). Mapping page derives this from its data hook. */
  salesforceMappingPct?: number
  onGoToMapping: () => void
}

export function ConnectionsPage({ salesforceMappingPct = 0, onGoToMapping }: Props) {
  const pct = Math.max(0, Math.min(100, Math.round(salesforceMappingPct)))
  return (
    <>
      <PageBar
        eyebrow="02 · Integrations"
        title="Connections"
        tag="The data sources flowing into Clarion. Salesforce is the most critical — configure mapping under the dedicated tab."
      />

      {/* Salesforce hero — links to SF Mapping */}
      <div className="sf-hero-card">
        <div className="sf-hero-logo">SF</div>
        <div style={{ minWidth: 0 }}>
          <div className="sf-hero-name">
            Salesforce
            <span className="badge badge-ok"><span className="dot" />Active</span>
            {pct < 100 && (
              <span className="badge badge-warn">
                <Icon name="alert" size={10} /> Mapping {pct}%
              </span>
            )}
          </div>
          <div className="sf-hero-sub">
            Lead, Opportunity, Campaign objects · the most critical connection in Clarion. Configure mapping to power attribution, funnel reporting, and channel ROAS.
          </div>
        </div>
        <div className="sf-hero-progress">
          <div className="sf-hero-progress-eye">MAPPING</div>
          <div className="sf-hero-progress-val">
            {pct}
            <span>%</span>
          </div>
          <div className="sf-hero-bar">
            <div style={{ width: pct + '%' }} />
          </div>
        </div>
        <button className="btn btn-primary" onClick={onGoToMapping}>
          Configure mapping →
        </button>
      </div>

      {/* Embedded ConnectionsPanel — keeps OAuth flows, modals, discovery wiring intact */}
      <div className="settings-connections-classic">
        <ConnectionsPanel />
      </div>
    </>
  )
}
