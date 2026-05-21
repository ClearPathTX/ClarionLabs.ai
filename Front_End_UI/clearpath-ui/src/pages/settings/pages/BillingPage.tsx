import { useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { PageBar } from '../SettingsShell'
import { Icon } from '../Icon'
import { Tooltip } from '../sf/Tooltip'
import {
  saasApi,
  type SubscriptionStatus,
  type BillingEvent,
  type BillingPlan,
} from '../../../services/saasApi'
import { useCapability } from '../../../hooks/useCapability'


// ============================================================================
// Formatting helpers
// ============================================================================

const fmtDate = (iso?: string) => {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      month: 'short', day: 'numeric', year: 'numeric',
    })
  } catch {
    return iso
  }
}

const fmtAmount = (cents?: number, currency = 'USD') => {
  if (typeof cents !== 'number') return '—'
  try {
    return new Intl.NumberFormat(undefined, {
      style: 'currency', currency: currency.toUpperCase(),
    }).format(cents / 100)
  } catch {
    return `$${(cents / 100).toFixed(2)}`
  }
}

/** $1,500 / mo formatter. Returns "Custom" for Enterprise (price = 0). */
const fmtTierPrice = (cents: number): string => {
  if (!cents) return 'Custom'
  const dollars = Math.round(cents / 100)
  return `$${dollars.toLocaleString()}`
}

/** Compact token count: 1000000 → "1M", 5000000 → "5M". Mirrors what's
 *  meaningful to a customer reading their usage bar — exact ones digit
 *  doesn't matter, the order of magnitude does. */
const fmtTokens = (n: number): string => {
  if (n >= 1_000_000) {
    const millions = n / 1_000_000
    return `${millions % 1 === 0 ? millions.toFixed(0) : millions.toFixed(1)}M`
  }
  if (n >= 1_000) return `${Math.round(n / 1_000)}K`
  return String(n)
}

const usagePct = (used: number, included: number): number => {
  if (included <= 0) return 0
  return Math.min(100, Math.round((used / included) * 100))
}


// ============================================================================
// Status badge
// ============================================================================

const statusBadge = (
  status: SubscriptionStatus['subscription_status'] | undefined,
  isLegacy: boolean,
) => {
  if (isLegacy) {
    return (
      <span className="badge badge-ok">
        <Icon name="crown" size={10} /> Founding customer
      </span>
    )
  }
  switch (status) {
    case 'active':
      return <span className="badge badge-ok"><span className="dot" />Active</span>
    case 'trialing':
      return <span className="badge badge-ok"><span className="dot" />Trialing</span>
    case 'past_due':
      return <span className="badge badge-warn"><span className="dot" />Past due</span>
    case 'canceled':
      return <span className="badge badge-mute"><span className="dot" />Canceled</span>
    case 'incomplete':
      return <span className="badge badge-warn"><span className="dot" />Incomplete</span>
    default:
      return <span className="badge badge-mute"><span className="dot" />—</span>
  }
}


// ============================================================================
// Usage tile
// ============================================================================

interface UsageTileProps {
  label: string
  used: number
  included: number
  /** Display formatter for `used` and `included` values. */
  fmt: (n: number) => string
  /** Optional helper text shown below the bar. */
  hint?: string
}

function UsageTile({ label, used, included, fmt, hint }: UsageTileProps) {
  const pct = usagePct(used, included)
  const isOver = used > included
  // Heuristic: 80%+ flips to warn; over-cap flips to crit. Below that the
  // bar reads as "you have headroom" and stays accent-tinted.
  const barClass = isOver ? 'bar-crit' : pct >= 80 ? 'bar-warn' : 'bar-ok'
  return (
    <div
      style={{
        background: 'var(--surface-2)',
        border: '1px solid var(--hairline)',
        borderRadius: 'var(--r-md)',
        padding: 16,
      }}
    >
      <div
        style={{
          fontFamily: 'var(--f-mono)',
          fontSize: 10,
          letterSpacing: '0.16em',
          textTransform: 'uppercase',
          color: 'var(--ink-mute)',
          marginBottom: 8,
        }}
      >
        {label}
      </div>
      <div
        style={{
          fontFamily: 'var(--f-display)',
          fontSize: 22,
          fontWeight: 700,
          color: 'var(--ink)',
          marginBottom: 8,
        }}
      >
        {fmt(used)}{' '}
        <span style={{ fontWeight: 400, color: 'var(--ink-mute)', fontSize: 14 }}>
          / {fmt(included)}
        </span>
      </div>
      <div
        style={{
          width: '100%',
          height: 6,
          background: 'var(--surface-3)',
          borderRadius: 999,
          overflow: 'hidden',
          marginBottom: hint ? 8 : 0,
        }}
      >
        <div
          className={barClass}
          style={{
            width: `${Math.max(pct, isOver ? 100 : 0)}%`,
            height: '100%',
            background:
              barClass === 'bar-crit' ? 'var(--crit)'
              : barClass === 'bar-warn' ? 'var(--warn)'
              : 'var(--accent)',
            transition: 'width 0.3s ease',
          }}
        />
      </div>
      {hint && (
        <div style={{ fontSize: 11, color: 'var(--ink-mute)' }}>{hint}</div>
      )}
    </div>
  )
}


// ============================================================================
// Facility usage tile (Epic 12 Phase 6)
//
// Wraps UsageTile so the "Unlimited" rendering for Enterprise / overridden
// orgs doesn't pollute the generic tile. Three rendering modes:
//   - Unlimited (cap === null)                  → big "∞" with no bar
//   - Cap exceeded (used > cap)                 → crit bar + overage hint
//   - Within cap                                → standard usage tile
// ============================================================================

interface FacilityUsageTileProps {
  usage: { used: number; included: number; overage: number }
  cap: number | null
  overrideActive: boolean
  extraMonthlyCents: number
}

function FacilityUsageTile({
  usage,
  cap,
  overrideActive,
  extraMonthlyCents,
}: FacilityUsageTileProps) {
  // Unlimited — Enterprise tier or admin override marked unlimited. Skip the
  // bar entirely; a percentage doesn't mean anything for unbounded.
  if (cap === null) {
    return (
      <div
        style={{
          background: 'var(--surface-2)',
          border: '1px solid var(--hairline)',
          borderRadius: 'var(--r-md)',
          padding: 16,
        }}
      >
        <div
          style={{
            fontFamily: 'var(--f-mono)',
            fontSize: 10,
            letterSpacing: '0.16em',
            textTransform: 'uppercase',
            color: 'var(--ink-mute)',
            marginBottom: 8,
          }}
        >
          Facilities
        </div>
        <div
          style={{
            fontFamily: 'var(--f-display)',
            fontSize: 22,
            fontWeight: 700,
            color: 'var(--ink)',
            marginBottom: 8,
          }}
        >
          {usage.used.toLocaleString()}{' '}
          <span style={{ fontWeight: 400, color: 'var(--ink-mute)', fontSize: 14 }}>
            / Unlimited
          </span>
        </div>
        <div style={{ fontSize: 11, color: 'var(--ink-mute)' }}>
          {overrideActive ? 'Custom contract' : 'Enterprise plan'}
        </div>
      </div>
    )
  }

  // Capped — render through UsageTile with `included` as the *effective* cap.
  // The tier's free allotment may be lower than `cap` when an override is in
  // place; the hint surfaces the overage cost when applicable.
  const hint =
    extraMonthlyCents > 0
      ? `${usage.overage.toLocaleString()} extra · $${(
          extraMonthlyCents / 100
        ).toLocaleString()}/mo`
      : `${Math.max(0, cap - usage.used).toLocaleString()} remaining`

  return (
    <UsageTile
      label="Facilities"
      used={usage.used}
      included={cap}
      fmt={(n) => n.toLocaleString()}
      hint={hint}
    />
  )
}


// ============================================================================
// Page
// ============================================================================

export function BillingPage() {
  const [sub, setSub] = useState<SubscriptionStatus | null>(null)
  const [plans, setPlans] = useState<BillingPlan[]>([])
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
        const msg = e instanceof Error ? e.message : String(e)
        if (!/not found|no subscription/i.test(msg)) setErr(msg)
        return null
      }),
      saasApi.getPlans().catch(() => null),
      saasApi.getBillingHistory(20).catch(() => [] as BillingEvent[]),
    ]).then(([subResp, plansResp, hist]) => {
      if (cancelled) return
      setSub(subResp)
      setPlans(plansResp?.plans || [])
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

  const isLegacy = !!sub?.is_legacy
  const isCanceling = !!sub?.cancel_at_period_end
  const currentTierKey = (sub?.subscription_tier || '').toLowerCase()
  const tierName = sub?.tier_name || 'Pro'

  return (
    <>
      <PageBar
        eyebrow="07 · Plan"
        title="Billing"
        tag={isLegacy
          ? 'You\'re on a founding-customer plan — full Operator-tier access at no charge.'
          : 'Plan, usage, payment, and invoice history.'}
        right={
          // Legacy customers don't have a Stripe customer to manage, and
          // shouldn't see an "Open portal" button anyway. Hide it for them.
          isLegacy ? null
          : canManage ? (
            <button
              className="btn btn-primary btn-sm"
              onClick={handleOpenPortal}
              disabled={portalLoading || !sub?.stripe_customer_id}
              title={
                !sub?.stripe_customer_id
                  ? 'No Stripe customer on file yet'
                  : 'Open Stripe customer portal'
              }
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
          {/* ──────────────────────────────────────────────────────────
              CURRENT PLAN — large hero card with tier, status,
              renewal date, and the two usage tiles.
              ────────────────────────────────────────────────────────── */}
          <div className="bill-hero">
            <div className="bill-hero-band">
              <div className="bill-hero-eye">
                <span className="bill-hero-eye-dot" /> Current plan ·{' '}
                {statusBadge(sub?.subscription_status, isLegacy)}
                {isCanceling && (
                  <span style={{ marginLeft: 10, color: 'var(--warn)' }}>
                    · cancels at period end
                  </span>
                )}
              </div>
            </div>
            <div className="bill-hero-grid">
              <div style={{ minWidth: 0 }}>
                <div className="bill-hero-name">
                  {tierName}<span className="dot">.</span>
                </div>
                <p className="bill-hero-tag">
                  {isLegacy
                    ? 'You\'re a pre-launch Clarion customer. Operator-tier feature access at no charge — thanks for being early.'
                    : sub?.subscription_status === 'trialing'
                      ? 'You\'re currently in your free trial. Pick a plan below before it ends to keep your data flowing.'
                      : 'Active subscription. Use Manage subscription to change plan, payment method, or download invoices.'}
                </p>

                {/* Epic 12 Phase 6 — itemized monthly cost when extra
                    facilities are being billed. Hidden by default; only
                    shows when overage is non-zero. */}
                {sub && sub.tier_extra_monthly_cents > 0 && (
                  <div
                    style={{
                      marginTop: 12,
                      padding: '8px 12px',
                      background: 'var(--surface-3)',
                      borderRadius: 'var(--r-sm)',
                      fontSize: 12,
                      color: 'var(--ink-mute)',
                      fontFamily: 'var(--f-mono)',
                    }}
                  >
                    {fmtAmount(sub.tier_monthly_price_cents)} ({tierName}) +{' '}
                    {sub.facility_usage.overage}{' '}
                    {sub.facility_usage.overage === 1 ? 'extra facility' : 'extra facilities'} (
                    {fmtAmount(sub.tier_extra_monthly_cents)}) ={' '}
                    <strong style={{ color: 'var(--ink)' }}>
                      {fmtAmount(
                        sub.tier_monthly_price_cents + sub.tier_extra_monthly_cents,
                      )}
                    </strong>
                    /mo
                  </div>
                )}

                {/* Usage tiles. Always render — even for legacy customers
                    so they can see how their consumption compares to the
                    Operator caps they're benefiting from. */}
                {sub?.vob_usage && sub?.token_usage && (
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                      gap: 12,
                      marginTop: 16,
                    }}
                  >
                    <UsageTile
                      label="VOB checks this period"
                      used={sub.vob_usage.used}
                      included={sub.vob_usage.included}
                      fmt={(n) => n.toLocaleString()}
                      hint={
                        sub.vob_usage.overage > 0
                          ? `${sub.vob_usage.overage.toLocaleString()} over cap · $1.00/check`
                          : `${(sub.vob_usage.included - sub.vob_usage.used).toLocaleString()} remaining`
                      }
                    />
                    <UsageTile
                      label="Analyst tokens this period"
                      used={sub.token_usage.used}
                      included={sub.token_usage.included}
                      fmt={fmtTokens}
                      hint={
                        sub.token_usage.overage > 0
                          ? `${fmtTokens(sub.token_usage.overage)} over cap · $25/M`
                          : `${fmtTokens(sub.token_usage.included - sub.token_usage.used)} remaining`
                      }
                    />
                    {/* Epic 12 Phase 6 — facility usage. Renders "Unlimited"
                        for Enterprise / overridden orgs by passing the
                        effective cap (which may be `null`) to the tile
                        wrapper below the regular UsageTile.            */}
                    {sub?.facility_usage && (
                      <FacilityUsageTile
                        usage={sub.facility_usage}
                        cap={sub.facility_cap}
                        overrideActive={sub.facility_cap_override_active}
                        extraMonthlyCents={sub.tier_extra_monthly_cents}
                      />
                    )}
                  </div>
                )}

                {/* Stripe identifiers — only meaningful when there's a
                    real Stripe customer behind this org. Hide for legacy. */}
                {!isLegacy && (
                  <div className="bill-hero-stats" style={{ marginTop: 16 }}>
                    <div>
                      <div className="bill-hero-stat-eye">Renews</div>
                      <div className="bill-hero-stat-val" style={{ fontSize: 20 }}>
                        {fmtDate(sub?.current_period_end)}
                      </div>
                    </div>
                    <div>
                      <div className="bill-hero-stat-eye">Customer</div>
                      <div
                        className="bill-hero-stat-val"
                        style={{ fontSize: 13, fontFamily: 'var(--f-mono)' }}
                      >
                        {sub?.stripe_customer_id
                          ? sub.stripe_customer_id.slice(0, 14) + '…'
                          : '—'}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* ──────────────────────────────────────────────────────────
              TIER COMPARISON — Pro / Business / Operator / Enterprise.
              Sources from /saas/billing/plans so the constants in
              app/core/tiers.py are the single source of truth.
              ────────────────────────────────────────────────────────── */}
          {plans.length > 0 && (
            <>
              <div
                style={{
                  fontFamily: 'var(--f-mono)',
                  fontSize: 11,
                  letterSpacing: '0.18em',
                  textTransform: 'uppercase',
                  color: 'var(--ink-mute)',
                  margin: '32px 0 12px',
                }}
              >
                Plans
              </div>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
                  gap: 14,
                }}
              >
                {plans.map((plan) => {
                  const isCurrent = plan.key === currentTierKey
                  return (
                    <div
                      key={plan.key}
                      className={`bill-tier${isCurrent ? ' current' : ''}`}
                      style={{
                        display: 'flex',
                        flexDirection: 'column',
                        // Subtle accent for the customer's current tier
                        outline: isCurrent
                          ? '2px solid var(--accent)'
                          : '1px solid var(--hairline)',
                        outlineOffset: -1,
                      }}
                    >
                      <div className="bill-tier-eye">
                        {isCurrent && <span className="bill-tier-dot" />}
                        {plan.name}
                      </div>
                      <div className="bill-tier-price">
                        {fmtTierPrice(plan.monthly_price_cents)}
                        {plan.monthly_price_cents > 0 && <span>/mo</span>}
                      </div>
                      <div
                        style={{
                          fontSize: 11,
                          color: 'var(--ink-mute)',
                          marginBottom: 8,
                          minHeight: 28,
                        }}
                      >
                        {plan.tagline}
                      </div>
                      <ul
                        className="bill-tier-features"
                        style={{ flex: 1 }}
                      >
                        {plan.features.map((f, i) => <li key={i}>{f}</li>)}
                      </ul>

                      {/* CTA logic:
                          - Current tier (or legacy org viewing Operator): show
                            "Current plan" badge instead of a button
                          - Enterprise: always "Contact sales"
                          - Other tiers: "Upgrade" stub (no Stripe yet — shows
                            a coming-soon tooltip + disabled button) */}
                      {isCurrent || (isLegacy && plan.key === 'operator') ? (
                        <button className="btn btn-primary btn-sm" disabled>
                          {isLegacy && plan.key === 'operator' ? 'Founding plan' : 'Current plan'}
                        </button>
                      ) : !plan.is_self_serve ? (
                        <a
                          className="btn btn-secondary btn-sm"
                          href="mailto:sales@clarionlabs.ai?subject=Enterprise%20plan"
                        >
                          <Icon name="crown" size={12} /> Contact sales
                        </a>
                      ) : (
                        <Tooltip
                          content="Self-serve upgrades coming soon. Contact sales to switch tiers today."
                          side="top"
                        >
                          <button className="btn btn-secondary btn-sm" disabled>
                            Upgrade · soon
                          </button>
                        </Tooltip>
                      )}
                    </div>
                  )
                })}
              </div>
            </>
          )}

          {/* ──────────────────────────────────────────────────────────
              PAYMENT METHOD — Stripe Customer Portal handoff.
              Hidden for legacy customers (no Stripe customer to manage).
              ────────────────────────────────────────────────────────── */}
          {!isLegacy && (
            <div className="card" style={{ marginTop: 24 }}>
              <div className="card-head">
                <div className="card-icon"><Icon name="card" size={20} /></div>
                <div className="card-titles">
                  <div className="card-eyebrow">B.3 · Payment</div>
                  <h3 className="card-title">Payment method</h3>
                  <p className="card-sub">
                    Update your card, billing address, and tax ID in the
                    Stripe customer portal.
                  </p>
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
          )}

          {/* ──────────────────────────────────────────────────────────
              BILLING HISTORY — real events from Stripe webhooks.
              Even legacy customers can see this section (it'll just
              be empty for them since they have no Stripe events).
              ────────────────────────────────────────────────────────── */}
          <div className="card" style={{ marginTop: 24 }}>
            <div className="card-head">
              <div className="card-icon"><Icon name="download" size={20} /></div>
              <div className="card-titles">
                <div className="card-eyebrow">B.5 · History</div>
                <h3 className="card-title">Billing history</h3>
                <p className="card-sub">
                  Recent billing events. Download or refund individual
                  invoices from the Stripe portal.
                </p>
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
                  {isLegacy
                    ? 'No billing events — you\'re on a founding-customer plan.'
                    : 'No billing events yet.'}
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
                      <span className="bill-invoice-desc">
                        {ev.event_type.replace(/_/g, ' ')}
                      </span>
                      <span className="bill-invoice-amt">
                        {fmtAmount(ev.amount_cents, ev.currency)}
                      </span>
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
