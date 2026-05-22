import { useCallback, useEffect, useState } from 'react'
import { AlertTriangle, ExternalLink, RefreshCw } from 'lucide-react'

import { saasApi } from '../../services/saasApi'

/* MetaLeadsAccessBanner — surfaces orgs whose Meta Pages aren't actually
 * delivering leads despite a successful webhook subscription, because the
 * Business admin hasn't assigned ClarionLabs as a CRM in Meta Business
 * Manager → Business Settings → Integrations → Leads Access.
 *
 * The Celery probe (every 6h) writes the per-Page status; this banner reads
 * it and prompts the admin with a direct link to the Leads Access page in
 * Business Manager and a "Re-check" button that dispatches an on-demand
 * probe via POST /saas/meta/leads-access-status/recheck.
 *
 * Self-suppressing: renders nothing when needs_attention === false. Polls
 * on visibilitychange so it picks up the new state when the user tabs back
 * after fixing the assignment in Business Manager.
 *
 * Tone reuses `mc-trial-banner` tokens for visual consistency with
 * SubscriptionStatusBanner and TrialBanner. */

interface LeadsAccessPage {
  page_id: string
  page_name: string | null
  status: 'revoked' | 'stale'
  last_checked_at: string | null
  last_lead_received_at: string | null
}

const LEADS_ACCESS_URL = 'https://business.facebook.com/settings/leads-access'

export const MetaLeadsAccessBanner = () => {
  const [pages, setPages] = useState<LeadsAccessPage[] | null>(null)
  const [rechecking, setRechecking] = useState(false)

  const load = useCallback(async () => {
    try {
      const data = await saasApi.getMetaLeadsAccessStatus()
      setPages(data.needs_attention ? data.pages : [])
    } catch {
      // Don't surface errors here — banner is best-effort. If the endpoint
      // is unreachable we just don't show anything.
      setPages([])
    }
  }, [])

  useEffect(() => {
    load()
    const onVisible = () => {
      if (document.visibilityState === 'visible') void load()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [load])

  const recheck = useCallback(async () => {
    setRechecking(true)
    try {
      await saasApi.recheckMetaLeadsAccess()
      // The probe runs async in Celery; give it a beat then reload.
      setTimeout(() => {
        void load()
        setRechecking(false)
      }, 4000)
    } catch {
      setRechecking(false)
    }
  }, [load])

  if (!pages || pages.length === 0) return null

  const revoked = pages.filter((p) => p.status === 'revoked')
  const tone = revoked.length > 0 ? 'crit' : 'warn'

  const message = (() => {
    if (revoked.length === 1) {
      const name = revoked[0].page_name || revoked[0].page_id
      return `Meta leads aren't reaching ClarionLabs for "${name}". Assign ClarionLabs as a CRM in Meta Business Manager → Leads Access to start receiving leads.`
    }
    if (revoked.length > 1) {
      return `Meta leads aren't reaching ClarionLabs for ${revoked.length} Pages. Assign ClarionLabs as a CRM in Meta Business Manager → Leads Access to start receiving leads.`
    }
    // stale only
    const stale = pages[0]
    const name = stale.page_name || stale.page_id
    return `"${name}" hasn't sent a lead in 14+ days. Verify ClarionLabs is still assigned in Meta Business Manager → Leads Access.`
  })()

  return (
    <div className={`mc-trial-banner mc-trial-banner--${tone}`} role="status">
      <div className="mc-trial-banner__inner">
        <div className="mc-trial-banner__lead">
          <AlertTriangle className="mc-trial-banner__icon" aria-hidden />
          <span className="mc-trial-banner__msg">{message}</span>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <a
            href={LEADS_ACCESS_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="mc-trial-banner__cta"
          >
            Open Leads Access
            <ExternalLink size={14} style={{ marginLeft: 6, verticalAlign: -2 }} aria-hidden />
          </a>
          <button
            type="button"
            onClick={recheck}
            disabled={rechecking}
            className="mc-trial-banner__cta"
            aria-label="Re-check Leads Access status"
          >
            <RefreshCw
              size={14}
              style={{
                marginRight: 6,
                verticalAlign: -2,
                animation: rechecking ? 'spin 1s linear infinite' : undefined,
              }}
              aria-hidden
            />
            {rechecking ? 'Checking…' : 'Re-check'}
          </button>
        </div>
      </div>
    </div>
  )
}
