import { useState } from 'react'
import {
  LineChart, CheckCircle2, Shield, Users, AlertCircle,
  HelpCircle, ChevronDown, ExternalLink, Settings, Key, Clock, Copy,
} from 'lucide-react'
import { Button } from '../ui/Button'

/* ============================================================
 * <MetaConnectModal> — shared "Connect Meta Ads" picker.
 * ------------------------------------------------------------
 * Lets the user choose between two connection methods:
 *   1. OAuth (recommended)         — one-click, auto-refreshing
 *   2. System User token (advanced) — server-to-server, non-expiring
 *
 * Used by:
 *   - Settings → Connections page (SaaSConnections) when the user
 *     clicks Connect / Reconnect on the Meta Ads service
 *   - (Optional) Registration step 2 — call sites can choose to
 *     open this modal instead of going straight to OAuth
 *
 * Token handling: the parent owns the textarea value via the
 * `token` + `onTokenChange` props. The submit calls `onTokenSubmit`
 * — parent decides whether to call saasApi.connectMetaWithToken or
 * something else. OAuth path: `onOAuthClick` triggers parent's
 * saasApi.getOAuthUrl + redirect.
 *
 * Internal state owned by the modal: which method is currently
 * selected, whether the long instructions accordion is expanded.
 * Both reset every time `open` flips false→true.
 * ============================================================ */
export interface MetaConnectModalProps {
  open: boolean
  /** True when reconnecting an existing connection (changes copy + button label). */
  reconnect?: boolean
  /** Controlled value for the System User token textarea. */
  token: string
  onTokenChange: (v: string) => void
  /** Disable buttons + show "Verifying…" / "Redirecting…" state. */
  connecting: boolean
  /** Surface-rendered error message (e.g. from a failed token connect). */
  error?: string | null
  /** Close the modal — parent decides whether to clear error/token state. */
  onCancel: () => void
  /** Initiate the OAuth redirect flow. */
  onOAuthClick: () => void
  /** Submit the System User token. */
  onTokenSubmit: () => void
}

export function MetaConnectModal({
  open, reconnect = false, token, onTokenChange,
  connecting, error, onCancel, onOAuthClick, onTokenSubmit,
}: MetaConnectModalProps) {
  const [method, setMethod] = useState<'oauth' | 'token'>('oauth')
  const [showInstructions, setShowInstructions] = useState(false)

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto p-6 rounded-2xl bg-(--surface-2) border border-(--hairline) shadow-2xl">
        {/* Header */}
        <div className="flex items-center gap-3 mb-6">
          <div className="p-2.5 rounded-xl bg-(--accent-2-soft)">
            <LineChart className="w-6 h-6 text-(--accent-2)" />
          </div>
          <div>
            <h3 className="text-base font-semibold text-(--ink)">
              {reconnect ? 'Reconnect' : 'Connect'} Meta Ads
            </h3>
            <p className="text-xs text-(--ink-mute)">Choose how to connect your Meta ad accounts</p>
          </div>
        </div>

        {/* Option Selector */}
        <div className="space-y-3 mb-5">
          {/* Option A: OAuth (Recommended) */}
          <button
            onClick={() => { setMethod('oauth'); setShowInstructions(false) }}
            className={`w-full text-left p-4 rounded-xl border-2 transition-all ${
              method === 'oauth'
                ? 'border-(--accent-2-line) bg-(--accent-2-soft)'
                : 'border-(--hairline) bg-(--surface) hover:border-(--hairline-2)'
            }`}
          >
            <div className="flex items-start gap-3">
              <div className={`mt-0.5 w-4 h-4 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                method === 'oauth' ? 'border-(--accent-2)' : 'border-(--hairline-2)'
              }`}>
                {method === 'oauth' && (
                  <div className="w-2 h-2 rounded-full bg-(--accent-2)" />
                )}
              </div>
              <div className="flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-(--ink)">Sign in with Meta</span>
                  <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-(--accent-2-soft) text-(--accent-2) border border-(--accent-2-line)">Recommended</span>
                </div>
                <p className="text-xs text-(--ink-mute) mt-1">
                  Authorize with your Meta account in one click. We'll automatically detect your ad accounts and keep the connection active. No manual setup required.
                </p>
                <div className="flex items-center gap-3 mt-2">
                  <span className="inline-flex items-center gap-1 text-[10px] text-(--ok)/80">
                    <CheckCircle2 className="w-3 h-3" /> Instant setup
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10px] text-(--ok)/80">
                    <CheckCircle2 className="w-3 h-3" /> Auto-refreshing
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10px] text-(--ok)/80">
                    <CheckCircle2 className="w-3 h-3" /> Self-service
                  </span>
                </div>
              </div>
            </div>
          </button>

          {/* Option B: System User Token (Advanced) */}
          <button
            onClick={() => setMethod('token')}
            className={`w-full text-left p-4 rounded-xl border-2 transition-all ${
              method === 'token'
                ? 'border-(--accent-2-line) bg-(--accent-2-soft)'
                : 'border-(--hairline) bg-(--surface) hover:border-(--hairline-2)'
            }`}
          >
            <div className="flex items-start gap-3">
              <div className={`mt-0.5 w-4 h-4 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                method === 'token' ? 'border-(--accent-2)' : 'border-(--hairline-2)'
              }`}>
                {method === 'token' && (
                  <div className="w-2 h-2 rounded-full bg-(--accent-2)" />
                )}
              </div>
              <div className="flex-1">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-(--ink)">System User Token</span>
                  <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-(--surface-3) text-(--ink-mute) border border-(--hairline)">Advanced</span>
                </div>
                <p className="text-xs text-(--ink-mute) mt-1">
                  For organizations that need server-to-server access independent of any individual user account. Requires creating a Meta App, a System User in Business Manager, assigning ad accounts, and generating a permanent token manually.
                </p>
                <div className="flex items-center gap-3 mt-2">
                  <span className="inline-flex items-center gap-1 text-[10px] text-(--ink-mute)">
                    <Shield className="w-3 h-3" /> Non-expiring token
                  </span>
                  <span className="inline-flex items-center gap-1 text-[10px] text-(--ink-mute)">
                    <Users className="w-3 h-3" /> Not tied to a user
                  </span>
                </div>
              </div>
            </div>
          </button>
        </div>

        {/* OAuth Flow Content */}
        {method === 'oauth' && (
          <div className="space-y-4">
            <div className="p-3.5 bg-(--surface) rounded-xl border border-(--hairline)">
              <p className="text-xs text-(--ink-mute) leading-relaxed">
                You'll be redirected to Meta to sign in and grant ClarionLabs access to your ad accounts.
                After authorizing, you'll select which accounts to sync. Your connection stays active automatically &mdash;
                no token management needed.
              </p>
            </div>

            {error && (
              <div className="flex items-start gap-2 p-3 rounded-lg bg-(--crit-soft) border border-(--crit-line)">
                <AlertCircle className="w-4 h-4 text-(--crit) flex-shrink-0" />
                <p className="text-xs text-(--crit)">{error}</p>
              </div>
            )}

            <div className="flex gap-2.5">
              <button
                className="flex-1 px-4 py-2.5 text-sm text-(--ink-mute) hover:text-(--ink) rounded-lg hover:bg-(--surface-3) transition-colors"
                onClick={onCancel}
              >
                Cancel
              </button>
              <Button
                variant="glow"
                size="sm"
                className="flex-1"
                onClick={onOAuthClick}
                disabled={connecting}
                isLoading={connecting}
              >
                {connecting ? 'Redirecting...' : 'Sign in with Meta'}
              </Button>
            </div>
          </div>
        )}

        {/* System User Token Content */}
        {method === 'token' && (
          <div className="space-y-4">
            {/* Support recommendation */}
            <div className="p-3.5 bg-(--accent-2-soft) rounded-xl border border-(--accent-2-line)">
              <div className="flex items-start gap-2.5">
                <HelpCircle className="w-4 h-4 text-(--accent-2) flex-shrink-0 mt-0.5" />
                <div>
                  <p className="text-xs text-(--accent-2) font-medium">Need help with this setup?</p>
                  <p className="text-xs text-(--ink-mute) mt-1 leading-relaxed">
                    The System User setup involves multiple steps in Meta Business Manager. We highly recommend reaching out to{' '}
                    <a href="mailto:support@clearpathtx.com" className="text-(--accent-2) hover:text-(--accent-2) underline underline-offset-2">
                      support@clearpathtx.com
                    </a>{' '}
                    to schedule an onboarding meeting where we'll walk you through each step.
                  </p>
                </div>
              </div>
            </div>

            {/* Why use System User */}
            <div className="p-3.5 bg-(--surface) rounded-xl border border-(--hairline)">
              <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold mb-2">Why choose a System User?</p>
              <ul className="space-y-1.5">
                <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                  <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                  Token is not tied to any individual's Meta account &mdash; no disruption if someone leaves the organization
                </li>
                <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                  <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                  Non-expiring token eliminates any need for periodic re-authorization
                </li>
                <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                  <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                  Granular control over exactly which ad accounts and permissions are assigned
                </li>
                <li className="text-xs text-(--ink-mute) flex items-start gap-2">
                  <span className="text-(--ink-mute) mt-0.5">&#8226;</span>
                  Preferred for organizations with strict security policies around service accounts
                </li>
              </ul>
            </div>

            {/* Collapsible Instructions */}
            <div className="rounded-xl border border-(--hairline) overflow-hidden">
              <button
                onClick={() => setShowInstructions(!showInstructions)}
                className="w-full flex items-center justify-between p-3.5 bg-(--surface-2) hover:bg-(--surface-3) transition-colors"
              >
                <div className="flex items-center gap-2.5">
                  <HelpCircle className="w-4 h-4 text-(--accent)" />
                  <span className="text-sm font-medium text-(--ink-soft)">Step-by-step setup guide</span>
                </div>
                <ChevronDown className={`w-4 h-4 text-(--ink-mute) transition-transform ${showInstructions ? 'rotate-180' : ''}`} />
              </button>

              {showInstructions && (
                <div className="p-4 bg-(--surface) space-y-4">
                  {/* Prerequisite: Create a Meta App */}
                  <div className="space-y-1.5">
                    <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Prerequisite &mdash; Create a Meta App</p>
                    <div className="space-y-2.5">
                      {[
                        { step: 1, icon: <ExternalLink className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Create a Meta App', desc: <>Go to <a href="https://developers.facebook.com/apps/" target="_blank" rel="noopener noreferrer" className="text-(--accent) hover:text-(--accent) underline underline-offset-2">developers.facebook.com/apps</a>, click <span className="text-(--accent)">Create App</span>, and select all <span className="text-(--ink)">Marketing API</span> use cases during setup.</> },
                        { step: 2, icon: <Settings className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Complete all required actions', desc: <>After the app is created, go to the app <span className="text-(--ink)">Homepage</span>. Complete all required actions listed there before proceeding.</> },
                        { step: 3, icon: <ExternalLink className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Add a Privacy Policy URL', desc: <>Go to <span className="text-(--ink)">Settings &rarr; Basic</span>. Add your website's privacy policy URL in the <span className="text-(--ink)">Privacy Policy URL</span> field. This is required before publishing.</> },
                        { step: 4, icon: <CheckCircle2 className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Publish the app', desc: <>Once all required actions are complete and the privacy policy is set, publish the app to make it <span className="text-(--ok) font-medium">Live</span>.</> },
                      ].map(({ step, icon, title, desc }) => (
                        <div key={step} className="flex gap-2.5">
                          <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                            <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                          </div>
                          <div className="flex-1 pt-0.5">
                            <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                            <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Section 1: Create System User */}
                  <div className="space-y-1.5">
                    <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Step 1 &mdash; Create a System User</p>
                    <a
                      href="https://business.facebook.com/settings/system-users"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center gap-2 px-4 py-2.5 bg-(--accent-2-soft) hover:bg-(--accent-2-soft) rounded-lg border border-(--accent-2-line) transition-colors text-sm"
                    >
                      <ExternalLink className="w-4 h-4 text-(--accent-2)" />
                      <span className="text-(--accent-2) font-medium">Open Meta Business Settings &rarr; System Users</span>
                    </a>
                    <div className="space-y-2.5 mt-2">
                      {[
                        { step: 5, icon: <Settings className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Go to Business Settings', desc: <>In Meta Business Suite, click <span className="text-(--ink)">Settings</span> (gear icon) &rarr; <span className="text-(--ink)">Business Settings</span></> },
                        { step: 6, icon: <Users className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Open System Users', desc: <>In the left sidebar under <span className="text-(--ink)">Users</span>, click <span className="text-(--accent)">System Users</span></> },
                        { step: 7, icon: <Key className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Create a new System User', desc: <>Click <span className="text-(--accent)">Add</span>. Name it <span className="text-(--ink)">"ClarionLabs"</span> and set the role to <span className="text-(--ink)">Admin</span>. Click <span className="text-(--accent)">Create System User</span>.</> },
                      ].map(({ step, icon, title, desc }) => (
                        <div key={step} className="flex gap-2.5">
                          <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                            <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                          </div>
                          <div className="flex-1 pt-0.5">
                            <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                            <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Section 2: Assign Ad Accounts */}
                  <div className="space-y-1.5">
                    <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Step 2 &mdash; Assign Ad Accounts & Request Access</p>
                    <div className="space-y-2.5">
                      {[
                        { step: 8, icon: <Shield className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Add Assets to System User', desc: <>Click the <span className="text-(--accent)">Add Assets</span> button on your new System User.</> },
                        { step: 9, icon: <Users className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Select all Ad Accounts', desc: <>Choose <span className="text-(--ink)">Ad Accounts</span> from the asset type list. Select <span className="text-(--ink)">every ad account</span> you want to track, then toggle on <span className="text-(--ink)">Full Control</span> for each.</> },
                        { step: 10, icon: <CheckCircle2 className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Save & request approval', desc: <>Click <span className="text-(--accent)">Save Changes</span>. If your Business Manager requires approval, another admin will need to accept the System User's access request.</> },
                      ].map(({ step, icon, title, desc }) => (
                        <div key={step} className="flex gap-2.5">
                          <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                            <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                          </div>
                          <div className="flex-1 pt-0.5">
                            <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                            <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>

                  {/* Section 3: Generate Token */}
                  <div className="space-y-1.5">
                    <p className="text-[10px] uppercase tracking-wider text-(--accent)/70 font-semibold">Step 3 &mdash; Generate a Permanent Token</p>
                    <div className="space-y-2.5">
                      {[
                        { step: 11, icon: <Key className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Generate token', desc: <>Click <span className="text-(--accent)">Generate New Token</span> on the System User page. Select the app you created in the prerequisite step from the dropdown.</> },
                        { step: 12, icon: <Shield className="w-3.5 h-3.5 text-(--ink-mute)" />, title: 'Select permissions', desc: <>Check these permissions: <span className="text-(--ink)">ads_read</span>, <span className="text-(--ink)">ads_management</span>, <span className="text-(--ink)">business_management</span>, and <span className="text-(--ink)">read_insights</span>.</> },
                      ].map(({ step, icon, title, desc }) => (
                        <div key={step} className="flex gap-2.5">
                          <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                            <span className="text-[10px] font-bold text-(--ink-mute)">{step}</span>
                          </div>
                          <div className="flex-1 pt-0.5">
                            <div className="flex items-center gap-1.5">{icon}<p className="text-xs text-(--ink) font-medium">{title}</p></div>
                            <p className="text-xs text-(--ink-mute) mt-0.5">{desc}</p>
                          </div>
                        </div>
                      ))}

                      <div className="flex gap-2.5">
                        <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--ok-soft) flex items-center justify-center">
                          <span className="text-[10px] font-bold text-(--ok)">13</span>
                        </div>
                        <div className="flex-1 pt-0.5">
                          <div className="flex items-center gap-1.5">
                            <Clock className="w-3.5 h-3.5 text-(--ok)" />
                            <p className="text-xs text-(--ok) font-medium">Set expiration to "Never"</p>
                          </div>
                          <p className="text-xs text-(--ink-mute) mt-0.5">
                            In the token expiration dropdown, select <span className="text-(--ok) font-medium">"Never"</span>. This ensures your connection stays active permanently.
                          </p>
                        </div>
                      </div>

                      <div className="flex gap-2.5">
                        <div className="flex-shrink-0 w-6 h-6 rounded-full bg-(--surface-3) flex items-center justify-center">
                          <span className="text-[10px] font-bold text-(--ink-mute)">14</span>
                        </div>
                        <div className="flex-1 pt-0.5">
                          <div className="flex items-center gap-1.5">
                            <Copy className="w-3.5 h-3.5 text-(--ink-mute)" />
                            <p className="text-xs text-(--ink) font-medium">Copy token & paste below</p>
                          </div>
                          <p className="text-xs text-(--ink-mute) mt-0.5">
                            Click <span className="text-(--accent)">Generate Token</span>, then copy the token immediately &mdash; you won't be able to see it again.
                          </p>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="p-2.5 bg-(--warn-soft) rounded-lg border border-(--warn-line)">
                    <p className="text-[11px] text-(--warn)/80">
                      <span className="font-medium">Important:</span> Make sure you assign <span className="text-(--ink)">all</span> the ad accounts you want to track before generating the token. The token only has access to accounts assigned to the System User.
                    </p>
                  </div>
                </div>
              )}
            </div>

            {/* Token Input */}
            <div>
              <label className="block text-xs font-medium text-(--ink-mute) mb-1.5">System User Token</label>
              <textarea
                value={token}
                onChange={e => onTokenChange(e.target.value)}
                placeholder="Paste your System User access token..."
                rows={3}
                className="w-full px-3 py-2.5 bg-(--surface) border border-(--hairline) rounded-lg text-sm text-(--ink) placeholder:text-(--ink-mute) focus:border-(--accent) focus:ring-1 focus:ring-(--accent-line) font-mono transition-colors"
              />
              {token && (
                <p className="text-[11px] text-(--ok)/80 mt-1 flex items-center gap-1">
                  <CheckCircle2 className="w-3 h-3" />
                  Token entered ({token.length} chars)
                </p>
              )}
            </div>

            {error && (
              <div className="flex items-start gap-2 p-3 rounded-lg bg-(--crit-soft) border border-(--crit-line)">
                <AlertCircle className="w-4 h-4 text-(--crit) flex-shrink-0" />
                <p className="text-xs text-(--crit)">{error}</p>
              </div>
            )}

            <div className="flex gap-2.5">
              <button
                className="flex-1 px-4 py-2.5 text-sm text-(--ink-mute) hover:text-(--ink) rounded-lg hover:bg-(--surface-3) transition-colors"
                onClick={onCancel}
              >
                Cancel
              </button>
              <Button
                variant="glow"
                size="sm"
                className="flex-1"
                onClick={onTokenSubmit}
                disabled={!token || connecting}
                isLoading={connecting}
              >
                {connecting ? 'Verifying...' : reconnect ? 'Reconnect' : 'Connect Meta Ads'}
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default MetaConnectModal
