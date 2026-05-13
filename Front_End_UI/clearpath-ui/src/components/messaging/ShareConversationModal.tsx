/**
 * ShareConversationModal — Day 6 unified rewrite.
 *
 * Single share surface for analyst conversations. Replaces the older
 * "send to teammates" modal AND the per-response ShareAnalysisModal.
 * Always operates at CONVERSATION scope.
 *
 * Three tabs:
 *   1. Send to teammate — internal org share via messagingApi.
 *   2. Get link        — public token-based URL via analysisShareApi.
 *      (Anchors to the latest assistant message in the conversation;
 *      the public page renders the whole thread, not just that message.)
 *   3. Download PDF    — client-side jsPDF render of every assistant
 *      message in the conversation.
 *
 * Visual: uses `cla-share-*` chrome (light Clarion surface, hairline
 * borders, no Tailwind utility hex colors) so it stays coherent with
 * the rest of the analyst surface.
 */
import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  X,
  Share2,
  Search,
  Check,
  Users,
  AlertCircle,
  Loader2,
  Send,
  Download,
  Link as LinkIcon,
  Copy,
  Trash2,
} from 'lucide-react'
import { messagingApi } from '../../services/messagingApi'
import type { User } from '../../services/messagingApi'
import analysisShareApi, {
  type AnalysisShareLink,
} from '../../services/analysisShareApi'
import {
  renderConversationPdf,
  slugifyTitle,
  type RenderableMessage,
} from '../share/pdfRenderer'


type Tab = 'teammate' | 'link' | 'pdf'


interface ShareConversationModalProps {
  isOpen: boolean
  onClose: () => void
  conversationId: number
  conversationTitle: string
  /** Shown in the preview band under the header. Defaults to a
   *  generic line when omitted. */
  conversationSubtitle?: string | null
  /** Latest assistant message id in this conversation — used as the
   *  anchor for the public share-link row (the schema requires a
   *  message_id today). The public page renders the whole thread. */
  anchorMessageId?: number | null
  /** All renderable messages for the conversation — used by the PDF
   *  tab. When empty, PDF tab disables itself. */
  messages?: RenderableMessage[]
  /** Optional starting tab. */
  initialTab?: Tab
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
    const days = Math.round(
      (exp.getTime() - now.getTime()) / (1000 * 60 * 60 * 24),
    )
    if (days < 0) return `Expired ${exp.toLocaleDateString()}`
    if (days === 0) return 'Expires today'
    if (days === 1) return 'Expires in 1 day'
    return `Expires in ${days} days`
  } catch {
    return 'Has expiry'
  }
}


export function ShareConversationModal({
  isOpen,
  onClose,
  conversationId,
  conversationTitle,
  conversationSubtitle,
  anchorMessageId,
  messages,
  initialTab = 'teammate',
}: ShareConversationModalProps) {
  const [tab, setTab] = useState<Tab>(initialTab)

  // ── Teammate-share state ────────────────────────────────────────
  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] = useState<User[]>([])
  const [selectedUsers, setSelectedUsers] = useState<User[]>([])
  const [isSearching, setIsSearching] = useState(false)
  const [isSharing, setIsSharing] = useState(false)
  const [teammateError, setTeammateError] = useState<string | null>(null)
  const [teammateSuccess, setTeammateSuccess] = useState(false)

  // ── Link-share state ────────────────────────────────────────────
  const [links, setLinks] = useState<AnalysisShareLink[] | null>(null)
  const [linksLoading, setLinksLoading] = useState(false)
  const [linksError, setLinksError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [expiryInput, setExpiryInput] = useState('')
  const [copiedLinkId, setCopiedLinkId] = useState<number | null>(null)
  const [revokingId, setRevokingId] = useState<number | null>(null)

  // ── PDF state ───────────────────────────────────────────────────
  const [includeProse, setIncludeProse] = useState(true)
  const [includeBlocks, setIncludeBlocks] = useState(true)
  const [includeBranding, setIncludeBranding] = useState(true)
  const [pdfBuilding, setPdfBuilding] = useState(false)
  const [pdfError, setPdfError] = useState<string | null>(null)

  const pdfAvailable = !!messages && messages.length > 0
  const linkAvailable = anchorMessageId != null

  // Reset all transient state on close.
  useEffect(() => {
    if (!isOpen) {
      setTab(initialTab)
      setSearchQuery('')
      setSearchResults([])
      setSelectedUsers([])
      setTeammateError(null)
      setTeammateSuccess(false)
      setLinks(null)
      setLinksError(null)
      setCreating(false)
      setExpiryInput('')
      setCopiedLinkId(null)
      setRevokingId(null)
      setPdfError(null)
    }
  }, [isOpen, initialTab])

  // ── Teammate tab — fetch users on open / search ────────────────
  useEffect(() => {
    if (!isOpen || tab !== 'teammate') return
    const query = searchQuery.trim()
    let cancelled = false
    setIsSearching(true)
    const debounce = window.setTimeout(async () => {
      try {
        const results = await messagingApi.searchUsers(
          query.length < 1 ? '@' : query,
          50,
        )
        if (!cancelled) setSearchResults(results)
      } catch (err) {
        // eslint-disable-next-line no-console
        console.error('Failed to search users:', err)
      } finally {
        if (!cancelled) setIsSearching(false)
      }
    }, 250)
    return () => {
      cancelled = true
      window.clearTimeout(debounce)
    }
  }, [isOpen, tab, searchQuery])

  // ── Link tab — fetch existing links the first time it's opened ──
  useEffect(() => {
    if (!isOpen || tab !== 'link' || links !== null || !linkAvailable) return
    if (anchorMessageId == null) return
    let cancelled = false
    setLinksLoading(true)
    setLinksError(null)
    void (async () => {
      try {
        const result =
          await analysisShareApi.listShareLinksForMessage(anchorMessageId)
        if (!cancelled) setLinks(result)
      } catch (err) {
        if (!cancelled) {
          setLinksError(
            err instanceof Error ? err.message : 'Could not load share links.',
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
  }, [isOpen, tab, links, linkAvailable, anchorMessageId])

  const availableResults = useMemo(
    () =>
      searchResults.filter(
        (u) => !selectedUsers.some((s) => s.id === u.id),
      ),
    [searchResults, selectedUsers],
  )

  const initial = (user: User): string =>
    (user.full_name?.charAt(0) || user.email.charAt(0) || '?').toUpperCase()

  // ── Teammate handlers ───────────────────────────────────────────
  const handleSelectUser = (user: User) => {
    setSelectedUsers((prev) => [...prev, user])
    setSearchQuery('')
  }
  const handleRemoveUser = (userId: number) => {
    setSelectedUsers((prev) => prev.filter((u) => u.id !== userId))
  }
  const handleShareToTeammates = async () => {
    if (selectedUsers.length === 0) return
    setIsSharing(true)
    setTeammateError(null)
    try {
      await messagingApi.shareConversation({
        conversation_id: conversationId,
        user_ids: selectedUsers.map((u) => u.id),
        permission_level: 'read',
      })
      setTeammateSuccess(true)
      window.setTimeout(() => {
        onClose()
      }, 1500)
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : 'Could not share the conversation. Try again.'
      setTeammateError(msg)
    } finally {
      setIsSharing(false)
    }
  }

  // ── Link handlers ───────────────────────────────────────────────
  const handleCreateLink = async () => {
    if (anchorMessageId == null) return
    setCreating(true)
    setLinksError(null)
    try {
      const payload = expiryInput
        ? { expires_at: new Date(expiryInput).toISOString() }
        : {}
      const link = await analysisShareApi.createShareLink(
        anchorMessageId,
        payload,
      )
      setLinks((prev) => [link, ...(prev ?? [])])
      setExpiryInput('')
    } catch (err) {
      setLinksError(
        err instanceof Error ? err.message : 'Could not generate link.',
      )
    } finally {
      setCreating(false)
    }
  }
  const handleCopy = async (link: AnalysisShareLink) => {
    const url = buildShareUrl(link.share_token)
    try {
      await navigator.clipboard.writeText(url)
      setCopiedLinkId(link.id)
      window.setTimeout(() => setCopiedLinkId(null), 1500)
    } catch {
      // Fallback: nothing — most browsers expose clipboard via secure
      // contexts and modern APIs. Localhost in dev sometimes blocks.
    }
  }
  const handleRevoke = async (link: AnalysisShareLink) => {
    if (!window.confirm('Revoke this link? Anyone using it will see "Link not found".')) {
      return
    }
    setRevokingId(link.id)
    try {
      const updated = await analysisShareApi.revokeShareLink(link.id)
      setLinks((prev) =>
        (prev ?? []).map((l) => (l.id === updated.id ? updated : l)),
      )
    } catch (err) {
      setLinksError(
        err instanceof Error ? err.message : 'Could not revoke link.',
      )
    } finally {
      setRevokingId(null)
    }
  }

  // ── PDF handlers ────────────────────────────────────────────────
  const filename = useMemo(() => {
    const slug = slugifyTitle(conversationTitle)
    const date = new Date().toISOString().slice(0, 10)
    return `clarion-conversation-${slug}-${date}.pdf`
  }, [conversationTitle])
  const handleDownloadPdf = async () => {
    if (!pdfAvailable || !messages) return
    setPdfBuilding(true)
    setPdfError(null)
    try {
      const blob = await renderConversationPdf(
        { title: conversationTitle, messages },
        { includeProse, includeBlocks, includeBranding },
      )
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.setTimeout(() => URL.revokeObjectURL(url), 1500)
    } catch (err) {
      setPdfError(err instanceof Error ? err.message : 'Could not build PDF.')
    } finally {
      setPdfBuilding(false)
    }
  }

  if (!isOpen) return null

  // Portaled into <body>, so wrap the inner content in `.cla` so the
  // existing `.cla .cla-actbtn` / `.cla .cla-iconbtn` selectors apply.
  // Without this wrapper the action buttons render unstyled — same bug
  // we hit on SaveAsTemplateModal and fixed the same way.
  const modal = (
    <div
      className="cla cla-share-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Share conversation"
      data-testid="share-conversation-modal"
      onClick={onClose}
    >
      <div
        className="cla-share-modal"
        onClick={(e) => e.stopPropagation()}
      >
        {/* ── Header ───────────────────────────────────────────── */}
        <div className="cla-share-head">
          <div className="cla-share-title">
            <Share2 size={16} aria-hidden="true" />
            <span>Share conversation</span>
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

        {/* ── Preview ─────────────────────────────────────────── */}
        <div className="cla-conv-share-preview">
          <div className="cla-conv-share-preview-eyebrow">Conversation</div>
          <div
            className="cla-conv-share-preview-title"
            title={conversationTitle}
          >
            {conversationTitle || '(untitled thread)'}
          </div>
          {conversationSubtitle ? (
            <div className="cla-conv-share-preview-sub">
              {conversationSubtitle}
            </div>
          ) : null}
        </div>

        {/* ── Tabs ────────────────────────────────────────────── */}
        <div className="cla-share-tabs" role="tablist" aria-label="Share options">
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'teammate'}
            className={`cla-share-tab ${tab === 'teammate' ? 'is-active' : ''}`}
            onClick={() => setTab('teammate')}
          >
            <Send size={13} /> Send to teammate
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'link'}
            className={`cla-share-tab ${tab === 'link' ? 'is-active' : ''}`}
            onClick={() => setTab('link')}
            disabled={!linkAvailable}
            title={
              !linkAvailable
                ? 'Need at least one analyst response to share publicly.'
                : undefined
            }
          >
            <LinkIcon size={13} /> Get link
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'pdf'}
            className={`cla-share-tab ${tab === 'pdf' ? 'is-active' : ''}`}
            onClick={() => setTab('pdf')}
            disabled={!pdfAvailable}
            title={
              !pdfAvailable
                ? 'Need at least one analyst response to export.'
                : undefined
            }
          >
            <Download size={13} /> Download PDF
          </button>
        </div>

        <div className="cla-share-body">
          {/* ───── TEAMMATE TAB ───── */}
          {tab === 'teammate' ? (
            <div role="tabpanel" aria-label="Send to teammate">
              {teammateSuccess ? (
                <div className="cla-conv-share-success" role="status">
                  <Check size={14} aria-hidden="true" />
                  <span>
                    Shared with {selectedUsers.length}{' '}
                    teammate{selectedUsers.length === 1 ? '' : 's'}.
                  </span>
                </div>
              ) : (
                <>
                  {teammateError ? (
                    <div className="cla-share-error" role="alert">
                      <AlertCircle size={13} aria-hidden="true" />
                      <span>{teammateError}</span>
                    </div>
                  ) : null}

                  {selectedUsers.length > 0 ? (
                    <div className="cla-conv-share-recipients">
                      <div className="cla-conv-share-recipients-eyebrow">
                        <Users size={11} aria-hidden="true" />
                        Recipients ({selectedUsers.length})
                      </div>
                      <div className="cla-conv-share-recipients-chips">
                        {selectedUsers.map((user) => (
                          <span
                            key={user.id}
                            className="cla-conv-share-chip"
                            data-testid={`recipient-chip-${user.id}`}
                          >
                            <span className="cla-conv-share-chip-avatar">
                              {initial(user)}
                            </span>
                            <span className="cla-conv-share-chip-name">
                              {user.full_name || user.email}
                            </span>
                            <button
                              type="button"
                              className="cla-conv-share-chip-remove"
                              onClick={() => handleRemoveUser(user.id)}
                              aria-label={`Remove ${user.full_name || user.email}`}
                            >
                              <X size={10} />
                            </button>
                          </span>
                        ))}
                      </div>
                    </div>
                  ) : null}

                  <div className="cla-conv-share-search">
                    <Search
                      size={13}
                      className="cla-conv-share-search-icon"
                      aria-hidden="true"
                    />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search by name or email"
                      className="cla-conv-share-search-input"
                      aria-label="Search team members"
                    />
                    {isSearching ? (
                      <Loader2
                        size={13}
                        className="cla-conv-share-search-spin"
                        aria-hidden="true"
                      />
                    ) : null}
                  </div>

                  {isSearching && availableResults.length === 0 ? (
                    <div className="cla-share-loading">
                      <Loader2
                        size={12}
                        className="cla-conv-share-search-spin"
                        aria-hidden="true"
                      />
                      Loading teammates…
                    </div>
                  ) : availableResults.length === 0 ? (
                    <div className="cla-share-empty">
                      {searchQuery.trim()
                        ? 'No teammates match that search.'
                        : 'No teammates available to share with.'}
                    </div>
                  ) : (
                    <ul
                      className="cla-conv-share-result-list"
                      role="listbox"
                    >
                      {availableResults.map((user) => (
                        <li key={user.id}>
                          <button
                            type="button"
                            className="cla-conv-share-result-row"
                            onClick={() => handleSelectUser(user)}
                          >
                            <span className="cla-conv-share-avatar">
                              {initial(user)}
                            </span>
                            <span className="cla-conv-share-result-body">
                              <span className="cla-conv-share-result-name">
                                {user.full_name || user.email}
                              </span>
                              {user.full_name ? (
                                <span className="cla-conv-share-result-email">
                                  {user.email}
                                </span>
                              ) : null}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </div>
          ) : null}

          {/* ───── LINK TAB ───── */}
          {tab === 'link' ? (
            <div role="tabpanel" aria-label="Get share link">
              <p className="cla-share-hint">
                Anyone with the link can view this conversation. No login
                required. Revoke any time.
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
                  disabled={creating || anchorMessageId == null}
                  data-testid="share-generate-link"
                >
                  {creating ? (
                    <>
                      <Loader2
                        size={13}
                        className="cla-conv-share-search-spin"
                      />{' '}
                      Generating…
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
                  <Loader2
                    size={14}
                    className="cla-conv-share-search-spin"
                  />{' '}
                  Loading links…
                </div>
              ) : links && links.length > 0 ? (
                <ul
                  className="cla-share-link-list"
                  data-testid="share-link-list"
                >
                  {links.map((link) => {
                    const isRevoked = !!link.revoked_at
                    const tokenTail = link.share_token.slice(-8)
                    return (
                      <li
                        key={link.id}
                        className={`cla-share-link-row${
                          isRevoked ? ' is-revoked' : ''
                        }`}
                      >
                        <div className="cla-share-link-meta">
                          <code className="cla-share-link-token">
                            …{tokenTail}
                          </code>
                          <span className="cla-share-link-expiry">
                            {formatExpiry(link)}
                          </span>
                          <span className="cla-share-link-views">
                            {link.view_count} view
                            {link.view_count === 1 ? '' : 's'}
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
          ) : null}

          {/* ───── PDF TAB ───── */}
          {tab === 'pdf' ? (
            <div role="tabpanel" aria-label="Download PDF">
              <p className="cla-share-hint">
                Generates a multi-page PDF of every analyst response in
                this conversation. Attach to email or drop into a deck.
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
                  disabled={pdfBuilding || !pdfAvailable}
                  data-testid="share-download-pdf"
                >
                  {pdfBuilding ? (
                    <>
                      <Loader2
                        size={13}
                        className="cla-conv-share-search-spin"
                      />{' '}
                      Building…
                    </>
                  ) : (
                    <>
                      <Download size={13} /> Download PDF
                    </>
                  )}
                </button>
              </div>
            </div>
          ) : null}
        </div>

        {/* ── Footer only for the teammate tab (matches v1 UX) ── */}
        {tab === 'teammate' && !teammateSuccess ? (
          <div className="cla-conv-share-foot">
            <button
              type="button"
              className="cla-actbtn"
              onClick={onClose}
              disabled={isSharing}
            >
              Cancel
            </button>
            <button
              type="button"
              className="cla-actbtn cla-actbtn-primary"
              onClick={handleShareToTeammates}
              disabled={selectedUsers.length === 0 || isSharing}
              data-testid="conv-share-submit"
            >
              {isSharing ? (
                <>
                  <Loader2
                    size={12}
                    className="cla-conv-share-search-spin"
                    aria-hidden="true"
                  />{' '}
                  Sharing…
                </>
              ) : (
                <>
                  <Send size={12} aria-hidden="true" /> Share
                  {selectedUsers.length > 0
                    ? ` with ${selectedUsers.length}`
                    : ''}
                </>
              )}
            </button>
          </div>
        ) : null}
      </div>
    </div>
  )

  if (typeof document === 'undefined') return modal
  return createPortal(modal, document.body)
}

export default ShareConversationModal
