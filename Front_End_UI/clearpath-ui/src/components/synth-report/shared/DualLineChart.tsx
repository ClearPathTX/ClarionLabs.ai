// Synth Report shared: dual-axis line + area chart (inline SVG, no Recharts).
// Left axis is series A (typically currency), right axis is series B (typically counts).
import { useId } from 'react';
import type React from 'react';

export interface DualLinePoint {
  x: string;
  a: number;
  b: number;
}

export interface DualLineChartProps {
  data: DualLinePoint[];
  aLabel: string;
  bLabel: string;
  aColor: string;
  bColor: string;
  aFormat?: (v: number) => string;
  bFormat?: (v: number) => string;
  height?: number;
  className?: string;
}

const defaultAFormat = (v: number): string => '$' + (v / 1000).toFixed(0) + 'k';
const defaultBFormat = (v: number): string => Math.round(v).toString();

export function DualLineChart(props: DualLineChartProps): React.JSX.Element {
  const {
    data,
    aLabel,
    bLabel,
    aColor,
    bColor,
    aFormat = defaultAFormat,
    bFormat = defaultBFormat,
    height = 220,
    className,
  } = props;

  const reactId = useId();
  // useId can produce characters that are unsafe in SVG fragment IDs; sanitize.
  const gradientId = `syn-area-${reactId.replace(/[^a-zA-Z0-9_-]/g, '')}`;

  const W = 1080;
  const H = height;
  const padL = 56;
  const padR = 56;
  const padT = 14;
  const padB = 30;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;

  const n = data.length;
  // Guard: if no data, render an empty chart frame so layout is still stable.
  const aValues = data.map((d) => d.a);
  const bValues = data.map((d) => d.b);
  const aMaxRaw = aValues.length ? Math.max(...aValues) : 0;
  const bMaxRaw = bValues.length ? Math.max(...bValues) : 0;
  const aMax = aMaxRaw > 0 ? aMaxRaw * 1.15 : 1;
  const bMax = bMaxRaw > 0 ? bMaxRaw * 1.15 : 1;

  const xAt = (i: number): number => {
    if (n <= 1) return padL + innerW / 2;
    return padL + (i / (n - 1)) * innerW;
  };
  const yA = (v: number): number => padT + (1 - v / aMax) * innerH;
  const yB = (v: number): number => padT + (1 - v / bMax) * innerH;

  const aPath = data
    .map((d, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yA(d.a).toFixed(1)}`)
    .join(' ');
  const bPath = data
    .map((d, i) => `${i === 0 ? 'M' : 'L'} ${xAt(i).toFixed(1)} ${yB(d.b).toFixed(1)}`)
    .join(' ');
  const aArea =
    n > 0
      ? `${aPath} L ${xAt(n - 1).toFixed(1)} ${(padT + innerH).toFixed(1)} L ${padL.toFixed(
          1,
        )} ${(padT + innerH).toFixed(1)} Z`
      : '';

  const yTicks = [0, 0.25, 0.5, 0.75, 1] as const;

  const xTickIdxs: number[] =
    n > 0
      ? Array.from(
          new Set([
            0,
            Math.floor(n / 4),
            Math.floor(n / 2),
            Math.floor((3 * n) / 4),
            n - 1,
          ].filter((i) => i >= 0 && i < n)),
        )
      : [];

  const wrapperClass = `syn-chart${height > 240 ? ' syn-chart-tall' : ''}${
    className ? ' ' + className : ''
  }`;

  // Inline style override so the wrapper actually honors the requested height
  // even when it doesn't fit the predefined .syn-chart-tall / -short presets.
  const wrapperStyle: React.CSSProperties = { height };

  return (
    <div className={wrapperClass} style={wrapperStyle}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        style={{ width: '100%', height: '100%' }}
      >
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={aColor} stopOpacity="0.18" />
            <stop offset="100%" stopColor={aColor} stopOpacity="0" />
          </linearGradient>
        </defs>

        <g className="syn-chart-grid">
          {yTicks.map((t) => {
            const y = padT + t * innerH;
            return <line key={`g${t}`} x1={padL} x2={W - padR} y1={y} y2={y} />;
          })}
        </g>

        <g className="syn-chart-axis">
          {yTicks.map((t) => {
            const y = padT + (1 - t) * innerH;
            return (
              <text key={`ya${t}`} x={padL - 8} y={y + 3} textAnchor="end">
                {aFormat(t * aMax)}
              </text>
            );
          })}
          {yTicks.map((t) => {
            const y = padT + (1 - t) * innerH;
            return (
              <text key={`yb${t}`} x={W - padR + 8} y={y + 3} textAnchor="start">
                {bFormat(t * bMax)}
              </text>
            );
          })}
          {xTickIdxs.map((i) => (
            <text key={`x${i}`} x={xAt(i)} y={H - 8} textAnchor="middle">
              {data[i].x}
            </text>
          ))}
        </g>

        {aArea && <path d={aArea} fill={`url(#${gradientId})`} />}
        {aPath && <path d={aPath} className="syn-chart-line" stroke={aColor} />}
        {bPath && <path d={bPath} className="syn-chart-line" stroke={bColor} />}

        {data.map((d, i) =>
          i % 5 === 0 ? (
            <circle
              key={`dotA${i}`}
              cx={xAt(i)}
              cy={yA(d.a)}
              r={3}
              fill={aColor}
              className="syn-chart-dot"
            />
          ) : null,
        )}
      </svg>

      <div className="syn-chart-legend">
        <span className="syn-legend-item">
          <span className="syn-legend-swatch" style={{ background: aColor }} />
          {aLabel}
        </span>
        <span className="syn-legend-item">
          <span className="syn-legend-swatch" style={{ background: bColor }} />
          {bLabel}
        </span>
      </div>
    </div>
  );
}
