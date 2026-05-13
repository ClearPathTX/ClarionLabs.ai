/**
 * Phase 10 Track B2 — ShareAnalysisModal
 *
 * Two-tab modal opened from the assistant message action row:
 *
 *   1. Download PDF — client-side, jsPDF lazy-imported. Toggles for prose
 *      / blocks / branding footer; emits a single-page A4 portrait PDF
 *      and triggers a browser download via createObjectURL + <a>.
 *   2. Get Link  — token-based public share URL. Lists existing share
 *      links, lets the user generate a new one with optional expiry,
 *      copy URL to clipboard, and revoke per-link.
 *
 * The link tab consumes `analysisShareApi` shipped in Track A2; the PDF
 * tab consumes `pdfRenderer.ts` in this folder.
 */
import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  X,
  Share2,
  Download,
  Link as LinkIcon,
  Copy,
  Check,
  Loader2,
  AlertCircle,
  Trash2,
} from 'lucide-react'
import analysisShareApi, {
  type AnalysisShareLink,
} from '../../services/analysisShareApi'
import { renderMessagePdf, slugifyTitle, type RenderableMessage } from './pdfRenderer'

type Tab = 'pdf' | 'link'

export interface ShareAnalysisModalProps {
  isOpen: boolean
  onClose: () => void
  /** DB id for the assistant message to share. Required for the link tab;
   *  may be optional in test scenarios but real usage always has one. */
  messageId: number
  /** Renderable payload — used by the PDF tab. */
  message: RenderableMessage
  /** Optional starting tab (default 'pdf'). */
  initialTab?: Tab
  /** Test injection — preloads the link list without hitting the API. */
  __testInitialLinks?: AnalysisShareLink[]
}


function buildShareUrl(token: string): string {
  if (typeof window === 'undefined') {
    return `/shared/analysis/${encodeURIComponent(token)}`
  }
  return `${window.location.origin}/shared/analysis/${encodeURIComponent(token)}`
}


function formatExpiry(link: AnalysisShareLink): string {
  if (link.revoked_at) {
    try {
      return `Revoked ${new Date(link.revoked_at).toLocaleDateString()}`
    } catch {
      return 'Revoked'
    }
  }
  if (!link.expires_at) return 'Never expires'
  try {
    const exp = new Date(link.expires_at)
    const now = new Date()
    const diffDays = Math.round(
      (exp.getTime() - now.getTime()) / (1000 * 60 * 60 * 24)
    )
    if (diffDays < 0) return `Expired ${exp.toLocaleDateString()}`
    if (diffDays === 0) return 'Expires today'
    if (diffDays === 1) return 'Expires in 1 day'
    return `Expires in ${diffDays} days`
  } catch {
    return 'Has expiry'
  }
}


export function ShareAnalysisModal({
  isOpen,
  onClose,
  messageId,
  message,
  initialTab = 'pdf',
  __testInitialLinks,
}: ShareAnalysisModalProps) {
  const [tab, setTab] = useState<Tab>(initialTab)

  // PDF state
  const [includeProse, setIncludeProse] = useState(true)
  const [includeBlocks, setIncludeBlocks] = useState(true)
  const [includeBranding, setIncludeBranding] = useState(true)
  const [pdfBuilding, setPdfBuilding] = useState(false)
  const [pdfError, setPdfError] = useState<string | null>(null)

  // Link state
  const [links, setLinks] = useState<AnalysisShareLink[] | null>(
    __testInitialLinks ?? null
  )
  const [linksLoading, setLinksLoading] = useState(false)
  const [linksError, setLinksError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [expiryInput, setExpiryInput] = useState('')
  const [copiedLinkId, setCopiedLinkId] = useState<number | null>(null)
  const [revokingId, setRevokingId] = useState<number | null>(null)

  // Reset state on close so the next open is clean.
  useEffect(() => {
    if (!isOpen) {
      setPdfError(null)
      setLinksError(null)
      setExpiryInput('')
      setCopiedLinkId(null)
      setRevokingId(null)
      setTab(initialTab)
    }
  }, [isOpen, initialTab])

  // Fetch existing links the first time the link tab is opened.
  useEffect(() => {
    if (!isOpen) return
    if (tab !== 'link') return
    if (links !== null) return
    if (__testInitialLinks !== undefined) return
    let cancelled = false
    setLinksLoading(true)
    setLinksError(null)
    void (async () => {
      try {
        const result = await analysisShareApi.listShareLinksForMessage(messageId)
        if (!cancelled) setLinks(result)
      } catch (err) {
        if (!cancelled) {
          setLinksError(
            err instanceof Error ? err.message : 'Could not load share links.'
          )
          setLinks([])
        }
      } finally {
        if (!cancelled) setLinksLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [isOpen, tab, messageId, links, __testInitialLinks])

  const filename = useMemo(() => {
    const slug = slugifyTitle(message.conversationTitle)
    const date = new Date().toISOString().slice(0, 10)
    return `clarion-analysis-${slug}-${date}.pdf`
  }, [message.conversationTitle])

  const handleDownloadPdf = async () => {
    setPdfBuilding(true)
    setPdfError(null)
    try {
      const blob = await renderMessagePdf(message, {
        includeProse,
        includeBlocks,
        includeBranding,
      })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      // Defer revoke so Safari has time to start the download.
      setTimeout(() => URL.revokeObjectURL(url), 1500)
    } catch (err) {
      setPdfError(err instanceof Error ? err.message : 'Could not build PDF.')
    } finally {
      setPdfBuilding(false)
    }
  }

  const handleCreateLink = async () => {
    setCreating(true)
    setLinksError(null)
    try {
      const expires_at = expiryInput.trim()
        ? new Date(expiryInput).toISOString()
        : null
      const created = await analysisShareApi.createShareLink(messageId, {
        expires_at,
      })
      setLinks((prev) => (prev ? [created, ...prev] : [created]))
      setExpiryInput('')
      // Best-effort copy. If the clipboard API is unavailable (HTTP, lab
      // browser), silently skip — the user still has the row's copy
      // button as a fallback.
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(buildShareUrl(created.share_token))
          setCopiedLinkId(created.id)
          setTimeout(() => setCopiedLinkId((c) => (c === created.id ? null : c)), 1500)
        }
      } catch {
        /* swallow clipboard failure */
      }
    } catch (err) {
      setLinksError(
        err instanceof Error ? err.message : 'Could not generate share link.'
      )
    } finally {
      setCreating(false)
    }
  }

  const handleCopy = async (link: AnalysisShareLink) => {
    const url = buildShareUrl(link.share_token)
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(url)
      } else {
        // Fallback for non-secure contexts.
        const ta = document.createElement('textarea')
        ta.value = url
        ta.style.position = 'fixed'
        ta.style.left = '-9999px'
        document.body.appendChild(ta)
        ta.select()
        document.execCommand('copy')
        document.body.removeChild(ta)
      }
      setCopiedLinkId(link.id)
      setTimeout(() => setCopiedLinkId((c) => (c === link.id ? null : c)), 1500)
    } catch {
      /* swallow */
    }
  }

  const handleRevoke = async (link: AnalysisShareLink) => {
    setRevokingId(link.id)
    setLinksError(null)
    try {
      const revoked = await analysisShareApi.revokeShareLink(link.id)
      setLinks((prev) =>
        prev ? prev.map((l) => (l.id === revoked.id ? revoked : l)) : prev
      )
    } catch (err) {
      setLinksError(
        err instanceof Error ? err.message : 'Could not revoke link.'
      )
    } finally {
      setRevokingId(null)
    }
  }

  if (!isOpen) return null

  const modal = (
    <div
      className="cla cla-share-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Share analysis"
      data-testid="share-analysis-modal"
      onClick={onClose}
    >
      <div
        className="cla-share-modal"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cla-share-head">
          <div className="cla-share-title">
            <Share2 size={16} aria-hidden="true" />
            <span>Share analysis</span>
          </div>
          <button
            type="button"
            className="cla-iconbtn"
            onClick={onClose}
            aria-label="Close share modal"
          >
            <X size={14} />
          </button>
        </div>

        <div className="cla-share-tabs" role="tablist" aria-label="Share options">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'pdf'}
            className={`cla-share-tab ${tab === 'pdf' ? 'is-active' : ''}`}
            onClick={() => setTab('pdf')}
          >
            <Download size={13} /> Download PDF
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'link'}
            className={`cla-share-tab ${tab === 'link' ? 'is-active' : ''}`}
            onClick={() => setTab('link')}
          >
            <LinkIcon size={13} /> Get link
          </button>
        </div>

        <div className="cla-share-body">
          {tab === 'pdf' ? (
            <div role="tabpanel" aria-label="Download PDF">
              <p className="cla-share-hint">
                Generates a single-page PDF you can attach to email or drop into
                a deck.
              </p>
              <label className="cla-share-toggle">
                <input
                  type="checkbox"
                  checked={includeProse}
                  onChange={(e) => setIncludeProse(e.target.checked)}
                />
                Include prose
              </label>
              <label className="cla-share-toggle">
                <input
                  type="checkbox"
                  checked={includeBlocks}
                  onChange={(e) => setIncludeBlocks(e.target.checked)}
                />
                Include data blocks
              </label>
              <label className="cla-share-toggle">
                <input
                  type="checkbox"
                  checked={includeBranding}
                  onChange={(e) => setIncludeBranding(e.target.checked)}
                />
                Include ClarionLabs footer
              </label>
              {pdfError ? (
                <div className="cla-share-error" role="alert">
                  <AlertCircle size={13} aria-hidden="true" />
                  <span>{pdfError}</span>
                </div>
              ) : null}
              <div className="cla-share-actions">
                <button
                  type="button"
                  className="cla-actbtn cla-actbtn-primary"
                  onClick={handleDownloadPdf}
                  disabled={pdfBuilding}
                  data-testid="share-download-pdf"
                >
                  {pdfBuilding ? (
                    <>
                      <Loader2 size={13} className="cla-share-spin" /> Building…
                    </>
                  ) : (
                    <>
                      <Download size={13} /> Download PDF
                    </>
                  )}
                </button>
              </div>
            </div>
          ) : (
            <div role="tabpanel" aria-label="Get share link">
              <p className="cla-share-hint">
                Anyone with the link can view this analysis. Revoke any time.
              </p>

              <div className="cla-share-create-row">
                <label className="cla-share-expiry-field">
                  <span>Expires (optional)</span>
                  <input
                    type="datetime-local"
                    value={expiryInput}
                    onChange={(e) => setExpiryInput(e.target.value)}
                    className="cla-share-expiry-input"
                    aria-label="Expiry date"
                  />
                </label>
                <button
                  type="button"
                  className="cla-actbtn cla-actbtn-primary"
                  onClick={handleCreateLink}
                  disabled={creating}
                  data-testid="share-generate-link"
                >
                  {creating ? (
                    <>
                      <Loader2 size={13} className="cla-share-spin" /> Generating…
                    </>
                  ) : (
                    <>
                      <LinkIcon size={13} /> Generate new link
                    </>
                  )}
                </button>
              </div>

              {linksError ? (
                <div className="cla-share-error" role="alert">
                  <AlertCircle size={13} aria-hidden="true" />
                  <span>{linksError}</span>
                </div>
              ) : null}

              {linksLoading && links === null ? (
                <div className="cla-share-loading">
                  <Loader2 size={14} className="cla-share-spin" /> Loading links…
                </div>
              ) : links && links.length > 0 ? (
                <ul className="cla-share-link-list" data-testid="share-link-list">
                  {links.map((link) => {
                    const isRevoked = !!link.revoked_at
                    const tokenTail = link.share_token.slice(-8)
                    return (
                      <li
                        key={link.id}
                        className={`cla-share-link-row${isRevoked ? ' is-revoked' : ''}`}
                      >
                        <div className="cla-share-link-meta">
                          <code className="cla-share-link-token">…{tokenTail}</code>
                          <span className="cla-share-link-expiry">
                            {formatExpiry(link)}
                          </span>
                          <span className="cla-share-link-views">
                            {link.view_count} view{link.view_count === 1 ? '' : 's'}
                          </span>
                        </div>
                        <div className="cla-share-link-actions">
                          {!isRevoked ? (
                            <>
                              <button
                                type="button"
                                className="cla-iconbtn"
                                title="Copy link"
                                aria-label="Copy share link"
                                onClick={() => void handleCopy(link)}
                              >
                                {copiedLinkId === link.id ? (
                                  <Check size={13} />
                                ) : (
                                  <Copy size={13} />
                                )}
                              </button>
                              <button
                                type="button"
                                className="cla-iconbtn"
                                title="Revoke link"
                                aria-label="Revoke share link"
                                onClick={() => void handleRevoke(link)}
                                disabled={revokingId === link.id}
                              >
                                <Trash2 size={13} />
                              </button>
                            </>
                          ) : null}
                        </div>
                      </li>
                    )
                  })}
                </ul>
              ) : (
                <div className="cla-share-empty">
                  No share links yet. Generate one to get started.
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )

  if (typeof document === 'undefined') return modal
  return createPortal(modal, document.body)
}

export default ShareAnalysisModal
