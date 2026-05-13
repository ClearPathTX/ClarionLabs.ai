/**
 * AnnotationClusterPopover — Phase 8 Track B1 (Day 4 add-on).
 *
 * Shown when an operator clicks the "N events" badge that
 * ChartAnnotationLayer renders for clusters of >=2 single-point
 * annotations within a 2-day window. Lists each annotation as a row;
 * clicking a row opens the standard AnnotationPopover for that single
 * annotation (so edit/delete still flows through the same auth path).
 *
 * Outside-click closes the popover. Same surface chrome as
 * AnnotationPopover so users feel like they're in the same UI.
 */
import type { ReactElement } from 'react'
import { useEffect, useRef } from 'react'
import { X } from 'lucide-react'
import type { ChartAnnotation } from '../../services/chartAnnotationsApi'
import {
  CATEGORY_COLOR,
  CATEGORY_ICON,
  CATEGORY_LABEL,
} from './ChartAnnotationLayer'


export interface AnnotationClusterPopoverProps {
  cluster: ChartAnnotation[]
  onClose: () => void
  /** Fired when the user clicks a single annotation row inside the
   *  cluster. Parent should swap this popover for an AnnotationPopover
   *  scoped to that annotation. */
  onPickAnnotation: (a: ChartAnnotation) => void
  /** Pixel offset relative to the chart container. */
  anchor?: { x: number; y: number }
}


function fmtDate(iso: string): string {
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso
    return d.toLocaleDateString(undefined, {
      month: 'short',
      day: 'numeric',
    })
  } catch {
    return iso
  }
}


export function AnnotationClusterPopover({
  cluster,
  onClose,
  onPickAnnotation,
  anchor,
}: AnnotationClusterPopoverProps): ReactElement {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    function onMouseDown(e: MouseEvent) {
      if (!ref.current) return
      if (!ref.current.contains(e.target as Node)) {
        onClose()
      }
    }
    document.addEventListener('mousedown', onMouseDown)
    return () => document.removeEventListener('mousedown', onMouseDown)
  }, [onClose])

  const style: React.CSSProperties = {
    position: 'absolute',
    zIndex: 50,
    minWidth: 280,
    maxWidth: 360,
    background: 'var(--surface-2, #16263d)',
    border: '1px solid var(--hairline, rgba(255,255,255,0.08))',
    borderRadius: 10,
    padding: 12,
    boxShadow: '0 8px 24px rgba(0,0,0,0.32)',
    color: 'var(--ink, #f0f6ff)',
    fontFamily: "'Inter', sans-serif",
    ...(anchor ? { left: anchor.x, top: anchor.y } : { right: 12, top: 12 }),
  }

  return (
    <div
      ref={ref}
      role="dialog"
      aria-label={`${cluster.length} annotations`}
      data-testid="annotation-cluster-popover"
      style={style}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 10,
        }}
      >
        <div
          style={{
            fontSize: 13,
            fontWeight: 600,
            lineHeight: 1.3,
          }}
        >
          {cluster.length} events in this window
        </div>
        <button
          type="button"
          aria-label="Close cluster popover"
          onClick={onClose}
          style={{
            background: 'transparent',
            border: 'none',
            color: 'var(--ink-mute, rgba(240,246,255,0.5))',
            cursor: 'pointer',
            padding: 2,
            borderRadius: 4,
            display: 'inline-flex',
            alignItems: 'center',
          }}
        >
          <X size={14} />
        </button>
      </div>

      <ul
        style={{
          listStyle: 'none',
          margin: 0,
          padding: 0,
          display: 'flex',
          flexDirection: 'column',
          gap: 6,
          maxHeight: 320,
          overflowY: 'auto',
        }}
      >
        {cluster.map((annotation) => {
          const color =
            CATEGORY_COLOR[annotation.category] ?? CATEGORY_COLOR.other
          const Icon =
            CATEGORY_ICON[annotation.category] ?? CATEGORY_ICON.other
          return (
            <li key={annotation.id}>
              <button
                type="button"
                onClick={() => onPickAnnotation(annotation)}
                style={{
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 8,
                  width: '100%',
                  padding: '6px 8px',
                  background: 'transparent',
                  border: '1px solid var(--hairline, rgba(255,255,255,0.06))',
                  borderRadius: 6,
                  cursor: 'pointer',
                  textAlign: 'left',
                  color: 'inherit',
                  fontFamily: 'inherit',
                  transition: 'background 120ms ease',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background =
                    'var(--surface-3, rgba(255,255,255,0.04))'
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = 'transparent'
                }}
              >
                <span
                  aria-hidden="true"
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    width: 20,
                    height: 20,
                    borderRadius: 5,
                    background: color,
                    color: '#ffffff',
                    flexShrink: 0,
                  }}
                >
                  <Icon size={11} />
                </span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div
                    style={{
                      fontSize: 12.5,
                      fontWeight: 500,
                      lineHeight: 1.3,
                      wordBreak: 'break-word',
                    }}
                  >
                    {annotation.label}
                  </div>
                  <div
                    style={{
                      fontSize: 10.5,
                      color: 'var(--ink-mute, rgba(240,246,255,0.55))',
                      marginTop: 2,
                    }}
                  >
                    {fmtDate(annotation.starts_at)}
                    {' · '}
                    {CATEGORY_LABEL[annotation.category]}
                    {' · '}
                    {annotation.author_name}
                  </div>
                </div>
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

export default AnnotationClusterPopover
