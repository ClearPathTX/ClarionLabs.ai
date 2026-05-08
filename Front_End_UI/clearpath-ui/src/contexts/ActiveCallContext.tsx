/**
 * ActiveCallContext — pub/sub between the always-mounted dialer page
 * and global UI surfaces (claim modal, mini call bar) that need to be
 * reachable from any route.
 *
 * Why this exists: the rep needs to navigate anywhere mid-call without
 * losing audio or losing access to the claim modal. AutoDialer remains
 * the owner of the WebSocket + Twilio Device + call state — it just
 * publishes the bits other surfaces care about into this context, and
 * registers handler functions (hang-up, claim/keep-in-dialer) that the
 * other surfaces invoke through the context.
 *
 * Stale-closure-proof: handlers are stored in a ref and accessed
 * through callable wrappers on the context value. Consumers do
 * `ctx.hangup()` (not `ctx.handlers.hangup()`), and the wrapper reads
 * the ref *at call time* — so a MiniCallBar that destructured the ctx
 * before AutoDialer registered its handler still calls the latest
 * registered function.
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

/** Subset of AutoDialer's local ClaimModalData shape — kept loose so
 *  the global context doesn't have to track every field AutoDialer
 *  tacks on internally. The fields present here are the ones MiniCallBar
 *  and any future global call surfaces actually read.
 *
 *  Intentionally NOT carrying an index signature: AutoDialer's local
 *  shape is wider (it adds salesforce_lead_id, transfer_to_number, etc.)
 *  but those fields are irrelevant to global surfaces and would force
 *  every consumer to type-narrow. AutoDialer publishes with a structural
 *  cast — see the publish effect there. */
export interface ClaimModalData {
  lead_id: string | number
  lead_name?: string | null
  lead_phone?: string | null
  lead_state?: string | null
  facility_name?: string | null
  campaign_name?: string | null
  ad_name?: string | null
  form_name?: string | null
  form_responses?: Record<string, unknown> | null
  call_sid?: string | null
  /** ISO date string for when the call connected. Matches AutoDialer's
   *  internal payload exactly (don't mutate when publishing). */
  timestamp?: string | null
  attempts?: number | null
  last_outcome?: string | null
  agent_name?: string | null
  age_group?: string | null
}

interface RegisteredHandlers {
  /** Hang up the active call. The implementation must also re-open
   *  the claim modal so the rep is forced to disposition the lead. */
  hangup: () => Promise<void> | void
  /** Re-show a previously dismissed claim modal for the same call. */
  reopenClaimModal: () => void
}

const noop = () => {}
const noopAsync = async () => {}

export interface ActiveCallContextValue {
  // ── Claim modal state ────────────────────────────────────
  claimModalData: ClaimModalData | null
  setClaimModalData: (data: ClaimModalData | null) => void

  /** True while the rep has hit "minimize" on the claim modal but
   *  hasn't dispositioned yet. The modal hides; the underlying lead
   *  data is preserved in AutoDialer's claimModalDataRef so it can be
   *  re-shown via reopenClaimModal(). Drives:
   *    • MiniCallBar visibility on /auto-dialer (it normally hides
   *      there, but we want it as the "re-open" handle when the modal
   *      is minimized)
   *    • hasLiveCall — minimization shouldn't make us "forget" the
   *      call is in flight, otherwise the floating bar would vanish */
  claimModalMinimized: boolean
  setClaimModalMinimized: (m: boolean) => void

  // ── Call lifecycle flags (mirrored from AutoDialer) ──────
  isCallActive: boolean
  setIsCallActive: (active: boolean) => void

  /** Snapshot of the Twilio Device's call presence. AutoDialer pushes
   *  `!!twilioDevice.activeCall` into this so MiniCallBar/etc. can
   *  detect the very-early window where audio is up but no claim
   *  modal data has been populated yet. */
  hasTwilioCall: boolean
  setHasTwilioCall: (has: boolean) => void

  disconnectReason: string | null
  setDisconnectReason: (r: string | null) => void

  isSubmittingDecision: boolean
  setIsSubmittingDecision: (s: boolean) => void

  // ── Handler registration (AutoDialer wires these on mount) ─
  registerHandlers: (handlers: Partial<RegisteredHandlers>) => () => void

  // ── Stable wrapped handlers — always read latest ref ─────
  hangup: () => Promise<void> | void
  reopenClaimModal: () => void

  // ── Convenience derived flag ─────────────────────────────
  hasLiveCall: boolean
}

const ActiveCallContext = createContext<ActiveCallContextValue | null>(null)

export function ActiveCallProvider({ children }: { children: ReactNode }) {
  const [claimModalData, setClaimModalDataState] = useState<ClaimModalData | null>(null)
  const [claimModalMinimized, setClaimModalMinimizedState] = useState(false)
  const [isCallActive, setIsCallActiveState] = useState(false)
  const [hasTwilioCall, setHasTwilioCallState] = useState(false)
  const [disconnectReason, setDisconnectReasonState] = useState<string | null>(null)
  const [isSubmittingDecision, setIsSubmittingDecisionState] = useState(false)

  // Handlers live in a ref so registering them never triggers re-renders
  // of the consumers that only care about state. AutoDialer registers on
  // mount (via useEffect) and the returned cleanup unregisters on unmount.
  const handlersRef = useRef<RegisteredHandlers>({
    hangup: noopAsync,
    reopenClaimModal: noop,
  })

  // We use stable setter wrappers (referentially stable across renders)
  // so consumers' effects with these in their dep arrays don't re-fire
  // every time anything else in the context changes.
  const setClaimModalData = useCallback((d: ClaimModalData | null) => setClaimModalDataState(d), [])
  const setClaimModalMinimized = useCallback((m: boolean) => setClaimModalMinimizedState(m), [])
  const setIsCallActive = useCallback((a: boolean) => setIsCallActiveState(a), [])
  const setHasTwilioCall = useCallback((h: boolean) => setHasTwilioCallState(h), [])
  const setDisconnectReason = useCallback((r: string | null) => setDisconnectReasonState(r), [])
  const setIsSubmittingDecision = useCallback((s: boolean) => setIsSubmittingDecisionState(s), [])

  // registerHandlers replaces the registered slots and returns a cleanup
  // that *clears the slot* (back to no-op) rather than restoring the
  // previous value. AutoDialer is the only publisher in this app and
  // re-registers cleanly when its dep array changes; restoring a "prev"
  // closure on cleanup has caused subtle bugs where an effect re-run
  // would briefly point hangup() at the prior twilioDevice reference
  // (now stale). Clear-on-unmount is the safer invariant.
  const registerHandlers = useCallback((next: Partial<RegisteredHandlers>) => {
    handlersRef.current = { ...handlersRef.current, ...next }
    return () => {
      if (next.hangup) handlersRef.current.hangup = noopAsync
      if (next.reopenClaimModal) handlersRef.current.reopenClaimModal = noop
    }
  }, [])

  // Stable wrappers. Consumers call these directly — they always read
  // the *current* ref value so no stale closure can sneak in.
  const hangup = useCallback(() => handlersRef.current.hangup(), [])
  const reopenClaimModal = useCallback(() => handlersRef.current.reopenClaimModal(), [])

  // hasLiveCall is "anything in flight": Twilio audio up, claim modal
  // open or minimized, or a disposition still being submitted. Errs on
  // the side of showing the mini call bar / keeping the dialer host
  // mounted, which is the safer default for a sales rep.
  const hasLiveCall =
    isCallActive ||
    claimModalData !== null ||
    claimModalMinimized ||
    hasTwilioCall ||
    isSubmittingDecision

  const value = useMemo<ActiveCallContextValue>(
    () => ({
      claimModalData,
      setClaimModalData,
      claimModalMinimized,
      setClaimModalMinimized,
      isCallActive,
      setIsCallActive,
      hasTwilioCall,
      setHasTwilioCall,
      disconnectReason,
      setDisconnectReason,
      isSubmittingDecision,
      setIsSubmittingDecision,
      registerHandlers,
      hangup,
      reopenClaimModal,
      hasLiveCall,
    }),
    [
      claimModalData,
      claimModalMinimized,
      isCallActive,
      hasTwilioCall,
      disconnectReason,
      isSubmittingDecision,
      hasLiveCall,
      setClaimModalData,
      setClaimModalMinimized,
      setIsCallActive,
      setHasTwilioCall,
      setDisconnectReason,
      setIsSubmittingDecision,
      registerHandlers,
      hangup,
      reopenClaimModal,
    ],
  )

  // Block refresh / tab-close while a call is in flight. Refreshing
  // kills the browser-side WebRTC peer (the call's audio is gone the
  // moment the page reloads — there is no way to recover it), so the
  // right behavior is to warn the rep before that destructive action
  // happens, not to "recover" after the fact.
  //
  // Browser-controlled dialog: modern browsers ignore custom strings
  // and show a generic "Leave site?" / "Changes you made may not be
  // saved" prompt. The important behavior — giving the rep a chance to
  // cancel — works in every supported browser. setting returnValue is
  // the legacy-but-still-required incantation for Chrome/Edge.
  useEffect(() => {
    if (!hasLiveCall) return
    const handler = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      // Some browsers still need a non-empty returnValue to actually
      // show the dialog. The string itself is not displayed.
      e.returnValue = ''
      return ''
    }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [hasLiveCall])

  return (
    <ActiveCallContext.Provider value={value}>
      {children}
    </ActiveCallContext.Provider>
  )
}

export function useActiveCall(): ActiveCallContextValue {
  const ctx = useContext(ActiveCallContext)
  if (!ctx) {
    throw new Error('useActiveCall must be used within an ActiveCallProvider')
  }
  return ctx
}

/** Soft variant — returns null instead of throwing. Useful for surfaces
 *  that may render before the provider mounts (auth pages, etc.). */
export function useActiveCallSoft(): ActiveCallContextValue | null {
  return useContext(ActiveCallContext)
}
