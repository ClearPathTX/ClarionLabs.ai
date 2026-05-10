import type { CtmForwardStatus } from '../../services/metaFormsApi'

interface Props {
  status: CtmForwardStatus
  className?: string
}

const STATUS_LABEL: Record<string, string> = {
  success: 'Synced',
  failed: 'Failed',
  queued: 'Pending',
  skipped: 'Skipped',
  unknown: 'Not tracked',
}

const STATUS_TONE: Record<string, string> = {
  success: 'bg-(--ok-soft) text-(--ok) border border-(--ok-line)',
  failed: 'bg-(--crit-soft) text-(--crit) border border-(--crit-line)',
  queued: 'bg-(--warn-soft) text-(--warn) border border-(--warn-line)',
  skipped: 'bg-(--surface-3) text-(--ink-mute) border border-(--hairline)',
  unknown: 'bg-(--surface-3) text-(--ink-mute) border border-(--hairline)',
}

export const CtmStatusBadge = ({ status, className = '' }: Props) => {
  const key = status ?? 'unknown'
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium ${STATUS_TONE[key] || STATUS_TONE.unknown} ${className}`}
    >
      {STATUS_LABEL[key] || STATUS_LABEL.unknown}
    </span>
  )
}

export default CtmStatusBadge
