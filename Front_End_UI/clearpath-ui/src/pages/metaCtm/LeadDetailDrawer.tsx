import { useEffect, useState } from 'react'
import { X, Copy, RotateCw, AlertCircle, Loader2, Check } from 'lucide-react'
import { Button } from '../../components/ui/Button'
import { metaFormsApi, type LeadDetail } from '../../services/metaFormsApi'
import { CtmStatusBadge } from './CtmStatusBadge'

interface Props {
  leadId: number
  onClose: () => void
  onRetried?: (leadId: number) => void
}

const formatDateTime = (value: string | null | undefined): string => {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString()
  } catch {
    return value
  }
}

const KV = ({ label, value }: { label: string; value: React.ReactNode }) => (
  <div className="flex items-baseline gap-2 text-sm">
    <span className="text-[11px] uppercase tracking-wide text-(--ink-mute) shrink-0 w-28">
      {label}
    </span>
    <span className="text-(--ink) min-w-0 break-words">{value || '—'}</span>
  </div>
)

export const LeadDetailDrawer = ({ leadId, onClose, onRetried }: Props) => {
  const [detail, setDetail] = useState<LeadDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [retrying, setRetrying] = useState(false)
  const [copiedKey, setCopiedKey] = useState<string | null>(null)

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const d = await metaFormsApi.getLeadDetail(leadId)
      setDetail(d)
    } catch (e: any) {
      setError(e?.message || 'Failed to load lead')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leadId])

  // ESC closes the drawer.
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [onClose])

  const copy = (text: string, key: string) => {
    navigator.clipboard.writeText(text).then(() => {
      setCopiedKey(key)
      setTimeout(() => setCopiedKey((k) => (k === key ? null : k)), 1200)
    })
  }

  const handleRetry = async (force: boolean) => {
    if (!detail) return
    setRetrying(true)
    try {
      await metaFormsApi.resyncSingleLead(detail.lead_id, { force })
      onRetried?.(detail.lead_id)
      // Refetch to show the queued state.
      await load()
    } catch (e: any) {
      setError(e?.message || 'Retry failed')
    } finally {
      setRetrying(false)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="bg-(--surface) border-l border-(--hairline-2) shadow-2xl w-full max-w-2xl h-full flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between p-5 border-b border-(--hairline)">
          <div className="min-w-0">
            <h3 className="text-lg font-semibold text-(--ink) truncate">
              {detail?.name || (loading ? 'Loading…' : `Lead #${leadId}`)}
            </h3>
            {detail && (
              <div className="flex items-center gap-2 mt-1">
                <CtmStatusBadge status={detail.ctm_forward_status} />
                <span className="text-[11px] text-(--ink-mute)">
                  Lead ID: {detail.lead_id}
                </span>
              </div>
            )}
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-(--surface-2) text-(--ink-mute) hover:text-(--ink)"
            aria-label="Close"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto">
          {loading && (
            <div className="p-8 text-center text-sm text-(--ink-mute) flex items-center justify-center gap-2">
              <Loader2 className="w-4 h-4 animate-spin" />
              Loading lead details…
            </div>
          )}

          {error && (
            <div className="m-5 p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) text-sm flex items-start gap-2">
              <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {detail && (
            <div className="p-5 space-y-6">
              {/* Contact + attribution */}
              <section>
                <h4 className="text-[11px] uppercase tracking-wide text-(--ink-mute) mb-3">
                  Contact
                </h4>
                <div className="space-y-1.5">
                  <KV label="Name" value={detail.name} />
                  <KV
                    label="Phone"
                    value={
                      detail.phone ? (
                        <span className="font-mono">{detail.phone}</span>
                      ) : (
                        '—'
                      )
                    }
                  />
                  <KV label="Email" value={detail.email} />
                  <KV label="State" value={detail.state} />
                  <KV label="Facility" value={detail.facility_name} />
                  <KV label="Created" value={formatDateTime(detail.created_at)} />
                </div>
              </section>

              {/* Source */}
              <section>
                <h4 className="text-[11px] uppercase tracking-wide text-(--ink-mute) mb-3">
                  Source
                </h4>
                <div className="space-y-1.5">
                  <KV label="Form" value={detail.form_name || detail.form_id} />
                  <KV label="Campaign" value={detail.campaign_name || detail.campaign_id} />
                  <KV label="Ad" value={detail.ad_name || detail.ad_id} />
                </div>
              </section>

              {/* CTM forwarding state */}
              <section>
                <h4 className="text-[11px] uppercase tracking-wide text-(--ink-mute) mb-3">
                  CTM forwarding
                </h4>
                <div className="space-y-1.5">
                  <KV
                    label="Status"
                    value={<CtmStatusBadge status={detail.ctm_forward_status} />}
                  />
                  <KV
                    label="Forwarded at"
                    value={formatDateTime(detail.ctm_forwarded_at)}
                  />
                  <KV
                    label="Last attempt"
                    value={formatDateTime(detail.ctm_last_attempt_at)}
                  />
                  <KV label="Attempts" value={String(detail.ctm_attempt_count)} />
                  <KV
                    label="HTTP status"
                    value={
                      detail.ctm_last_status_code
                        ? String(detail.ctm_last_status_code)
                        : '—'
                    }
                  />
                  <KV
                    label="Forwarding"
                    value={detail.forwarding_enabled ? 'Enabled' : 'Disabled'}
                  />
                  <KV
                    label="Reactor URL"
                    value={
                      detail.ctm_receiver_url ? (
                        <code className="text-xs bg-(--surface-2) px-1.5 py-0.5 rounded">
                          {detail.ctm_receiver_url}
                        </code>
                      ) : (
                        '—'
                      )
                    }
                  />
                </div>
                {detail.ctm_last_error && (
                  <div className="mt-3 p-3 bg-(--crit-soft) border border-(--crit-line) rounded-xl text-(--crit) text-xs">
                    <div className="font-medium mb-1 flex items-center gap-1.5">
                      <AlertCircle className="w-3.5 h-3.5" />
                      Last error
                      {detail.ctm_last_status_code
                        ? ` (HTTP ${detail.ctm_last_status_code})`
                        : ''}
                    </div>
                    <pre className="whitespace-pre-wrap break-words opacity-80 max-h-40 overflow-auto">
                      {detail.ctm_last_error}
                    </pre>
                  </div>
                )}
              </section>

              {/* Form responses */}
              {Object.keys(detail.form_responses || {}).length > 0 && (
                <section>
                  <h4 className="text-[11px] uppercase tracking-wide text-(--ink-mute) mb-3">
                    Form responses
                  </h4>
                  <div className="bg-(--surface-2) border border-(--hairline) rounded-xl p-3 space-y-1">
                    {Object.entries(detail.form_responses).map(([k, v]) => (
                      <div key={k} className="flex items-baseline gap-2 text-xs">
                        <span className="text-(--ink-mute) shrink-0 font-mono w-32 truncate">
                          {k}
                        </span>
                        <span className="text-(--ink) break-words min-w-0">
                          {Array.isArray(v) ? v.join(', ') : String(v ?? '')}
                        </span>
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Payload preview */}
              <section>
                <div className="flex items-center justify-between mb-3">
                  <h4 className="text-[11px] uppercase tracking-wide text-(--ink-mute)">
                    CTM payload (form-encoded body)
                  </h4>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => copy(detail.payload_body, 'body')}
                      className="text-xs text-(--accent) hover:underline flex items-center gap-1"
                    >
                      {copiedKey === 'body' ? (
                        <>
                          <Check className="w-3 h-3" /> Copied
                        </>
                      ) : (
                        <>
                          <Copy className="w-3 h-3" /> Copy body
                        </>
                      )}
                    </button>
                  </div>
                </div>
                <div className="bg-(--surface-2) border border-(--hairline) rounded-xl overflow-hidden">
                  <table className="w-full text-xs">
                    <tbody>
                      {detail.payload_pairs.map(([k, v], i) => (
                        <tr key={`${k}-${i}`} className="border-b border-(--hairline) last:border-b-0">
                          <td className="px-3 py-1.5 font-mono text-(--ink-mute) align-top w-1/3 max-w-xs truncate">
                            {k}
                          </td>
                          <td className="px-3 py-1.5 text-(--ink) break-words">
                            {v || <span className="text-(--ink-mute)">(empty)</span>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="mt-2 text-[11px] text-(--ink-mute)">
                  Read-only preview. This is exactly what the forwarder POSTs to the
                  reactor URL when this lead fires.
                </div>
              </section>
            </div>
          )}
        </div>

        {/* Footer actions */}
        {detail && (
          <div className="flex items-center justify-between gap-2 p-4 border-t border-(--hairline) bg-(--surface)">
            <span className="text-[11px] text-(--ink-mute)">
              ESC to close
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => handleRetry(false)}
                disabled={retrying || detail.ctm_forward_status === 'queued'}
                title={
                  detail.ctm_forward_status === 'queued'
                    ? 'Already queued'
                    : 'Retry forwarding (skips already-synced)'
                }
              >
                <RotateCw className={`w-3.5 h-3.5 ${retrying ? 'animate-spin' : ''}`} />
                Retry
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={() => handleRetry(true)}
                disabled={retrying}
                title="Force re-send even if already synced (creates duplicate in CTM)"
              >
                Force re-send
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default LeadDetailDrawer
