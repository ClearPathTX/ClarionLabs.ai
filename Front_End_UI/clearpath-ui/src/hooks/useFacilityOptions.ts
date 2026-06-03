/**
 * useFacilityOptions — React hook for the calling org's facility list.
 *
 * Distinct from usePicklists because facilities are first-class entities
 * (their own table, FacilityRegistry per-org architecture), not
 * picklist values. See backend `list_facility_options` for context.
 *
 * Usage:
 *   const { options, isLoading } = useFacilityOptions()
 *   // options: [{ value: 'Wellness Haven', label: 'Wellness Haven' }, ...]
 *
 * Mirrors the shape of usePicklists — module-level cache shared by all
 * consumers, 5-minute TTL, dedup on concurrent fetches.
 */
import { useState, useEffect, useCallback, useRef } from 'react'
import { crmApi } from '../services/crmApi'
import type { FacilityOption } from '../services/crmApi'

let _cache: FacilityOption[] | null = null
let _cacheTimestamp = 0
let _fetchPromise: Promise<FacilityOption[]> | null = null

const CACHE_TTL_MS = 5 * 60 * 1000

interface UseFacilityOptionsResult {
  options: FacilityOption[]
  isLoading: boolean
  error: Error | null
  refetch: () => Promise<void>
}

function isCacheValid(): boolean {
  return _cache !== null && Date.now() - _cacheTimestamp < CACHE_TTL_MS
}

async function fetchAllFacilities(): Promise<FacilityOption[]> {
  if (_fetchPromise) return _fetchPromise

  _fetchPromise = crmApi.getFacilityOptions()
    .then((options) => {
      _cache = options
      _cacheTimestamp = Date.now()
      _fetchPromise = null
      return options
    })
    .catch((err) => {
      _fetchPromise = null
      throw err
    })

  return _fetchPromise
}

export function useFacilityOptions(): UseFacilityOptionsResult {
  const [options, setOptions] = useState<FacilityOption[]>(_cache ?? [])
  const [isLoading, setIsLoading] = useState(!isCacheValid())
  const [error, setError] = useState<Error | null>(null)
  const mountedRef = useRef(true)

  useEffect(() => {
    mountedRef.current = true
    return () => { mountedRef.current = false }
  }, [])

  useEffect(() => {
    if (isCacheValid()) {
      setOptions(_cache!)
      setIsLoading(false)
      return
    }
    setIsLoading(true)
    fetchAllFacilities()
      .then((data) => {
        if (mountedRef.current) {
          setOptions(data)
          setIsLoading(false)
          setError(null)
        }
      })
      .catch((err) => {
        if (mountedRef.current) {
          setError(err)
          setIsLoading(false)
        }
      })
  }, [])

  const refetch = useCallback(async () => {
    _cache = null
    _cacheTimestamp = 0
    setIsLoading(true)
    try {
      const data = await fetchAllFacilities()
      if (mountedRef.current) {
        setOptions(data)
        setError(null)
      }
    } catch (err) {
      if (mountedRef.current) setError(err as Error)
    } finally {
      if (mountedRef.current) setIsLoading(false)
    }
  }, [])

  return { options, isLoading, error, refetch }
}

/** Invalidate from outside React (e.g. after admin saves a new facility). */
export function invalidateFacilityOptionsCache(): void {
  _cache = null
  _cacheTimestamp = 0
}
