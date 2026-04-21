/**
 * usePicklists — React hook for org-configurable CRM picklist values.
 *
 * Fetches all picklists once, caches in module-level state, and provides
 * typed access to individual picklists by name.
 *
 * Usage:
 *   const { picklists, isLoading, getOptions } = usePicklists()
 *   const statuses = getOptions('lead_status')   // PicklistValue[]
 *   const stages = getOptions('pipeline_stage')   // PicklistValue[]
 *
 * The hook fetches once per session and shares the cache across all components.
 * Call refetch() to force a reload (e.g. after an admin edits picklists).
 */

import { useState, useEffect, useCallback, useRef } from 'react'
import { crmApi } from '../services/crmApi'
import type { PicklistValue } from '../services/crmApi'

// Module-level cache shared by all hook instances
let _cache: Record<string, PicklistValue[]> | null = null
let _cacheTimestamp = 0
let _fetchPromise: Promise<Record<string, PicklistValue[]>> | null = null

const CACHE_TTL_MS = 5 * 60 * 1000 // 5 minutes

interface UsePicklistsResult {
  /** All picklists keyed by name */
  picklists: Record<string, PicklistValue[]>
  /** True during initial load */
  isLoading: boolean
  /** Error from fetch, if any */
  error: Error | null
  /** Get values for a specific picklist. Returns [] if not loaded yet. */
  getOptions: (name: string) => PicklistValue[]
  /** Get the label for a specific value within a picklist */
  getLabel: (picklistName: string, value: string) => string
  /** Get the color for a specific value within a picklist */
  getColor: (picklistName: string, value: string) => string | null
  /** Get metadata for a specific value within a picklist */
  getMetadata: (picklistName: string, value: string) => Record<string, any> | null
  /** Force re-fetch from API (clears cache) */
  refetch: () => Promise<void>
}

function isCacheValid(): boolean {
  return _cache !== null && Date.now() - _cacheTimestamp < CACHE_TTL_MS
}

async function fetchAllPicklists(): Promise<Record<string, PicklistValue[]>> {
  // Deduplicate concurrent fetches
  if (_fetchPromise) return _fetchPromise

  _fetchPromise = crmApi.getPicklists()
    .then(response => {
      _cache = response.picklists
      _cacheTimestamp = Date.now()
      _fetchPromise = null
      return _cache
    })
    .catch(err => {
      _fetchPromise = null
      throw err
    })

  return _fetchPromise
}

export function usePicklists(): UsePicklistsResult {
  const [picklists, setPicklists] = useState<Record<string, PicklistValue[]>>(_cache ?? {})
  const [isLoading, setIsLoading] = useState(!isCacheValid())
  const [error, setError] = useState<Error | null>(null)
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => { mountedRef.current = false }
  }, [])

  useEffect(() => {
    if (isCacheValid()) {
      setPicklists(_cache!)
      setIsLoading(false)
      return
    }

    setIsLoading(true)
    fetchAllPicklists()
      .then(data => {
        if (mountedRef.current) {
          setPicklists(data)
          setIsLoading(false)
          setError(null)
        }
      })
      .catch(err => {
        if (mountedRef.current) {
          setError(err)
          setIsLoading(false)
        }
      })
  }, [])

  const getOptions = useCallback(
    (name: string): PicklistValue[] => picklists[name] ?? [],
    [picklists],
  )

  const getLabel = useCallback(
    (picklistName: string, value: string): string => {
      const items = picklists[picklistName] ?? []
      return items.find(i => i.value === value)?.label ?? value
    },
    [picklists],
  )

  const getColor = useCallback(
    (picklistName: string, value: string): string | null => {
      const items = picklists[picklistName] ?? []
      return items.find(i => i.value === value)?.color ?? null
    },
    [picklists],
  )

  const getMetadata = useCallback(
    (picklistName: string, value: string): Record<string, any> | null => {
      const items = picklists[picklistName] ?? []
      return items.find(i => i.value === value)?.metadata_json ?? null
    },
    [picklists],
  )

  const refetch = useCallback(async () => {
    _cache = null
    _cacheTimestamp = 0
    setIsLoading(true)
    try {
      const data = await fetchAllPicklists()
      if (mountedRef.current) {
        setPicklists(data)
        setError(null)
      }
    } catch (err) {
      if (mountedRef.current) setError(err as Error)
    } finally {
      if (mountedRef.current) setIsLoading(false)
    }
  }, [])

  return { picklists, isLoading, error, getOptions, getLabel, getColor, getMetadata, refetch }
}

/**
 * Invalidate the picklist cache from outside React (e.g. after admin saves).
 */
export function invalidatePicklistCache(): void {
  _cache = null
  _cacheTimestamp = 0
}
