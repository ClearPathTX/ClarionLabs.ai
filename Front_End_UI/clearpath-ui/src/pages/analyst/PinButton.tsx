import { useState } from 'react'
import { Pin, Check } from 'lucide-react'
import type { AnalystBlock } from '../../types/analystBlocks'
import { projectsApi } from '../../services/projectsApi'

interface PinButtonProps {
  block: AnalystBlock
  projectId: number | null
  sourceMessageId?: number
  sourceConversationId?: number
  onPinned?: () => void
}

export function PinButton({
  block,
  projectId,
  sourceMessageId,
  sourceConversationId,
  onPinned,
}: PinButtonProps) {
  const [status, setStatus] = useState<'idle' | 'pinning' | 'pinned' | 'error'>('idle')

  const disabled = !projectId || status === 'pinning' || status === 'pinned'
  const title = !projectId
    ? 'Open a project to pin this'
    : status === 'pinned'
      ? 'Pinned to project'
      : 'Pin to project'

  const onClick = async () => {
    if (!projectId || status !== 'idle') return
    setStatus('pinning')
    try {
      const { block_id: _bid, block_type, title: bTitle, subtitle, ...payload } = block
      await projectsApi.pinArtifact(projectId, {
        artifact_type: block_type,
        title: bTitle,
        subtitle: subtitle ?? undefined,
        payload,
        provenance: (block as { provenance?: unknown }).provenance ?? undefined,
        source_message_id: sourceMessageId,
        source_conversation_id: sourceConversationId,
      })
      setStatus('pinned')
      onPinned?.()
      // Auto-reset so the user can re-pin if they really want to (unusual).
      setTimeout(() => setStatus('idle'), 2500)
    } catch {
      setStatus('error')
      setTimeout(() => setStatus('idle'), 2000)
    }
  }

  return (
    <button
      type="button"
      className="cla-iconbtn cla-pin-btn"
      title={title}
      aria-label={title}
      onClick={onClick}
      disabled={disabled}
      data-pinned={status === 'pinned' ? 'true' : 'false'}
    >
      {status === 'pinned' ? <Check size={14} /> : <Pin size={14} />}
    </button>
  )
}
