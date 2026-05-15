import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArchiveRestore, ChevronLeft, ChevronRight, RefreshCw, Trash2 } from 'lucide-react'
import { CRMLayout, getCrmBase } from '../components/crm'
import { useCRM } from '../contexts/CRMContext'
import { crmApi } from '../services/crmApi'
import type { LeadListItem, TeamMember } from '../services/crmApi'

const PAGE_SIZE = 25

const formatDateTime = (iso: string | null | undefined): string => {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export const RecycleBin = () => {
  const navigate = useNavigate()
  const crmBase = getCrmBase()
  const { orgCrmConfig } = useCRM()
  const isAdmin = orgCrmConfig.user_role === 'admin'

  const [leads, setLeads] = useState<LeadListItem[]>([])
  const [members, setMembers] = useState<TeamMember[]>([])
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [restoringId, setRestoringId] = useState<number | null>(null)

  const memberById = useMemo(() => {
    const m = new Map<number, TeamMember>()
    members.forEach((u) => m.set(u.user_id, u))
    return m
  }, [members])

  const memberName = useCallback(
    (userId: number | null | undefined): string => {
      if (!userId) return '—'
      const u = memberById.get(userId)
      if (!u) return `User #${userId}`
      const name = [u.first_name, u.last_name].filter(Boolean).join(' ').trim()
      return name || u.email || `User #${userId}`
    },
    [memberById],
  )

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await crmApi.getDeletedLeads({ page, page_size: PAGE_SIZE })
      setLeads(res.leads)
      setTotal(res.total)
      setTotalPages(Math.max(1, res.total_pages))
    } catch (e: any) {
      setError(e?.message || 'Failed to load deleted prospects')
    } finally {
      setLoading(false)
    }
  }, [page])

  useEffect(() => {
    if (!isAdmin) return
    load()
  }, [load, isAdmin])

  useEffect(() => {
    if (!isAdmin) return
    crmApi.getTeamMembers().then(setMembers).catch(() => setMembers([]))
  }, [isAdmin])

  const handleRestore = async (leadId: number) => {
    if (!confirm('Restore this prospect? It will reappear in the pipeline.')) return
    setRestoringId(leadId)
    try {
      await crmApi.restoreLead(leadId)
      // Optimistically remove from list. If list is now empty and there's a
      // previous page, step back; otherwise refetch to refresh totals.
      setLeads((prev) => prev.filter((l) => l.id !== leadId))
      setTotal((t) => Math.max(0, t - 1))
      if (leads.length === 1 && page > 1) {
        setPage((p) => p - 1)
      } else {
        load()
      }
    } catch (e: any) {
      alert(e?.message || 'Failed to restore prospect')
    } finally {
      setRestoringId(null)
    }
  }

  if (!isAdmin) {
    return (
      <CRMLayout title="Recycle Bin" subtitle="Restore soft-deleted prospects">
        <div className="p-6 max-w-3xl mx-auto">
          <div className="rounded-xl border border-(--warn-line) bg-(--warn-soft) text-(--warn) p-5 text-sm">
            Recycle Bin is restricted to organization admins. Ask an admin to restore the record for you.
          </div>
        </div>
      </CRMLayout>
    )
  }

  return (
    <CRMLayout
      title="Recycle Bin"
      subtitle="Soft-deleted prospects — restore to put them back in the pipeline"
    >
      <div className="p-6 max-w-6xl mx-auto">
        <div className="flex items-center justify-between mb-4">
          <div className="flex items-center gap-2 text-xs text-(--ink-mute)">
            <Trash2 className="w-3.5 h-3.5" />
            <span>{total} deleted {total === 1 ? 'prospect' : 'prospects'}</span>
          </div>
          <button
            onClick={load}
            disabled={loading}
            className="px-3 py-1.5 rounded-md border border-(--hairline) bg-(--surface-2) text-(--ink-soft) text-xs font-medium hover:text-(--ink) transition-colors disabled:opacity-40 flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        {error && (
          <div className="rounded-xl border border-(--accent-2-line) bg-(--accent-2-soft) text-(--accent-2) p-4 text-sm mb-4">
            {error}
          </div>
        )}

        <div className="rounded-xl border border-(--hairline) bg-(--surface-2) overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-(--surface-3) text-(--ink-mute) text-[11px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-4 py-2.5 font-medium">Prospect</th>
                <th className="text-left px-4 py-2.5 font-medium">Phone</th>
                <th className="text-left px-4 py-2.5 font-medium">Status</th>
                <th className="text-left px-4 py-2.5 font-medium">Facility</th>
                <th className="text-left px-4 py-2.5 font-medium">Deleted</th>
                <th className="text-left px-4 py-2.5 font-medium">Deleted by</th>
                <th className="text-right px-4 py-2.5 font-medium">Action</th>
              </tr>
            </thead>
            <tbody>
              {loading && leads.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-12 text-center text-(--ink-mute)">
                    <RefreshCw className="w-5 h-5 mx-auto mb-2 animate-spin opacity-60" />
                    Loading…
                  </td>
                </tr>
              ) : leads.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-16 text-center text-(--ink-mute)">
                    <Trash2 className="w-6 h-6 mx-auto mb-2 opacity-40" />
                    No deleted prospects.
                  </td>
                </tr>
              ) : (
                leads.map((l) => (
                  <tr
                    key={l.id}
                    className="border-t border-(--hairline) hover:bg-(--surface-3)/40 transition-colors"
                  >
                    <td className="px-4 py-3">
                      <button
                        onClick={() => navigate(`${crmBase}/prospects/${l.id}`)}
                        className="text-(--accent) hover:underline text-left"
                      >
                        {l.contact_name || l.lead_id || `Prospect #${l.id}`}
                      </button>
                    </td>
                    <td className="px-4 py-3 text-(--ink-soft)">{l.contact_phone || '—'}</td>
                    <td className="px-4 py-3 text-(--ink-soft) capitalize">
                      {(l.status || '—').replace(/_/g, ' ')}
                    </td>
                    <td className="px-4 py-3 text-(--ink-soft)">{l.facility_name || '—'}</td>
                    <td className="px-4 py-3 text-(--ink-soft)">{formatDateTime(l.deleted_at)}</td>
                    <td className="px-4 py-3 text-(--ink-soft)">{memberName(l.deleted_by_user_id)}</td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={() => handleRestore(l.id)}
                        disabled={restoringId === l.id}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-(--ok-line) bg-(--ok-soft) text-(--ok) text-xs font-medium hover:bg-(--ok-soft) transition-colors disabled:opacity-40"
                      >
                        <ArchiveRestore className="w-3.5 h-3.5" />
                        {restoringId === l.id ? 'Restoring…' : 'Restore'}
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {totalPages > 1 && (
          <div className="mt-4 flex items-center justify-between text-xs text-(--ink-mute)">
            <span>
              Page {page} of {totalPages}
            </span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page === 1 || loading}
                className="px-2 py-1 rounded border border-(--hairline) bg-(--surface-2) text-(--ink-soft) hover:text-(--ink) disabled:opacity-40 flex items-center gap-1"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                Prev
              </button>
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page === totalPages || loading}
                className="px-2 py-1 rounded border border-(--hairline) bg-(--surface-2) text-(--ink-soft) hover:text-(--ink) disabled:opacity-40 flex items-center gap-1"
              >
                Next
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>
    </CRMLayout>
  )
}

export default RecycleBin
