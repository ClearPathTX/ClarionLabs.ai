import { clsx, type ClassValue } from 'clsx'

export function cn(...inputs: ClassValue[]) {
  return clsx(inputs)
}

export function formatNumber(num: number): string {
  return new Intl.NumberFormat('en-US').format(num)
}

export function formatCurrency(amount: number): string {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
  }).format(amount)
}

export function formatPercent(value: number): string {
  return `${(value * 100).toFixed(2)}%`
}

export function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60)
  const secs = Math.floor(seconds % 60)
  return `${mins}m ${secs}s`
}

// CRM-specific badge variant helpers
export function getROIBadgeVariant(rate: number, type: 'vob' | 'admission'): 'success' | 'warning' | 'error' {
  if (type === 'vob') {
    if (rate >= 0.5) return 'success'
    if (rate >= 0.3) return 'warning'
    return 'error'
  } else {
    if (rate >= 0.3) return 'success'
    if (rate >= 0.15) return 'warning'
    return 'error'
  }
}

export function getQualityBadgeVariant(score: number): 'success' | 'warning' | 'error' {
  if (score >= 0.25) return 'success'
  if (score >= 0.15) return 'warning'
  return 'error'
}

export function getStatusBadgeVariant(status: string | null): 'default' | 'success' | 'warning' | 'error' {
  if (!status) return 'default'
  const lower = status.toLowerCase()
  if (lower === 'new') return 'default'
  if (lower === 'contact' || lower === 'contacted') return 'default'
  if (lower === 'vob' || lower === 'vob verified') return 'warning'
  if (lower === 'qualified' || lower === 'qualif') return 'warning'
  if (lower === 'admitted' || lower === 'admit') return 'success'
  if (lower === 'lost' || lower === 'closed') return 'error'
  return 'default'
}

export function getStatusColor(status: string | null): string {
  if (!status) return 'text-gray-400'
  const lower = status.toLowerCase()
  if (lower === 'new') return 'text-blue-400'
  if (lower === 'contact' || lower === 'contacted') return 'text-purple-400'
  if (lower === 'vob' || lower === 'vob verified') return 'text-yellow-400'
  if (lower === 'qualified' || lower === 'qualif') return 'text-teal-400'
  if (lower === 'admitted' || lower === 'admit') return 'text-green-400'
  if (lower === 'lost' || lower === 'closed') return 'text-red-400'
  return 'text-gray-400'
}