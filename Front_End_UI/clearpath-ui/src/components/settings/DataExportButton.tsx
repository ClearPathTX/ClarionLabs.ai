import { useState } from 'react'
import { Download, Loader2 } from 'lucide-react'
import { Button } from '../ui/Button'
import { apiFetch } from '../../services/apiFetch'
import { API_URL } from '../../config'

type AuthMode = 'internal' | 'saas'

interface DataExportButtonProps {
  authMode: AuthMode
}

const tokenKeyFor = (mode: AuthMode) => (mode === 'saas' ? 'saas_token' : 'auth_token')

export const DataExportButton = ({ authMode }: DataExportButtonProps) => {
  const [isExporting, setIsExporting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleExport = async () => {
    setIsExporting(true)
    setError(null)
    try {
      const token = localStorage.getItem(tokenKeyFor(authMode))
      if (!token) throw new Error('Not authenticated')

      const response = await apiFetch(`${API_URL}/auth/export-data?download=true`, {
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!response.ok) {
        throw new Error(`Export failed (${response.status})`)
      }

      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      // Backend supplies its own filename via Content-Disposition, but browsers
      // don't honor it cross-origin without an `a.download`. Match the server's
      // pattern so the saved file name stays consistent.
      const today = new Date().toISOString().slice(0, 10)
      a.download = `clarionlabs_data_export_${today}.json`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Export failed')
    } finally {
      setIsExporting(false)
    }
  }

  return (
    <div className="rounded-3xl p-6 bg-(--surface) border border-(--hairline)">
      <div className="flex items-center gap-3 mb-3">
        <div className="w-10 h-10 rounded-2xl flex items-center justify-center bg-(--ok-soft) border border-(--ok-line)">
          <Download className="w-5 h-5 text-(--ok)" />
        </div>
        <h3 className="text-lg font-semibold text-(--ink)">Your data</h3>
      </div>
      <p className="text-sm text-(--ink-mute) mb-4">
        Download a copy of your account data — profile, conversations, notifications, alerts,
        tasks, and audit log summary — in JSON format (GDPR Article 15 / CCPA right to know).
      </p>
      <Button
        onClick={handleExport}
        disabled={isExporting}
        variant="secondary"
        className="w-full sm:w-auto"
      >
        {isExporting ? (
          <>
            <Loader2 className="w-4 h-4 mr-2 animate-spin" />
            Preparing export…
          </>
        ) : (
          <>
            <Download className="w-4 h-4 mr-2" />
            Export my data
          </>
        )}
      </Button>
      {error && (
        <p className="text-xs text-(--crit) mt-3" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
