// Synth Report shared: monochrome KPI grid (label, value, optional sub w/ tone)
import type React from 'react';

export type KpiTone = 'good' | 'warn' | 'bad' | 'mute';

export interface KpiItem {
  label: string;
  value: string;
  sub?: string;
  tone?: KpiTone;
}

export interface KpiGridProps {
  items: KpiItem[];
  cols?: 6 | 7 | 8 | 9;
  className?: string;
}

function toneClass(tone?: KpiTone): string {
  if (tone === 'good') return 'syn-tone-good';
  if (tone === 'warn') return 'syn-tone-warn';
  if (tone === 'bad') return 'syn-tone-bad';
  if (tone === 'mute') return 'syn-tone-mute';
  return '';
}

export function KpiGrid({ items, cols, className }: KpiGridProps): React.JSX.Element {
  const cls = className ? `syn-kpi-grid ${className}` : 'syn-kpi-grid';
  const dataCols = cols ? { 'data-cols': String(cols) } : {};
  return (
    <div className={cls} {...dataCols}>
      {items.map((k, i) => {
        const subCls = k.sub ? `syn-kpi-sub ${toneClass(k.tone)}`.trim() : '';
        return (
          <div key={i} className="syn-kpi">
            <span className="syn-kpi-label">{k.label}</span>
            <span className="syn-kpi-value">{k.value}</span>
            {k.sub && <span className={subCls}>{k.sub}</span>}
          </div>
        );
      })}
    </div>
  );
}
