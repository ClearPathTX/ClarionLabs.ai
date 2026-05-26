/**
 * Rotations — list page.
 *
 * Shows draft + active rotations with status pills, period, effective
 * dates. "New rotation" opens an inline form. Click a row to edit in
 * the RotationBuilder.
 */
import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Archive, ChevronLeft, Plus, Settings as SettingsIcon } from 'lucide-react'

import { GlobalNav } from '../components/navigation/GlobalNav'
import { useToast } from '../components/ui/Toast'
import { scheduleApi } from '../services/scheduleApi'
import type { RotationCreate, RotationRead } from '../types/schedule'


function isoToday(): string {
  return new Date().toISOString().slice(0, 10)
}

function statusColor(status: string): string {
  if (status === 'active') return 'bg-green-100 text-green-800'
  if (status === 'archived') return 'bg-gray-200 text-gray-600'
  return 'bg-blue-100 text-blue-800'
}

export function Rotations() {
  const navigate = useNavigate()
  const toast = useToast()
  const isSaas = window.location.pathname.startsWith('/saas/')
  const homePath = isSaas ? '/saas/schedule' : '/schedule'
  const settingsPath = isSaas ? '/saas/schedule/settings' : '/schedule/settings'

  const [rotations, setRotations] = useState<RotationRead[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [newName, setNewName] = useState('Admissions 2-week')
  const [newStart, setNewStart] = useState(isoToday())
  const [newPeriod, setNewPeriod] = useState(2)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const data = await scheduleApi.listRotations()
      setRotations(data)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const handleCreate = async () => {
    try {
      const payload: RotationCreate = {
        name: newName,
        period_weeks: newPeriod,
        effective_start: newStart,
      }
      const row = await scheduleApi.createRotation(payload)
      toast.success('Rotation created')
      setCreating(false)
      navigate(`${homePath}/rotations/${row.id}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Create failed')
    }
  }

  const handleArchive = async (id: string) => {
    try {
      await scheduleApi.archiveRotation(id)
      toast.success('Rotation archived')
      void load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Archive failed')
    }
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <GlobalNav />
      <main className="mx-auto max-w-6xl px-4 py-6">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => navigate(homePath)}
              className="flex items-center gap-1 text-sm text-blue-600 hover:underline"
            >
              <ChevronLeft className="h-4 w-4" />
              Back to schedule
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => navigate(settingsPath)}
              className="flex items-center gap-1 rounded border border-gray-300 bg-white px-3 py-1.5 text-sm hover:bg-gray-50"
            >
              <SettingsIcon className="h-4 w-4" />
              Settings
            </button>
            <button
              type="button"
              onClick={() => setCreating(true)}
              className="flex items-center gap-1 rounded bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700"
            >
              <Plus className="h-4 w-4" />
              New rotation
            </button>
          </div>
        </div>

        <h1 className="mb-2 text-xl font-bold">Rotations</h1>
        <p className="mb-4 text-sm text-gray-600">
          Named multi-week shift patterns. Activate one to materialize shifts
          on a rolling horizon.
        </p>

        {error && (
          <div className="mb-3 rounded bg-red-50 p-2 text-xs text-red-700">{error}</div>
        )}

        {creating && (
          <div className="mb-4 rounded-lg border border-gray-200 bg-white p-3">
            <h3 className="mb-2 text-sm font-semibold">New rotation</h3>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <label className="text-xs">
                <div className="mb-1 text-gray-600">Name</div>
                <input
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="w-full rounded border border-gray-300 px-2 py-1 text-sm"
                />
              </label>
              <label className="text-xs">
                <div className="mb-1 text-gray-600">Period (weeks)</div>
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={newPeriod}
                  onChange={(e) => setNewPeriod(Number(e.target.value) || 2)}
                  className="w-full rounded border border-gray-300 px-2 py-1 text-sm"
                />
              </label>
              <label className="text-xs">
                <div className="mb-1 text-gray-600">Effective start (Mon)</div>
                <input
                  type="date"
                  value={newStart}
                  onChange={(e) => setNewStart(e.target.value)}
                  className="w-full rounded border border-gray-300 px-2 py-1 text-sm"
                />
              </label>
            </div>
            <div className="mt-3 flex gap-2">
              <button
                type="button"
                onClick={handleCreate}
                className="rounded bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700"
              >
                Create + open builder
              </button>
              <button
                type="button"
                onClick={() => setCreating(false)}
                className="rounded border border-gray-300 px-3 py-1.5 text-sm hover:bg-gray-50"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {loading ? (
          <div className="p-4 text-sm text-gray-500">Loading rotations…</div>
        ) : rotations.length === 0 ? (
          <div className="rounded-lg border border-dashed border-gray-300 p-8 text-center text-sm text-gray-500">
            No rotations yet. Click "New rotation" to start.
          </div>
        ) : (
          <div className="overflow-hidden rounded-lg border border-gray-200 bg-white">
            <table className="w-full text-sm">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold">Name</th>
                  <th className="px-3 py-2 text-left font-semibold">Status</th>
                  <th className="px-3 py-2 text-left font-semibold">Period</th>
                  <th className="px-3 py-2 text-left font-semibold">Effective</th>
                  <th className="px-3 py-2 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody>
                {rotations.map((r) => (
                  <tr key={r.id} className="border-t border-gray-100 hover:bg-gray-50">
                    <td className="cursor-pointer px-3 py-2"
                        onClick={() => navigate(`${homePath}/rotations/${r.id}`)}>
                      <div className="font-medium">{r.name}</div>
                      {r.description && (
                        <div className="text-xs text-gray-500">{r.description}</div>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <span className={`rounded px-2 py-0.5 text-xs font-medium ${statusColor(r.status)}`}>
                        {r.status}
                      </span>
                    </td>
                    <td className="px-3 py-2">{r.period_weeks} weeks</td>
                    <td className="px-3 py-2 text-xs">
                      {r.effective_start}
                      {r.end_date && ` → ${r.end_date}`}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {r.status !== 'archived' && (
                        <button
                          type="button"
                          onClick={() => handleArchive(r.id)}
                          className="inline-flex items-center gap-1 rounded border border-gray-300 px-2 py-1 text-xs hover:bg-gray-50"
                        >
                          <Archive className="h-3.5 w-3.5" />
                          Archive
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  )
}
