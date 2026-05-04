// Synth Report shared: section slab card with eyebrow/title/meta + right-slot
import type React from 'react';

export interface SlabProps {
  eyebrow?: string;
  title?: string;
  meta?: string;
  right?: React.ReactNode;
  className?: string;
  children?: React.ReactNode;
}

export function Slab({ eyebrow, title, meta, right, className, children }: SlabProps): React.JSX.Element {
  const hasHead = Boolean(eyebrow || title || meta || right);
  const cls = className ? `syn-slab ${className}` : 'syn-slab';
  return (
    <section className={cls}>
      {hasHead && (
        <div className="syn-slab-head">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {eyebrow && <span className="syn-eyebrow">{eyebrow}</span>}
            {title && <span className="syn-slab-title">{title}</span>}
            {meta && <span className="syn-slab-meta">{meta}</span>}
          </div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}
