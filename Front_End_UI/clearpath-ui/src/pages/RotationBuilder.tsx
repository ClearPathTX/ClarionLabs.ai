/**
 * RotationBuilder — the main rotation editor.
 *
 * Composition: RotationGrid (left) + ConstraintBadges + CoverageHeatmap
 * (right). Click cells to cycle M/E/OFF. Validate runs server-side and
 * highlights cells with violations. Auto-fill proposes a full grid;
 * admin reviews + saves. Activate materializes 4 weeks of shifts.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ChevronLeft, Loader2, Play, Save, Sparkles, ShieldCheck } from 'lucide-react'

import { GlobalNav } from '../components/navigation/GlobalNav'
import { ConstraintBadges } from '../components/schedule/ConstraintBadges'
import { CoverageHeatmap } from '../components/schedule/CoverageHeatmap'
import { RotationGrid, cycleShift } from '../components/schedule/RotationGrid'
import { useToast } from '../components/ui/Toast'
import { scheduleApi } from '../services/scheduleApi'
import type {
  ConstraintProfileRead,
  RepAttributeRead,
  RotationDetail,
  RotationSlotInput,
  ValidationResponse,
} from '../types/schedule'


export function RotationBuilder() {
  const { rotationId } = useParams<{ rotationId: string }>()
  const navigate = useNavigate()
  const toast = useToast()
  const isSaas = window.location.pathname.startsWith('/saas/')
  const listPath = isSaas ? '/saas/schedule/rotations' : '/schedule/rotations'

  const [rotation, setRotation] = useState<RotationDetail | null>(null)
  const [reps, setReps] = useState<RepAttributeRead[]>([])
  const [profile, setProfile] = useState<ConstraintProfileRead | null>(null)
  const [slots, setSlots] = useState<RotationSlotInput[]>([])
  const [validation, setValidation] = useState<ValidationResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string | null>(null)
  const [dirty, setDirty] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!rotationId) return
    setLoading(true)
    try {
      const [rot, repList, profiles] = await Promise.all([
        scheduleApi.getRotation(rotationId),
        scheduleApi.listRepAttributes(),
        scheduleApi.listConstraintProfiles(),
      ])
      setRotation(rot)
      setReps(repList)
      setProfile(profiles.find((p) => p.is_default) ?? profiles[0] ?? null)
      setSlots(rot.slots.map((s) => ({
        week_index: s.week_index,
        weekday: s.weekday,
        user_id: s.user_id,
        shift_type: s.shift_type,
      })))
      setDirty(false)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }, [rotationId])

  useEffect(() => {
    void load()
  }, [load])

  // Debounced auto-validate when slots change.
  useEffect(() => {
    if (!rotationId || slots.length === 0) return
    const t = setTimeout(() => {
      void runValidate(false)
    }, 500)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slots])

  // Map for O(1) cell lookup
  const slotIndex = useMemo(() => {
    const m = new Map<string, number>()
    slots.forEach((s, idx) => m.set(`${s.user_id}:${s.week_index}:${s.weekday}`, idx))
    return m
  }, [slots])

  const handleCellClick = (userId: number, weekIndex: number, weekday: number) => {
    const key = `${userId}:${weekIndex}:${weekday}`
    const existingIdx = slotIndex.get(key)
    if (existingIdx == null) {
      setSlots([...slots, { user_id: userId, week_index: weekIndex, weekday, shift_type: 'M' }])
    } else {
      const next = [...slots]
      next[existingIdx] = { ...next[existingIdx], shift_type: cycleShift(next[existingIdx].shift_type) }
      setSlots(next)
    }
    setDirty(true)
  }

  const runValidate = async (showToast: boolean = true) => {
    if (!rotationId) return
    // If dirty, save first so validation reflects current state.
    if (dirty) {
      try {
        const updated = await scheduleApi.replaceRotationSlots(rotationId, {
          slots,
          expected_updated_at: rotation?.updated_at ?? null,
        })
        setRotation(updated)
        setDirty(false)
      } catch (e) {
        if (showToast) {
          const msg = e instanceof Error ? e.message : 'Save before validate failed'
          toast.error(msg.includes('409') ? 'Another editor changed this rotation — reload before saving' : msg)
        }
        return
      }
    }
    try {
      const v = await scheduleApi.validateRotation(rotationId)
      setValidation(v)
      if (showToast) {
        if (v.is_valid) toast.success('Rotation passes all rules')
        else toast.warning(`${v.errors.length} error(s)`)
      }
    } catch (e) {
      if (showToast) toast.error(e instanceof Error ? e.message : 'Validate failed')
    }
  }

  const runAutoFill = async () => {
    if (!rotationId) return
    setBusy('autofill')
    try {
      const preserved = slots.length
      const resp = await scheduleApi.autoFillRotation(rotationId, { only_unassigned: true })
      setSlots(resp.proposed_slots)
      setValidation(resp.validation)
      setDirty(true)
      const preservedNote = preserved > 0 ? ` (${preserved} manual cells preserved)` : ''
      if (resp.validation.is_valid) {
        toast.success(`Auto-fill complete${preservedNote} — passes all rules`)
      } else {
        toast.warning(
          `Auto-fill done${preservedNote} with ${resp.validation.errors.length} error(s)`,
        )
      }
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Auto-fill failed')
    } finally {
      setBusy(null)
    }
  }

  const runSave = async () => {
    if (!rotationId) return
    setBusy('save')
    try {
      const updated = await scheduleApi.replaceRotationSlots(rotationId, {
        slots,
        expected_updated_at: rotation?.updated_at ?? null,
      })
      setRotation(updated)
      setDirty(false)
      toast.success('Rotation saved')
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Save failed'
      if (msg.includes('409')) {
        toast.error('Another editor changed this rotation — refresh to load latest before saving')
      } else {
        toast.error(msg)
      }
    } finally {
      setBusy(null)
    }
  }

  const runActivate = async () => {
    if (!rotationId) return
    if (dirty) {
      toast.warning('Save changes before activating')
      return
    }
    setBusy('activate')
    try {
      const resp = await scheduleApi.activateRotation(rotationId, { horizon_weeks: 4 })
      toast.success(
        `Activated — ${resp.shifts_created} shifts, ${resp.slots_created} slots through ${resp.horizon_end}`,
      )
      if (resp.template_conflicts && resp.template_conflicts.length > 0) {
        const dates = resp.template_conflicts
          .slice(0, 3)
          .map((c) => c.date)
          .join(', ')
        const more = resp.template_conflicts.length > 3 ? `, +${resp.template_conflicts.length - 3} more` : ''
        toast.warning(
          `${resp.template_conflicts.length} template shifts overlap (${dates}${more}). Both will run; review and cancel duplicates if needed.`,
        )
      }
      void load()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Activate failed')
    } finally {
      setBusy(null)
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-gray-50">
        <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
      </div>
    )
  }

  if (!rotation) {
    return (
      <div className="min-h-screen bg-gray-50">
        <GlobalNav />
        <main className="mx-auto max-w-6xl px-4 py-6">
          <div className="rounded-lg bg-red-50 p-4 text-red-800">
            {error ?? 'Rotation not found'}
          </div>
        </main>
      </div>
    )
  }

  const priorityDays = profile?.tier1_anchor_days ?? []

  return (
    <div className="min-h-screen bg-gray-50">
      <GlobalNav />
      <main className="mx-auto max-w-[1600px] px-4 py-4">
        <div className="mb-3 flex items-center justify-between">
          <button
            type="button"
            onClick={() => navigate(listPath)}
            className="flex items-center gap-1 text-sm text-blue-600 hover:underline"
          >
            <ChevronLeft className="h-4 w-4" />
            Rotations
          </button>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void runValidate(true)}
              disabled={Boolean(busy)}
              className="flex items-center gap-1 rounded border border-gray-300 bg-white px-3 py-1.5 text-sm hover:bg-gray-50 disabled:opacity-50"
            >
              <ShieldCheck className="h-4 w-4" />
              Validate
            </button>
            <button
              type="button"
              onClick={runAutoFill}
              disabled={Boolean(busy)}
              title="Generate a full rotation from rep attributes. Any manually-placed cells you've already set are preserved."
              className="flex items-center gap-1 rounded border border-purple-300 bg-purple-50 px-3 py-1.5 text-sm text-purple-700 hover:bg-purple-100 disabled:opacity-50"
            >
              {busy === 'autofill' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
              Auto-fill
            </button>
            <button
              type="button"
              onClick={runSave}
              disabled={Boolean(busy) || !dirty}
              className="flex items-center gap-1 rounded bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:bg-gray-300"
            >
              {busy === 'save' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {dirty ? 'Save changes' : 'Saved'}
            </button>
            <button
              type="button"
              onClick={runActivate}
              disabled={Boolean(busy) || dirty || rotation.status === 'archived'}
              className="flex items-center gap-1 rounded bg-green-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-green-700 disabled:bg-gray-300"
            >
              {busy === 'activate' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {rotation.status === 'active' ? 'Re-materialize' : 'Activate'}
            </button>
          </div>
        </div>

        <div className="mb-4">
          <h1 className="text-xl font-bold">{rotation.name}</h1>
          <p className="text-sm text-gray-500">
            {rotation.period_weeks}-week pattern · effective {rotation.effective_start} ·{' '}
            <span className="font-medium uppercase">{rotation.status}</span>
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_320px]">
          <div>
            <RotationGrid
              reps={reps}
              periodWeeks={rotation.period_weeks}
              slots={slots}
              priorityDays={priorityDays}
              violations={validation?.errors ?? []}
              shiftHours={profile?.shift_hours ?? 8}
              onCellClick={handleCellClick}
            />
          </div>
          <div className="space-y-3">
            <ConstraintBadges validation={validation} />
            <CoverageHeatmap validation={validation} profile={profile} />
          </div>
        </div>
      </main>
    </div>
  )
}
