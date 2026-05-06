/**
 * Phase 8 Track B1 — small "+" affordance in chart headers.
 *
 * Sits in the SectionHeader's rightSlot next to PinButton. Clicking
 * opens an AnnotationEditorModal pre-filled with the chart's current
 * x-window and entity context, so an operator can drop a marker
 * without re-typing dates.
 */
import type { ReactElement } from 'react'
import { useState } from 'react'
import { Plus } from 'lucide-react'
import AnnotationEditorModal from './AnnotationEditorModal'
import type { ChartAnnotation } from '../../services/chartAnnotationsApi'


export interface AddAnnotationButtonProps {
  /** Title of the chart this button belongs to — used for the
   *  modal's accessible name. */
  chartTitle?: string
  /** Default starts_at for the modal — usually the chart's first x. */
  startDefault?: string
  /** Default ends_at for the modal — usually the chart's last x. */
  endDefault?: string | null
  platformDefault?: string | null
  entityTypeDefault?: string | null
  entityIdDefault?: string | null
  /** Bubbles the saved annotation up so ChartBlockView can refresh
   *  its annotation list. */
  onSaved: (a: ChartAnnotation) => void
}


export function AddAnnotationButton({
  chartTitle: _chartTitle,
  startDefault,
  endDefault,
  platformDefault,
  entityTypeDefault,
  entityIdDefault,
  onSaved,
}: AddAnnotationButtonProps): ReactElement {
  const [open, setOpen] = useState(false)
  void _chartTitle // currently unused — reserved for telemetry / a11y label

  return (
    <>
      <button
        type="button"
        className="cla-iconbtn"
        title="Add annotation"
        aria-label="Add annotation"
        data-testid="add-annotation-btn"
        onClick={() => setOpen(true)}
      >
        <Plus size={14} />
      </button>
      <AnnotationEditorModal
        isOpen={open}
        onClose={() => setOpen(false)}
        onSaved={(a) => {
          onSaved(a)
          setOpen(false)
        }}
        startDefault={startDefault}
        endDefault={endDefault}
        platformDefault={platformDefault}
        entityTypeDefault={entityTypeDefault}
        entityIdDefault={entityIdDefault}
      />
    </>
  )
}

export default AddAnnotationButton
