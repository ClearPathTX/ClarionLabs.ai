/**
 * CoachingContext — global state for an active whisper-coaching session.
 *
 * One coach can only coach one call at a time (Twilio gives each coach
 * Device identity a single audio leg). The context lets the LiveCalls page
 * own the join/leave flow, but exposes the active state + a "stop" handler
 * to a global floating bar so the user can navigate anywhere in the app
 * without losing the coach audio.
 *
 * Mirrors the pattern used by ActiveCallContext for the rep's call.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'

import { useCoachDevice, type CoachDeviceState } from '../hooks/useCoachDevice'

export interface ActiveCoachingSession {
  /** The lead-call SID the coach has joined. */
  call_sid: string
  /** The rep currently on the call (display name). */
  rep_name: string
  rep_id: number | null
  /** Lead identity */
  lead_id: string | number | null
  lead_name: string | null
  lead_phone: string | null
  lead_state: string | null
  /** Source context */
  facility_name: string | null
  campaign_name: string | null
  ad_name: string | null
  form_name: string | null
  form_responses: Record<string, unknown> | null
  /** Cadence */
  age_group: string | null
  agent_name: string | null
  attempt_number: number | null
  /** Salesforce */
  salesforce_lead_id: string | null
  salesforce_instance_url: string | null
  /** When the coach actually joined (Twilio in-progress event). Null while
   *  the coach leg is still ringing — the modal/bar show "Connecting..."
   *  in that window. */
  joined_at: string | null
}

interface CoachingContextValue {
  /** The session the coach is currently in, or null. */
  session: ActiveCoachingSession | null
  setSession: (s: ActiveCoachingSession | null) => void
  /** Mark the session as fully connected (Twilio fired in-progress). */
  markConnected: () => void
  /** Stop coaching. Calls the registered handler from LiveCalls. */
  stopCoaching: () => Promise<void> | void
  /** LiveCalls registers its stop handler here so the floating bar can
   *  invoke it without import gymnastics. */
  registerStopHandler: (fn: () => Promise<void> | void) => void
  /** Twilio Voice SDK Device state for the coach. Lives at App root so
   *  the audio leg survives route changes. LiveCalls flips
   *  `requestDevice(true)` on mount; once a session is active the hook
   *  keeps the Device registered regardless of what page the user is on. */
  device: CoachDeviceState
  /** LiveCalls calls this when it mounts to opt into having the coach
   *  Device initialized. Idempotent. */
  requestDevice: (wanted: boolean) => void
  /** Whether the full coaching modal is hidden (minimized) so the user
   *  can navigate around. The floating bar acts as the re-open handle.
   *  Auto-opened (set to false) once on a fresh successful join. */
  modalMinimized: boolean
  setModalMinimized: (m: boolean) => void
}

const noopAsync = async () => {}

const CoachingContext = createContext<CoachingContextValue | null>(null)

export function CoachingProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<ActiveCoachingSession | null>(null)
  const [pageWantsDevice, setPageWantsDevice] = useState(false)
  const [modalMinimized, setModalMinimized] = useState(true)
  const stopRef = useRef<() => Promise<void> | void>(noopAsync)
  const autoOpenedCallSidRef = useRef<string | null>(null)

  // Keep the Device alive while (a) a page has opted in OR (b) we have an
  // active session. Without (b), navigating away from LiveCalls mid-call
  // would tear down the Device and drop the coach's audio leg.
  const deviceEnabled = pageWantsDevice || !!session
  const device = useCoachDevice(deviceEnabled)

  const requestDevice = useCallback((wanted: boolean) => {
    setPageWantsDevice(wanted)
  }, [])

  const registerStopHandler = useCallback(
    (fn: () => Promise<void> | void) => {
      stopRef.current = fn
    },
    [],
  )

  const stopCoaching = useCallback(async () => {
    try {
      await stopRef.current()
    } catch {
      /* swallow — stop is best-effort */
    }
  }, [])

  const markConnected = useCallback(() => {
    setSession((prev) =>
      prev && !prev.joined_at
        ? { ...prev, joined_at: new Date().toISOString() }
        : prev,
    )
  }, [])

  // Flip the session to "connected" whenever the Device reports an active
  // call. Lives here (not in LiveCalls) so the flip works even after the
  // user has navigated away.
  useEffect(() => {
    if (device.activeCall && session && !session.joined_at) {
      markConnected()
    }
  }, [device.activeCall, session, markConnected])

  // Auto-open the modal exactly once per session, the moment the join
  // succeeds. Tracked by call_sid so re-entering coaching on the same call
  // (rare) re-opens. Once the user minimizes, this effect doesn't re-open
  // until a different call is coached.
  useEffect(() => {
    if (session && session.joined_at && autoOpenedCallSidRef.current !== session.call_sid) {
      autoOpenedCallSidRef.current = session.call_sid
      setModalMinimized(false)
    }
  }, [session])

  // If the active call disappears (lead hangs up, rep hangs up, network
  // drop), clear the session so the floating bar disappears.
  const hadCallRef = useRef(false)
  useEffect(() => {
    if (device.activeCall) {
      hadCallRef.current = true
    } else if (hadCallRef.current && session) {
      // Was on a call, now isn't — clean up.
      hadCallRef.current = false
      setSession(null)
      autoOpenedCallSidRef.current = null
      setModalMinimized(true)
    }
  }, [device.activeCall, session])

  const value = useMemo<CoachingContextValue>(
    () => ({
      session,
      setSession,
      markConnected,
      stopCoaching,
      registerStopHandler,
      device,
      requestDevice,
      modalMinimized,
      setModalMinimized,
    }),
    [session, markConnected, stopCoaching, registerStopHandler, device, requestDevice, modalMinimized],
  )

  return <CoachingContext.Provider value={value}>{children}</CoachingContext.Provider>
}

export function useCoaching(): CoachingContextValue {
  const ctx = useContext(CoachingContext)
  if (!ctx) {
    throw new Error('useCoaching must be used within CoachingProvider')
  }
  return ctx
}
