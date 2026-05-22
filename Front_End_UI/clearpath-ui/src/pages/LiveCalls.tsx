/**
 * Live Calls — listen-in / whisper coaching page for the dialer module.
 *
 * Lists every active rep<->lead call in the org with full lead context
 * (phone, facility, form responses, campaign source). Clicking "Listen In"
 * adds the current user to that call's Twilio Conference as a
 * muted+coaching participant (audible only to the rep).
 *
 * The Twilio Voice SDK Device is initialized on page mount via
 * useCoachDevice so the audio path is ready before the user clicks
 * anything. Once a coach is joined, the CoachingContext keeps the floating
 * CoachingBar visible across the rest of the app so the coach can
 * navigate without losing the audio leg.
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import { Headphones, Phone, PhoneOff, Users, MapPin, FileText, Hash } from 'lucide-react'

import { API_BASE_URL } from '../config'
import { authApi } from '../services/authApi'
import { apiFetch } from '../services/apiFetch'
import { useToast } from '../components/ui/Toast'
import { useCoaching } from '../contexts/CoachingContext'

interface CoachInfo {
  coach_id: string
  coach_name: string | null
}

interface LiveCallRow {
  call_sid: string
  rep_id: number
  rep_name: string | null
  lead_id: string | number | null
  lead_name: string | null
  lead_phone: string | null
  lead_state: string | null
  facility_name: string | null
  campaign_name: string | null
  ad_name: string | null
  form_name: string | null
  form_responses: Record<string, unknown> | null
  age_group: string | null
  agent_id: number | null
  agent_name: string | null
  attempt_number: number | null
  retry_step: string | null
  salesforce_lead_id: string | null
  salesforce_instance_url: string | null
  status: string | null
  started_at: string | null
  answered_at: string | null
  rep_picked_up_at: string | null
  is_conference_ready: boolean
  kind: string
  active_coaches: CoachInfo[]
  i_am_coaching: boolean
}

interface LiveCallsResponse {
  calls: LiveCallRow[]
}

const POLL_INTERVAL_MS = 4000

function getAuthHeaders(): HeadersInit {
  const token = authApi.getToken()
  return {
    'Content-Type': 'application/json',
    'X-Requested-With': 'XMLHttpRequest',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

function CallTimer({ startTime }: { startTime: string | null }) {
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    if (!startTime) return
    const start = new Date(startTime).getTime()
    if (isNaN(start)) return
    const tick = () =>
      setElapsed(Math.max(0, Math.floor((Date.now() - start) / 1000)))
    tick()
    const id = setInterval(tick, 1000)
    return () => clearInterval(id)
  }, [startTime])
  if (!startTime) return <span className="font-mono">—</span>
  const m = Math.floor(elapsed / 60)
  const s = elapsed % 60
  return (
    <span className="font-mono">
      {m}:{s.toString().padStart(2, '0')}
    </span>
  )
}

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

/** Render the lead's form_responses as a compact key→value list. */
function FormResponses({ responses }: { responses: Record<string, unknown> | null }) {
  const entries = useMemo(() => {
    if (!responses) return []
    return Object.entries(responses)
      .filter(([, v]) => v !== null && v !== undefined && v !== '')
      .slice(0, 6) // cap so a card doesn't explode
  }, [responses])

  if (entries.length === 0) return null

  return (
    <div
      style={{
        background: 'var(--surface-3, var(--surface-2))',
        border: '1px solid var(--line-soft, var(--line))',
        borderRadius: 'var(--r-sm)',
        padding: '8px 10px',
        display: 'flex',
        flexDirection: 'column',
        gap: 4,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 6,
          fontSize: 10,
          color: 'var(--ink-mute)',
          letterSpacing: '0.1em',
          textTransform: 'uppercase',
        }}
      >
        <FileText size={11} />
        Form responses
      </div>
      {entries.map(([k, v]) => (
        <div
          key={k}
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            gap: 8,
            fontSize: 12,
          }}
        >
          <span style={{ color: 'var(--ink-mute)', flexShrink: 0 }}>{k}:</span>
          <span style={{ color: 'var(--ink)', textAlign: 'right', wordBreak: 'break-word' }}>
            {typeof v === 'object' ? JSON.stringify(v) : String(v)}
          </span>
        </div>
      ))}
    </div>
  )
}

export function LiveCalls() {
  const [calls, setCalls] = useState<LiveCallRow[]>([])
  const [loading, setLoading] = useState(true)
  const [busyCallSid, setBusyCallSid] = useState<string | null>(null)
  const toast = useToast()
  const coaching = useCoaching()
  const coach = coaching.device

  // Tell the context to keep the Twilio Device alive while this page is
  // mounted. The context also keeps the Device alive whenever a session
  // is active, so audio survives route changes mid-coach.
  useEffect(() => {
    coaching.requestDevice(true)
    return () => {
      coaching.requestDevice(false)
    }
  }, [coaching])

  const fetchCalls = useCallback(async () => {
    try {
      const res = await apiFetch(`${API_BASE_URL}/auto-dialer/my/live-calls`, {
        headers: getAuthHeaders(),
      })
      if (!res.ok) {
        setLoading(false)
        return
      }
      const data: LiveCallsResponse = await res.json()
      setCalls(data.calls || [])
    } catch {
      /* polling failures are non-fatal — try again next tick */
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchCalls()
    const id = setInterval(fetchCalls, POLL_INTERVAL_MS)
    return () => clearInterval(id)
  }, [fetchCalls])

  // Keep the active coaching session in sync with poll data so the modal
  // shows up-to-date form responses / facility / etc. without needing a
  // re-join. Doesn't touch joined_at — Twilio Device drives that.
  useEffect(() => {
    if (!coaching.session) return
    const fresh = calls.find((c) => c.call_sid === coaching.session?.call_sid)
    if (!fresh) return
    coaching.setSession({
      call_sid: fresh.call_sid,
      rep_name: fresh.rep_name ?? `Rep ${fresh.rep_id}`,
      rep_id: fresh.rep_id,
      lead_id: fresh.lead_id,
      lead_name: fresh.lead_name,
      lead_phone: fresh.lead_phone,
      lead_state: fresh.lead_state,
      facility_name: fresh.facility_name,
      campaign_name: fresh.campaign_name,
      ad_name: fresh.ad_name,
      form_name: fresh.form_name,
      form_responses: fresh.form_responses,
      age_group: fresh.age_group,
      agent_name: fresh.agent_name,
      attempt_number: fresh.attempt_number,
      salesforce_lead_id: fresh.salesforce_lead_id,
      salesforce_instance_url: fresh.salesforce_instance_url,
      // preserve joined_at — the Twilio in-progress event is the source of truth
      joined_at: coaching.session.joined_at,
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calls])

  const handleListenIn = useCallback(
    async (call: LiveCallRow) => {
      setBusyCallSid(call.call_sid)
      coach.unlockAudio()
      // Seed the coaching session immediately so the floating bar appears
      // the moment the user clicks — even if the SDK takes a moment to
      // accept the incoming leg. `joined_at` stays null until Twilio
      // fires in-progress, which flips the card + bar to "Connected" and
      // auto-opens the CoachingModal.
      coaching.setSession({
        call_sid: call.call_sid,
        rep_name: call.rep_name ?? `Rep ${call.rep_id}`,
        rep_id: call.rep_id,
        lead_id: call.lead_id,
        lead_name: call.lead_name,
        lead_phone: call.lead_phone,
        lead_state: call.lead_state,
        facility_name: call.facility_name,
        campaign_name: call.campaign_name,
        ad_name: call.ad_name,
        form_name: call.form_name,
        form_responses: call.form_responses,
        age_group: call.age_group,
        agent_name: call.agent_name,
        attempt_number: call.attempt_number,
        salesforce_lead_id: call.salesforce_lead_id,
        salesforce_instance_url: call.salesforce_instance_url,
        joined_at: null,
      })
      try {
        const res = await apiFetch(
          `${API_BASE_URL}/auto-dialer/my/listen-in`,
          {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify({ call_sid: call.call_sid }),
          },
        )
        if (!res.ok) {
          const text = await res.text()
          toast.error(`Couldn't join call: ${text}`)
          coaching.setSession(null)
          return
        }
        const data = await res.json()
        if (data.already_coaching) {
          toast.info('You were already coaching this call')
          coaching.markConnected()
        } else {
          toast.success(`Connecting to ${call.rep_name ?? 'rep'}'s call`)
        }
        setCalls((prev) =>
          prev.map((c) =>
            c.call_sid === call.call_sid ? { ...c, i_am_coaching: true } : c,
          ),
        )
      } catch (e) {
        toast.error(`Couldn't join call: ${e instanceof Error ? e.message : e}`)
        coaching.setSession(null)
      } finally {
        setBusyCallSid(null)
      }
    },
    [coach, coaching, toast],
  )

  const handleStopCoaching = useCallback(
    async (call: LiveCallRow) => {
      setBusyCallSid(call.call_sid)
      try {
        await apiFetch(
          `${API_BASE_URL}/auto-dialer/my/listen-out`,
          {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify({ call_sid: call.call_sid }),
          },
        )
        toast.info('Stopped coaching')
        coach.disconnectActiveCall()
        coaching.setSession(null)
        setCalls((prev) =>
          prev.map((c) =>
            c.call_sid === call.call_sid ? { ...c, i_am_coaching: false } : c,
          ),
        )
      } catch (e) {
        toast.error(`Couldn't stop coaching: ${e instanceof Error ? e.message : e}`)
      } finally {
        setBusyCallSid(null)
      }
    },
    [coach, coaching, toast],
  )

  // Wire stopCoaching into CoachingContext so the floating bar (on any
  // other route) can call it. Re-registered every time the active session
  // or handler changes; the context just reads stopRef at call time.
  useEffect(() => {
    coaching.registerStopHandler(async () => {
      if (!coaching.session) return
      const row = calls.find((c) => c.call_sid === coaching.session?.call_sid)
      if (row) {
        await handleStopCoaching(row)
      } else {
        // Row already gone from the list — still try to end the leg so the
        // floating bar disappears and audio drops.
        try {
          await apiFetch(`${API_BASE_URL}/auto-dialer/my/listen-out`, {
            method: 'POST',
            headers: getAuthHeaders(),
            body: JSON.stringify({ call_sid: coaching.session.call_sid }),
          })
        } catch {
          /* ignore */
        }
        coach.disconnectActiveCall()
        coaching.setSession(null)
      }
    })
  }, [coaching, calls, handleStopCoaching, coach])

  return (
    <div
      style={{
        padding: '24px 28px',
        maxWidth: 1200,
        margin: '0 auto',
        color: 'var(--ink)',
      }}
    >
      <header
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 20,
          flexWrap: 'wrap',
          gap: 12,
        }}
      >
        <div>
          <h1
            style={{
              fontSize: 22,
              fontWeight: 600,
              margin: 0,
              display: 'flex',
              alignItems: 'center',
              gap: 10,
            }}
          >
            <Headphones size={20} style={{ color: 'var(--accent)' }} />
            Live Calls
            <span
              className="dialer-pill"
              style={{
                background: 'var(--accent-soft)',
                color: 'var(--accent)',
                fontSize: 12,
              }}
            >
              {calls.length} active
            </span>
          </h1>
          <p
            style={{
              margin: '6px 0 0',
              fontSize: 13,
              color: 'var(--ink-soft)',
            }}
          >
            Listen in to coach a rep — they hear you, the lead doesn't.
          </p>
        </div>

        <div
          style={{
            fontSize: 12,
            color: 'var(--ink-mute)',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
          }}
        >
          <span
            className={
              coach.isRegistered
                ? 'dialer-dot dialer-dot-ok'
                : 'dialer-dot dialer-dot-mute'
            }
          />
          {coach.error
            ? `Audio: ${coach.error}`
            : coach.isRegistered
            ? 'Coach audio ready'
            : 'Connecting audio...'}
        </div>
      </header>

      {loading ? (
        <div
          style={{
            padding: 40,
            textAlign: 'center',
            color: 'var(--ink-soft)',
          }}
        >
          Loading active calls...
        </div>
      ) : calls.length === 0 ? (
        <div
          style={{
            padding: 60,
            textAlign: 'center',
            background: 'var(--surface-2)',
            border: '1px solid var(--line)',
            borderRadius: 'var(--r-lg)',
            color: 'var(--ink-soft)',
          }}
        >
          <Phone
            size={28}
            style={{ color: 'var(--ink-mute)', marginBottom: 12 }}
          />
          <div style={{ fontSize: 15, fontWeight: 500 }}>No active calls</div>
          <div style={{ fontSize: 13, marginTop: 4 }}>
            When a rep is on a live call, it will appear here.
          </div>
        </div>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(360px, 1fr))',
            gap: 16,
          }}
        >
          {calls.map((call) => {
            const busy = busyCallSid === call.call_sid
            const isLiveConnected = !!call.rep_picked_up_at
            const coachIsConnectedHere =
              call.i_am_coaching && coaching.session?.call_sid === call.call_sid && !!coaching.session?.joined_at

            return (
              <div
                key={call.call_sid}
                style={{
                  background: 'var(--surface-2)',
                  border: coachIsConnectedHere
                    ? '2px solid var(--ok)'
                    : '1px solid var(--line)',
                  borderRadius: 'var(--r-md)',
                  padding: 16,
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 12,
                  boxShadow: coachIsConnectedHere
                    ? '0 0 0 4px var(--ok-soft)'
                    : undefined,
                  transition: 'border-color 200ms, box-shadow 200ms',
                }}
              >
                {/* Header: rep → lead + live timer */}
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'flex-start',
                    justifyContent: 'space-between',
                    gap: 10,
                  }}
                >
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span
                        className={
                          isLiveConnected
                            ? 'dialer-dot dialer-dot-ok dialer-dot-pulse'
                            : 'dialer-dot dialer-dot-info dialer-dot-pulse'
                        }
                      />
                      <span style={{ fontWeight: 600, fontSize: 15 }}>
                        {call.rep_name ?? `Rep ${call.rep_id}`}
                      </span>
                      <span style={{ color: 'var(--ink-mute)' }}>→</span>
                      <span style={{ fontSize: 14 }}>
                        {call.lead_name ?? formatPhone(call.lead_phone)}
                      </span>
                    </div>
                    <div
                      style={{
                        fontSize: 12,
                        color: 'var(--ink-soft)',
                        fontFamily: 'monospace',
                      }}
                    >
                      {formatPhone(call.lead_phone)}
                      {call.lead_state ? ` · ${call.lead_state}` : ''}
                    </div>
                  </div>
                  <div
                    style={{
                      fontSize: 12,
                      color: 'var(--ink-mute)',
                      whiteSpace: 'nowrap',
                      textAlign: 'right',
                    }}
                  >
                    <CallTimer startTime={call.rep_picked_up_at ?? call.started_at} />
                    <div style={{ fontSize: 10, letterSpacing: '0.06em' }}>
                      {isLiveConnected ? 'CONNECTED' : 'CONNECTING'}
                    </div>
                  </div>
                </div>

                {/* Source / context row */}
                <div
                  style={{
                    fontSize: 12,
                    color: 'var(--ink-soft)',
                    display: 'flex',
                    gap: 10,
                    flexWrap: 'wrap',
                  }}
                >
                  {call.facility_name && (
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                      }}
                    >
                      <MapPin size={11} />
                      {call.facility_name}
                    </span>
                  )}
                  {call.age_group && (
                    <span className="dialer-pill dialer-pill-mute" style={{ fontSize: 10 }}>
                      {call.age_group}
                    </span>
                  )}
                  {call.attempt_number != null && (
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 4,
                      }}
                    >
                      <Hash size={11} />
                      Attempt {call.attempt_number}
                    </span>
                  )}
                  {call.agent_name && (
                    <span className="dialer-pill" style={{ fontSize: 10, background: 'var(--accent-soft)', color: 'var(--accent)' }}>
                      {call.agent_name}
                    </span>
                  )}
                </div>

                {/* Campaign / ad / form source — only if at least one is set */}
                {(call.campaign_name || call.ad_name || call.form_name) && (
                  <div
                    style={{
                      fontSize: 11,
                      color: 'var(--ink-mute)',
                      lineHeight: 1.4,
                    }}
                  >
                    {call.campaign_name && (
                      <div>📢 {call.campaign_name}</div>
                    )}
                    {call.ad_name && <div>🎯 {call.ad_name}</div>}
                    {call.form_name && <div>📝 {call.form_name}</div>}
                  </div>
                )}

                {/* Form responses — only shown when present and rep has connected */}
                <FormResponses responses={call.form_responses} />

                {/* Other coaches on this call */}
                {call.active_coaches.length > 0 && (
                  <div
                    style={{
                      fontSize: 11,
                      color: 'var(--accent)',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                    }}
                  >
                    <Users size={12} />
                    {call.active_coaches
                      .map((c) => c.coach_name ?? `User ${c.coach_id}`)
                      .join(', ')}{' '}
                    {call.active_coaches.length === 1 ? 'is' : 'are'} coaching
                  </div>
                )}

                {/* Coach connected banner — only when YOU are connected to THIS call */}
                {coachIsConnectedHere && (
                  <div
                    style={{
                      background: 'var(--ok-soft)',
                      border: '1px solid var(--ok-line, var(--ok))',
                      borderRadius: 'var(--r-sm)',
                      padding: '6px 10px',
                      fontSize: 12,
                      color: 'var(--ok)',
                      fontWeight: 600,
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                    }}
                  >
                    <span className="dialer-dot dialer-dot-ok dialer-dot-pulse" />
                    You are coaching — only the rep can hear you
                  </div>
                )}

                {/* Action */}
                {call.i_am_coaching ? (
                  <button
                    type="button"
                    onClick={() => handleStopCoaching(call)}
                    disabled={busy}
                    className="dialer-btn dialer-btn-danger"
                    style={{ width: '100%', justifyContent: 'center', boxSizing: 'border-box' }}
                  >
                    <PhoneOff size={14} />
                    {busy ? 'Stopping...' : 'Stop Coaching'}
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleListenIn(call)}
                    disabled={busy || !call.is_conference_ready}
                    className="dialer-btn dialer-btn-primary"
                    style={{ width: '100%', justifyContent: 'center', boxSizing: 'border-box' }}
                    title={
                      !call.is_conference_ready
                        ? "Call isn't conference-ready yet"
                        : 'Listen in — only the rep will hear you'
                    }
                  >
                    <Headphones size={14} />
                    {busy ? 'Joining...' : 'Listen In'}
                  </button>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
