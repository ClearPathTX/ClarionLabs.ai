import type { ReactNode } from 'react'
import { BillerHeader } from './BillerHeader'

interface BillerLayoutProps {
  children: ReactNode
}

/**
 * App shell for the biller portal. Wraps biller-only pages with the
 * dedicated header + footer chrome so the experience feels distinct from
 * the main CRM. Global MessengerWidget already renders site-wide and is
 * intentionally not re-mounted here.
 */
export const BillerLayout = ({ children }: BillerLayoutProps) => (
  <div className="min-h-screen bg-slate-950 text-slate-100">
    <BillerHeader />
    <main className="mx-auto max-w-7xl px-4 py-6">{children}</main>
  </div>
)
