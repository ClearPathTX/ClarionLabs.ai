import { useEffect, useState } from 'react'
import { Phone, Mail } from 'lucide-react'
import { MADrawer, useDrillState } from '../primitives'
import { saasApi, type MetaLead } from '../../../../services/saasApi'

/**
 * Leads-by-status drawer.
 *
 * Opens when `?drill=lead-status:<status>` is in the URL — typically set by
 * clicking a step in the Lead Pipeline funnel on Overview. Pulls the most
 * recent matching leads from saasApi (which queries OrganizationMetaLead)
 * and renders them in a compact list with phone / email actions.
 *
 * Status values are the canonical OrganizationMetaLead.status values:
 *   new | contacted | qualified | promoted | archived
 * Plus 'all' for the "Lead form submits" step which has no status filter.
 */

const STATUS_LABEL: Record<string, string> = {
  all: 'All Meta leads',
  new: 'New leads',
  contacted: 'Contacted leads',
  qualified: 'Qualified leads',
  promoted: 'Admitted leads',
  archived: 'Disqualified leads',
}

const initials = (l: MetaLead): string => {
  const source =
    l.full_name || `${l.first_name ?? ''} ${l.last_name ?? ''}`.trim()
  if (!source) return '??'
  return source
    .split(/\s+/)
    .slice(0, 2)
    .map(s => s[0]?.toUpperCase() ?? '')
    .join('')
}

const timeAgo = (iso: string | null): string => {
  if (!iso) return '—'
  try {
    const t = new Date(iso).getTime()
    const mins = Math.max(0, Math.round((Date.now() - t) / 60_000))
    if (mins < 60) return `${mins}m ago`
    const hours = Math.round(mins / 60)
    if (hours < 24) return `${hours}h ago`
    const days = Math.round(hours / 24)
    return `${days}d ago`
  } catch {
    return iso.slice(0, 10)
  }
}

export const LeadsByStatusDrawer = () => {
  const drill = useDrillState()
  const target = drill.drawer
  const open = !!target && target.kind === 'lead-status'
  const status = open && target.kind === 'lead-status' ? target.status : null

  const [leads, setLeads] = useState<MetaLead[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open || !status) return
    let cancelled = false
    setLoading(true)
    setError(null)
    setLeads([])
    // saasApi.getMetaLeads doesn't take a status filter today — pull a
    // generous window and filter client-side. If perf becomes an issue
    // we'll add a `?status=` param to the backend endpoint.
    saasApi
      .getMetaLeads({ per_page: 200, sort: 'created_time', order: 'desc' })
      .then(r => {
        if (cancelled) return
        const filtered =
          status === 'all' ? r.leads : r.leads.filter(l => l.status === status)
        setLeads(filtered)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Leads by status load failed', err)
        setError('Could not load leads')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [open, status])

  if (!open || !status) return null

  return (
    <MADrawer
      open={open}
      onClose={() => drill.closeDrawer()}
      title={STATUS_LABEL[status] ?? `Leads · ${status}`}
      subtitle={`${leads.length} match${leads.length === 1 ? '' : 'es'} · most recent first`}
    >
      {loading && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>Loading leads…</div>
      )}
      {error && !loading && (
        <div style={{ color: 'var(--crit)', fontSize: 13 }}>{error}</div>
      )}
      {!loading && !error && leads.length === 0 && (
        <div style={{ color: 'var(--ink-mute)', fontSize: 13 }}>
          No leads match this status in the recent window.
        </div>
      )}
      {!loading && !error && leads.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {leads.slice(0, 50).map(l => {
            const name =
              l.full_name ||
              `${l.first_name ?? ''} ${l.last_name ?? ''}`.trim() ||
              'Unnamed lead'
            const source = l.campaign_name || l.ad_name || l.form_name || 'Direct'
            const loc = [l.city, l.state].filter(Boolean).join(', ') || l.state || '—'
            return (
              <div
                key={l.meta_lead_id}
                style={{
                  display: 'grid',
                  gridTemplateColumns: '36px 1fr auto',
                  alignItems: 'center',
                  gap: 12,
                  padding: 10,
                  background: 'var(--surface-2)',
                  border: '1px solid var(--hairline)',
                  borderRadius: 'var(--r-md)',
                }}
              >
                <div
                  style={{
                    width: 36,
                    height: 36,
                    borderRadius: 9,
                    background: 'var(--accent-soft)',
                    color: 'var(--accent)',
                    display: 'grid',
                    placeItems: 'center',
                    fontWeight: 600,
                    fontSize: 12,
                  }}
                >
                  {initials(l)}
                </div>
                <div style={{ minWidth: 0 }}>
                  <div
                    style={{
                      fontSize: 13,
                      color: 'var(--ink)',
                      fontWeight: 500,
                      whiteSpace: 'nowrap',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                    }}
                  >
                    {name}
                  </div>
                  <div
                    style={{
                      fontSize: 11,
                      color: 'var(--ink-mute)',
                      display: 'flex',
                      gap: 8,
                      flexWrap: 'wrap',
                    }}
                  >
                    <span>{loc}</span>
                    <span>·</span>
                    <span>{source}</span>
                    <span>·</span>
                    <span>{timeAgo(l.created_time ?? l.created_at)}</span>
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 4 }}>
                  {l.phone_number && (
                    <a
                      className="ma-iconbtn"
                      href={`tel:${l.phone_number}`}
                      aria-label="Call"
                      onClick={e => e.stopPropagation()}
                    >
                      <Phone size={12} />
                    </a>
                  )}
                  {l.email && (
                    <a
                      className="ma-iconbtn"
                      href={`mailto:${l.email}`}
                      aria-label="Email"
                      onClick={e => e.stopPropagation()}
                    >
                      <Mail size={12} />
                    </a>
                  )}
                </div>
              </div>
            )
          })}
          {leads.length > 50 && (
            <div
              style={{
                color: 'var(--ink-mute)',
                fontSize: 11.5,
                textAlign: 'center',
                marginTop: 8,
              }}
            >
              Showing first 50 of {leads.length}. Use the Leads tab for the
              full list with filtering + Kanban view.
            </div>
          )}
        </div>
      )}
    </MADrawer>
  )
}
