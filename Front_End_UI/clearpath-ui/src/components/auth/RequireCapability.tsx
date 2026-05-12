/**
 * RequireCapability — wrap a subtree to gate it on an RBAC capability.
 *
 * Reads through `useCapability` (see hooks/useCapability.ts). When the
 * matrix is still loading, renders the children optimistically so the
 * UI doesn't flicker — the backend remains authoritative on writes, so
 * a brief over-permissive render is safe.
 *
 * Usage:
 *   <RequireCapability capability="settings.billing.manage">
 *     <button onClick={openStripePortal}>Manage subscription</button>
 *   </RequireCapability>
 *
 * Pass `fallback` to render an alternate node (e.g. a tooltip-wrapped
 * disabled button) when the user doesn't have the capability.
 */
import type { ReactNode } from 'react'
import { useCapability } from '../../hooks/useCapability'

interface Props {
  capability: string
  children: ReactNode
  fallback?: ReactNode
  /** If true, render children even while the matrix is loading (default).
   *  Set false to hide them until the gate resolves. */
  optimistic?: boolean
}

export function RequireCapability({ capability, children, fallback = null, optimistic = true }: Props) {
  const { allowed, loading } = useCapability(capability)
  if (loading && optimistic) return <>{children}</>
  if (loading) return null
  if (allowed) return <>{children}</>
  return <>{fallback}</>
}
