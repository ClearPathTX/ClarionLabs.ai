import { Icon } from './Icon'

interface SetupGateProps {
  /** Platform label shown in the copy, e.g. "Salesforce", "Google Ads". */
  service: string
  /** What this area does with the connection, e.g. "map your CRM fields". */
  action: string
  /** Jump back to the Connections area. Optional — omitted = no CTA button. */
  onGoToConnections?: () => void
}

/**
 * Dependency gate for a Data Setup area whose work is meaningless until an
 * upstream connection exists. Informational, never blocking — it explains
 * *why* the area is empty and links to where the connection is established.
 *
 * Reuses the warn-soft tile language from the connection hero cards so it
 * reads as part of the same surface, not a parallel system.
 */
export function SetupGate({ service, action, onGoToConnections }: SetupGateProps) {
  return (
    <div className="setup-gate" role="status">
      <span className="setup-gate-icon" aria-hidden>
        <Icon name="info" size={20} />
      </span>
      <div className="setup-gate-body">
        <div className="setup-gate-title">Connect {service} first</div>
        <p className="setup-gate-copy">
          This area needs the {service} connection before you can {action}. Set it up under
          Connections, then come back here.
        </p>
        {onGoToConnections && (
          <button type="button" className="setup-gate-cta" onClick={onGoToConnections}>
            Go to Connections <Icon name="arrow_right" size={13} />
          </button>
        )}
      </div>
    </div>
  )
}
