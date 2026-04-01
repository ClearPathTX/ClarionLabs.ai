import {
  LineChart,
  BarChart3,
  Database,
  Phone,
  Cloud,
} from 'lucide-react'
import { createElement } from 'react'

// ---------------------------------------------------------------------------
// Time / number formatting
// ---------------------------------------------------------------------------

export function relativeTime(iso: string | null): string {
  if (!iso) return 'Never'
  const diff = Date.now() - new Date(iso).getTime()
  if (diff < 0) return 'Just now'
  const secs = Math.floor(diff / 1000)
  if (secs < 60) return 'Just now'
  const mins = Math.floor(secs / 60)
  if (mins < 60) return `${mins}m ago`
  const hrs = Math.floor(mins / 60)
  if (hrs < 24) return `${hrs}h ago`
  const days = Math.floor(hrs / 24)
  return `${days}d ago`
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || seconds <= 0) return '--'
  const s = Math.round(seconds)
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  const remainder = s % 60
  if (m < 60) return `${m}m ${remainder}s`
  const h = Math.floor(m / 60)
  const mRem = m % 60
  return `${h}h ${mRem}m`
}

export function formatNumber(n: number | null | undefined): string {
  if (n == null) return '0'
  return n.toLocaleString()
}

export function jobDuration(startedAt: string | null, completedAt: string | null): string {
  if (!startedAt) return '--'
  const start = new Date(startedAt).getTime()
  const end = completedAt ? new Date(completedAt).getTime() : Date.now()
  const diffSec = Math.max(0, Math.floor((end - start) / 1000))
  return formatDuration(diffSec)
}

// ---------------------------------------------------------------------------
// Platform config
// ---------------------------------------------------------------------------

export interface PlatformInfo {
  name: string
  icon: React.ReactNode
  color: string
}

export function getPlatform(key: string): PlatformInfo {
  switch (key) {
    case 'meta_ads':
      return { name: 'Meta Ads', icon: createElement(LineChart, { className: 'w-4 h-4 text-indigo-400' }), color: 'indigo' }
    case 'google_ads':
      return { name: 'Google Ads', icon: createElement(BarChart3, { className: 'w-4 h-4 text-blue-400' }), color: 'blue' }
    case 'ga4':
      return { name: 'GA4', icon: createElement(BarChart3, { className: 'w-4 h-4 text-orange-400' }), color: 'orange' }
    case 'salesforce':
      return { name: 'Salesforce', icon: createElement(Cloud, { className: 'w-4 h-4 text-cyan-400' }), color: 'cyan' }
    case 'ctm':
      return { name: 'CTM', icon: createElement(Phone, { className: 'w-4 h-4 text-emerald-400' }), color: 'emerald' }
    default:
      return { name: key, icon: createElement(Database, { className: 'w-4 h-4 text-gray-400' }), color: 'gray' }
  }
}

// All platform keys in display order
export const ALL_PLATFORMS = ['meta_ads', 'google_ads', 'ga4', 'salesforce', 'ctm'] as const
export type PlatformKey = typeof ALL_PLATFORMS[number]
