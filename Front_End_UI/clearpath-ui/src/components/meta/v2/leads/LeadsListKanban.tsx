import { useEffect, useMemo, useRef, useState } from 'react'
import { Columns, List as ListIcon, Filter, Search, X } from 'lucide-react'
import { saasApi, type MetaLead } from '../../../../services/saasApi'
import type { SelectedCampaign } from '../tabs/LeadsTab'
import { LeadDetailDrawer } from './LeadDetailDrawer'

interface Props {
  refreshNonce?: number
  selectedCampaign: SelectedCampaign | null
  onClearCampaign: () => void
}

type View = 'list' | 'kanban'
type StageKey = 'new' | 'contacted' | 'qualified' | 'promoted' | 'archived'

const STAGE_CONFIG: Array<{
  key: StageKey
  label: string
  pillClass: string
  headClass: string
}> = [
  { key: 'new', label: 'New', pillClass: 'ma-stage-new', headClass: 'is-new' },
  { key: 'contacted', label: 'Contacted', pillClass: 'ma-stage-contacted', headClass: 'is-contacted' },
  { key: 'qualified', label: 'Qualified', pillClass: 'ma-stage-scheduled', headClass: 'is-qualified' },
  { key: 'promoted', label: 'Admitted', pillClass: 'ma-stage-admitted', headClass: 'is-admitted' },
  { key: 'archived', label: 'Disqualified', pillClass: 'ma-stage-disqualified', headClass: 'is-disqualified' },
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

const LeadRow = ({ lead, onOpen }: { lead: MetaLead; onOpen: (l: MetaLead) => void }) => {
  const stage = stageFor(lead.status)
  const cfg = STAGE_CONFIG.find(s => s.key === stage)!
  const name = lead.full_name || `${lead.first_name ?? ''} ${lead.last_name ?? ''}`.trim() || 'Unnamed lead'
  const loc =
    [lead.city, lead.state].filter(Boolean).join(', ') ||
    lead.state ||
    '—'
  const source = lead.campaign_name || lead.ad_name || lead.form_name || 'Direct'
  return (
    <button
      type="button"
      className="ma-leadcard ma-leadcard-btn"
      onClick={() => onOpen(lead)}
      aria-label={`Open lead detail for ${name}`}
    >
      <div className="ma-leadcard-av">{initials(lead)}</div>
      <div style={{ minWidth: 0 }}>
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
          <span className="ma-leadcard-source">{source}</span>
        </div>
      </div>
      <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
        <span className={`ma-stage-pill ${cfg.pillClass}`}>{cfg.label}</span>
        <span className="ma-mono ma-leadcard-time">{timeAgo(lead.created_time ?? lead.created_at)}</span>
      </div>
    </button>
  )
}

const KanbanCard = ({ lead, onOpen }: { lead: MetaLead; onOpen: (l: MetaLead) => void }) => {
  const name = lead.full_name || `${lead.first_name ?? ''} ${lead.last_name ?? ''}`.trim() || 'Unnamed lead'
  const source = lead.campaign_name || lead.ad_name || 'Direct'
  const loc = lead.city || lead.state || '—'
  return (
    <button
      type="button"
      className="ma-kan-card ma-kan-card-btn"
      onClick={() => onOpen(lead)}
      aria-label={`Open lead detail for ${name}`}
    >
      <div className="ma-kan-name">{name}</div>
      <div className="ma-kan-source">{source}</div>
      <div className="ma-kan-meta">
        <span>{loc}</span>
        <span>{timeAgo(lead.created_time ?? lead.created_at)}</span>
      </div>
    </button>
  )
}

const LIST_PER_PAGE = 25
const KANBAN_PER_PAGE = 100
const KANBAN_PER_COLUMN = 25

export const LeadsListKanban = ({ refreshNonce, selectedCampaign, onClearCampaign }: Props) => {
  const [view, setView] = useState<View>('list')
  const [leads, setLeads] = useState<MetaLead[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<'all' | StageKey>('all')
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [activeLead, setActiveLead] = useState<MetaLead | null>(null)

  // Debounce search input → search query
  const searchTimer = useRef<number | null>(null)
  useEffect(() => {
    if (searchTimer.current) window.clearTimeout(searchTimer.current)
    searchTimer.current = window.setTimeout(() => {
      setSearch(searchInput.trim())
    }, 300)
    return () => {
      if (searchTimer.current) window.clearTimeout(searchTimer.current)
    }
  }, [searchInput])

  // Reset page when any filter changes
  useEffect(() => {
    setPage(1)
  }, [statusFilter, search, selectedCampaign?.campaign_id, view])

  const perPage = view === 'kanban' ? KANBAN_PER_PAGE : LIST_PER_PAGE

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)

    const apiStatus =
      statusFilter === 'all'
        ? undefined
        : statusFilter === 'promoted'
          ? 'promoted,admitted'
          : statusFilter === 'archived'
            ? 'archived,disqualified'
            : statusFilter

    saasApi
      .getMetaLeads({
        per_page: perPage,
        page,
        sort: 'created_time',
        order: 'desc',
        status: apiStatus,
        search: search || undefined,
        campaign_id: selectedCampaign?.campaign_id,
      })
      .then(r => {
        if (cancelled) return
        setLeads(r.leads)
        setTotal(r.total)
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
  }, [refreshNonce, page, perPage, statusFilter, search, selectedCampaign?.campaign_id])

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

  const totalPages = Math.max(1, Math.ceil(total / perPage))
  const showingFrom = total === 0 ? 0 : (page - 1) * perPage + 1
  const showingTo = Math.min(page * perPage, total)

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
            color: 'var(--ink)',
            letterSpacing: '-0.015em',
          }}
        >
          Lead pipeline
        </h2>
        <span style={{ color: 'var(--ink-mute)', fontSize: 12 }}>
          {total} lead{total === 1 ? '' : 's'}
        </span>
        <div style={{ flex: 1 }} />

        <div className="ma-search">
          <Search size={12} />
          <input
            type="text"
            value={searchInput}
            onChange={e => setSearchInput(e.target.value)}
            placeholder="Search by name…"
            aria-label="Search leads by name"
          />
        </div>

        <div
          style={{
            display: 'flex',
            gap: 4,
            padding: 3,
            background: 'var(--surface)',
            border: '1px solid var(--hairline)',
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
            <Filter size={11} color="var(--ink-mute)" />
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

      {selectedCampaign && (
        <div className="ma-filter-chip">
          <span>
            Filtering by campaign:{' '}
            <strong>{selectedCampaign.campaign_name}</strong>
          </span>
          <button
            type="button"
            onClick={onClearCampaign}
            aria-label="Clear campaign filter"
          >
            <X size={11} />
            Clear
          </button>
        </div>
      )}

      {loading && (
        <div className="ma-panel" style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>
          Loading leads…
        </div>
      )}
      {error && !loading && (
        <div className="ma-panel" style={{ padding: 24, color: 'var(--crit)', fontSize: 13 }}>
          {error}
        </div>
      )}
      {!loading && !error && total === 0 && (
        <div className="ma-panel" style={{ padding: 24, color: 'var(--ink-mute)', fontSize: 13 }}>
          {search
            ? `No leads match "${search}".`
            : selectedCampaign
              ? 'No leads attributed to this campaign in the current window.'
              : statusFilter !== 'all'
                ? 'No leads match the selected stage.'
                : "No Meta leads yet — once a lead form fires a webhook, it'll appear here."}
        </div>
      )}

      {!loading && !error && total > 0 && view === 'list' && (
        <>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {leads.map(l => (
              <LeadRow key={l.id} lead={l} onOpen={setActiveLead} />
            ))}
          </div>
          {totalPages > 1 && (
            <div className="ma-pagination">
              <span className="ma-pagination-summary">
                {showingFrom}–{showingTo} of {total}
              </span>
              <div className="ma-pagination-controls">
                <button
                  type="button"
                  className="ma-page-btn"
                  disabled={page <= 1}
                  onClick={() => setPage(p => Math.max(1, p - 1))}
                >
                  ‹ Prev
                </button>
                <span className="ma-mono ma-pagination-pages">
                  {page} / {totalPages}
                </span>
                <button
                  type="button"
                  className="ma-page-btn"
                  disabled={page >= totalPages}
                  onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                >
                  Next ›
                </button>
              </div>
            </div>
          )}
        </>
      )}

      {!loading && !error && total > 0 && view === 'kanban' && (
        <div className="ma-kan">
          {STAGE_CONFIG.map(s => {
            const colLeads = byStage[s.key]
            const truncated = Math.max(0, colLeads.length - KANBAN_PER_COLUMN)
            return (
              <div key={s.key} className="ma-kan-col">
                <div className={`ma-kan-head ${s.headClass}`}>
                  <span className="ma-kan-head-label">{s.label}</span>
                  <span className="ma-kan-count">{colLeads.length}</span>
                </div>
                {colLeads.slice(0, KANBAN_PER_COLUMN).map(l => (
                  <KanbanCard key={l.id} lead={l} onOpen={setActiveLead} />
                ))}
                {colLeads.length === 0 && (
                  <div className="ma-kan-empty">None</div>
                )}
                {truncated > 0 && (
                  <div className="ma-kan-more">+{truncated} more</div>
                )}
              </div>
            )
          })}
        </div>
      )}

      <LeadDetailDrawer lead={activeLead} onClose={() => setActiveLead(null)} />
    </>
  )
}
