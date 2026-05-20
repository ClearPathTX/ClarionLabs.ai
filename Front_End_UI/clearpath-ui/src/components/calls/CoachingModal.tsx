/**
 * CoachingModal — full-screen modal that auto-opens when a coach
 * successfully joins a rep's call. Shows everything the coach needs to
 * understand the conversation:
 *   - Lead identity (name, phone, state)
 *   - Source (facility, campaign, ad, form name)
 *   - Form responses (the answers the lead gave)
 *   - Cadence context (age group, attempt #, agent)
 *   - Salesforce link
 *
 * Two primary actions: Stop Coaching (red) and Minimize. Minimizing hides
 * the modal — the CoachingBar takes over as the re-open handle.
 *
 * Mirrors the ClaimModal pattern reps use, intentionally — coaches
 * navigate the same way after the join.
 */

import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Headphones,
  PhoneOff,
  Minimize2,
  X,
  MapPin,
  FileText,
  Hash,
  ExternalLink,
  Megaphone,
  Target,
  ClipboardList,
  Mic,
  MicOff,
} from 'lucide-react'

import { useCoaching } from '../../contexts/CoachingContext'

function formatPhone(phone: string | null): string {
  if (!phone) return '—'
  const digits = phone.replace(/\D/g, '')
  if (digits.length === 11 && digits.startsWith('1')) {
    return `(${digits.slice(1, 4)}) ${digits.slice(4, 7)}-${digits.slice(7)}`
  }
  if (digits.length === 10) {
    return `(${digits.slice(0, 3)}) ${digits.slice(3, 6)}-${digits.slice(6)}`
  }
  return phone
}

function CoachingTimer({ joinedAt }: { joinedAt: string | null }) {
  const [, force] = useState(0)
  useEffect(() => {
    const id = setInterval(() => force((n) => n + 1), 1000)
    return () => clearInterval(id)
  }, [])
  if (!joinedAt) return <span className="font-mono">0:00</span>
  const start = new Date(joinedAt).getTime()
  if (isNaN(start)) return <span className="font-mono">0:00</span>
  const seconds = Math.max(0, Math.floor((Date.now() - start) / 1000))
  const m = Math.floor(seconds / 60)
  const s = seconds % 60
  return (
    <span className="font-mono">
      {m}:{s.toString().padStart(2, '0')}
    </span>
  )
}

export function CoachingModal() {
  const { session, modalMinimized, setModalMinimized, stopCoaching, device } = useCoaching()
  const [stopping, setStopping] = useState(false)

  const formEntries = useMemo(() => {
    if (!session?.form_responses) return []
    return Object.entries(session.form_responses).filter(
      ([, v]) => v !== null && v !== undefined && v !== '',
    )
  }, [session?.form_responses])

  if (!session || modalMinimized) return null

  const isConnected = !!session.joined_at
  const handleStop = async () => {
    setStopping(true)
    try {
      await stopCoaching()
    } finally {
      setStopping(false)
    }
  }

  const sfHref =
    session.salesforce_lead_id && session.salesforce_instance_url
      ? `${session.salesforce_instance_url.replace(/\/$/, '')}/${session.salesforce_lead_id}`
      : null

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Active coaching session"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 4900,
        background: 'rgba(0,0,0,0.55)',
        backdropFilter: 'blur(4px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 20,
      }}
      onClick={(e) => {
        // Click on backdrop minimizes (doesn't stop coaching — that requires the explicit button)
        if (e.target === e.currentTarget) setModalMinimized(true)
      }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: 640,
          maxHeight: '90vh',
          overflow: 'auto',
          background: 'var(--surface)',
          border: '1px solid var(--line)',
          borderRadius: 'var(--r-lg, 16px)',
          boxShadow: '0 24px 60px rgba(0,0,0,.4)',
          color: 'var(--ink)',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        {/* Header */}
        <div
          style={{
            padding: '16px 20px',
            borderBottom: '1px solid var(--line)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: 12,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div
              style={{
                width: 34,
                height: 34,
                borderRadius: '50%',
                background: isConnected ? 'var(--ok-soft)' : 'var(--accent-soft)',
                color: isConnected ? 'var(--ok)' : 'var(--accent)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <Headphones size={16} />
            </div>
            <div style={{ display: 'flex', flexDirection: 'column' }}>
              <div
                style={{
                  fontSize: 11,
                  letterSpacing: '0.12em',
                  fontWeight: 600,
                  textTransform: 'uppercase',
                  color: isConnected ? 'var(--ok)' : 'var(--accent)',
                }}
              >
                {isConnected ? 'Coaching · ' : 'Connecting…'}
                {isConnected && <CoachingTimer joinedAt={session.joined_at} />}
              </div>
              <div style={{ fontSize: 14, color: 'var(--ink-soft)' }}>
                You whisper to {session.rep_name} — the lead can't hear you
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              type="button"
              onClick={() => setModalMinimized(true)}
              title="Minimize — keep coaching, navigate the app"
              aria-label="Minimize coaching modal"
              style={{
                width: 32,
                height: 32,
                borderRadius: 8,
                background: 'transparent',
                border: '1px solid var(--line)',
                color: 'var(--ink-soft)',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <Minimize2 size={14} />
            </button>
            <button
              type="button"
              onClick={() => setModalMinimized(true)}
              title="Close (minimize)"
              aria-label="Close coaching modal"
              style={{
                width: 32,
                height: 32,
                borderRadius: 8,
                background: 'transparent',
                border: '1px solid var(--line)',
                color: 'var(--ink-soft)',
                cursor: 'pointer',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <X size={14} />
            </button>
          </div>
        </div>

        {/* Body */}
        <div style={{ padding: '20px', display: 'flex', flexDirection: 'column', gap: 18 }}>
          {/* Lead block */}
          <section style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div
              style={{
                fontSize: 10,
                letterSpacing: '0.12em',
                color: 'var(--ink-mute)',
                textTransform: 'uppercase',
              }}
            >
              Lead
            </div>
            <div style={{ fontSize: 20, fontWeight: 600 }}>
              {session.lead_name || 'Unknown lead'}
            </div>
            <div
              style={{
                fontSize: 14,
                fontFamily: 'monospace',
                color: 'var(--ink-soft)',
              }}
            >
              {formatPhone(session.lead_phone)}
              {session.lead_state ? ` · ${session.lead_state}` : ''}
            </div>
          </section>

          {/* Context pills */}
          <section style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {session.facility_name && (
              <span
                className="dialer-pill"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  background: 'var(--surface-2)',
                  color: 'var(--ink-soft)',
                }}
              >
                <MapPin size={11} /> {session.facility_name}
              </span>
            )}
            {session.age_group && (
              <span
                className="dialer-pill"
                style={{ background: 'var(--surface-2)', color: 'var(--ink-soft)' }}
              >
                {session.age_group}
              </span>
            )}
            {session.attempt_number != null && (
              <span
                className="dialer-pill"
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                  background: 'var(--surface-2)',
                  color: 'var(--ink-soft)',
                }}
              >
                <Hash size={11} /> Attempt {session.attempt_number}
              </span>
            )}
            {session.agent_name && (
              <span
                className="dialer-pill"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                {session.agent_name}
              </span>
            )}
          </section>

          {/* Campaign / ad / form source */}
          {(session.campaign_name || session.ad_name || session.form_name) && (
            <section
              style={{
                background: 'var(--surface-2)',
                border: '1px solid var(--line)',
                borderRadius: 'var(--r-sm, 8px)',
                padding: '10px 12px',
                fontSize: 13,
                color: 'var(--ink-soft)',
                display: 'flex',
                flexDirection: 'column',
                gap: 6,
              }}
            >
              {session.campaign_name && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Megaphone size={12} style={{ color: 'var(--ink-mute)' }} />
                  <span style={{ color: 'var(--ink-mute)' }}>Campaign:</span>
                  <span>{session.campaign_name}</span>
                </div>
              )}
              {session.ad_name && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <Target size={12} style={{ color: 'var(--ink-mute)' }} />
                  <span style={{ color: 'var(--ink-mute)' }}>Ad:</span>
                  <span>{session.ad_name}</span>
                </div>
              )}
              {session.form_name && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <ClipboardList size={12} style={{ color: 'var(--ink-mute)' }} />
                  <span style={{ color: 'var(--ink-mute)' }}>Form:</span>
                  <span>{session.form_name}</span>
                </div>
              )}
            </section>
          )}

          {/* Form responses */}
          {formEntries.length > 0 && (
            <section
              style={{
                background: 'var(--surface-2)',
                border: '1px solid var(--line)',
                borderRadius: 'var(--r-sm, 8px)',
                padding: '12px 14px',
                display: 'flex',
                flexDirection: 'column',
                gap: 8,
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 6,
                  fontSize: 11,
                  letterSpacing: '0.12em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                }}
              >
                <FileText size={12} />
                Lead's form responses
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                {formEntries.map(([k, v]) => (
                  <div
                    key={k}
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'minmax(120px, 35%) 1fr',
                      gap: 12,
                      fontSize: 13,
                      borderBottom: '1px dashed var(--line-soft, var(--line))',
                      paddingBottom: 6,
                    }}
                  >
                    <div style={{ color: 'var(--ink-mute)' }}>{k}</div>
                    <div style={{ color: 'var(--ink)', wordBreak: 'break-word' }}>
                      {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Salesforce link */}
          {sfHref && (
            <a
              href={sfHref}
              target="_blank"
              rel="noreferrer"
              className="dialer-btn dialer-btn-secondary"
              style={{
                alignSelf: 'flex-start',
                textDecoration: 'none',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
              }}
            >
              <ExternalLink size={13} />
              Open lead in Salesforce
            </a>
          )}

          {/* Coaching guidance */}
          {isConnected && (
            <section
              style={{
                background: device.isMicMuted ? 'var(--surface-2)' : 'var(--ok-soft)',
                border: `1px solid ${device.isMicMuted ? 'var(--line)' : 'var(--ok-line, var(--ok))'}`,
                borderRadius: 'var(--r-sm, 8px)',
                padding: '10px 12px',
                fontSize: 12,
                color: device.isMicMuted ? 'var(--ink-soft)' : 'var(--ok)',
                fontWeight: 500,
                display: 'flex',
                alignItems: 'center',
                gap: 8,
              }}
            >
              <span
                className={
                  device.isMicMuted
                    ? 'dialer-dot dialer-dot-mute'
                    : 'dialer-dot dialer-dot-ok dialer-dot-pulse'
                }
              />
              {device.isMicMuted
                ? `Your mic is muted. ${session.rep_name} cannot hear you right now.`
                : `You are live. ${session.rep_name} can hear you. The lead cannot.`}
            </section>
          )}
        </div>

        {/* Footer */}
        <div
          style={{
            padding: '12px 20px',
            borderTop: '1px solid var(--line)',
            display: 'flex',
            gap: 8,
            justifyContent: 'space-between',
            alignItems: 'center',
            background: 'var(--surface-2)',
            position: 'sticky',
            bottom: 0,
            flexWrap: 'wrap',
          }}
        >
          <button
            type="button"
            onClick={() => setModalMinimized(true)}
            className="dialer-btn dialer-btn-ghost"
            style={{ boxSizing: 'border-box' }}
          >
            <Minimize2 size={13} />
            Minimize
          </button>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              type="button"
              onClick={device.toggleMicMute}
              disabled={!isConnected}
              className={
                device.isMicMuted
                  ? 'dialer-btn dialer-btn-primary'
                  : 'dialer-btn dialer-btn-secondary'
              }
              style={{ boxSizing: 'border-box' }}
              title={
                device.isMicMuted
                  ? 'Unmute your mic — the rep will be able to hear you again'
                  : 'Mute your mic — the rep will stop hearing you until you unmute'
              }
            >
              {device.isMicMuted ? <MicOff size={13} /> : <Mic size={13} />}
              {device.isMicMuted ? 'Unmute Mic' : 'Mute Mic'}
            </button>
            <button
              type="button"
              onClick={handleStop}
              disabled={stopping}
              className="dialer-btn dialer-btn-danger"
              style={{ boxSizing: 'border-box' }}
            >
              <PhoneOff size={13} />
              {stopping ? 'Stopping…' : 'Stop Coaching'}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  )
}
