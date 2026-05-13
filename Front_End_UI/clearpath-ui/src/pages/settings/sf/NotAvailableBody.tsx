import { Icon } from '../Icon'

interface NotAvailableBodyProps {
  title: string
  body: string
  cta?: { label: string; onClick: () => void }
}

export function NotAvailableBody({ title, body, cta }: NotAvailableBodyProps) {
  return (
    <div
      style={{
        padding: 50,
        textAlign: 'center',
        background: 'var(--surface-2)',
        border: '1.5px dashed var(--divider)',
        borderRadius: 'var(--r-card)',
      }}
    >
      <div
        style={{
          width: 56,
          height: 56,
          borderRadius: 16,
          background: 'var(--surface-3)',
          color: 'var(--ink-mute)',
          display: 'inline-grid',
          placeItems: 'center',
          marginBottom: 16,
        }}
      >
        <Icon name="info" size={24} />
      </div>
      <h3
        style={{
          margin: 0,
          fontFamily: 'var(--f-display)',
          fontSize: 20,
          fontWeight: 700,
          letterSpacing: '-0.015em',
          color: 'var(--ink)',
        }}
      >
        {title}
      </h3>
      <p
        style={{
          margin: '8px auto 0',
          color: 'var(--ink-soft)',
          maxWidth: 480,
          fontSize: 14,
          lineHeight: 1.55,
        }}
      >
        {body}
      </p>
      {cta && (
        <button className="btn btn-primary btn-sm" style={{ marginTop: 18 }} onClick={cta.onClick}>
          {cta.label} →
        </button>
      )}
    </div>
  )
}
