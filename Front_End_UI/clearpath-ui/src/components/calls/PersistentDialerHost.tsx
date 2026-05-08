/**
 * PersistentDialerHost — keeps the AutoDialer page mounted across
 * route changes after the rep has visited /auto-dialer at least once
 * during the current session.
 *
 * Why: the dialer owns the WebSocket subscription, the Twilio Voice
 * Device, and all per-call state. Unmounting it on navigation drops
 * the call audio. By keeping it mounted (hidden via CSS when the rep
 * is on another route) we get "call survives navigation" without
 * lifting hundreds of state fields out of the page.
 *
 * Lazy: we don't mount on first authentication — only after the rep
 * actually visits /auto-dialer. This preserves the existing safety
 * property: a tab that has never been to /auto-dialer never registers
 * a Twilio Device, so cross-tab incoming-call auto-accept is still
 * blocked.
 *
 * Refresh: there is no recovery path. Refreshing the page kills the
 * browser-side WebRTC peer (the call's audio is gone the moment the
 * page reloads — that's a fundamental browser constraint, not
 * something we can engineer around). ActiveCallContext attaches a
 * `beforeunload` listener while a call is live so the browser shows
 * its native "leave site?" confirmation; the rep can cancel and stay
 * on the call. We deliberately do NOT try to bounce them back to the
 * dialer or "rehydrate" anything after a refresh — the audio is dead,
 * so the only honest behavior is to make the refresh hard to do
 * accidentally in the first place.
 */

import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { authApi } from '../../services/authApi'
import { TwilioDeviceProvider } from '../../contexts/TwilioDeviceContext'

const AutoDialer = lazy(() =>
  import('../../pages/AutoDialer').then((m) => ({ default: m.AutoDialer })),
)

const RouteLoadingFallback = () => null

export function PersistentDialerHost() {
  const location = useLocation()
  const [hasVisited, setHasVisited] = useState(false)
  const onDialer = location.pathname === '/auto-dialer'

  // Re-evaluate auth on every render. useLocation() forces re-render on
  // every route change so this stays in sync with login/logout flows
  // that triggered a navigation.
  const isAuthed = authApi.isAuthenticated()
  const isClient = authApi.isClient()
  const isStaffAuthed = isAuthed && !isClient

  // Once the rep visits /auto-dialer, stay mounted. We never flip
  // `hasVisited` back to false — the host should stick around for the
  // whole session. (On logout the auth gate below unmounts us anyway.)
  useEffect(() => {
    if (onDialer && isStaffAuthed && !hasVisited) {
      setHasVisited(true)
    }
  }, [onDialer, isStaffAuthed, hasVisited])

  // Auth gate. Internal staff only — SaaS users never use the dialer.
  // We also gate on hasVisited so the host doesn't mount (and doesn't
  // import AutoDialer's bundle) for staff who never open it.
  if (!isStaffAuthed) return null
  if (!hasVisited) return null

  return (
    <DialerHostShell onDialer={onDialer}>
      <Suspense fallback={<RouteLoadingFallback />}>
        <TwilioDeviceProvider>
          <AutoDialer />
        </TwilioDeviceProvider>
      </Suspense>
    </DialerHostShell>
  )
}

/** Shell that hides the dialer subtree when the rep is off-route, but
 *  keeps the DOM (and therefore React state, WebSocket, Twilio Device)
 *  intact. We use `display: none` not `visibility: hidden` because:
 *    - display:none collapses layout (no scroll-jank when re-shown)
 *    - React reconciliation still runs on hidden subtrees, so any WS
 *      payload that updates state still re-renders the (hidden) DOM
 *    - browser audio (WebRTC peer connection) is unaffected by CSS
 *      display — it's tied to the JS Twilio Device, which keeps
 *      running because the React tree is mounted.
 *  Trade-off: chart libraries that read element width on mount may
 *  measure 0 if a chart appears in a `display:none` subtree first.
 *  None of AutoDialer's heavy charts render before user interaction,
 *  so this is acceptable; if it becomes a problem we'd switch to
 *  the off-screen-position trick. */
function DialerHostShell({
  onDialer,
  children,
}: {
  onDialer: boolean
  children: React.ReactNode
}) {
  // Memoize the wrapper style object so the only thing changing
  // between hidden / shown is `display`, not the whole object identity.
  const style = useMemo<React.CSSProperties>(
    () => ({ display: onDialer ? 'block' : 'none' }),
    [onDialer],
  )
  return (
    <div data-persistent-dialer-host="" aria-hidden={!onDialer} style={style}>
      {children}
    </div>
  )
}

export default PersistentDialerHost
