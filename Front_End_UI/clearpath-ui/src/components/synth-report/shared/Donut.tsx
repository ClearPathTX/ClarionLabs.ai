// Synth Report shared: categorical donut chart (inline SVG, no Recharts).
// Slices use the .syn-donut-color-0..7 palette unless an explicit `color` is
// provided per-slice.
import type React from 'react';

export interface DonutSlice {
  label: string;
  value: number;
  /** Optional explicit color override; otherwise palette index 0..7 is used. */
  color?: string;
}

export interface DonutProps {
  data: DonutSlice[];
  size?: number;
  thickness?: number;
  centerLabel?: string;
  centerSub?: string;
  showLegend?: boolean;
  className?: string;
}

interface ComputedSlice {
  path: string;
  label: string;
  value: number;
  pct: number;
  idx: number;
  color?: string;
}

function polarToCartesian(cx: number, cy: number, r: number, angleDeg: number): {
  x: number;
  y: number;
} {
  const rad = (angleDeg - 90) * (Math.PI / 180);
  return {
    x: cx + r * Math.cos(rad),
    y: cy + r * Math.sin(rad),
  };
}

function buildSlicePath(
  cx: number,
  cy: number,
  rOuter: number,
  rInner: number,
  startAngle: number,
  endAngle: number,
): string {
  // Full-circle slice: render two half-circle arcs to avoid a degenerate path.
  const isFullCircle = Math.abs(endAngle - startAngle) >= 359.999;
  if (isFullCircle) {
    const o1 = polarToCartesian(cx, cy, rOuter, 0);
    const o2 = polarToCartesian(cx, cy, rOuter, 180);
    const i1 = polarToCartesian(cx, cy, rInner, 0);
    const i2 = polarToCartesian(cx, cy, rInner, 180);
    return [
      `M ${o1.x} ${o1.y}`,
      `A ${rOuter} ${rOuter} 0 1 1 ${o2.x} ${o2.y}`,
      `A ${rOuter} ${rOuter} 0 1 1 ${o1.x} ${o1.y}`,
      `M ${i1.x} ${i1.y}`,
      `A ${rInner} ${rInner} 0 1 0 ${i2.x} ${i2.y}`,
      `A ${rInner} ${rInner} 0 1 0 ${i1.x} ${i1.y}`,
      'Z',
    ].join(' ');
  }
  const start = polarToCartesian(cx, cy, rOuter, startAngle);
  const end = polarToCartesian(cx, cy, rOuter, endAngle);
  const innerStart = polarToCartesian(cx, cy, rInner, startAngle);
  const innerEnd = polarToCartesian(cx, cy, rInner, endAngle);
  const largeArc = endAngle - startAngle > 180 ? 1 : 0;
  return [
    `M ${start.x} ${start.y}`,
    `A ${rOuter} ${rOuter} 0 ${largeArc} 1 ${end.x} ${end.y}`,
    `L ${innerEnd.x} ${innerEnd.y}`,
    `A ${rInner} ${rInner} 0 ${largeArc} 0 ${innerStart.x} ${innerStart.y}`,
    'Z',
  ].join(' ');
}

export function Donut(props: DonutProps): React.JSX.Element {
  const {
    data,
    size = 180,
    thickness = 28,
    centerLabel,
    centerSub,
    showLegend = true,
    className,
  } = props;

  const cx = size / 2;
  const cy = size / 2;
  const rOuter = size / 2 - 4;
  const rInner = Math.max(0, rOuter - thickness);

  const total = data.reduce((s, d) => s + (d.value > 0 ? d.value : 0), 0);

  const slices: ComputedSlice[] = [];
  if (total > 0) {
    let acc = 0;
    data.forEach((d, i) => {
      const v = d.value > 0 ? d.value : 0;
      const startAngle = (acc / total) * 360;
      acc += v;
      const endAngle = (acc / total) * 360;
      // Skip empty slices
      if (v <= 0) return;
      slices.push({
        path: buildSlicePath(cx, cy, rOuter, rInner, startAngle, endAngle),
        label: d.label,
        value: v,
        pct: (v / total) * 100,
        idx: i,
        color: d.color,
      });
    });
  }

  const wrapperStyle: React.CSSProperties = {
    display: 'flex',
    alignItems: 'center',
    gap: 24,
    flexWrap: 'wrap',
  };

  return (
    <div className={className} style={wrapperStyle}>
      <svg
        viewBox={`0 0 ${size} ${size}`}
        style={{ width: size, height: size, flex: '0 0 auto' }}
      >
        {slices.map((s) => {
          const baseClass = `syn-donut-color-${s.idx % 8}`;
          if (s.color) {
            return <path key={s.idx} d={s.path} fill={s.color} />;
          }
          return <path key={s.idx} d={s.path} className={baseClass} />;
        })}
        {centerLabel && (
          <text
            x={cx}
            y={centerSub ? cy - 2 : cy + 6}
            textAnchor="middle"
            style={{
              fontFamily: 'Inter, sans-serif',
              fontSize: Math.max(14, size * 0.18),
              fontWeight: 700,
              fontVariantNumeric: 'tabular-nums',
              fill: 'var(--ink)',
            }}
          >
            {centerLabel}
          </text>
        )}
        {centerSub && (
          <text
            x={cx}
            y={cy + 16}
            textAnchor="middle"
            style={{
              fontFamily: 'Inter, sans-serif',
              fontSize: Math.max(9, size * 0.07),
              fontWeight: 500,
              letterSpacing: '0.04em',
              textTransform: 'uppercase',
              fill: 'var(--ink-mute)',
            }}
          >
            {centerSub}
          </text>
        )}
      </svg>
      {showLegend && (
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
            flex: 1,
            minWidth: 140,
          }}
        >
          {data.map((d, i) => {
            const pct = total > 0 ? (Math.max(0, d.value) / total) * 100 : 0;
            const swatchClass = d.color ? undefined : `syn-donut-color-${i % 8}`;
            return (
              <div
                key={i}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  fontSize: 12,
                }}
              >
                <svg
                  width={10}
                  height={10}
                  viewBox="0 0 10 10"
                  style={{ flex: '0 0 auto', borderRadius: 2 }}
                >
                  <rect
                    x={0}
                    y={0}
                    width={10}
                    height={10}
                    rx={2}
                    ry={2}
                    className={swatchClass}
                    fill={d.color}
                  />
                </svg>
                <span style={{ flex: 1, color: 'var(--ink-soft)' }}>{d.label}</span>
                <span
                  style={{
                    color: 'var(--ink)',
                    fontVariantNumeric: 'tabular-nums',
                    fontWeight: 600,
                  }}
                >
                  {pct.toFixed(1)}%
                </span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
