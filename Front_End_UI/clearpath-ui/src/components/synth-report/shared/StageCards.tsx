// Synth Report shared: stage-card pipeline visualization.
//
// Two layout modes, picked automatically from the data:
//
// 1) Tree-grid (when any stage has parentStageKey set). Cards lay out as a
//    CSS grid with one column per tree depth. Siblings sharing a parent
//    stack vertically inside their column. Connectors are drawn between
//    parent and each child so a branching funnel like Pending VOB →
//    {Viable VOB, Referred Out} reads correctly at a glance.
//
// 2) Legacy flat row (when no parentStageKey is present anywhere). Original
//    horizontal pipeline with chevron arrows between neighbors. Preserved
//    so older callers / endpoints not yet emitting tree metadata keep
//    working unchanged.
//
// Standalone (non-funnel) buckets always render in a separate row below
// the pipeline regardless of layout mode — they sit outside the funnel.
import type React from 'react';

export interface StageCard {
  key: string;
  label: string;
  count: number;
  /** Optional already-formatted secondary string (e.g. "$12.3k"). */
  value?: string;
  /** Bar color (hex like "#4FD1C5"). */
  color: string;
  /**
   * Conversion rate from the **tree parent** (when topology is provided),
   * else from the immediately preceding card. The component computes this
   * itself from counts when not supplied — this prop is kept for
   * backward-compat with callers that pre-compute their own rate.
   */
  rateFromPrev?: number;
  /**
   * Tree edge to this card's parent stage. When set on at least one
   * stage in the array, the component switches to tree-grid layout and
   * computes rates against the parent's count (not the layout neighbor).
   */
  parentStageKey?: string | null;
}

export interface StageCardsProps {
  stages: StageCard[];
  /**
   * Optional standalone (non-funnel) buckets like "Not Viable" or "Lost".
   * Rendered as a second row below the funnel pipeline with no arrows.
   */
  nonFunnelStages?: StageCard[];
  onStageClick?: (key: string) => void;
  className?: string;
}

function formatCount(n: number): string {
  return n.toLocaleString();
}

function formatRate(pct: number): string {
  if (!Number.isFinite(pct)) return '—';
  if (pct === 0) return '0%';
  if (pct >= 10) return `${pct.toFixed(0)}%`;
  return `${pct.toFixed(1)}%`;
}

function rateLabel(prevLabel: string | null, rate: number | undefined, isFirst: boolean): string {
  if (isFirst) return '100%';
  if (rate === undefined || !Number.isFinite(rate)) return '—';
  if (!prevLabel) return formatRate(rate);
  return `${formatRate(rate)} of ${prevLabel}`;
}

// ---------------------------------------------------------------------------
// Card body — shared between flat-row and tree-grid layouts.

function StageCardBody(props: {
  stage: StageCard;
  rateFromParent: number | undefined;
  parentLabel: string | null;
  isRoot: boolean;
  onStageClick?: (key: string) => void;
}): React.JSX.Element {
  const { stage, rateFromParent, parentLabel, isRoot, onStageClick } = props;
  const cardStyle: React.CSSProperties = {
    background: `linear-gradient(135deg, ${stage.color}1f 0%, ${stage.color}0d 100%)`,
    borderColor: `${stage.color}66`,
  };
  const accentStyle: React.CSSProperties = { backgroundColor: stage.color };
  const clickable = Boolean(onStageClick);
  const handleClick = onStageClick ? () => onStageClick(stage.key) : undefined;
  const handleKeyDown = onStageClick
    ? (e: React.KeyboardEvent<HTMLDivElement>) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onStageClick(stage.key);
        }
      }
    : undefined;

  return (
    <div
      className="syn-stage-card"
      data-clickable={clickable ? 'true' : 'false'}
      style={cardStyle}
      onClick={handleClick}
      onKeyDown={handleKeyDown}
      role={clickable ? 'button' : undefined}
      tabIndex={clickable ? 0 : undefined}
      aria-label={
        clickable
          ? `${stage.label}: ${formatCount(stage.count)} (click for details)`
          : `${stage.label}: ${formatCount(stage.count)}`
      }
    >
      <span className="syn-stage-card-accent" style={accentStyle} aria-hidden />
      {clickable && (
        <span className="syn-stage-card-chevron" aria-hidden>
          ›
        </span>
      )}
      <div className="syn-stage-card-count">{formatCount(stage.count)}</div>
      {stage.value && <div className="syn-stage-card-value">{stage.value}</div>}
      <div className="syn-stage-card-label">{stage.label}</div>
      <div className="syn-stage-card-rate">
        {rateLabel(parentLabel, rateFromParent, isRoot)}
      </div>
      {clickable && <div className="syn-stage-card-hint">click to drill in</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tree-grid layout. Stacks siblings under their shared parent.

interface TreeNode {
  stage: StageCard;
  children: TreeNode[];
  /** Tree depth (root = 0) — used to assign the grid column. */
  depth: number;
  /** Stable order within siblings (taken from the input array's index). */
  siblingIndex: number;
}

function buildTree(stages: StageCard[]): { roots: TreeNode[]; maxDepth: number } {
  const byKey = new Map<string, TreeNode>();
  // Materialize each stage as a node with empty children. We'll wire
  // parents in a second pass so out-of-order arrays still build correctly.
  stages.forEach((s, i) => {
    byKey.set(s.key, { stage: s, children: [], depth: 0, siblingIndex: i });
  });
  const roots: TreeNode[] = [];
  for (const s of stages) {
    const node = byKey.get(s.key)!;
    const parentKey = s.parentStageKey ?? null;
    if (parentKey && byKey.has(parentKey)) {
      byKey.get(parentKey)!.children.push(node);
    } else {
      roots.push(node);
    }
  }
  // BFS to compute depth.
  let maxDepth = 0;
  const queue: TreeNode[] = roots.map(r => {
    r.depth = 0;
    return r;
  });
  while (queue.length) {
    const cur = queue.shift()!;
    if (cur.depth > maxDepth) maxDepth = cur.depth;
    for (const child of cur.children) {
      child.depth = cur.depth + 1;
      queue.push(child);
    }
  }
  // Stable sort children at each node by their original sibling index so
  // the user's display_order from the wizard is honoured.
  const sortRecursive = (n: TreeNode) => {
    n.children.sort((a, b) => a.siblingIndex - b.siblingIndex);
    n.children.forEach(sortRecursive);
  };
  roots.forEach(sortRecursive);
  return { roots, maxDepth };
}

/**
 * Lay out the tree onto a 2D grid: rows × columns. Each column = depth.
 * For each node we walk its subtree and reserve a number of rows equal to
 * the count of leaf descendants (so siblings stack and parent vertically
 * spans across them).
 *
 * Branching strategy: at each parent with multiple children, we visit the
 * child whose subtree extends DEEPEST first. That child stays on the
 * parent's row (forming the "main pipeline path"); shorter-subtree
 * siblings stack onto additional rows below it. This matches the visual
 * intent: predefined linear chain along the top, custom side-branches
 * (Referred Out, etc.) stacked beneath.
 */
function layoutTree(roots: TreeNode[]): {
  cells: { node: TreeNode; row: number; rowSpan: number; col: number }[];
  totalRows: number;
} {
  const cells: { node: TreeNode; row: number; rowSpan: number; col: number }[] = [];
  let nextRow = 1;

  // Compute subtree depth (max distance from node to any leaf) once.
  // Used to pick the "main" child at each branching parent.
  const subtreeDepth = (n: TreeNode): number => {
    if (n.children.length === 0) return 0;
    return 1 + Math.max(...n.children.map(subtreeDepth));
  };

  // Returns number of leaf rows under this node (1 if leaf, sum of children
  // otherwise). Records the cell placement.
  const place = (node: TreeNode, col: number): number => {
    if (node.children.length === 0) {
      cells.push({ node, row: nextRow, rowSpan: 1, col });
      nextRow += 1;
      return 1;
    }
    const startRow = nextRow;
    let leafSum = 0;
    // Order children: deepest subtree first (stays on parent's row),
    // then shallower siblings below. Within equal-depth siblings keep
    // the original display_order via stable sort (siblingIndex).
    const ordered = [...node.children].sort((a, b) => {
      const dDiff = subtreeDepth(b) - subtreeDepth(a);
      if (dDiff !== 0) return dDiff;
      return a.siblingIndex - b.siblingIndex;
    });
    for (const child of ordered) {
      leafSum += place(child, col + 1);
    }
    cells.push({ node, row: startRow, rowSpan: leafSum, col });
    return leafSum;
  };

  for (const root of roots) {
    place(root, 1);
  }
  return { cells, totalRows: nextRow - 1 };
}

function TreeGridLayout(props: {
  stages: StageCard[];
  onStageClick?: (key: string) => void;
}): React.JSX.Element {
  const { stages, onStageClick } = props;
  const { roots, maxDepth } = buildTree(stages);
  const { cells, totalRows } = layoutTree(roots);

  const byKey = new Map(stages.map(s => [s.key, s]));
  const colCount = maxDepth + 1;

  // Compute parent label + rate for each node (for the rate caption inside
  // the card body).
  const parentMeta = (node: TreeNode): { parentLabel: string | null; rate: number | undefined; isRoot: boolean } => {
    const pk = node.stage.parentStageKey ?? null;
    if (!pk) return { parentLabel: null, rate: undefined, isRoot: true };
    const parent = byKey.get(pk);
    if (!parent) return { parentLabel: null, rate: undefined, isRoot: true };
    const parentCount = parent.count;
    const rate =
      typeof node.stage.rateFromPrev === 'number'
        ? node.stage.rateFromPrev
        : parentCount > 0
          ? (node.stage.count / parentCount) * 100
          : undefined;
    return { parentLabel: parent.label, rate, isRoot: false };
  };

  return (
    <div
      className="syn-stage-tree-grid"
      style={{
        gridTemplateColumns: `repeat(${colCount}, minmax(140px, 1fr))`,
        gridTemplateRows: `repeat(${totalRows}, auto)`,
      }}
    >
      {cells.map(({ node, row, rowSpan, col }) => {
        const meta = parentMeta(node);
        return (
          <div
            key={node.stage.key}
            className="syn-stage-tree-cell"
            style={{
              gridColumn: `${col} / span 1`,
              gridRow: `${row} / span ${rowSpan}`,
            }}
          >
            <StageCardBody
              stage={node.stage}
              rateFromParent={meta.rate}
              parentLabel={meta.parentLabel}
              isRoot={meta.isRoot}
              onStageClick={onStageClick}
            />
          </div>
        );
      })}
      {/* Connector overlay: for each cell with a parent in a column to its
          left, draw a horizontal line + vertical jog when needed. Drawn via
          ::before on the cell — see CSS. */}
      {cells.map(({ node, row, rowSpan, col }) => {
        const pk = node.stage.parentStageKey ?? null;
        if (!pk) return null;
        // Find parent cell to know if we need a vertical jog (siblings stack
        // under the parent's row range; the connector goes from the parent's
        // mid-row to this child's mid-row).
        const parentCell = cells.find(c => c.node.stage.key === pk);
        if (!parentCell) return null;
        return (
          <div
            key={`conn-${node.stage.key}`}
            className="syn-stage-tree-connector"
            aria-hidden
            style={{
              gridColumn: `${col} / span 1`,
              gridRow: `${row} / span ${rowSpan}`,
            }}
          />
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Legacy flat-row layout (used when no parentStageKey is provided).

function FlatRowLayout(props: {
  stages: StageCard[];
  onStageClick?: (key: string) => void;
}): React.JSX.Element {
  const { stages, onStageClick } = props;
  return (
    <div className="syn-stage-cards">
      {stages.map((stage, idx) => {
        const isFirst = idx === 0;
        const prev = isFirst ? null : stages[idx - 1];
        return (
          <div key={stage.key} className="syn-stage-cards-cell">
            <StageCardBody
              stage={stage}
              rateFromParent={stage.rateFromPrev}
              parentLabel={prev?.label || null}
              isRoot={isFirst}
              onStageClick={onStageClick}
            />
            {idx < stages.length - 1 && (
              <div className="syn-stage-cards-arrow" aria-hidden>›</div>
            )}
          </div>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------------------

export function StageCards(props: StageCardsProps): React.JSX.Element {
  const { stages, nonFunnelStages, onStageClick, className } = props;
  const hasTopology = stages.some(s => s.parentStageKey !== undefined && s.parentStageKey !== null);
  const wrapperClass = className ? `syn-stage-cards-wrap ${className}` : 'syn-stage-cards-wrap';

  return (
    <div className={wrapperClass}>
      {hasTopology ? (
        <TreeGridLayout stages={stages} onStageClick={onStageClick} />
      ) : (
        <FlatRowLayout stages={stages} onStageClick={onStageClick} />
      )}
      {nonFunnelStages && nonFunnelStages.length > 0 && (
        <div className="syn-stage-cards-nonfunnel">
          <div className="syn-stage-cards-nonfunnel-label">Standalone buckets</div>
          <div className="syn-stage-cards syn-stage-cards-no-arrows">
            {nonFunnelStages.map(stage => (
              <div key={stage.key} className="syn-stage-cards-cell">
                <StageCardBody
                  stage={stage}
                  rateFromParent={undefined}
                  parentLabel={null}
                  isRoot={true}
                  onStageClick={onStageClick}
                />
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default StageCards;
