/**
 * Lightweight org-member loader for schedule UIs.
 *
 * Pulls active members of the caller's org from `/saas/members`, caches
 * the result at module scope so multiple pickers on the same page don't
 * each refetch. Backend returns `{ user_id, name, email, role, status, ... }`
 * for active OrganizationMember rows scoped to the request's tenant.
 */
import { useEffect, useState } from 'react'

import { saasApi } from '../services/saasApi'

export interface OrgMember {
  user_id: number
  name: string | null
  email: string
  role: string
  status: string
}

let cached: OrgMember[] | null = null
let inFlight: Promise<OrgMember[]> | null = null

export async function loadOrgMembers(forceRefresh = false): Promise<OrgMember[]> {
  if (!forceRefresh && cached) return cached
  if (inFlight) return inFlight
  inFlight = (async () => {
    const rows: any[] = await saasApi.getMembers()
    cached = rows
      .filter((m) => m.status === 'active' && m.user_id)
      .map((m) => ({
        user_id: m.user_id,
        name: m.name,
        email: m.email,
        role: m.role,
        status: m.status,
      }))
    inFlight = null
    return cached
  })()
  return inFlight
}

export function useOrgMembers(): {
  members: OrgMember[]
  loading: boolean
  error: string | null
} {
  const [members, setMembers] = useState<OrgMember[]>(cached ?? [])
  const [loading, setLoading] = useState(!cached)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    if (cached) {
      setMembers(cached)
      setLoading(false)
      return
    }
    setLoading(true)
    loadOrgMembers()
      .then((rows) => {
        if (cancelled) return
        setMembers(rows)
        setError(null)
      })
      .catch((err) => {
        if (cancelled) return
        setError(err instanceof Error ? err.message : 'Failed to load members')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  return { members, loading, error }
}
