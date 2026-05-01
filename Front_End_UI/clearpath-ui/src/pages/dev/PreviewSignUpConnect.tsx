import { SignUpConnect, type SourceId, type ConnectionState } from '../../components/auth/SignUpConnect'

/* ============================================================
 * Dev preview — SignUpConnect with all 4 tile states wired via
 * `initialStates`. No real OAuth happens; the onConnect callback
 * just logs to the console so the tile flips to 'connecting'
 * indefinitely (which is exactly what would happen during a real
 * OAuth bounce — the redirect leaves the page).
 * ============================================================ */
const MOCK_STATES: Partial<Record<SourceId, ConnectionState>> = {
  meta_ads:   { status: 'connecting' },
  google_ads: { status: 'connected', accounts: 12 },
  ga4:        { status: 'idle' },
  salesforce: { status: 'error', error: 'Invalid OAuth state — try again' },
  ctm:        { status: 'idle' },
}

export const PreviewSignUpConnect = () => {
  return (
    <SignUpConnect
      initialStates={MOCK_STATES}
      onConnect={(id) => {
        console.log('[preview] onConnect', id)
      }}
      onLaunch={() => alert('[preview] onLaunch — would advance to Stripe payment.')}
      onSkip={() => alert('[preview] onSkip — would advance to Stripe payment without connecting.')}
      onBack={() => window.history.back()}
    />
  )
}

export default PreviewSignUpConnect
