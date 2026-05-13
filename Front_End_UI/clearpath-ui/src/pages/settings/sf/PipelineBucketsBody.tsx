import { useMemo, useState } from 'react'
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'
import {
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
  arrayMove,
} from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { Icon } from '../Icon'
import { Tooltip } from './Tooltip'
import type {
  PipelineStage,
  PipelineStageScope,
  UpdatePipelineStageInput,
} from '../../../services/saasApi'
import type { UseSalesforceMappingDataResult } from './useSalesforceMappingData'

const SWATCHES = [
  '#60a5fa', '#fbbf24', '#22d3ee', '#c084fc', '#4ade80',
  '#f87171', '#a78bfa', '#34d399', '#fb923c', '#94a3b8',
]

interface Props {
  data: UseSalesforceMappingDataResult
  scope: PipelineStageScope
}

interface DraftStage {
  label: string
  color: string
  isFunnelStage: boolean
  parentStageKey: string | null
}

interface TopologyNode {
  stage: PipelineStage
  children: TopologyNode[]
}

const deepestFunnelLeafKey = (funnel: PipelineStage[]): string | null => {
  if (funnel.length === 0) return null
  const hasChild = new Set<string>()
  for (const s of funnel) if (s.parent_stage_key) hasChild.add(s.parent_stage_key)
  const leaves = funnel.filter((s) => !hasChild.has(s.stage_key))
  if (leaves.length === 0) return funnel[funnel.length - 1].stage_key
  return leaves.slice().sort((a, b) => b.display_order - a.display_order)[0].stage_key
}

const isDescendant = (funnel: PipelineStage[], ancestor: string, descendant: string): boolean => {
  const byKey = new Map(funnel.map((s) => [s.stage_key, s]))
  let cur: string | null = ancestor
  const seen = new Set<string>()
  while (cur != null) {
    if (cur === descendant) return true
    if (seen.has(cur)) return true
    seen.add(cur)
    cur = byKey.get(cur)?.parent_stage_key ?? null
  }
  return false
}

const buildTree = (funnel: PipelineStage[]): TopologyNode[] => {
  const byKey = new Map(funnel.map((s) => [s.stage_key, s]))
  const childrenOf = new Map<string | null, PipelineStage[]>()
  for (const s of funnel) {
    const arr = childrenOf.get(s.parent_stage_key ?? null) ?? []
    arr.push(s)
    childrenOf.set(s.parent_stage_key ?? null, arr)
  }
  for (const [k, arr] of childrenOf) {
    childrenOf.set(k, arr.slice().sort((a, b) => a.display_order - b.display_order))
  }
  const build = (parentKey: string | null): TopologyNode[] =>
    (childrenOf.get(parentKey) ?? []).map((s) => ({ stage: s, children: build(s.stage_key) }))
  const roots = funnel.filter((s) => s.parent_stage_key == null || !byKey.has(s.parent_stage_key))
  return roots
    .slice().sort((a, b) => a.display_order - b.display_order)
    .map((s) => ({ stage: s, children: build(s.stage_key) }))
}

export function PipelineBucketsBody({ data, scope }: Props) {
  const allStages = scope === 'Lead' ? data.leadPipelineStages : data.oppPipelineStages

  const funnelStages = useMemo(
    () => allStages.filter((s) => s.is_funnel_stage).slice().sort((a, b) => a.display_order - b.display_order),
    [allStages],
  )
  const nonFunnelStages = useMemo(
    () => allStages.filter((s) => !s.is_funnel_stage).slice().sort((a, b) => a.display_order - b.display_order),
    [allStages],
  )

  const childrenByParent = useMemo(() => {
    const m = new Map<string, PipelineStage[]>()
    for (const s of funnelStages) {
      if (!s.parent_stage_key) continue
      const arr = m.get(s.parent_stage_key) ?? []
      arr.push(s)
      m.set(s.parent_stage_key, arr)
    }
    return m
  }, [funnelStages])

  const [busy, setBusy] = useState<number | 'add' | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [explainerCollapsed, setExplainerCollapsed] = useState(false)

  const [showAdd, setShowAdd] = useState(false)
  const [draft, setDraft] = useState<DraftStage>({
    label: '',
    color: SWATCHES[0],
    isFunnelStage: true,
    parentStageKey: null,
  })
  const [insertChoice, setInsertChoice] = useState<'insert' | 'parallel' | null>(null)

  const [deleteTarget, setDeleteTarget] = useState<PipelineStage | null>(null)

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )

  const handleUpdate = async (stage: PipelineStage, patch: Partial<PipelineStage>) => {
    setBusy(stage.id); setErr(null)
    try {
      const payload: UpdatePipelineStageInput = {
        label: patch.label,
        color: patch.color,
        is_enabled: patch.is_enabled,
        is_funnel_stage: patch.is_funnel_stage,
        parent_stage_key: patch.parent_stage_key === undefined ? undefined : patch.parent_stage_key,
        clear_parent: patch.parent_stage_key === null,
      }
      await data.updatePipelineStage(stage.id, payload)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Update failed')
    } finally {
      setBusy(null)
    }
  }

  const handleReorderGroup = async (group: 'funnel' | 'nonfunnel', orderedIds: number[]) => {
    const funnelIds = group === 'funnel' ? orderedIds : funnelStages.map((s) => s.id)
    const nonFunnelIds = group === 'nonfunnel' ? orderedIds : nonFunnelStages.map((s) => s.id)
    const items = [
      ...funnelIds.map((id, i) => ({ id, display_order: i + 1 })),
      ...nonFunnelIds.map((id, i) => ({ id, display_order: funnelIds.length + i + 1 })),
    ]
    setErr(null)
    try {
      await data.reorderPipelineStages(scope, items)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Reorder failed')
    }
  }

  const handleDragEnd = async (event: DragEndEvent, group: 'funnel' | 'nonfunnel') => {
    const { active, over } = event
    if (!over || active.id === over.id) return
    const list = group === 'funnel' ? funnelStages : nonFunnelStages
    const oldIndex = list.findIndex((s) => s.id === active.id)
    const newIndex = list.findIndex((s) => s.id === over.id)
    if (oldIndex < 0 || newIndex < 0) return
    const reordered = arrayMove(list, oldIndex, newIndex)
    await handleReorderGroup(group, reordered.map((s) => s.id))
  }

  const handleDelete = async () => {
    if (!deleteTarget) return
    setBusy(deleteTarget.id); setErr(null)
    try {
      await data.deletePipelineStage(deleteTarget.id)
      setDeleteTarget(null)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Delete failed')
    } finally {
      setBusy(null)
    }
  }

  const handleConvertToInLine = async (stage: PipelineStage) => {
    if (!stage.parent_stage_key) return
    const siblings = (childrenByParent.get(stage.parent_stage_key) ?? []).filter((s) => s.id !== stage.id)
    if (siblings.length === 0) return
    setBusy(stage.id); setErr(null)
    try {
      for (const sib of siblings) {
        await data.updatePipelineStage(sib.id, { parent_stage_key: stage.stage_key })
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Conversion failed')
    } finally {
      setBusy(null)
    }
  }

  const handleConvertToParallel = async (stage: PipelineStage) => {
    const directChildren = childrenByParent.get(stage.stage_key) ?? []
    if (directChildren.length === 0) return
    setBusy(stage.id); setErr(null)
    try {
      for (const child of directChildren) {
        await data.updatePipelineStage(child.id, {
          parent_stage_key: stage.parent_stage_key ?? null,
          clear_parent: stage.parent_stage_key == null,
        })
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Conversion failed')
    } finally {
      setBusy(null)
    }
  }

  const openAdd = () => {
    setDraft({
      label: '',
      color: SWATCHES[0],
      isFunnelStage: true,
      parentStageKey: deepestFunnelLeafKey(funnelStages),
    })
    setInsertChoice(null)
    setShowAdd(true)
  }

  const submitAdd = async () => {
    if (!draft.label.trim()) {
      setErr('Bucket name is required')
      return
    }
    let needsChoice = false
    if (draft.isFunnelStage && draft.parentStageKey) {
      const children = childrenByParent.get(draft.parentStageKey) ?? []
      if (children.length > 0 && insertChoice === null) needsChoice = true
    }
    if (needsChoice) return  // The UI shows the insert/parallel prompt
    setBusy('add'); setErr(null)
    try {
      await data.createPipelineStage({
        object_scope: scope,
        label: draft.label.trim(),
        color: draft.color,
        is_funnel_stage: draft.isFunnelStage,
        parent_stage_key: draft.isFunnelStage ? draft.parentStageKey : null,
        repoint_existing_children: insertChoice === 'insert',
      })
      setShowAdd(false)
      setInsertChoice(null)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to add bucket')
    } finally {
      setBusy(null)
    }
  }

  // Insert prompt is shown when the chosen parent already has children
  const childrenOfDraftParent = draft.parentStageKey
    ? childrenByParent.get(draft.parentStageKey) ?? []
    : []
  const showInsertPrompt =
    draft.isFunnelStage &&
    !!draft.parentStageKey &&
    childrenOfDraftParent.length > 0
  const parentLabel = draft.parentStageKey
    ? funnelStages.find((s) => s.stage_key === draft.parentStageKey)?.label ?? null
    : null

  if (data.pipelineStagesLoading && allStages.length === 0) {
    return (
      <div style={{ padding: 40, textAlign: 'center', color: 'var(--ink-soft)' }}>
        Loading buckets…
      </div>
    )
  }

  return (
    <>
      {/* Explainer banner */}
      {explainerCollapsed ? (
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={() => setExplainerCollapsed(false)}
          style={{ marginBottom: 14 }}
        >
          <Icon name="info" size={12} /> How does this work?
        </button>
      ) : (
        <div className="pb-explainer">
          <div className="pb-explainer-head">
            <div className="pb-explainer-icon"><Icon name="info" size={14} /></div>
            <div style={{ flex: 1 }}>
              <h4>How {scope.toLowerCase()} buckets work</h4>
              <p>
                Buckets are the boxes your {scope.toLowerCase()}s land in on the report. Clarion gives you 5 standard
                buckets (New → Pending VOB → Viable VOB → Pitched → Admitted) and you can add more or turn some off.
              </p>
            </div>
            <button
              type="button"
              className="pb-explainer-hide"
              onClick={() => setExplainerCollapsed(true)}
            >
              Hide
            </button>
          </div>
          <div className="pb-explainer-cells">
            <div className="pb-explainer-cell">
              <div className="pb-explainer-term">
                <Icon name="arrow_down" size={11} /> In funnel
              </div>
              <p>
                The bucket counts toward your conversion math. Pending&nbsp;VOB → Viable&nbsp;VOB → Admitted is the funnel.
                Turn off for terminal outcomes (e.g. 'Not Viable').
              </p>
            </div>
            <div className="pb-explainer-cell">
              <div className="pb-explainer-term warm">
                <Icon name="branch" size={11} /> Branches from
              </div>
              <p>
                The stage this bucket comes after. If two buckets branch from the same stage, they're sibling
                outcomes — a lead goes to one OR the other, never both.
              </p>
            </div>
            <div className="pb-explainer-cell">
              <div className="pb-explainer-term mute">
                <Icon name="eye" size={11} /> Show
              </div>
              <p>
                Hides the bucket from the report without deleting it. Predefined buckets can be hidden but not deleted.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Topology preview */}
      <TopologyPreview
        funnelStages={funnelStages.filter((s) => s.is_enabled)}
        nonFunnelStages={nonFunnelStages.filter((s) => s.is_enabled)}
      />

      {/* Toolbar */}
      <div className="pb-toolbar">
        <div className="pb-hint">
          <Icon name="info" size={11} />
          Reordering rows is <b>visual only</b>. The funnel math is driven by <b>Branches from</b>.
        </div>
        {!showAdd && (
          <button type="button" className="btn btn-primary btn-sm" onClick={openAdd}>
            <Icon name="plus" size={13} /> Add bucket
          </button>
        )}
      </div>

      {err && (
        <div className="msg error" role="alert">
          <Icon name="alert" size={14} /> {err}
          <button className="btn btn-ghost btn-sm" style={{ marginLeft: 'auto' }} onClick={() => setErr(null)}>
            Dismiss
          </button>
        </div>
      )}

      {/* Add bucket inline panel */}
      {showAdd && (
        <div className="pb-add-row">
          <input
            placeholder="Bucket label (e.g. Discovery Call)"
            value={draft.label}
            onChange={(e) => setDraft({ ...draft, label: e.target.value })}
            autoFocus
            aria-label="New bucket label"
          />
          <div className="pb-swatches" role="radiogroup" aria-label="Color">
            {SWATCHES.map((c) => (
              <button
                key={c}
                type="button"
                role="radio"
                aria-checked={draft.color === c}
                className={`pb-swatch${draft.color === c ? ' on' : ''}`}
                style={{ background: c }}
                onClick={() => setDraft({ ...draft, color: c })}
                aria-label={`Color ${c}`}
              />
            ))}
          </div>
          <Tooltip content="Off-funnel buckets (e.g. 'Not Viable') appear in their own section and are never counted in cumulative funnel math.">
            <label className="pb-funnel-toggle">
              <input
                type="checkbox"
                checked={draft.isFunnelStage}
                onChange={(e) => setDraft({ ...draft, isFunnelStage: e.target.checked })}
              />
              In funnel
            </label>
          </Tooltip>
          {draft.isFunnelStage && funnelStages.length > 0 && (
            <Tooltip content="Pick the stage that this bucket comes immediately after. Used by the report to compute conversion math.">
              <label className="pb-parent-select">
                <span>Branches from</span>
                <select
                  value={draft.parentStageKey || ''}
                  onChange={(e) => {
                    setDraft({ ...draft, parentStageKey: e.target.value || null })
                    setInsertChoice(null)
                  }}
                >
                  <option value="">— root (start of funnel) —</option>
                  {funnelStages.map((s) => (
                    <option key={s.stage_key} value={s.stage_key}>{s.label}</option>
                  ))}
                </select>
              </label>
            </Tooltip>
          )}
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={submitAdd}
            disabled={busy === 'add' || !draft.label.trim()}
          >
            {busy === 'add' ? 'Saving…' : 'Add'}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => { setShowAdd(false); setInsertChoice(null) }}
          >
            Cancel
          </button>

          {showInsertPrompt && (
            <div className="pb-insert-prompt">
              <div className="pb-insert-prompt-head">
                <b>{parentLabel}</b> already has children: {childrenOfDraftParent.map((c) => c.label).join(', ')}.
                Where should this new bucket go?
              </div>
              <div className="pb-insert-prompt-actions">
                <button
                  type="button"
                  className={`pb-choice${insertChoice === 'insert' ? ' on' : ''}`}
                  onClick={() => setInsertChoice('insert')}
                >
                  <b>Insert in chain</b>
                  <span>Children become downstream of this new bucket.</span>
                </button>
                <button
                  type="button"
                  className={`pb-choice${insertChoice === 'parallel' ? ' on' : ''}`}
                  onClick={() => setInsertChoice('parallel')}
                >
                  <b>Parallel branch</b>
                  <span>This bucket joins as a sibling. Children stay where they are.</span>
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Funnel stages */}
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={(e) => handleDragEnd(e, 'funnel')}>
        <SortableContext items={funnelStages.map((s) => s.id)} strategy={verticalListSortingStrategy}>
          <div className="pb-list">
            {funnelStages.map((s) => {
              const siblings = s.parent_stage_key
                ? (childrenByParent.get(s.parent_stage_key) ?? []).filter((x) => x.id !== s.id)
                : []
              const directChildren = childrenByParent.get(s.stage_key) ?? []
              return (
                <SortableBucketRow
                  key={s.id}
                  stage={s}
                  funnelStages={funnelStages}
                  siblings={siblings}
                  directChildren={directChildren}
                  saving={busy === s.id}
                  onUpdate={handleUpdate}
                  onDelete={() => setDeleteTarget(s)}
                  onConvertInLine={handleConvertToInLine}
                  onConvertParallel={handleConvertToParallel}
                />
              )
            })}
            {funnelStages.length === 0 && (
              <div className="pb-empty">No funnel stages yet. Click <b>Add bucket</b> to create one.</div>
            )}
          </div>
        </SortableContext>
      </DndContext>

      {/* Standalone buckets */}
      {nonFunnelStages.length > 0 && (
        <>
          <div className="pb-section-divider">
            <span className="pb-section-eye">Standalone buckets</span>
            <Tooltip content="Buckets that don't fit the funnel — e.g. 'Not Viable', 'Lost'. They appear as their own card on the report and are NEVER counted in cumulative funnel math.">
              <span className="pb-section-help"><Icon name="info" size={11} /></span>
            </Tooltip>
          </div>
          <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={(e) => handleDragEnd(e, 'nonfunnel')}>
            <SortableContext items={nonFunnelStages.map((s) => s.id)} strategy={verticalListSortingStrategy}>
              <div className="pb-list">
                {nonFunnelStages.map((s) => (
                  <SortableBucketRow
                    key={s.id}
                    stage={s}
                    funnelStages={funnelStages}
                    siblings={[]}
                    directChildren={[]}
                    saving={busy === s.id}
                    onUpdate={handleUpdate}
                    onDelete={() => setDeleteTarget(s)}
                    onConvertInLine={handleConvertToInLine}
                    onConvertParallel={handleConvertToParallel}
                  />
                ))}
              </div>
            </SortableContext>
          </DndContext>
        </>
      )}

      {/* Delete-confirm modal */}
      {deleteTarget && (
        <div
          className="pb-delete-overlay"
          role="dialog"
          aria-modal="true"
          onClick={(e) => { if (e.target === e.currentTarget) setDeleteTarget(null) }}
        >
          <div className="pb-delete-modal">
            <h3>Delete bucket <b>{deleteTarget.label}</b>?</h3>
            <p>Picklist values mapped to it will revert to unassigned. This action cannot be undone.</p>
            <div className="pb-delete-actions">
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDeleteTarget(null)}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-rose btn-sm"
                onClick={handleDelete}
                disabled={busy === deleteTarget.id}
              >
                {busy === deleteTarget.id ? 'Deleting…' : 'Delete bucket'}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  )
}


/* =========================================================================
 * TopologyPreview — visual funnel shape (branching included)
 * ======================================================================= */
function TopologyPreview({
  funnelStages,
  nonFunnelStages,
}: {
  funnelStages: PipelineStage[]
  nonFunnelStages: PipelineStage[]
}) {
  const tree = useMemo(() => buildTree(funnelStages), [funnelStages])
  if (funnelStages.length === 0 && nonFunnelStages.length === 0) return null

  return (
    <div className="pb-topology">
      <div className="pb-topology-head">
        <Icon name="sparkle" size={11} />
        <span>Your funnel</span>
        <span className="pb-topology-sub">— this is how the report will look</span>
      </div>
      <div className="pb-topology-scroll">
        <div className="pb-topology-row">
          {tree.map((node, i) => (
            <TopologyNodeView key={node.stage.id} node={node} isFirst={i === 0} />
          ))}
        </div>
      </div>
      {nonFunnelStages.length > 0 && (
        <div className="pb-topology-standalone">
          <div className="pb-topology-eye">Standalone buckets</div>
          <div className="pb-topology-chips">
            {nonFunnelStages.map((s) => <TopologyChip key={s.id} stage={s} />)}
          </div>
        </div>
      )}
    </div>
  )
}

function TopologyNodeView({ node, isFirst }: { node: TopologyNode; isFirst: boolean }) {
  const hasMultipleChildren = node.children.length >= 2
  return (
    <div className="pb-topo-node">
      {!isFirst && <Icon name="arrow_right" size={12} />}
      <TopologyChip stage={node.stage} />
      {node.children.length > 0 && (
        <>
          <Icon name="arrow_right" size={12} />
          {hasMultipleChildren ? (
            <div className="pb-topo-branches">
              {node.children.map((child) => (
                <div className="pb-topo-branch" key={child.stage.id}>
                  <TopologyNodeView node={child} isFirst />
                </div>
              ))}
            </div>
          ) : (
            node.children.map((child) => <TopologyNodeView key={child.stage.id} node={child} isFirst />)
          )}
        </>
      )}
    </div>
  )
}

function TopologyChip({ stage }: { stage: PipelineStage }) {
  return (
    <span
      className="pb-topo-chip"
      style={{
        borderColor: `color-mix(in srgb, ${stage.color} 45%, var(--hairline))`,
        background: `linear-gradient(135deg, color-mix(in srgb, ${stage.color} 14%, var(--surface)) 0%, color-mix(in srgb, ${stage.color} 6%, var(--surface)) 100%)`,
      }}
    >
      <span className="pb-topo-dot" style={{ background: stage.color }} />
      {stage.label}
    </span>
  )
}


/* =========================================================================
 * SortableBucketRow
 * ======================================================================= */
interface RowProps {
  stage: PipelineStage
  funnelStages: PipelineStage[]
  siblings: PipelineStage[]
  directChildren: PipelineStage[]
  saving: boolean
  onUpdate: (stage: PipelineStage, patch: Partial<PipelineStage>) => Promise<void>
  onDelete: () => void
  onConvertInLine: (stage: PipelineStage) => Promise<void>
  onConvertParallel: (stage: PipelineStage) => Promise<void>
}

function SortableBucketRow(props: RowProps) {
  const {
    stage, funnelStages, siblings, directChildren,
    saving, onUpdate, onDelete, onConvertInLine, onConvertParallel,
  } = props

  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: stage.id })
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.6 : 1,
  }

  const [editingLabel, setEditingLabel] = useState(false)
  const [labelDraft, setLabelDraft] = useState(stage.label)
  const [editingColor, setEditingColor] = useState(false)

  const commitLabel = () => {
    setEditingLabel(false)
    if (labelDraft.trim() && labelDraft !== stage.label) {
      void onUpdate(stage, { label: labelDraft.trim() })
    } else {
      setLabelDraft(stage.label)
    }
  }

  // Parent-select options exclude the row itself and any of its descendants
  // (preventing a cycle). Only available for funnel rows.
  const parentOptions = useMemo(
    () => funnelStages.filter((s) => s.id !== stage.id && !isDescendant(funnelStages, s.stage_key, stage.stage_key)),
    [funnelStages, stage],
  )

  return (
    <div ref={setNodeRef} style={style} className={`pb-row${isDragging ? ' dragging' : ''}`}>
      <button
        type="button"
        className="pb-grip"
        aria-label="Drag to reorder"
        {...attributes}
        {...listeners}
      >
        <Icon name="grip" size={14} />
      </button>

      <div className="pb-dot-wrap">
        <button
          type="button"
          className="pb-dot"
          style={{ background: stage.color }}
          aria-label="Change color"
          onClick={() => setEditingColor((v) => !v)}
        />
        {editingColor && (
          <div className="pb-swatches inline floating" role="radiogroup" aria-label="Color">
            {SWATCHES.map((c) => (
              <button
                key={c}
                type="button"
                role="radio"
                aria-checked={stage.color === c}
                className={`pb-swatch${stage.color === c ? ' on' : ''}`}
                style={{ background: c }}
                onClick={() => {
                  setEditingColor(false)
                  if (c !== stage.color) void onUpdate(stage, { color: c })
                }}
                aria-label={`Color ${c}`}
              />
            ))}
          </div>
        )}
      </div>

      {editingLabel ? (
        <input
          className="pb-edit-input"
          value={labelDraft}
          onChange={(e) => setLabelDraft(e.target.value)}
          onBlur={commitLabel}
          onKeyDown={(e) => {
            if (e.key === 'Enter') commitLabel()
            else if (e.key === 'Escape') { setEditingLabel(false); setLabelDraft(stage.label) }
          }}
          autoFocus
          aria-label="Bucket label"
        />
      ) : (
        <button
          type="button"
          className="pb-label"
          onClick={() => { setLabelDraft(stage.label); setEditingLabel(true) }}
        >
          {stage.label}
        </button>
      )}

      <div className="pb-row-tags">
        {stage.is_predefined && (
          <Tooltip content="Predefined buckets ship with Clarion. You can hide, recolor, or rename them but not delete them.">
            <span className="pb-tag predefined">predefined</span>
          </Tooltip>
        )}
        {stage.is_funnel_stage && siblings.length > 0 && (
          <Tooltip content={`Sibling outcome with ${siblings.map((s) => s.label).join(', ')}. A lead goes to one OR the other, never both. Click to convert to in-line.`}>
            <button
              type="button"
              className="pb-tag sibling clickable"
              onClick={() => onConvertInLine(stage)}
              disabled={saving}
            >
              <Icon name="branch" size={10} />
              with {siblings.map((s) => s.label).join(', ')}
            </button>
          </Tooltip>
        )}
        {stage.is_funnel_stage && siblings.length === 0 && directChildren.length > 0 && (
          <Tooltip content="This bucket is in-line with its children. Click to convert to a parallel branch — children would become siblings of this bucket.">
            <button
              type="button"
              className="pb-tag inline clickable"
              onClick={() => onConvertParallel(stage)}
              disabled={saving}
            >
              <Icon name="branch" size={10} /> in-line
            </button>
          </Tooltip>
        )}
        {!stage.is_funnel_stage && (
          <span className="pb-tag offstage">off-funnel</span>
        )}
      </div>

      <div className="pb-row-controls">
        {stage.is_funnel_stage && (
          <Tooltip content="When on, this bucket counts toward your conversion math. Off keeps the bucket visible but excluded from funnel totals.">
            <label className="pb-row-check">
              <input
                type="checkbox"
                checked={stage.is_funnel_stage}
                onChange={(e) => onUpdate(stage, { is_funnel_stage: e.target.checked })}
                disabled={saving}
              />
              In funnel
            </label>
          </Tooltip>
        )}
        {stage.is_funnel_stage && (
          <Tooltip content="Pick the stage this bucket comes immediately after. Two buckets that branch from the same stage are sibling outcomes.">
            <label className="pb-row-select">
              <span>Branches from</span>
              <select
                value={stage.parent_stage_key || ''}
                onChange={(e) => onUpdate(stage, { parent_stage_key: e.target.value || null })}
                disabled={saving}
              >
                <option value="">— root (start of funnel) —</option>
                {parentOptions.map((s) => (
                  <option key={s.stage_key} value={s.stage_key}>{s.label}</option>
                ))}
              </select>
            </label>
          </Tooltip>
        )}
        <Tooltip content="Toggle visibility on the report. Hidden buckets stay in your config but don't appear in dashboards.">
          <label className="pb-row-check">
            <input
              type="checkbox"
              checked={stage.is_enabled}
              onChange={(e) => onUpdate(stage, { is_enabled: e.target.checked })}
              disabled={saving}
            />
            <Icon name="eye" size={11} /> Show on report
          </label>
        </Tooltip>
      </div>

      <Tooltip
        content={stage.is_predefined
          ? "Predefined buckets can't be deleted — toggle Show on report to hide them instead."
          : 'Delete this bucket. Any picklist values mapped to it will revert to unassigned.'}
        align="end"
      >
        <button
          type="button"
          className="pb-iconbtn danger"
          onClick={onDelete}
          disabled={stage.is_predefined || saving}
          aria-label={`Delete ${stage.label}`}
        >
          <Icon name="trash" size={13} />
        </button>
      </Tooltip>
    </div>
  )
}
