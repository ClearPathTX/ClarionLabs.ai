// Synth Report shared: horizontal-bar funnel visualization.
// Stage colors are caller-controlled (hex). Bar background uses `${color}33`
// (alpha ~0.2) to match the harmonized design vocabulary.
import type React from 'react';

export interface FunnelStage {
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

export interface FunnelVizProps {
  stages: FunnelStage[];
  onStageClick?: (key: string) => void;
  className?: string;
}

const MIN_BAR_PCT = 3;

function formatRate(pct: number): string {
  return `${pct.toFixed(1)}%`;
}

function formatCount(n: number): string {
  return n.toLocaleString();
}

export function FunnelViz(props: FunnelVizProps): React.JSX.Element {
  const { stages, onStageClick, className } = props;

  const maxCount = stages.reduce((m, s) => (s.count > m ? s.count : m), 0);

  const wrapperClass = className ? `syn-funnel ${className}` : 'syn-funnel';

  return (
    <div className={wrapperClass}>
      {stages.map((stage) => {
        const ratio = maxCount > 0 ? (stage.count / maxCount) * 100 : 0;
        const widthPct =
          stage.count > 0 ? Math.max(MIN_BAR_PCT, ratio) : 0;

        const barStyle: React.CSSProperties = {
          width: `${widthPct}%`,
          backgroundColor: `${stage.color}33`,
          borderLeft: `3px solid ${stage.color}`,
        };
        if (!onStageClick) {
          barStyle.cursor = 'default';
        }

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

        return (
          <div key={stage.key} className="syn-funnel-row">
            <span className="syn-funnel-label">{stage.label}</span>
            <div className="syn-funnel-bar-wrap">
              <div
                className="syn-funnel-bar"
                style={barStyle}
                onClick={handleClick}
                onKeyDown={handleKeyDown}
                role={onStageClick ? 'button' : undefined}
                tabIndex={onStageClick ? 0 : undefined}
                aria-label={onStageClick ? `${stage.label}: ${formatCount(stage.count)}` : undefined}
              >
                <b>{formatCount(stage.count)}</b>
                {stage.value && (
                  <span
                    style={{
                      marginLeft: 6,
                      fontSize: 11,
                      color: 'var(--ink-mute)',
                      fontVariantNumeric: 'tabular-nums',
                    }}
                  >
                    , {stage.value}
                  </span>
                )}
              </div>
            </div>
            <span className="syn-funnel-rate">
              {stage.rateFromPrev !== undefined ? formatRate(stage.rateFromPrev) : '—'}
            </span>
          </div>
        );
      })}
    </div>
  );
}
