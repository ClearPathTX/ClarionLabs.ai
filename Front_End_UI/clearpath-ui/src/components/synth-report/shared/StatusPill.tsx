// Synth Report shared: small uppercase status pill with data-tone color
import type React from 'react';

export type StatusPillTone = 'good' | 'warn' | 'bad' | 'info' | 'mute';

export interface StatusPillProps {
  tone?: StatusPillTone;
  children: React.ReactNode;
  className?: string;
}

export function StatusPill({ tone = 'mute', children, className }: StatusPillProps): React.JSX.Element {
  const cls = className ? `syn-pill-status ${className}` : 'syn-pill-status';
  return (
    <span className={cls} data-tone={tone}>
      {children}
    </span>
  );
}
