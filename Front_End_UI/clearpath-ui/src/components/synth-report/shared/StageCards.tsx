// Synth Report shared: stage-card pipeline visualization.
// Renders each funnel stage as a colored card in a horizontal row with
// arrows between them. Cards are clickable for drill-in; a hover lift +
// chevron in the corner signals affordance to the user.
import type React from 'react';

export interface StageCard {
  key: string;
  label: string;
  count: number;
  /** Optional already-formatted secondary string (e.g. "$12.3k"). */
  value?: string;
  /** Bar color (hex like "#4FD1C5"). */
  color: string;
  /** Conversion rate from previous stage as a percent (0..100). */
  rateFromPrev?: number;
}

export interface StageCardsProps {
  stages: StageCard[];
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

export function StageCards(props: StageCardsProps): React.JSX.Element {
  const { stages, onStageClick, className } = props;
  const wrapperClass = className ? `syn-stage-cards ${className}` : 'syn-stage-cards';

  return (
    <div className={wrapperClass}>
      {stages.map((stage, idx) => {
        const isFirst = idx === 0;
        const prev = isFirst ? null : stages[idx - 1];
        const cardStyle: React.CSSProperties = {
          // Soft gradient using the stage color: vivid border-left + tinted fill.
          background: `linear-gradient(135deg, ${stage.color}1f 0%, ${stage.color}0d 100%)`,
          borderColor: `${stage.color}66`,
        };
        const accentStyle: React.CSSProperties = {
          backgroundColor: stage.color,
        };

        const handleClick = onStageClick
          ? () => onStageClick(stage.key)
          : undefined;
        const handleKeyDown = onStageClick
          ? (e: React.KeyboardEvent<HTMLDivElement>) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                onStageClick(stage.key);
              }
            }
          : undefined;

        const clickable = Boolean(onStageClick);

        return (
          <div key={stage.key} className="syn-stage-cards-cell">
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
              {stage.value && (
                <div className="syn-stage-card-value">{stage.value}</div>
              )}
              <div className="syn-stage-card-label">{stage.label}</div>
              <div className="syn-stage-card-rate">
                {rateLabel(prev?.label || null, stage.rateFromPrev, isFirst)}
              </div>
              {clickable && (
                <div className="syn-stage-card-hint">click to drill in</div>
              )}
            </div>
            {idx < stages.length - 1 && (
              <div className="syn-stage-cards-arrow" aria-hidden>
                ›
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export default StageCards;
