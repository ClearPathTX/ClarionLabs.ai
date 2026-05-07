import { useEffect, useMemo, useState } from 'react'
import {
  Plus,
  Trash2,
  GripVertical,
  Loader2,
  AlertTriangle,
  X,
  GitBranch,
  Check,
  Sparkles,
  Eye,
  EyeOff,
  HelpCircle,
  ArrowRight,
  ArrowDownToLine,
  Combine,
  Info,
  ChevronUp,
  ChevronDown,
} from 'lucide-react'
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
import { cn } from '../../lib/utils'
import {
  saasApi,
  type PipelineStage,
  type PipelineStageScope,
} from '../../services/saasApi'

interface PipelineStageManagerProps {
  scope: PipelineStageScope
}

interface AddStageDraft {
  label: string
  color: string
  isFunnelStage: boolean
  parentStageKey: string | null
}

const SWATCHES = [
  '#60a5fa', '#fbbf24', '#22d3ee', '#c084fc', '#4ade80',
  '#f87171', '#a78bfa', '#34d399', '#fb923c', '#94a3b8',
]

/**
 * Per-org bucket management for pipeline stages.
 *
 * Lets users define and reshape their funnel:
 *  - Drag rows to reorder visually (display_order only — does not change funnel math).
 *  - Edit label/color inline; toggle "In funnel" and "Show" with explanatory tooltips.
 *  - Convert sibling branches to in-line stages and vice versa with one click.
 *  - Add new buckets via the modal, with the insert-vs-parallel choice when
 *    the chosen parent already has children.
 *  - Visual tree preview shows the current topology at a glance.
 */
export function PipelineStageManager({ scope }: PipelineStageManagerProps) {
  const [stages, setStages] = useState<PipelineStage[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [savingStageId, setSavingStageId] = useState<number | null>(null)

  const [showAdd, setShowAdd] = useState(false)
  const [draft, setDraft] = useState<AddStageDraft>({
    label: '',
    color: SWATCHES[0],
    isFunnelStage: true,
    parentStageKey: null,
  })
  const [addPending, setAddPending] = useState(false)
  const [insertChoice, setInsertChoice] = useState<'insert' | 'parallel' | null>(null)
  const [showInsertPrompt, setShowInsertPrompt] = useState(false)

  const reload = async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await saasApi.getPipelineStages(scope)
      setStages(data)
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to load pipeline stages')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope])

  const funnelStages = useMemo(
    () => stages.filter(s => s.is_funnel_stage).slice().sort((a, b) => a.display_order - b.display_order),
    [stages],
  )
  const nonFunnelStages = useMemo(
    () => stages.filter(s => !s.is_funnel_stage).slice().sort((a, b) => a.display_order - b.display_order),
    [stages],
  )

  // Map of parent_stage_key → children, used for sibling badges and conversion actions.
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

  const updateField = async (stageId: number, patch: Partial<PipelineStage>) => {
    setSavingStageId(stageId)
    setError(null)
    try {
      const updated = await saasApi.updatePipelineStage(stageId, {
        label: patch.label,
        color: patch.color,
        is_enabled: patch.is_enabled,
        is_funnel_stage: patch.is_funnel_stage,
        parent_stage_key: patch.parent_stage_key === undefined ? undefined : patch.parent_stage_key,
        clear_parent: patch.parent_stage_key === null,
      })
      setStages(prev => prev.map(s => (s.id === stageId ? updated : s)))
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Update failed')
      void reload()
    } finally {
      setSavingStageId(null)
    }
  }

  /**
   * Reorder within a single group (funnel-only or standalone-only). Reassigns
   * `display_order` to be a contiguous sequence so subsequent moves are
   * predictable. Cross-group moves are not allowed — reordering the funnel
   * group does not affect standalone buckets and vice versa.
   */
  const reorderWithinGroup = async (group: 'funnel' | 'nonfunnel', orderedIds: number[]) => {
    // Reassign display_order so funnel rows occupy 1..N and standalone rows
    // occupy N+1..M (so the API always sees a stable global ordering).
    const funnelIds = group === 'funnel'
      ? orderedIds
      : funnelStages.map(s => s.id)
    const nonFunnelIds = group === 'nonfunnel'
      ? orderedIds
      : nonFunnelStages.map(s => s.id)

    const items = [
      ...funnelIds.map((id, i) => ({ id, display_order: i + 1 })),
      ...nonFunnelIds.map((id, i) => ({ id, display_order: funnelIds.length + i + 1 })),
    ]

    setError(null)
    try {
      await saasApi.reorderPipelineStages(scope, items)
      await reload()
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Reorder failed')
      void reload()
    }
  }

  const moveStage = async (stage: PipelineStage, direction: 'up' | 'down') => {
    const group: 'funnel' | 'nonfunnel' = stage.is_funnel_stage ? 'funnel' : 'nonfunnel'
    const list = group === 'funnel' ? funnelStages : nonFunnelStages
    const idx = list.findIndex(s => s.id === stage.id)
    if (idx < 0) return
    const swapWith = direction === 'up' ? idx - 1 : idx + 1
    if (swapWith < 0 || swapWith >= list.length) return
    const next = list.slice()
    ;[next[idx], next[swapWith]] = [next[swapWith], next[idx]]
    setSavingStageId(stage.id)
    try {
      await reorderWithinGroup(group, next.map(s => s.id))
    } finally {
      setSavingStageId(null)
    }
  }

  const handleDragEnd = async (event: DragEndEvent, group: 'funnel' | 'nonfunnel') => {
    const { active, over } = event
    if (!over || active.id === over.id) return
    const list = group === 'funnel' ? funnelStages : nonFunnelStages
    const oldIndex = list.findIndex(s => s.id === active.id)
    const newIndex = list.findIndex(s => s.id === over.id)
    if (oldIndex < 0 || newIndex < 0) return
    const reordered = arrayMove(list, oldIndex, newIndex)
    // Optimistic update so the UI doesn't snap back during the round trip
    setStages(prev => {
      const others = prev.filter(s => (group === 'funnel' ? !s.is_funnel_stage : s.is_funnel_stage))
      const merged = [...reordered, ...others]
      return merged.map(s => {
        const idx = merged.indexOf(s)
        return { ...s, display_order: idx + 1 }
      })
    })
    await reorderWithinGroup(group, reordered.map(s => s.id))
  }

  const deleteStage = async (stage: PipelineStage) => {
    if (stage.is_predefined) return
    if (!window.confirm(`Delete bucket "${stage.label}"? Any picklist values mapped to it will be unmapped.`)) return
    setSavingStageId(stage.id)
    try {
      await saasApi.deletePipelineStage(stage.id)
      await reload()
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Delete failed')
    } finally {
      setSavingStageId(null)
    }
  }

  /**
   * Convert this row from "sibling branch" to "in the chain":
   *   - Re-points each sibling's parent to this row.
   *   - Sibling becomes downstream of this row, no longer a parallel branch.
   * Only available when the row has at least one sibling.
   */
  const convertToInLine = async (stage: PipelineStage) => {
    if (!stage.parent_stage_key) return
    const siblings = (childrenByParent.get(stage.parent_stage_key) ?? []).filter(s => s.id !== stage.id)
    if (siblings.length === 0) return
    setSavingStageId(stage.id)
    try {
      for (const sib of siblings) {
        await saasApi.updatePipelineStage(sib.id, { parent_stage_key: stage.stage_key })
      }
      await reload()
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Conversion failed')
    } finally {
      setSavingStageId(null)
    }
  }

  /**
   * Convert this row from "in the chain" to "parallel branch":
   *   - Detaches each direct child and re-points them to this row's own parent.
   *   - This row becomes a sibling of its former children.
   * Only available when the row has at least one direct child.
   */
  const convertToParallel = async (stage: PipelineStage) => {
    const children = childrenByParent.get(stage.stage_key) ?? []
    if (children.length === 0) return
    setSavingStageId(stage.id)
    try {
      for (const child of children) {
        await saasApi.updatePipelineStage(child.id, {
          parent_stage_key: stage.parent_stage_key ?? null,
          clear_parent: stage.parent_stage_key == null,
        })
      }
      await reload()
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Conversion failed')
    } finally {
      setSavingStageId(null)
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
    setShowInsertPrompt(false)
    setShowAdd(true)
  }

  const submitAdd = async () => {
    if (!draft.label.trim()) {
      setError('Bucket name is required')
      return
    }
    if (draft.isFunnelStage && draft.parentStageKey) {
      const childrenOfParent = childrenByParent.get(draft.parentStageKey) ?? []
      if (childrenOfParent.length > 0 && insertChoice === null) {
        setShowInsertPrompt(true)
        return
      }
    }
    setAddPending(true)
    setError(null)
    try {
      await saasApi.createPipelineStage({
        object_scope: scope,
        label: draft.label.trim(),
        color: draft.color,
        is_funnel_stage: draft.isFunnelStage,
        parent_stage_key: draft.isFunnelStage ? draft.parentStageKey : null,
        repoint_existing_children: insertChoice === 'insert',
      })
      setShowAdd(false)
      setShowInsertPrompt(false)
      setInsertChoice(null)
      await reload()
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Failed to add bucket')
    } finally {
      setAddPending(false)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center gap-2 px-4 py-6 text-sm text-(--ink-mute)">
        <Loader2 size={14} className="animate-spin" />
        Loading {scope.toLowerCase()} buckets…
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {/* Explainer banner */}
      <ExplainerBanner scope={scope} />

      {/* Topology preview */}
      <FunnelTopologyPreview
        funnelStages={funnelStages.filter(s => s.is_enabled)}
        nonFunnelStages={nonFunnelStages.filter(s => s.is_enabled)}
      />

      {/* Toolbar */}
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0 flex items-center gap-1.5">
          <Info size={12} className="text-(--ink-mute) shrink-0" />
          <p className="text-[11px] text-(--ink-mute)">
            Reordering rows is <span className="text-(--ink-soft)">visual only</span>. The funnel math is driven by{' '}
            <span className="text-(--ink-soft)">Branches from</span>.
          </p>
        </div>
        <button
          type="button"
          onClick={openAdd}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-(--accent-soft) text-(--accent) border border-(--accent-line) hover:brightness-110 transition-all shrink-0"
        >
          <Plus size={14} />
          Add bucket
        </button>
      </div>

      {error && (
        <div className="flex items-start gap-2 px-3 py-2.5 rounded-lg border border-(--crit-line) bg-(--crit-soft) text-xs text-(--crit)">
          <AlertTriangle size={14} className="mt-0.5 shrink-0" />
          <span className="wrap-break-word">{error}</span>
          <button
            onClick={() => setError(null)}
            className="ml-auto shrink-0 text-(--crit)/60 hover:text-(--crit)"
            aria-label="Dismiss error"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* Funnel stage list */}
      <SortableGroup
        items={funnelStages}
        onDragEnd={(e) => handleDragEnd(e, 'funnel')}
        emptyLabel={`No ${scope.toLowerCase()} funnel stages yet.`}
        renderRow={(s, idx, list) => {
          const sibs = s.parent_stage_key
            ? (childrenByParent.get(s.parent_stage_key) ?? []).filter(x => x.id !== s.id)
            : []
          const directChildren = childrenByParent.get(s.stage_key) ?? []
          return (
            <StageRow
              key={s.id}
              stage={s}
              allFunnel={funnelStages}
              siblings={sibs}
              directChildren={directChildren}
              isFirst={idx === 0}
              isLast={idx === list.length - 1}
              saving={savingStageId === s.id}
              onUpdate={updateField}
              onMove={moveStage}
              onDelete={deleteStage}
              onConvertToInLine={convertToInLine}
              onConvertToParallel={convertToParallel}
              setLocalLabel={(v) => setStages(prev => prev.map(x => x.id === s.id ? { ...x, label: v } : x))}
            />
          )
        }}
      />

      {/* Non-funnel section */}
      {nonFunnelStages.length > 0 && (
        <div className="pt-3 mt-2 border-t border-(--hairline) space-y-2">
          <div className="flex items-center gap-2 mb-2">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-(--ink-mute)">
              Standalone buckets
            </span>
            <Tooltip
              content="Buckets that don't fit the funnel — e.g. 'Not Viable', 'Lost'. They appear as their own card on the report and are NEVER counted in any cumulative funnel math."
            />
          </div>
          <SortableGroup
            items={nonFunnelStages}
            onDragEnd={(e) => handleDragEnd(e, 'nonfunnel')}
            emptyLabel=""
            renderRow={(s, idx, list) => (
              <StageRow
                key={s.id}
                stage={s}
                allFunnel={funnelStages}
                siblings={[]}
                directChildren={[]}
                isFirst={idx === 0}
                isLast={idx === list.length - 1}
                saving={savingStageId === s.id}
                onUpdate={updateField}
                onMove={moveStage}
                onDelete={deleteStage}
                onConvertToInLine={convertToInLine}
                onConvertToParallel={convertToParallel}
                setLocalLabel={(v) => setStages(prev => prev.map(x => x.id === s.id ? { ...x, label: v } : x))}
              />
            )}
          />
        </div>
      )}

      {showAdd && (
        <AddBucketModal
          scope={scope}
          draft={draft}
          setDraft={setDraft}
          funnelStages={funnelStages}
          onCancel={() => {
            setShowAdd(false)
            setShowInsertPrompt(false)
            setInsertChoice(null)
          }}
          onSubmit={submitAdd}
          submitting={addPending}
          showInsertPrompt={showInsertPrompt}
          insertChoice={insertChoice}
          setInsertChoice={setInsertChoice}
          existingChildLabels={
            draft.parentStageKey
              ? funnelStages
                  .filter(s => s.parent_stage_key === draft.parentStageKey)
                  .map(s => s.label)
              : []
          }
          parentLabel={
            draft.parentStageKey
              ? funnelStages.find(s => s.stage_key === draft.parentStageKey)?.label ?? null
              : null
          }
        />
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// ExplainerBanner — plain-language onboarding for the whole section
// ---------------------------------------------------------------------------

function ExplainerBanner({ scope }: { scope: PipelineStageScope }) {
  const [collapsed, setCollapsed] = useState(false)
  if (collapsed) {
    return (
      <button
        type="button"
        onClick={() => setCollapsed(false)}
        className="inline-flex items-center gap-1.5 text-[11px] text-(--ink-mute) hover:text-(--ink) transition-colors"
      >
        <HelpCircle size={12} />
        How does this work?
      </button>
    )
  }
  return (
    <div className="rounded-xl border border-(--hairline) bg-(--surface-2)/40 p-4 space-y-2.5">
      <div className="flex items-start gap-2.5">
        <div className="w-7 h-7 rounded-lg bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center shrink-0">
          <HelpCircle size={14} className="text-(--accent)" />
        </div>
        <div className="flex-1 min-w-0">
          <h4 className="text-sm font-semibold text-(--ink)">
            How {scope.toLowerCase()} buckets work
          </h4>
          <p className="text-[12px] text-(--ink-soft) leading-relaxed mt-0.5">
            Buckets are the boxes your {scope.toLowerCase()}s land in on the report. ClarionLabs gives you 5 standard
            buckets (New → Pending VOB → Viable VOB → Pitched → Admitted) and you can add more or turn some off.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCollapsed(true)}
          className="text-[11px] text-(--ink-mute) hover:text-(--ink) transition-colors shrink-0"
        >
          Hide
        </button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
        <ExplainerCell
          icon={<ArrowDownToLine size={11} className="text-(--accent)" />}
          term="In funnel"
          body="The bucket counts toward your conversion math. Pending VOB → Viable VOB → Admitted is the funnel. Turn off for terminal outcomes (e.g. 'Not Viable')."
        />
        <ExplainerCell
          icon={<GitBranch size={11} className="text-(--warn)" />}
          term="Branches from"
          body="The stage this bucket comes after. If two buckets branch from the same stage, they're sibling outcomes — a lead goes to one OR the other, never both."
        />
        <ExplainerCell
          icon={<Eye size={11} className="text-(--ink-soft)" />}
          term="Show"
          body="Hides the bucket from the report without deleting it. Predefined buckets can be hidden but not deleted."
        />
      </div>
    </div>
  )
}

function ExplainerCell({ icon, term, body }: { icon: React.ReactNode; term: string; body: string }) {
  return (
    <div className="rounded-lg border border-(--hairline) bg-(--surface)/60 px-3 py-2.5">
      <div className="flex items-center gap-1.5 mb-1">
        {icon}
        <span className="text-[11px] font-semibold text-(--ink) uppercase tracking-wider">{term}</span>
      </div>
      <p className="text-[11px] text-(--ink-mute) leading-relaxed">{body}</p>
    </div>
  )
}

// ---------------------------------------------------------------------------
// FunnelTopologyPreview — visual tree of the current funnel shape
// ---------------------------------------------------------------------------

interface TopologyNode {
  stage: PipelineStage
  children: TopologyNode[]
}

function buildTree(stages: PipelineStage[]): TopologyNode[] {
  const byKey = new Map(stages.map(s => [s.stage_key, s]))
  const childrenOf = new Map<string | null, PipelineStage[]>()
  for (const s of stages) {
    const arr = childrenOf.get(s.parent_stage_key ?? null) ?? []
    arr.push(s)
    childrenOf.set(s.parent_stage_key ?? null, arr)
  }
  // Sort each child group by display_order
  for (const [k, arr] of childrenOf) {
    childrenOf.set(k, arr.slice().sort((a, b) => a.display_order - b.display_order))
  }
  const build = (parentKey: string | null): TopologyNode[] =>
    (childrenOf.get(parentKey) ?? []).map(s => ({
      stage: s,
      children: build(s.stage_key),
    }))
  // Tree roots = funnel stages whose parent is null OR whose parent is not in the funnel set
  const roots = stages.filter(s => s.parent_stage_key == null || !byKey.has(s.parent_stage_key))
  return roots
    .slice().sort((a, b) => a.display_order - b.display_order)
    .map(s => ({ stage: s, children: build(s.stage_key) }))
}

function FunnelTopologyPreview({
  funnelStages,
  nonFunnelStages,
}: {
  funnelStages: PipelineStage[]
  nonFunnelStages: PipelineStage[]
}) {
  const tree = useMemo(() => buildTree(funnelStages), [funnelStages])

  if (funnelStages.length === 0 && nonFunnelStages.length === 0) return null

  return (
    <div className="rounded-xl border border-(--hairline) bg-(--surface)/60 p-4">
      <div className="flex items-center gap-1.5 mb-3">
        <Sparkles size={12} className="text-(--accent)" />
        <span className="text-[11px] font-semibold text-(--ink) uppercase tracking-wider">
          Your funnel
        </span>
        <span className="text-[10px] text-(--ink-mute)">
          — this is how the report will look
        </span>
      </div>
      <div className="overflow-x-auto pb-1">
        <div className="flex items-stretch gap-2 min-w-min">
          {tree.map((node, i) => (
            <TreeNodeView key={node.stage.id} node={node} isFirst={i === 0} />
          ))}
        </div>
      </div>
      {nonFunnelStages.length > 0 && (
        <div className="mt-3 pt-3 border-t border-dashed border-(--hairline)">
          <div className="text-[10px] text-(--ink-mute) mb-1.5 uppercase tracking-wider">
            Standalone buckets
          </div>
          <div className="flex flex-wrap gap-1.5">
            {nonFunnelStages.map(s => (
              <TreeChip key={s.id} stage={s} />
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function TreeNodeView({ node, isFirst }: { node: TopologyNode; isFirst: boolean }) {
  const hasMultipleChildren = node.children.length >= 2
  return (
    <div className="flex items-center gap-2 shrink-0">
      {!isFirst && <ArrowRight size={12} className="text-(--ink-mute)/60 shrink-0" />}
      <TreeChip stage={node.stage} />
      {node.children.length > 0 && (
        <>
          <ArrowRight size={12} className="text-(--ink-mute)/60 shrink-0" />
          {hasMultipleChildren ? (
            <div className="flex flex-col gap-1 border-l-2 border-dashed border-(--warn)/40 pl-2">
              {node.children.map(child => (
                <div key={child.stage.id} className="flex items-center gap-2">
                  <TreeNodeView node={child} isFirst />
                </div>
              ))}
            </div>
          ) : (
            node.children.map(child => (
              <TreeNodeView key={child.stage.id} node={child} isFirst />
            ))
          )}
        </>
      )}
    </div>
  )
}

function TreeChip({ stage }: { stage: PipelineStage }) {
  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-1 rounded-md border text-[11px] font-medium shrink-0"
      style={{
        borderColor: `${stage.color}66`,
        background: `linear-gradient(135deg, ${stage.color}1f 0%, ${stage.color}0d 100%)`,
        color: 'var(--ink)',
      }}
    >
      <span
        aria-hidden
        className="w-2 h-2 rounded-full"
        style={{ backgroundColor: stage.color }}
      />
      {stage.label}
    </span>
  )
}

// ---------------------------------------------------------------------------
// SortableGroup — DnD wrapper for a list of rows
// ---------------------------------------------------------------------------

interface SortableGroupProps {
  items: PipelineStage[]
  onDragEnd: (e: DragEndEvent) => void
  emptyLabel: string
  renderRow: (stage: PipelineStage, idx: number, list: PipelineStage[]) => React.ReactNode
}

function SortableGroup({ items, onDragEnd, emptyLabel, renderRow }: SortableGroupProps) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 4 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )

  if (items.length === 0) {
    if (!emptyLabel) return null
    return (
      <div className="flex items-center justify-center px-4 py-8 rounded-xl border border-dashed border-(--hairline) text-xs text-(--ink-mute)">
        {emptyLabel}
      </div>
    )
  }

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
      <SortableContext items={items.map(s => s.id)} strategy={verticalListSortingStrategy}>
        <div className="space-y-2">
          {items.map((s, idx) => renderRow(s, idx, items))}
        </div>
      </SortableContext>
    </DndContext>
  )
}

// ---------------------------------------------------------------------------
// StageRow — single sortable bucket row
// ---------------------------------------------------------------------------

interface StageRowProps {
  stage: PipelineStage
  allFunnel: PipelineStage[]
  siblings: PipelineStage[]
  directChildren: PipelineStage[]
  isFirst: boolean
  isLast: boolean
  saving: boolean
  onUpdate: (id: number, patch: Partial<PipelineStage>) => Promise<void>
  onMove: (stage: PipelineStage, direction: 'up' | 'down') => Promise<void>
  onDelete: (stage: PipelineStage) => Promise<void>
  onConvertToInLine: (stage: PipelineStage) => Promise<void>
  onConvertToParallel: (stage: PipelineStage) => Promise<void>
  setLocalLabel: (v: string) => void
}

function StageRow(props: StageRowProps) {
  const {
    stage: s, allFunnel, siblings, directChildren, isFirst, isLast, saving,
    onUpdate, onDelete, onConvertToInLine, onConvertToParallel, setLocalLabel,
  } = props
  const dimmed = !s.is_enabled

  const {
    attributes, listeners, setNodeRef, transform, transition, isDragging,
  } = useSortable({ id: s.id })

  const style: React.CSSProperties = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : undefined,
  }

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={cn(
        'group relative flex items-stretch gap-3 px-3 py-2.5 rounded-xl border transition-all',
        'border-(--hairline) bg-(--surface)',
        'hover:border-(--hairline-2) hover:bg-(--surface-2)/40',
        dimmed && 'opacity-55',
        saving && 'opacity-50 pointer-events-none',
        isDragging && 'shadow-(--shadow-md) ring-1 ring-(--accent-line)',
      )}
    >
      {/* Drag handle (full row height) */}
      <button
        type="button"
        {...attributes}
        {...listeners}
        className="flex items-center justify-center text-(--ink-mute)/50 hover:text-(--ink) cursor-grab active:cursor-grabbing touch-none px-0.5 -ml-0.5 rounded shrink-0"
        title="Drag to reorder (visual only)"
        aria-label="Drag to reorder"
      >
        <GripVertical size={14} aria-hidden />
      </button>

      {/* Main content — two-row stack */}
      <div className="flex-1 min-w-0 flex flex-col gap-2">
        {/* Top row: color, label, badges */}
        <div className="flex items-center gap-2.5 min-w-0">
          {/* Color swatch */}
          <label className="relative flex items-center shrink-0" title="Click to change color">
            <span
              aria-hidden
              className="block w-7 h-7 rounded-md border border-(--hairline) shadow-(--shadow-sm)"
              style={{
                background: `linear-gradient(135deg, ${s.color} 0%, ${s.color}cc 100%)`,
              }}
            />
            <input
              type="color"
              value={s.color}
              disabled={saving}
              onChange={e => onUpdate(s.id, { color: e.target.value })}
              className="absolute inset-0 opacity-0 cursor-pointer"
              aria-label="Edit bucket color"
            />
          </label>

          {/* Label — readonly span for predefined, editable input for custom */}
          {s.is_predefined ? (
            <span
              className="flex-1 min-w-0 px-2.5 py-1.5 text-sm font-medium text-(--ink) truncate"
              title={s.label}
            >
              {s.label}
            </span>
          ) : (
            <input
              type="text"
              value={s.label}
              disabled={saving}
              onChange={e => setLocalLabel(e.target.value)}
              onBlur={e => {
                const v = e.target.value.trim()
                if (v && v !== s.label) onUpdate(s.id, { label: v })
              }}
              onKeyDown={e => {
                if (e.key === 'Enter') (e.target as HTMLInputElement).blur()
              }}
              className="flex-1 min-w-0 px-2.5 py-1.5 text-sm rounded-md bg-transparent text-(--ink) placeholder:text-(--ink-mute) border border-transparent hover:border-(--hairline) focus:border-(--accent-line) focus:bg-(--surface-2)/60 focus:outline-none transition-colors"
            />
          )}

          {/* Predefined badge */}
          {s.is_predefined && (
            <Tooltip
              content="Built-in stage that came with the system. The name is locked, but you can recolor, hide, and reposition it. Predefined stages cannot be deleted."
              align="end"
            >
              <span className="inline-flex items-center px-1.5 py-0.5 rounded-full text-[9px] font-semibold uppercase tracking-wider bg-(--surface-3) text-(--ink-mute) border border-(--hairline) shrink-0 cursor-help">
                Predefined
              </span>
            </Tooltip>
          )}

          {/* Sibling badge with click-to-convert */}
          {s.is_funnel_stage && siblings.length > 0 && (
            <Tooltip
              content={`A lead at this point goes to ONE of: ${[s.label, ...siblings.map(x => x.label)].join(', ')}. Click to make this stage in-line instead (chain ${siblings.map(x => x.label).join(', ')} downstream of ${s.label}).`}
              align="end"
            >
              <button
                type="button"
                onClick={() => onConvertToInLine(s)}
                disabled={saving}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-(--warn-soft) text-(--warn) border border-(--warn-line) hover:brightness-110 hover:ring-1 hover:ring-(--warn-line) shrink-0 cursor-pointer transition-all"
              >
                <GitBranch size={10} />
                {siblings.length === 1 ? `with ${siblings[0].label}` : `with ${siblings.length} others`}
              </button>
            </Tooltip>
          )}

          {/* In-line indicator (no siblings, has children) — offer convert-to-parallel */}
          {s.is_funnel_stage && siblings.length === 0 && directChildren.length > 0 && !s.is_predefined && (
            <Tooltip
              content={`In-line stage. Click to make ${directChildren.map(c => c.label).join(', ')} a sibling branch instead of a downstream stage.`}
              align="end"
            >
              <button
                type="button"
                onClick={() => onConvertToParallel(s)}
                disabled={saving}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-(--surface-3) text-(--ink-mute) border border-(--hairline) hover:text-(--ink-soft) hover:border-(--hairline-2) shrink-0 cursor-pointer transition-all"
              >
                <Combine size={10} />
                in-line
              </button>
            </Tooltip>
          )}
        </div>

        {/* Bottom row: controls. Wraps cleanly on narrow rows. */}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 pl-9">
          {/* Funnel toggle */}
          <Tooltip
            content="Counts toward the cumulative funnel math. ON: this bucket rolls up into upstream stages. OFF: standalone outcome that's counted on its own (won't be cumulative)."
          >
            <label className="inline-flex items-center gap-1.5 text-[11px] text-(--ink-soft) shrink-0 cursor-pointer">
              <input
                type="checkbox"
                checked={s.is_funnel_stage}
                disabled={saving}
                onChange={e => onUpdate(s.id, { is_funnel_stage: e.target.checked })}
                className="w-3 h-3 rounded border-(--hairline) bg-(--surface-2) text-(--accent) focus:ring-(--accent-line)"
              />
              In funnel
            </label>
          </Tooltip>

          {/* Branches-from picker */}
          {s.is_funnel_stage ? (
            <Tooltip
              content="Which stage feeds into this one. Pick a parent — leads in that parent flow into this bucket. To make sibling branches, point two buckets at the same parent."
              align="start"
            >
              <span className="inline-flex items-center gap-1.5 shrink-0">
                <span className="text-[11px] text-(--ink-mute)">Branches from</span>
                <select
                  value={s.parent_stage_key ?? ''}
                  disabled={saving || (s.is_predefined && s.stage_key === 'new')}
                  onChange={e => onUpdate(s.id, { parent_stage_key: e.target.value || null })}
                  className="text-[11px] px-2 py-1 rounded-md bg-(--surface-2)/60 text-(--ink-soft) border border-(--hairline) hover:border-(--hairline-2) focus:border-(--accent-line) focus:outline-none transition-colors cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                  aria-label="Branches from"
                >
                  <option value="">— root (start of funnel) —</option>
                  {allFunnel
                    .filter(other => other.id !== s.id && !isDescendant(allFunnel, other.stage_key, s.stage_key))
                    .map(other => (
                      <option key={other.stage_key} value={other.stage_key}>
                        {other.label}
                      </option>
                    ))}
                </select>
              </span>
            </Tooltip>
          ) : (
            <span className="inline-flex items-center gap-1 text-[10px] uppercase tracking-wider text-(--ink-mute)/70 shrink-0">
              <EyeOff size={10} />
              Standalone outcome
            </span>
          )}

          {/* Show toggle */}
          <Tooltip
            content="Hides the bucket from the report without deleting it. Mapped picklist values stay mapped; the bucket just won't render. Predefined buckets can be hidden to remove them from your funnel."
          >
            <label className="inline-flex items-center gap-1.5 text-[11px] text-(--ink-soft) shrink-0 cursor-pointer">
              <input
                type="checkbox"
                checked={s.is_enabled}
                disabled={saving}
                onChange={e => onUpdate(s.id, { is_enabled: e.target.checked })}
                className="w-3 h-3 rounded border-(--hairline) bg-(--surface-2) text-(--accent) focus:ring-(--accent-line)"
              />
              {s.is_enabled ? <Eye size={10} className="text-(--ink-mute)" /> : <EyeOff size={10} className="text-(--ink-mute)" />}
              Show on report
            </label>
          </Tooltip>

          {/* Spacer pushes action buttons to the right */}
          <span className="ml-auto inline-flex items-center gap-1 shrink-0">
            {/* Reorder up/down (keyboard a11y; drag is the primary path) */}
            <button
              type="button"
              onClick={() => props.onMove(s, 'up')}
              disabled={saving || isFirst}
              className="p-1 rounded text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3) disabled:opacity-30 disabled:hover:bg-transparent transition-colors"
              title="Move up"
              aria-label="Move up"
            >
              <ChevronUp size={12} />
            </button>
            <button
              type="button"
              onClick={() => props.onMove(s, 'down')}
              disabled={saving || isLast}
              className="p-1 rounded text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3) disabled:opacity-30 disabled:hover:bg-transparent transition-colors"
              title="Move down"
              aria-label="Move down"
            >
              <ChevronDown size={12} />
            </button>

            {/* Delete (custom only) */}
            {!s.is_predefined ? (
              <button
                type="button"
                onClick={() => onDelete(s)}
                disabled={saving}
                className="p-1 rounded text-(--ink-mute) hover:text-(--crit) hover:bg-(--crit-soft) transition-colors"
                title="Delete bucket"
                aria-label="Delete bucket"
              >
                <Trash2 size={12} />
              </button>
            ) : (
              <Tooltip
                content="Predefined buckets cannot be deleted. Hide it instead with the Show toggle."
                align="end"
              >
                <span className="p-1 text-(--ink-mute)/30 cursor-not-allowed" aria-disabled>
                  <Trash2 size={12} />
                </span>
              </Tooltip>
            )}
          </span>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Tooltip — lightweight info bubble (CSS-only, no external dep)
// ---------------------------------------------------------------------------

interface TooltipProps {
  content: string
  align?: 'start' | 'center' | 'end'
  children?: React.ReactNode
}

function Tooltip({ content, align = 'center', children }: TooltipProps) {
  return (
    <span className="relative inline-flex group/tip">
      {children ?? (
        <HelpCircle
          size={11}
          className="text-(--ink-mute)/70 hover:text-(--ink-soft) cursor-help shrink-0"
        />
      )}
      <span
        className={cn(
          'pointer-events-none absolute bottom-full mb-1.5 z-50 px-2.5 py-1.5 rounded-md',
          'bg-(--surface-3) text-(--ink-soft) text-[11px] leading-snug font-normal normal-case tracking-normal',
          'border border-(--hairline-2) shadow-(--shadow-md)',
          'min-w-[180px] max-w-[260px] whitespace-normal',
          'opacity-0 group-hover/tip:opacity-100 transition-opacity duration-100',
          align === 'start' && 'left-0',
          align === 'center' && 'left-1/2 -translate-x-1/2',
          align === 'end' && 'right-0',
        )}
      >
        {content}
      </span>
    </span>
  )
}

// ---------------------------------------------------------------------------
// Add Bucket Modal
// ---------------------------------------------------------------------------

interface AddBucketModalProps {
  scope: PipelineStageScope
  draft: AddStageDraft
  setDraft: (d: AddStageDraft) => void
  funnelStages: PipelineStage[]
  onCancel: () => void
  onSubmit: () => void
  submitting: boolean
  showInsertPrompt: boolean
  insertChoice: 'insert' | 'parallel' | null
  setInsertChoice: (c: 'insert' | 'parallel') => void
  existingChildLabels: string[]
  parentLabel: string | null
}

function AddBucketModal(props: AddBucketModalProps) {
  const {
    scope, draft, setDraft, funnelStages, onCancel, onSubmit, submitting,
    showInsertPrompt, insertChoice, setInsertChoice,
    existingChildLabels, parentLabel,
  } = props

  return (
    <div className="fixed inset-0 z-100 flex items-center justify-center p-4 bg-black/55 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-(--hairline) bg-(--surface) shadow-(--shadow-overlay) overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between gap-3 px-6 py-4 border-b border-(--hairline) bg-(--surface-2)/40">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-(--accent-soft) border border-(--accent-line) flex items-center justify-center shrink-0">
              <Sparkles size={14} className="text-(--accent)" />
            </div>
            <div className="min-w-0">
              <h3 className="text-sm font-semibold text-(--ink) truncate">
                {showInsertPrompt ? 'Where should this bucket fit?' : `Add ${scope} bucket`}
              </h3>
              <p className="text-[11px] text-(--ink-mute) truncate">
                {showInsertPrompt
                  ? `Choose how ${draft.label} relates to the existing funnel.`
                  : 'Define a new stage or standalone bucket for your funnel.'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            className="p-1.5 rounded-md text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3) transition-colors shrink-0"
            aria-label="Close"
          >
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        <div className="px-6 py-5 space-y-5">
          {!showInsertPrompt ? (
            <>
              {/* Bucket name */}
              <div className="space-y-1.5">
                <label className="block text-[11px] font-medium uppercase tracking-wider text-(--ink-mute)">
                  Bucket name
                </label>
                <input
                  autoFocus
                  type="text"
                  value={draft.label}
                  onChange={e => setDraft({ ...draft, label: e.target.value })}
                  placeholder="e.g. Transferred, Not Viable, VOB Sent"
                  className="w-full px-3 py-2.5 rounded-lg text-sm bg-(--surface-2)/60 text-(--ink) placeholder:text-(--ink-mute) border border-(--hairline) focus:border-(--accent-line) focus:bg-(--surface-2) focus:outline-none transition-colors"
                />
              </div>

              {/* Color */}
              <div className="space-y-1.5">
                <label className="block text-[11px] font-medium uppercase tracking-wider text-(--ink-mute)">
                  Color
                </label>
                <div className="flex items-center gap-3 flex-wrap">
                  <label className="relative shrink-0" title="Custom color">
                    <span
                      aria-hidden
                      className="block w-9 h-9 rounded-lg border border-(--hairline) shadow-(--shadow-sm)"
                      style={{ background: `linear-gradient(135deg, ${draft.color} 0%, ${draft.color}cc 100%)` }}
                    />
                    <input
                      type="color"
                      value={draft.color}
                      onChange={e => setDraft({ ...draft, color: e.target.value })}
                      className="absolute inset-0 opacity-0 cursor-pointer"
                      aria-label="Pick custom color"
                    />
                  </label>
                  <div className="flex flex-wrap gap-1.5">
                    {SWATCHES.map(c => {
                      const active = draft.color.toLowerCase() === c.toLowerCase()
                      return (
                        <button
                          key={c}
                          type="button"
                          onClick={() => setDraft({ ...draft, color: c })}
                          className={cn(
                            'relative w-6 h-6 rounded-full transition-all',
                            active
                              ? 'ring-2 ring-(--accent) ring-offset-2 ring-offset-(--surface) scale-105'
                              : 'border border-(--hairline) hover:scale-110',
                          )}
                          style={{ backgroundColor: c }}
                          aria-label={`Use color ${c}`}
                          aria-pressed={active}
                        >
                          {active && <Check size={10} className="absolute inset-0 m-auto text-white drop-shadow" />}
                        </button>
                      )
                    })}
                  </div>
                </div>
              </div>

              {/* Funnel toggle */}
              <div className="space-y-1.5">
                <label className="block text-[11px] font-medium uppercase tracking-wider text-(--ink-mute)">
                  Bucket type
                </label>
                <div className="grid grid-cols-2 gap-2">
                  <TypeChoice
                    selected={draft.isFunnelStage}
                    onSelect={() => setDraft({ ...draft, isFunnelStage: true })}
                    icon={<ArrowDownToLine size={12} className="text-(--accent)" />}
                    title="In funnel"
                    description="Counts cumulatively. The bucket sits inside the conversion math."
                  />
                  <TypeChoice
                    selected={!draft.isFunnelStage}
                    onSelect={() => setDraft({ ...draft, isFunnelStage: false })}
                    icon={<EyeOff size={12} className="text-(--ink-soft)" />}
                    title="Standalone"
                    description="Counted on its own. Doesn't roll up. Examples: 'Not Viable', 'Lost'."
                  />
                </div>
              </div>

              {/* Branches from */}
              {draft.isFunnelStage && (
                <div className="space-y-1.5">
                  <label className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-(--ink-mute)">
                    Branches from
                    <Tooltip content="The stage that feeds into this one. Leads at the chosen stage progress to this bucket. If two buckets share a parent, they're sibling outcomes (a lead goes to one OR the other)." />
                  </label>
                  <select
                    value={draft.parentStageKey ?? ''}
                    onChange={e => setDraft({ ...draft, parentStageKey: e.target.value || null })}
                    className="w-full px-3 py-2.5 rounded-lg text-sm bg-(--surface-2)/60 text-(--ink) border border-(--hairline) focus:border-(--accent-line) focus:bg-(--surface-2) focus:outline-none transition-colors"
                  >
                    <option value="">— root (start of funnel) —</option>
                    {funnelStages.map(s => (
                      <option key={s.stage_key} value={s.stage_key}>{s.label}</option>
                    ))}
                  </select>
                </div>
              )}
            </>
          ) : (
            <div className="space-y-3">
              <p className="text-sm text-(--ink-soft) leading-relaxed">
                <span className="font-semibold text-(--ink)">{parentLabel}</span> currently flows to{' '}
                <span className="font-semibold text-(--ink)">{existingChildLabels.join(', ')}</span>. Where should{' '}
                <span className="font-semibold text-(--accent)">{draft.label}</span> fit?
              </p>
              <div className="space-y-2">
                <ChoiceCard
                  selected={insertChoice === 'insert'}
                  onSelect={() => setInsertChoice('insert')}
                  title="Insert in the chain"
                  description={`Every lead now goes ${parentLabel} → ${draft.label} → ${existingChildLabels.join(' / ')}. Use this if ${draft.label} is a step that always happens before the next stage.`}
                  preview={[parentLabel ?? '', draft.label, ...existingChildLabels]}
                />
                <ChoiceCard
                  selected={insertChoice === 'parallel'}
                  onSelect={() => setInsertChoice('parallel')}
                  title="Add as a parallel branch"
                  description={`Leads at ${parentLabel} now go EITHER to ${draft.label} OR to ${existingChildLabels.join(', ')}. Use this if ${draft.label} is an alternative outcome (e.g. transferred out, dropped off).`}
                  preview={[parentLabel ?? '', `${draft.label} | ${existingChildLabels.join(' | ')}`]}
                />
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-end gap-2 px-6 py-3 border-t border-(--hairline) bg-(--surface-2)/40">
          <button
            type="button"
            onClick={onCancel}
            disabled={submitting}
            className="px-3 py-1.5 text-xs font-medium rounded-lg text-(--ink-mute) hover:text-(--ink) hover:bg-(--surface-3) transition-colors disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onSubmit}
            disabled={submitting || !draft.label.trim() || (showInsertPrompt && insertChoice === null)}
            className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-semibold rounded-lg bg-(--accent-soft) text-(--accent) border border-(--accent-line) hover:brightness-110 transition-all disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {submitting && <Loader2 size={12} className="animate-spin" />}
            {showInsertPrompt ? 'Save bucket' : 'Continue'}
          </button>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------------
// TypeChoice — funnel vs standalone selector card
// ---------------------------------------------------------------------------

function TypeChoice({
  selected, onSelect, icon, title, description,
}: {
  selected: boolean
  onSelect: () => void
  icon: React.ReactNode
  title: string
  description: string
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={cn(
        'flex flex-col gap-1.5 px-3 py-3 rounded-xl border text-left transition-all',
        selected
          ? 'border-(--accent-line) bg-(--accent-soft)/70 ring-1 ring-(--accent-line)'
          : 'border-(--hairline) bg-(--surface-2)/40 hover:border-(--hairline-2)',
      )}
    >
      <div className="flex items-center gap-1.5">
        {icon}
        <span className={cn(
          'text-xs font-semibold',
          selected ? 'text-(--accent)' : 'text-(--ink)',
        )}>{title}</span>
      </div>
      <p className="text-[11px] text-(--ink-mute) leading-relaxed">{description}</p>
    </button>
  )
}

// ---------------------------------------------------------------------------
// ChoiceCard — radio-style selectable card for the insert-vs-parallel modal
// ---------------------------------------------------------------------------

interface ChoiceCardProps {
  selected: boolean
  onSelect: () => void
  title: string
  description: string
  preview: string[]
}

function ChoiceCard({ selected, onSelect, title, description, preview }: ChoiceCardProps) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className={cn(
        'w-full flex flex-col gap-2 px-4 py-3 rounded-xl border text-left transition-all',
        selected
          ? 'border-(--accent-line) bg-(--accent-soft)/70 ring-1 ring-(--accent-line) shadow-(--shadow-sm)'
          : 'border-(--hairline) bg-(--surface-2)/40 hover:border-(--hairline-2) hover:bg-(--surface-2)/70',
      )}
    >
      <div className="flex items-start gap-2.5">
        <span
          className={cn(
            'mt-0.5 w-4 h-4 rounded-full border flex items-center justify-center shrink-0 transition-colors',
            selected
              ? 'border-(--accent) bg-(--accent)'
              : 'border-(--hairline-2) bg-(--surface-2)',
          )}
        >
          {selected && <span className="w-1.5 h-1.5 rounded-full bg-(--accent-ink)" />}
        </span>
        <div className="min-w-0 flex-1">
          <div className={cn(
            'text-sm font-semibold',
            selected ? 'text-(--accent)' : 'text-(--ink)',
          )}>
            {title}
          </div>
          <p className="text-[11px] text-(--ink-mute) mt-0.5 leading-relaxed">{description}</p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-1 pl-6 pt-1">
        {preview.map((label, i) => (
          <span key={`${label}-${i}`} className="contents">
            <span className={cn(
              'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium',
              selected
                ? 'bg-(--accent-soft) text-(--accent) border border-(--accent-line)'
                : 'bg-(--surface-3) text-(--ink-soft) border border-(--hairline)',
            )}>
              {label}
            </span>
            {i < preview.length - 1 && (
              <span className="text-(--ink-mute) text-xs px-0.5">›</span>
            )}
          </span>
        ))}
      </div>
    </button>
  )
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function deepestFunnelLeafKey(funnel: PipelineStage[]): string | null {
  if (funnel.length === 0) return null
  const hasChild = new Set<string>()
  for (const s of funnel) {
    if (s.parent_stage_key) hasChild.add(s.parent_stage_key)
  }
  const leaves = funnel.filter(s => !hasChild.has(s.stage_key))
  if (leaves.length === 0) return funnel[funnel.length - 1].stage_key
  return leaves.slice().sort((a, b) => b.display_order - a.display_order)[0].stage_key
}

function isDescendant(funnel: PipelineStage[], candidateAncestor: string, descendant: string): boolean {
  const byKey = new Map(funnel.map(s => [s.stage_key, s]))
  let cur: string | null = candidateAncestor
  const seen = new Set<string>()
  while (cur != null) {
    if (cur === descendant) return true
    if (seen.has(cur)) return true
    seen.add(cur)
    cur = byKey.get(cur)?.parent_stage_key ?? null
  }
  return false
}
