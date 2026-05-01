import { useEffect, useMemo, useState } from 'react'
import {
  Columns,
  List as ListIcon,
  MoreHorizontal,
  Phone,
  MessageCircle,
  Filter,
} from 'lucide-react'
import { saasApi, type MetaLead } from '../../../../services/saasApi'

interface Props {
  refreshNonce?: number
}

type View = 'list' | 'kanban'
type StageKey = 'new' | 'contacted' | 'qualified' | 'promoted' | 'archived'

const STAGE_CONFIG: Array<{
  key: StageKey
  label: string
  pillClass: string
  color: string
}> = [
  { key: 'new', label: 'New', pillClass: 'ma-stage-new', color: '#00e6e6' },
  { key: 'contacted', label: 'Contacted', pillClass: 'ma-stage-contacted', color: '#0080ff' },
  { key: 'qualified', label: 'Qualified', pillClass: 'ma-stage-scheduled', color: '#a855f7' },
  { key: 'promoted', label: 'Admitted', pillClass: 'ma-stage-admitted', color: '#6B9D3E' },
  { key: 'archived', label: 'Disqualified', pillClass: 'ma-stage-disqualified', color: '#8b95a5' },
]

const stageFor = (status: string): StageKey => {
  if (status === 'promoted' || status === 'admitted') return 'promoted'
  if (status === 'qualified') return 'qualified'
  if (status === 'contacted') return 'contacted'
  if (status === 'disqualified' || status === 'archived') return 'archived'
  return 'new'
}

const initials = (lead: MetaLead): string => {
  const source = lead.full_name || `${lead.first_name ?? ''} ${lead.last_name ?? ''}`.trim()
  if (!source) return '??'
  return source
    .split(/\s+/)
    .slice(0, 2)
    .map(s => s[0]?.toUpperCase() || '')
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

const LeadRow = ({ lead }: { lead: MetaLead }) => {
  const stage = stageFor(lead.status)
  const cfg = STAGE_CONFIG.find(s => s.key === stage)!
  const name = lead.full_name || `${lead.first_name ?? ''} ${lead.last_name ?? ''}`.trim() || 'Unnamed lead'
  const loc =
    [lead.city, lead.state].filter(Boolean).join(', ') ||
    lead.state ||
    '—'
  const source = lead.campaign_name || lead.ad_name || lead.form_name || 'Direct'
  return (
    <div className="ma-leadcard">
      <div className="ma-leadcard-av">{initials(lead)}</div>
      <div>
        <div className="ma-leadcard-name">{name}</div>
        <div className="ma-leadcard-meta">
          <span>{loc}</span>
          {lead.platform && (
            <>
              <span>·</span>
              <span style={{ textTransform: 'uppercase' }}>{lead.platform}</span>
            </>
          )}
          <span>·</span>
          <span style={{ color: '#e6edf3' }}>{source}</span>
        </div>
      </div>
      <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
        <span className={`ma-stage-pill ${cfg.pillClass}`}>{cfg.label}</span>
        <span
          className="ma-mono"
          style={{ fontSize: 11, color: '#8b95a5', minWidth: 60, textAlign: 'right' }}
        >
          {timeAgo(lead.created_at)}
        </span>
      </div>
      <div className="ma-row-actions" style={{ opacity: 1 }}>
        {lead.phone_number && (
          <a
            className="ma-iconbtn"
            href={`tel:${lead.phone_number}`}
            aria-label="Call"
          >
            <Phone size={12} />
          </a>
        )}
        {lead.email && (
          <a
            className="ma-iconbtn"
            href={`mailto:${lead.email}`}
            aria-label="Email"
          >
            <MessageCircle size={12} />
          </a>
        )}
        <button className="ma-iconbtn" type="button" disabled aria-label="More">
          <MoreHorizontal size={12} />
        </button>
      </div>
    </div>
  )
}

const KanbanCard = ({ lead }: { lead: MetaLead }) => {
  const name = lead.full_name || `${lead.first_name ?? ''} ${lead.last_name ?? ''}`.trim() || 'Unnamed lead'
  const source = lead.campaign_name || lead.ad_name || 'Direct'
  const loc = lead.city || lead.state || '—'
  return (
    <div className="ma-kan-card">
      <div className="ma-kan-name">{name}</div>
      <div style={{ fontSize: 10.5, color: '#b8c1cc', marginBottom: 6 }}>{source}</div>
      <div className="ma-kan-meta">
        <span>{loc}</span>
        <span>{timeAgo(lead.created_at)}</span>
      </div>
    </div>
  )
}

export const LeadsListKanban = ({ refreshNonce }: Props) => {
  const [view, setView] = useState<View>('list')
  const [leads, setLeads] = useState<MetaLead[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<'all' | StageKey>('all')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    saasApi
      .getMetaLeads({ per_page: 50, sort: 'created_at', order: 'desc' })
      .then(r => {
        if (!cancelled) setLeads(r.leads)
      })
      .catch(err => {
        if (cancelled) return
        console.error('Meta leads load failed', err)
        setError('Could not load leads')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [refreshNonce])

  const filtered = useMemo(() => {
    if (statusFilter === 'all') return leads
    return leads.filter(l => stageFor(l.status) === statusFilter)
  }, [leads, statusFilter])

  const byStage = useMemo(() => {
    const out: Record<StageKey, MetaLead[]> = {
      new: [],
      contacted: [],
      qualified: [],
      promoted: [],
      archived: [],
    }
    leads.forEach(l => out[stageFor(l.status)].push(l))
    return out
  }, [leads])

  return (
    <>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          marginBottom: 16,
          flexWrap: 'wrap',
        }}
      >
        <h2
          style={{
            margin: 0,
            fontSize: 22,
            fontWeight: 600,
            color: '#fff',
            letterSpacing: '-0.015em',
          }}
        >
          Lead pipeline
        </h2>
        <span style={{ color: '#8b95a5', fontSize: 12 }}>
          {leads.length} lead{leads.length === 1 ? '' : 's'}
        </span>
        <div style={{ flex: 1 }} />
        <div
          style={{
            display: 'flex',
            gap: 4,
            padding: 3,
            background: 'rgba(21,27,35,0.6)',
            border: '1px solid rgba(30,58,95,0.4)',
            borderRadius: 10,
          }}
        >
          <button
            type="button"
            onClick={() => setView('list')}
            className={`ma-chipbtn ${view === 'list' ? 'on' : ''}`}
            style={{ border: 'none' }}
          >
            <ListIcon size={11} />
            List
          </button>
          <button
            type="button"
            onClick={() => setView('kanban')}
            className={`ma-chipbtn ${view === 'kanban' ? 'on' : ''}`}
            style={{ border: 'none' }}
          >
            <Columns size={11} />
            Kanban
          </button>
        </div>
        {view === 'list' && (
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <Filter size={11} color="#8b95a5" />
            <select
              className="ma-pill-select"
              value={statusFilter}
              onChange={e => setStatusFilter(e.target.value as 'all' | StageKey)}
              aria-label="Filter by stage"
              style={{ padding: '6px 28px 6px 10px', fontSize: 12 }}
            >
              <option value="all">All stages</option>
              {STAGE_CONFIG.map(s => (
                <option key={s.key} value={s.key}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {loading && (
        <div className="ma-panel" style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>
          Loading leads…
        </div>
      )}
      {error && !loading && (
        <div className="ma-panel" style={{ padding: 24, color: '#ff8a8a', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && leads.length === 0 && (
        <div className="ma-panel" style={{ padding: 24, color: '#8b95a5', fontSize: 13 }}>
          No Meta leads yet — once a lead form fires a webhook, it'll appear here.
        </div>
      )}

      {!loading && !error && leads.length > 0 && view === 'list' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          {filtered.map(l => (
            <LeadRow key={l.id} lead={l} />
          ))}
          {filtered.length === 0 && (
            <div className="ma-panel" style={{ padding: 16, color: '#8b95a5', fontSize: 13 }}>
              No leads match the selected stage.
            </div>
          )}
        </div>
      )}

      {!loading && !error && leads.length > 0 && view === 'kanban' && (
        <div className="ma-kan">
          {STAGE_CONFIG.map(s => (
            <div key={s.key} className="ma-kan-col">
              <div className="ma-kan-head">
                <span style={{ color: s.color }}>{s.label}</span>
                <span className="ma-kan-count">{byStage[s.key].length}</span>
              </div>
              {byStage[s.key].slice(0, 25).map(l => (
                <KanbanCard key={l.id} lead={l} />
              ))}
              {byStage[s.key].length === 0 && (
                <div style={{ fontSize: 11, color: '#5a6a80', padding: 6 }}>None</div>
              )}
            </div>
          ))}
        </div>
      )}
    </>
  )
}
