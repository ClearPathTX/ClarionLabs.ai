// Synth Report shared: underline-accent sub-tab row
import type React from 'react';

export interface SubtabItem {
  key: string;
  label: string;
}

export interface SynthSubtabsProps {
  items: SubtabItem[];
  active: string;
  onChange: (key: string) => void;
  className?: string;
}

export function SynthSubtabs({ items, active, onChange, className }: SynthSubtabsProps): React.JSX.Element {
  const cls = className ? `syn-subtabs ${className}` : 'syn-subtabs';
  return (
    <div className={cls} role="tablist">
      {items.map((t) => {
        const on = active === t.key;
        return (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={on}
            className={`syn-subtab ${on ? 'on' : ''}`}
            onClick={() => onChange(t.key)}
          >
            {t.label}
          </button>
        );
      })}
    </div>
  );
}
