import { useState } from 'react'
import { Pin, Check } from 'lucide-react'
import type { AnalystBlock } from '../../types/analystBlocks'
import { projectsApi } from '../../services/projectsApi'
import { useToast } from '../../components/ui/Toast'

interface PinButtonProps {
  block: AnalystBlock
  projectId: number | null
  /** Display name of the project we're pinning into. Used in the success
   *  toast — without it the toast falls back to "the project's Knowledge
   *  Panel" so the message still makes sense. */
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  onPinned?: () => void
  /** Click handler for the toast's "View" action. AnalystV3 wires this to a
   *  KnowledgeCanvas ref that uncollapses the rail and scrolls the new pin
   *  into view. */
  onViewPinned?: () => void
}

export function PinButton({
  block,
  projectId,
  projectName,
  sourceMessageId,
  sourceConversationId,
  onPinned,
  onViewPinned,
}: PinButtonProps) {
  const [status, setStatus] = useState<'idle' | 'pinning' | 'pinned' | 'error'>('idle')
  const toast = useToast()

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
      // Broadcast pin-success so the KnowledgeCanvas re-fetches its
      // artifact list even when the user doesn't click the toast's
      // "View" action. AnalystV3 listens for this and bumps the rail
      // refresh token. Avoids threading another prop through 4 layers.
      window.dispatchEvent(new CustomEvent('clarion:artifact-pinned'))
      const projectLabel = projectName?.trim()
        ? `${projectName.trim()}'s Knowledge Panel`
        : "the project's Knowledge Panel"
      toast.success(`Pinned to ${projectLabel}`, {
        action: onViewPinned
          ? { label: 'View', onClick: onViewPinned }
          : undefined,
      })
      // Auto-reset so the user can re-pin if they really want to (unusual).
      setTimeout(() => setStatus('idle'), 2500)
    } catch {
      setStatus('error')
      toast.error('Could not pin to project. Please try again.')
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
