import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon, type IconName } from '../Icon'
import { Tooltip } from '../sf/Tooltip'
import { saasApi, type SubscriptionStatus, type BillingEvent } from '../../../services/saasApi'
import { useCapability } from '../../../hooks/useCapability'

interface AddOn {
  name: string
  sub: string
  price: string
  cta: string
  status: 'available' | 'locked'
  icon: IconName
}
// Add-on catalog is still hardcoded — the Stripe backend doesn't expose
// a products endpoint yet. Tracked in the ClickUp ticket for full
// catalog wiring. The plan tier card below pulls from real subscription state.
const ADDONS: AddOn[] = [
  { name: 'B.E.N. (Benefits Eligibility Navigator)', sub: 'Automated insurance verification across 240+ payers',
    price: 'Custom', cta: 'Contact sales', status: 'available', icon: 'shield' },
  { name: 'Media Generator', sub: 'AI-powered ad creative generation & variant testing',
    price: 'Custom', cta: 'Contact sales', status: 'available', icon: 'sparkle' },
  { name: 'Advanced Attribution', sub: 'Multi-touch attribution with custom decay models',
    price: '$1,200/mo', cta: 'Contact sales', status: 'available', icon: 'activity' },
  { name: 'Dedicated CSM', sub: 'Named customer success manager + quarterly business reviews',
    price: 'Included on Enterprise', cta: 'Upgrade plan', status: 'locked', icon: 'crown' },
]

const TIER_LABELS: Record<string, string> = {
  free: 'Free',
  starter: 'Starter',
  professional: 'Professional',
  enterprise: 'Enterprise',
  trial: 'Trial',
}

const fmtDate = (iso?: string) => {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
  } catch {
    return iso
  }
}

const fmtAmount = (cents?: number, currency = 'USD') => {
  if (typeof cents !== 'number') return '—'
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency: currency.toUpperCase() }).format(cents / 100)
  } catch {
    return `$${(cents / 100).toFixed(2)}`
  }
}

const tierLabel = (raw?: string) => {
  if (!raw) return 'Free'
  const lower = raw.toLowerCase()
  return TIER_LABELS[lower] || raw.charAt(0).toUpperCase() + raw.slice(1)
}

const statusBadge = (status?: SubscriptionStatus['subscription_status']) => {
  switch (status) {
    case 'active': return <span className="badge badge-ok"><span className="dot" />Active</span>
    case 'trialing': return <span className="badge badge-ok"><span className="dot" />Trialing</span>
    case 'past_due': return <span className="badge badge-warn"><span className="dot" />Past due</span>
    case 'canceled': return <span className="badge badge-mute"><span className="dot" />Canceled</span>
    case 'incomplete': return <span className="badge badge-warn"><span className="dot" />Incomplete</span>
    default: return <span className="badge badge-mute"><span className="dot" />—</span>
  }
}

export function BillingPage() {
  const [sub, setSub] = useState<SubscriptionStatus | null>(null)
  const [history, setHistory] = useState<BillingEvent[]>([])
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState<string | null>(null)
  const [portalLoading, setPortalLoading] = useState(false)
  const { allowed: canManage } = useCapability('settings.billing.manage')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setErr(null)
    Promise.all([
      saasApi.getSubscriptionStatus().catch((e) => {
        if (cancelled) return null
        // Missing subscription is not an error — render the empty / free state
        const msg = e instanceof Error ? e.message : String(e)
        if (!/not found|no subscription/i.test(msg)) setErr(msg)
        return null
      }),
      saasApi.getBillingHistory(20).catch(() => [] as BillingEvent[]),
    ]).then(([subResp, hist]) => {
      if (cancelled) return
      setSub(subResp)
      setHistory(hist || [])
    }).finally(() => {
      if (!cancelled) setLoading(false)
    })
    return () => { cancelled = true }
  }, [])

  const handleOpenPortal = async () => {
    setPortalLoading(true)
    try {
      const ret = window.location.href
      const resp = await saasApi.createPortalSession(ret)
      if (resp.portal_url) window.location.href = resp.portal_url
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to open billing portal')
    } finally {
      setPortalLoading(false)
    }
  }

  const tier = tierLabel(sub?.subscription_tier)
  const tierLower = (sub?.subscription_tier || '').toLowerCase()
  const isCanceling = !!sub?.cancel_at_period_end

  return (
    <>
      <PageBar
        eyebrow="07 · Plan"
        title="Billing"
        tag="Plan, add-ons, payment, and invoice history."
        right={
          canManage ? (
            <button
              className="btn btn-primary btn-sm"
              onClick={handleOpenPortal}
              disabled={portalLoading || !sub?.stripe_customer_id}
              title={!sub?.stripe_customer_id ? 'No Stripe customer on file yet' : 'Open Stripe customer portal'}
            >
              {portalLoading ? <Loader2 size={14} className="animate-spin" /> : <Icon name="settings" size={14} />}
              Manage subscription
            </button>
          ) : (
            <Tooltip
              content="You don't have permission to manage billing. Ask an admin or the workspace owner."
              side="bottom"
              align="end"
            >
              <button className="btn btn-primary btn-sm" disabled>
                <Icon name="settings" size={14} />
                Manage subscription
              </button>
            </Tooltip>
          )
        }
      />

      {err && (
        <div className="msg error" role="alert">
          <Icon name="alert" size={14} /> {err}
        </div>
      )}

      {loading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
          <Loader2 className="animate-spin" />
        </div>
      ) : (
        <>
          {/* HERO — driven by real subscription state */}
          <div className="bill-hero">
            <div className="bill-hero-band">
              <div className="bill-hero-eye">
                <span className="bill-hero-eye-dot" /> Current plan · {statusBadge(sub?.subscription_status)}
                {isCanceling && <span style={{ marginLeft: 10, color: 'var(--warn)' }}>· cancels at period end</span>}
              </div>
            </div>
            <div className="bill-hero-grid">
              <div>
                <div className="bill-hero-name">
                  {tier}<span className="dot">.</span>
                </div>
                <p className="bill-hero-tag">
                  {sub
                    ? 'Subscription state is synced live from Stripe. Use Manage subscription to change plan, payment method, or download invoices.'
                    : 'No active subscription. Contact sales or upgrade to unlock billing details here.'}
                </p>
                <div className="bill-hero-stats">
                  <div>
                    <div className="bill-hero-stat-eye">Status</div>
                    <div className="bill-hero-stat-val" style={{ fontSize: 20 }}>
                      {sub?.subscription_status ? sub.subscription_status.replace(/_/g, ' ') : '—'}
                    </div>
                  </div>
                  <div>
                    <div className="bill-hero-stat-eye">Renews</div>
                    <div className="bill-hero-stat-val" style={{ fontSize: 20 }}>{fmtDate(sub?.current_period_end)}</div>
                  </div>
                  <div>
                    <div className="bill-hero-stat-eye">Customer</div>
                    <div className="bill-hero-stat-val" style={{ fontSize: 13, fontFamily: 'var(--f-mono)' }}>
                      {sub?.stripe_customer_id ? sub.stripe_customer_id.slice(0, 14) + '…' : '—'}
                    </div>
                  </div>
                  <div>
                    <div className="bill-hero-stat-eye">Subscription</div>
                    <div className="bill-hero-stat-val" style={{ fontSize: 13, fontFamily: 'var(--f-mono)' }}>
                      {sub?.stripe_subscription_id ? sub.stripe_subscription_id.slice(0, 14) + '…' : '—'}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Tiers — still a reference list; selecting a tier hands off to the Stripe portal */}
          <div className="bill-tiers">
            <div className={`bill-tier${tierLower === 'starter' ? ' current' : ''}`}>
              <div className="bill-tier-eye">{tierLower === 'starter' && <span className="bill-tier-dot" />} Starter</div>
              <div className="bill-tier-price">$600<span>/mo</span></div>
              <ul className="bill-tier-features">
                <li>3 ad platform connections</li>
                <li>Salesforce sync (one-way)</li>
                <li>5 seats, email support</li>
              </ul>
              <button className="btn btn-ghost btn-sm" onClick={handleOpenPortal} disabled={portalLoading || !sub?.stripe_customer_id}>
                {tierLower === 'starter' ? 'Current plan' : 'Switch in portal'}
              </button>
            </div>
            <div className={`bill-tier${tierLower === 'professional' ? ' current' : ''}`}>
              <div className="bill-tier-eye">
                {tierLower === 'professional' && <span className="bill-tier-dot" />} Professional
              </div>
              <div className="bill-tier-name">Professional</div>
              <div className="bill-tier-price">$2,400<span>/mo</span></div>
              <ul className="bill-tier-features">
                <li>Unlimited connections &amp; seats</li>
                <li>Full bidirectional Salesforce sync</li>
                <li>Pulse insights + custom dashboards</li>
                <li>Priority Slack-shared support</li>
              </ul>
              <button
                className={`btn ${tierLower === 'professional' ? 'btn-primary' : 'btn-secondary'} btn-sm`}
                onClick={handleOpenPortal}
                disabled={portalLoading || !sub?.stripe_customer_id}
              >
                {tierLower === 'professional' ? 'Current plan' : 'Switch in portal'}
              </button>
            </div>
            <div className={`bill-tier${tierLower === 'enterprise' ? ' current' : ''}`}>
              <div className="bill-tier-eye">{tierLower === 'enterprise' && <span className="bill-tier-dot" />} Enterprise</div>
              <div className="bill-tier-price">Custom</div>
              <ul className="bill-tier-features">
                <li>Dedicated CSM + named SE</li>
                <li>SSO, SCIM, audit log streaming</li>
                <li>Custom data residency · BAA</li>
                <li>99.95% SLA + 24/7 oncall</li>
              </ul>
              <a className="btn btn-secondary btn-sm" href="mailto:sales@clarionlabs.io?subject=Enterprise%20plan">
                <Icon name="crown" size={12} /> Talk to sales
              </a>
            </div>
          </div>

          {/* Add-ons — reference catalog (preview) */}
          <div className="card">
            <div className="card-head">
              <div className="card-icon rose"><Icon name="sparkle" size={20} /></div>
              <div className="card-titles">
                <div className="card-eyebrow">B.2 · Modules <span className="preview-chip">Preview</span></div>
                <h3 className="card-title">Add-ons</h3>
                <p className="card-sub">Optional capability modules. Contact sales to add to your plan.</p>
              </div>
            </div>
            <div className="bill-addons">
              {ADDONS.map((a) => (
                <div key={a.name} className={`bill-addon${a.status === 'locked' ? ' locked' : ''}`}>
                  <div className="bill-addon-icon"><Icon name={a.icon} size={18} /></div>
                  <div className="bill-addon-body">
                    <div className="bill-addon-name">{a.name}</div>
                    <div className="bill-addon-sub">{a.sub}</div>
                    <div className="bill-addon-price">{a.price}</div>
                  </div>
                  <a
                    className={`btn btn-sm ${a.status === 'locked' ? 'btn-ghost' : 'btn-secondary'}`}
                    href={`mailto:sales@clarionlabs.io?subject=${encodeURIComponent(a.name)}`}
                  >
                    {a.cta}<Icon name="chevron_r" size={12} />
                  </a>
                </div>
              ))}
            </div>
          </div>

          {/* Payment + Contact — payment method UI deferred; portal handles it */}
          <div className="card">
            <div className="card-head">
              <div className="card-icon"><Icon name="card" size={20} /></div>
              <div className="card-titles">
                <div className="card-eyebrow">B.3 · Payment</div>
                <h3 className="card-title">Payment method</h3>
                <p className="card-sub">Update your card, billing address, and tax ID in the Stripe customer portal.</p>
              </div>
              <div className="card-aside">
                <button
                  className="btn btn-secondary btn-sm"
                  onClick={handleOpenPortal}
                  disabled={portalLoading || !sub?.stripe_customer_id}
                >
                  Open portal
                </button>
              </div>
            </div>
          </div>

          {/* Billing history — real billing events */}
          <div className="card">
            <div className="card-head">
              <div className="card-icon"><Icon name="download" size={20} /></div>
              <div className="card-titles">
                <div className="card-eyebrow">B.5 · History</div>
                <h3 className="card-title">Billing history</h3>
                <p className="card-sub">Recent billing events. Download or refund individual invoices from the Stripe portal.</p>
              </div>
            </div>
            <div>
              {history.length === 0 ? (
                <div
                  style={{
                    padding: 40,
                    textAlign: 'center',
                    color: 'var(--ink-mute)',
                    fontSize: 13,
                    background: 'var(--surface-2)',
                    border: '1px dashed var(--hairline)',
                    borderRadius: 'var(--r-md)',
                  }}
                >
                  No billing events yet.
                </div>
              ) : (
                <>
                  <div className="bill-invoices-head">
                    <span>Date</span>
                    <span>Event</span>
                    <span>Description</span>
                    <span>Amount</span>
                    <span>Status</span>
                  </div>
                  {history.map((ev) => (
                    <div key={ev.id} className="bill-invoice-row">
                      <span className="bill-invoice-date">{fmtDate(ev.created_at)}</span>
                      <span className="bill-invoice-num">{ev.event_type}</span>
                      <span className="bill-invoice-desc">{ev.event_type.replace(/_/g, ' ')}</span>
                      <span className="bill-invoice-amt">{fmtAmount(ev.amount_cents, ev.currency)}</span>
                      <span>
                        {ev.status
                          ? <span className="badge badge-ok"><span className="dot" />{ev.status}</span>
                          : <span className="badge badge-mute">—</span>}
                      </span>
                    </div>
                  ))}
                </>
              )}
            </div>
          </div>
        </>
      )}
    </>
  )
}
