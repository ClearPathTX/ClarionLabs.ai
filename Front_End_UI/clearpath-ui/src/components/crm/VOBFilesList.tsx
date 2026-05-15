import { useEffect, useState } from 'react'
import { FileText, Download, Loader2 } from 'lucide-react'
import { crmApi, type FileRecord } from '../../services/crmApi'

// Lists every PDF/file ever attached to a VOB record (auto-saved on parse,
// plus any manual uploads via the file attachment endpoint). Rendered inside
// both the manager VOBDetailDrawer and the biller BillerVOBDrawer so admins
// can re-pull the source document weeks later when a payer disputes a
// benefit summary.
//
// Each row links to a 1-hour presigned S3 URL. The URL is regenerated on
// every list fetch so it never goes stale in the user's tab; if they want
// a permanent share link they should use a different distribution path.

interface VOBFilesListProps {
  leadId: number
  vobId: string
  // Bump this from the parent after a parse-pdf or upload completes so the
  // list refreshes without forcing a full drawer re-render.
  refreshKey?: number | string
}

const fmtBytes = (n: number | null): string => {
  if (n == null) return ''
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

const fmtDate = (s: string): string => {
  const d = new Date(s)
  return `${d.toLocaleDateString()} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`
}

export function VOBFilesList({ leadId, vobId, refreshKey }: VOBFilesListProps) {
  const [files, setFiles] = useState<FileRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    setLoading(true)
    setError(null)
    crmApi
      .getVOBFiles(leadId, vobId)
      .then((rows) => {
        if (!alive) return
        setFiles(rows)
      })
      .catch((e) => {
        if (!alive) return
        setError(e instanceof Error ? e.message : 'Failed to load files')
      })
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [leadId, vobId, refreshKey])

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-xs text-(--ink-mute)">
        <Loader2 className="w-3 h-3 animate-spin" />
        Loading files…
      </div>
    )
  }

  if (error) {
    return <p className="text-xs text-(--crit)">{error}</p>
  }

  if (files.length === 0) {
    return (
      <p className="text-xs text-(--ink-mute)">
        No source documents attached yet. Uploading + parsing a VOB PDF saves it here automatically.
      </p>
    )
  }

  return (
    <ul className="space-y-1.5">
      {files.map((f) => (
        <li
          key={f.id}
          className="flex items-center justify-between gap-2 rounded-lg border border-(--hairline) bg-(--surface-2) px-3 py-2"
        >
          <div className="flex min-w-0 items-center gap-2">
            <FileText className="h-4 w-4 shrink-0 text-(--accent)" />
            <div className="min-w-0">
              <p className="truncate text-sm text-(--ink)">{f.file_name}</p>
              <p className="text-[10px] text-(--ink-mute)">
                {fmtBytes(f.file_size)}
                {f.uploaded_by_name ? ` • ${f.uploaded_by_name}` : ''}
                {' • '}
                {fmtDate(f.created_at)}
                {f.description ? ` • ${f.description}` : ''}
              </p>
            </div>
          </div>
          {f.download_url ? (
            <a
              href={f.download_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded-md border border-(--hairline) px-2 py-1 text-xs text-(--ink) hover:bg-(--surface-3)/30"
              aria-label={`Download ${f.file_name}`}
            >
              <Download className="h-3 w-3" />
              Download
            </a>
          ) : (
            <span className="text-[10px] text-(--ink-mute)">no link</span>
          )}
        </li>
      ))}
    </ul>
  )
}
