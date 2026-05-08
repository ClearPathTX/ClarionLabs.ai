import { X, UserPlus, Trash2, Loader2, Check } from 'lucide-react'

interface FacilityRepAssignment {
  rep_id: number
  rep_name: string
  is_active: boolean
}

interface FacilityLite {
  id: string
  name: string
  assigned_reps: FacilityRepAssignment[]
  rep_count: number
}

interface Rep {
  id: number
  email: string
  full_name: string | null
}

interface RepWithStatus extends Rep {
  status: 'available' | 'busy' | 'offline' | 'on_call'
}

interface RepAssignmentModalProps {
  facility: FacilityLite
  reps: Rep[]
  repsWithStatus: RepWithStatus[]
  selectedRepIds: Set<number>
  loading: boolean
  onSelectionChange: (next: Set<number>) => void
  onRemoveRep: (repId: number) => void | Promise<void>
  onSubmit: () => void | Promise<void>
  onClose: () => void
}

const statusDot = (status: RepWithStatus['status']) => {
  switch (status) {
    case 'available': return 'dialer-dot dialer-dot-ok'
    case 'busy':      return 'dialer-dot dialer-dot-warn'
    case 'on_call':   return 'dialer-dot dialer-dot-crit'
    default:          return 'dialer-dot'
  }
}

export const RepAssignmentModal = ({
  facility,
  reps,
  repsWithStatus,
  selectedRepIds,
  loading,
  onSelectionChange,
  onRemoveRep,
  onSubmit,
  onClose,
}: RepAssignmentModalProps) => {
  const assigned = Array.from(selectedRepIds)
  const available = repsWithStatus.filter(r => !selectedRepIds.has(r.id))

  return (
    <div
      className="dialer-modal-overlay"
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}
    >
      <div className="dialer-modal md" onClick={(e) => e.stopPropagation()}>
        <div className="dialer-modal-head">
          <div className="dialer-modal-title">
            <span className="inline-flex items-center gap-2">
              <UserPlus className="w-5 h-5" style={{ color: 'var(--accent)' }} />
              Assign Reps
            </span>
            <span className="dialer-modal-title-sub">{facility.name}</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="dialer-modal-close"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        <div className="dialer-modal-body">
          {assigned.length > 0 && (
            <div>
              <div className="dialer-section-title">Currently Assigned</div>
              <div className="flex flex-col gap-2">
                {assigned.map((repId) => {
                  const rep = repsWithStatus.find(r => r.id === repId) || reps.find(r => r.id === repId)
                  if (!rep) return null
                  const repWithSt = rep as RepWithStatus
                  return (
                    <div
                      key={repId}
                      className="dialer-row dialer-row-selected"
                      style={{ cursor: 'default' }}
                    >
                      <span className={statusDot(repWithSt.status || 'offline')} />
                      <span className="dialer-row-name">{rep.full_name || rep.email}</span>
                      {repWithSt.status && (
                        <span className="dialer-row-meta capitalize">
                          ({repWithSt.status.replace('_', ' ')})
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => onRemoveRep(repId)}
                        className="dialer-btn dialer-btn-sm dialer-btn-danger"
                        aria-label="Remove rep from facility"
                        title="Remove rep"
                      >
                        <Trash2 size={14} />
                      </button>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          <div>
            <div className="dialer-section-title">Available Reps</div>
            <div className="flex flex-col gap-2">
              {available.length === 0 ? (
                <p
                  className="text-sm text-center py-4"
                  style={{ color: 'var(--ink-mute)' }}
                >
                  All reps are assigned to this facility
                </p>
              ) : (
                available.map((rep) => (
                  <label key={rep.id} className="dialer-row">
                    <input
                      type="checkbox"
                      className="dialer-checkbox"
                      checked={selectedRepIds.has(rep.id)}
                      onChange={(e) => {
                        const newSet = new Set(selectedRepIds)
                        if (e.target.checked) newSet.add(rep.id)
                        else newSet.delete(rep.id)
                        onSelectionChange(newSet)
                      }}
                    />
                    <span className={statusDot(rep.status)} />
                    <span className="dialer-row-name">{rep.full_name || rep.email}</span>
                    <span className="dialer-row-meta capitalize">
                      {rep.status.replace('_', ' ')}
                    </span>
                  </label>
                ))
              )}
            </div>
          </div>

          <div
            className="flex flex-wrap items-center gap-4 pt-2"
            style={{ borderTop: '1px solid var(--hairline)' }}
          >
            {[
              { dot: 'dialer-dot dialer-dot-ok',   label: 'Available' },
              { dot: 'dialer-dot dialer-dot-warn', label: 'Busy' },
              { dot: 'dialer-dot dialer-dot-crit', label: 'On Call' },
              { dot: 'dialer-dot',                 label: 'Offline' },
            ].map((s) => (
              <span
                key={s.label}
                className="inline-flex items-center gap-1.5 text-xs"
                style={{ color: 'var(--ink-mute)' }}
              >
                <span className={s.dot} />
                {s.label}
              </span>
            ))}
          </div>
        </div>

        <div className="dialer-modal-foot">
          <button
            type="button"
            onClick={onClose}
            className="dialer-btn dialer-btn-ghost"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onSubmit}
            disabled={loading}
            className="dialer-btn dialer-btn-primary"
          >
            {loading ? (
              <Loader2 size={16} className="animate-spin" />
            ) : (
              <>
                <Check size={16} />
                Save Assignments
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  )
}
