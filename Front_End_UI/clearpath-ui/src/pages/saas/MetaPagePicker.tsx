import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { saasApi } from '../../services/saasApi'
import { FONT } from '../../lib/clarion-tokens'
import { consumeMetaOAuthReturn } from '../../lib/metaOAuthReturn'
import { AuthLockup } from '../../components/auth/AuthLockup'
import { Btn } from '../../components/auth/AuthPrimitives'
import {
  CheckCircle2,
  Loader2,
  AlertCircle,
  ArrowLeft,
  CheckSquare,
  Square,
  Globe,
  Unplug,
} from 'lucide-react'

interface MetaPage {
  id: string
  name: string
  has_leadgen_forms: boolean
  is_selected: boolean
  is_subscribed: boolean
  leads_count: number
}

// ============================================================
// Preview-mode mock data (?preview=1). Used by /dev/preview/*
// to inspect the redesign without running through OAuth.
// ============================================================
const MOCK_META_PAGES: MetaPage[] = [
  // Already-subscribed pages (top section)
  { id: 'pg_1234567890', name: 'ClearPath Behavioral Health', has_leadgen_forms: true, is_selected: false, is_subscribed: true, leads_count: 287 },
  { id: 'pg_2345678901', name: 'Flagler Detox Center',         has_leadgen_forms: true, is_selected: false, is_subscribed: true, leads_count: 142 },
  // Available pages (bottom section)
  { id: 'pg_4815162342', name: 'ClearPath · Outpatient Programs', has_leadgen_forms: true,  is_selected: false, is_subscribed: false, leads_count: 0 },
  { id: 'pg_7188491234', name: 'ClearPath · Telehealth',          has_leadgen_forms: true,  is_selected: false, is_subscribed: false, leads_count: 0 },
  { id: 'pg_5503291234', name: 'Flagler · Aftercare Resources',   has_leadgen_forms: true,  is_selected: false, is_subscribed: false, leads_count: 0 },
  { id: 'pg_6603305678', name: 'ClearPath · Family Resources',    has_leadgen_forms: false, is_selected: false, is_subscribed: false, leads_count: 0 },
  { id: 'pg_9921007890', name: 'Legacy Brand Page',               has_leadgen_forms: false, is_selected: false, is_subscribed: false, leads_count: 0 },
]

/* ============================================================
 * Local visual primitives — Clarion design-system tokens.
 * Kept inline (not exported) so this page remains a single-file
 * port. The page never bypasses the auth Btn for primary/skip
 * actions; small helpers below are visual-only chrome.
 * ============================================================ */

const PAGE_WRAP: React.CSSProperties = {
  minHeight: '100vh',
  background: 'var(--canvas)',
  color: 'var(--ink)',
  fontFamily: FONT.sans,
}

const INNER_WRAP: React.CSSProperties = {
  maxWidth: 880,
  margin: '0 auto',
  padding: '32px 40px',
}

const EYEBROW_STYLE: React.CSSProperties = {
  fontFamily: FONT.mono,
  fontSize: 11,
  letterSpacing: '0.20em',
  textTransform: 'uppercase',
  color: 'var(--ink-mute)',
}

const HEADLINE_STYLE: React.CSSProperties = {
  fontSize: 'clamp(22px, 2.2vw, 32px)',
  fontWeight: 700,
  color: 'var(--ink)',
  letterSpacing: '-0.02em',
  margin: 0,
}

const SUBTITLE_STYLE: React.CSSProperties = {
  color: 'var(--ink-soft)',
  fontSize: 14,
  lineHeight: 1.5,
  margin: '8px 0 0 0',
}

const SECTION_EYEBROW: React.CSSProperties = {
  fontFamily: FONT.mono,
  fontSize: 10.5,
  fontWeight: 700,
  letterSpacing: '0.20em',
  textTransform: 'uppercase',
  color: 'var(--ink-mute)',
}

const HAIRLINE_DIVIDER: React.CSSProperties = {
  height: 1,
  background: 'var(--hairline)',
  border: 'none',
  margin: '8px 0 16px 0',
}

const PAGE_ID_STYLE: React.CSSProperties = {
  fontFamily: FONT.mono,
  fontSize: 11,
  color: 'var(--ink-mute)',
}

interface RowStyleArgs {
  selected: boolean
  subscribed: boolean
  disabled: boolean
}

function rowStyle({ selected, subscribed, disabled }: RowStyleArgs): React.CSSProperties {
  return {
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 16,
    padding: 12,
    borderRadius: 10,
    background: subscribed
      ? 'var(--accent-soft)'
      : selected
        ? 'var(--accent-soft)'
        : 'var(--surface-2)',
    border: `1px solid ${selected || subscribed ? 'var(--accent-line)' : 'var(--hairline)'}`,
    cursor: disabled ? 'not-allowed' : subscribed ? 'default' : 'pointer',
    opacity: disabled ? 0.4 : 1,
    transition: 'border-color 160ms ease, background 160ms ease',
  }
}

function Pill({
  bg,
  ink,
  children,
}: {
  bg: string
  ink: string
  children: React.ReactNode
}) {
  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        padding: '3px 8px',
        borderRadius: 999,
        fontFamily: FONT.sans,
        fontSize: 11,
        fontWeight: 600,
        letterSpacing: '0.01em',
        background: bg,
        color: ink,
        whiteSpace: 'nowrap',
      }}
    >
      {children}
    </span>
  )
}

export const MetaPagePicker = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [pages, setPages] = useState<MetaPage[]>([])
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [disconnecting, setDisconnecting] = useState<string | null>(null)
  const [results, setResults] = useState<Array<{
    page_id: string
    page_name: string
    is_subscribed: boolean
    subscription_error: string | null
  }> | null>(null)

  const connectionId = searchParams.get('connection_id') || undefined

  useEffect(() => {
    loadPages()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const loadPages = async () => {
    // ?preview=1 — render with mock data (no auth, no network). Used by
    // the dev preview routes so the redesign can be inspected without
    // running through OAuth.
    if (searchParams.get('preview') === '1') {
      setPages(MOCK_META_PAGES)
      setSelectedIds(new Set(['pg_4815162342']))
      setLoading(false)
      return
    }
    try {
      setError(null)
      const data = await saasApi.getMetaPages(connectionId)
      setPages(data.pages)
      // Only pre-select pages that aren't already connected
      const preSelected = data.pages
        .filter((p: MetaPage) => p.is_selected && !p.is_subscribed)
        .map((p: MetaPage) => p.id)
      if (preSelected.length > 0) {
        setSelectedIds(new Set(preSelected))
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load pages'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  const togglePage = (id: string) => {
    // Don't allow toggling already-connected pages (use disconnect instead)
    const page = pages.find((p) => p.id === id)
    if (page?.is_subscribed) return
    if (page && !page.has_leadgen_forms) return

    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  const unconnectedPages = pages.filter((p) => !p.is_subscribed)
  const connectedPages = pages.filter((p) => p.is_subscribed)
  const pagesWithForms = unconnectedPages.filter((p) => p.has_leadgen_forms)

  const toggleAll = () => {
    if (selectedIds.size === pagesWithForms.length) {
      setSelectedIds(new Set())
    } else {
      setSelectedIds(new Set(pagesWithForms.map((p) => p.id)))
    }
  }

  const handleSelectPages = async () => {
    if (selectedIds.size === 0) return

    setSaving(true)
    setError(null)

    try {
      const data = await saasApi.selectMetaPages(Array.from(selectedIds), connectionId)
      setResults(data.pages)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to connect pages'
      setError(message)
      setSaving(false)
    }
  }

  const handleDisconnect = async (pageId: string) => {
    setDisconnecting(pageId)
    setError(null)
    try {
      await saasApi.disconnectMetaPage(pageId)
      // Reload pages to reflect the change
      await loadPages()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to disconnect page')
    } finally {
      setDisconnecting(null)
    }
  }

  /* ── Loading ─────────────────────────────────────────── */
  if (loading) {
    return (
      <div style={{ ...PAGE_WRAP, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ textAlign: 'center' }}>
          <Loader2
            className="animate-spin"
            style={{ width: 40, height: 40, color: 'var(--accent)', margin: '0 auto 12px' }}
          />
          <p style={{ color: 'var(--ink-soft)', fontFamily: FONT.sans, fontSize: 14 }}>
            Loading your Facebook Pages...
          </p>
        </div>
      </div>
    )
  }

  /* ── Results screen (post-save) ─────────────────────── */
  if (results) {
    const subscribed = results.filter((r) => r.is_subscribed).length
    const failed = results.filter((r) => !r.is_subscribed).length

    return (
      <div style={PAGE_WRAP}>
        <div style={INNER_WRAP}>
          <div style={{ marginBottom: 24 }}>
            <AuthLockup size="sm" ink="var(--ink)" taglineScale={0} />
          </div>

          <div style={{ marginBottom: 8, ...EYEBROW_STYLE }}>STEP 4 · PAGES</div>
          <h1 style={HEADLINE_STYLE}>Pages connected</h1>
          <p style={SUBTITLE_STYLE}>
            {subscribed} page{subscribed !== 1 ? 's' : ''} connected for lead retrieval
            {failed > 0 && `, ${failed} failed`}.
          </p>

          <div style={{ marginTop: 32 }}>
            <div style={SECTION_EYEBROW}>RESULT · {results.length}</div>
            <hr style={HAIRLINE_DIVIDER} />

            <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 24 }}>
              {results.map((r) => (
                <div
                  key={r.page_id}
                  style={rowStyle({
                    selected: false,
                    subscribed: r.is_subscribed,
                    disabled: false,
                  })}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
                    <Globe
                      style={{
                        width: 18,
                        height: 18,
                        color: r.is_subscribed ? 'var(--accent)' : 'var(--ink-mute)',
                        flexShrink: 0,
                      }}
                    />
                    <span
                      style={{
                        color: 'var(--ink)',
                        fontWeight: 600,
                        fontSize: 14,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                    >
                      {r.page_name}
                    </span>
                  </div>
                  {r.is_subscribed ? (
                    <Pill bg="rgba(0,195,180,0.14)" ink="var(--accent)">
                      Subscribed
                    </Pill>
                  ) : (
                    <div style={{ textAlign: 'right' }}>
                      <Pill bg="rgba(255,71,137,0.10)" ink="var(--crit)">
                        Failed
                      </Pill>
                      {r.subscription_error && (
                        <p
                          style={{
                            fontSize: 11,
                            color: 'var(--crit)',
                            marginTop: 4,
                            margin: '4px 0 0 0',
                          }}
                        >
                          {r.subscription_error}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>

            {subscribed > 0 && (
              <div
                style={{
                  marginBottom: 24,
                  padding: 16,
                  background: 'var(--accent-soft)',
                  border: '1px solid var(--accent-line)',
                  borderRadius: 10,
                  display: 'flex',
                  alignItems: 'flex-start',
                  gap: 12,
                }}
              >
                <Loader2
                  className="animate-spin"
                  style={{ width: 18, height: 18, color: 'var(--accent)', flexShrink: 0, marginTop: 2 }}
                />
                <div>
                  <p style={{ color: 'var(--ink)', fontWeight: 600, fontSize: 13, margin: 0 }}>
                    Importing historical leads
                  </p>
                  <p style={{ color: 'var(--ink-soft)', fontSize: 12, margin: '4px 0 0 0', lineHeight: 1.5 }}>
                    We're fetching existing leads from your connected pages. This may take a few
                    minutes — leads will appear on the Leads page as they are imported.
                  </p>
                </div>
              </div>
            )}

            <div style={{ display: 'flex', gap: 12 }}>
              <Btn kind="secondary" onClick={() => navigate(consumeMetaOAuthReturn(true))}>
                Back to Connections
              </Btn>
              <Btn
                kind="primary"
                iconRight="arrow-right"
                onClick={() => navigate(consumeMetaOAuthReturn(true, '/saas/meta?tab=leads?just_connected=true'))}
              >
                View Leads
              </Btn>
            </div>
          </div>
        </div>
      </div>
    )
  }

  const allSelected = pagesWithForms.length > 0 && selectedIds.size === pagesWithForms.length

  /* ── Main picker ────────────────────────────────────── */
  return (
    <div style={PAGE_WRAP}>
      <div style={INNER_WRAP}>
        {/* Brand row + back link */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            marginBottom: 24,
          }}
        >
          <AuthLockup size="sm" ink="var(--ink)" taglineScale={0} />
          <button
            onClick={() => navigate(consumeMetaOAuthReturn(true))}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontFamily: FONT.sans,
              fontSize: 13,
              color: 'var(--ink-soft)',
              background: 'transparent',
              border: 'none',
              cursor: 'pointer',
              padding: 4,
              transition: 'color 160ms ease',
            }}
            onMouseEnter={(e) => {
              ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--ink)'
            }}
            onMouseLeave={(e) => {
              ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--ink-soft)'
            }}
          >
            <ArrowLeft style={{ width: 14, height: 14 }} />
            Back to Connections
          </button>
        </div>

        {/* Headline block */}
        <div style={{ marginBottom: 8, ...EYEBROW_STYLE }}>STEP 4 · PAGES</div>
        <h1 style={HEADLINE_STYLE}>Pick your Meta pages</h1>
        <p style={SUBTITLE_STYLE}>
          Connect or disconnect Facebook Pages for lead form submissions. Only pages that host lead
          forms can be subscribed.
        </p>

        {/* Error banner */}
        {error && (
          <div
            role="alert"
            style={{
              marginTop: 24,
              padding: 16,
              background: 'rgba(255,71,137,0.10)',
              border: '1px solid var(--crit-line)',
              borderRadius: 10,
              display: 'flex',
              alignItems: 'flex-start',
              gap: 12,
            }}
          >
            <AlertCircle
              style={{ width: 18, height: 18, color: 'var(--crit)', flexShrink: 0, marginTop: 2 }}
            />
            <div>
              <p style={{ color: 'var(--crit)', fontWeight: 600, fontSize: 13, margin: 0 }}>Error</p>
              <p style={{ color: 'var(--ink-soft)', fontSize: 12, margin: '4px 0 0 0', lineHeight: 1.5 }}>
                {error}
              </p>
            </div>
          </div>
        )}

        {/* Empty state */}
        {pages.length === 0 ? (
          <div
            style={{
              marginTop: 32,
              padding: 32,
              textAlign: 'center',
              background: 'var(--surface)',
              border: '1px solid var(--hairline)',
              borderRadius: 14,
            }}
          >
            <AlertCircle
              style={{ width: 40, height: 40, color: 'var(--ink-mute)', margin: '0 auto 16px' }}
            />
            <h3
              style={{
                fontSize: 16,
                fontWeight: 600,
                color: 'var(--ink)',
                margin: '0 0 8px 0',
              }}
            >
              No Pages Found
            </h3>
            <p
              style={{
                color: 'var(--ink-soft)',
                fontSize: 13,
                lineHeight: 1.5,
                margin: '0 0 24px 0',
              }}
            >
              No Facebook Pages found for your account. Make sure you manage at least one Page with
              lead forms.
            </p>
            <Btn kind="secondary" onClick={() => navigate(consumeMetaOAuthReturn(true))}>
              Back to Connections
            </Btn>
          </div>
        ) : (
          <>
            {/* Connected Pages Section */}
            {connectedPages.length > 0 && (
              <section style={{ marginTop: 32 }}>
                <div style={SECTION_EYEBROW}>CONNECTED · {connectedPages.length}</div>
                <hr style={HAIRLINE_DIVIDER} />

                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  {connectedPages.map((page) => (
                    <div
                      key={page.id}
                      style={rowStyle({
                        selected: false,
                        subscribed: true,
                        disabled: false,
                      })}
                    >
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 12,
                          minWidth: 0,
                          flex: 1,
                        }}
                      >
                        <div
                          style={{
                            width: 36,
                            height: 36,
                            borderRadius: 8,
                            background: 'rgba(0,195,180,0.14)',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            flexShrink: 0,
                          }}
                        >
                          <Globe style={{ width: 18, height: 18, color: 'var(--accent)' }} />
                        </div>
                        <div style={{ minWidth: 0 }}>
                          <div
                            style={{
                              color: 'var(--ink)',
                              fontWeight: 600,
                              fontSize: 14,
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                              whiteSpace: 'nowrap',
                            }}
                          >
                            {page.name}
                          </div>
                          <div style={PAGE_ID_STYLE}>ID: {page.id}</div>
                        </div>
                      </div>

                      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                        {page.has_leadgen_forms && (
                          <Pill bg="rgba(0,195,180,0.14)" ink="var(--accent)">
                            Has Lead Forms
                          </Pill>
                        )}
                        <Pill bg="rgba(0,195,180,0.14)" ink="var(--accent)">
                          <CheckCircle2 style={{ width: 12, height: 12 }} />
                          Connected
                        </Pill>
                        {page.leads_count > 0 && (
                          <span style={{ fontSize: 11, color: 'var(--ink-mute)' }}>
                            {page.leads_count} leads
                          </span>
                        )}
                        <button
                          onClick={() => handleDisconnect(page.id)}
                          disabled={disconnecting === page.id}
                          aria-label={`Disconnect ${page.name}`}
                          title="Disconnect page"
                          style={{
                            padding: 6,
                            borderRadius: 8,
                            background: 'transparent',
                            border: 'none',
                            color: 'var(--ink-mute)',
                            cursor: disconnecting === page.id ? 'wait' : 'pointer',
                            display: 'inline-flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            transition: 'color 160ms ease, background 160ms ease',
                          }}
                          onMouseEnter={(e) => {
                            ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--crit)'
                            ;(e.currentTarget as HTMLButtonElement).style.background =
                              'rgba(255,71,137,0.10)'
                          }}
                          onMouseLeave={(e) => {
                            ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--ink-mute)'
                            ;(e.currentTarget as HTMLButtonElement).style.background = 'transparent'
                          }}
                        >
                          {disconnecting === page.id ? (
                            <Loader2 className="animate-spin" style={{ width: 16, height: 16 }} />
                          ) : (
                            <Unplug style={{ width: 16, height: 16 }} />
                          )}
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              </section>
            )}

            {/* Available Pages Section */}
            {unconnectedPages.length > 0 && (
              <section style={{ marginTop: 32 }}>
                <div style={SECTION_EYEBROW}>AVAILABLE · {unconnectedPages.length}</div>
                <hr style={HAIRLINE_DIVIDER} />

                {/* Select All */}
                {pagesWithForms.length > 1 && (
                  <div
                    style={{
                      marginBottom: 12,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                    }}
                  >
                    <button
                      onClick={toggleAll}
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 8,
                        padding: '6px 10px',
                        borderRadius: 8,
                        fontFamily: FONT.sans,
                        fontSize: 13,
                        fontWeight: 600,
                        color: 'var(--ink-soft)',
                        background: 'transparent',
                        border: '1px solid var(--hairline)',
                        cursor: 'pointer',
                        transition: 'color 160ms ease, border-color 160ms ease',
                      }}
                      onMouseEnter={(e) => {
                        ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--ink)'
                        ;(e.currentTarget as HTMLButtonElement).style.borderColor =
                          'var(--accent-line)'
                      }}
                      onMouseLeave={(e) => {
                        ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--ink-soft)'
                        ;(e.currentTarget as HTMLButtonElement).style.borderColor = 'var(--hairline)'
                      }}
                    >
                      {allSelected ? (
                        <CheckSquare style={{ width: 14, height: 14, color: 'var(--accent)' }} />
                      ) : (
                        <Square style={{ width: 14, height: 14, color: 'var(--ink-mute)' }} />
                      )}
                      {allSelected ? 'Deselect All' : 'Select All with Forms'}
                    </button>
                    <span style={{ fontSize: 13, color: 'var(--ink-mute)' }}>
                      {selectedIds.size} selected
                    </span>
                  </div>
                )}

                {/* Page list */}
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 24 }}>
                  {unconnectedPages.map((page) => {
                    const isSelected = selectedIds.has(page.id)
                    const disabled = !page.has_leadgen_forms
                    return (
                      <div
                        key={page.id}
                        role="button"
                        tabIndex={disabled ? -1 : 0}
                        aria-pressed={isSelected}
                        aria-disabled={disabled}
                        onClick={() => togglePage(page.id)}
                        onKeyDown={(e) => {
                          if (disabled) return
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault()
                            togglePage(page.id)
                          }
                        }}
                        style={rowStyle({
                          selected: isSelected,
                          subscribed: false,
                          disabled,
                        })}
                        onMouseEnter={(e) => {
                          if (disabled || isSelected) return
                          ;(e.currentTarget as HTMLDivElement).style.borderColor =
                            'var(--accent-line)'
                        }}
                        onMouseLeave={(e) => {
                          if (disabled || isSelected) return
                          ;(e.currentTarget as HTMLDivElement).style.borderColor = 'var(--hairline)'
                        }}
                      >
                        <div
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: 12,
                            minWidth: 0,
                            flex: 1,
                          }}
                        >
                          <div
                            style={{
                              width: 36,
                              height: 36,
                              borderRadius: 8,
                              background: isSelected ? 'rgba(0,195,180,0.14)' : 'var(--surface)',
                              border: isSelected
                                ? '1px solid var(--accent-line)'
                                : '1px solid var(--hairline)',
                              display: 'flex',
                              alignItems: 'center',
                              justifyContent: 'center',
                              flexShrink: 0,
                            }}
                          >
                            {isSelected ? (
                              <CheckCircle2
                                style={{ width: 18, height: 18, color: 'var(--accent)' }}
                              />
                            ) : (
                              <Globe
                                style={{ width: 18, height: 18, color: 'var(--ink-soft)' }}
                              />
                            )}
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div
                              style={{
                                color: 'var(--ink)',
                                fontWeight: 600,
                                fontSize: 14,
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                                whiteSpace: 'nowrap',
                              }}
                            >
                              {page.name}
                            </div>
                            <div style={PAGE_ID_STYLE}>ID: {page.id}</div>
                          </div>
                        </div>

                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          {page.has_leadgen_forms ? (
                            <Pill bg="rgba(0,195,180,0.14)" ink="var(--accent)">
                              Has Lead Forms
                            </Pill>
                          ) : (
                            <Pill bg="rgba(255,71,137,0.10)" ink="var(--crit)">
                              No leadgen forms
                            </Pill>
                          )}
                        </div>
                      </div>
                    )
                  })}
                </div>

                {/* Action Bar */}
                <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end' }}>
                  <Btn kind="secondary" onClick={() => navigate(consumeMetaOAuthReturn(true))}>
                    {connectedPages.length > 0 ? 'Back' : 'Skip for now'}
                  </Btn>
                  <Btn
                    kind="primary"
                    iconRight="arrow-right"
                    onClick={handleSelectPages}
                  >
                    {saving
                      ? 'Saving...'
                      : selectedIds.size === 0
                        ? 'Save'
                        : `Connect ${selectedIds.size} Page${selectedIds.size !== 1 ? 's' : ''}`}
                  </Btn>
                </div>
              </section>
            )}

            {/* All pages already connected */}
            {unconnectedPages.length === 0 && connectedPages.length > 0 && (
              <div style={{ textAlign: 'center', padding: '24px 0' }}>
                <p
                  style={{
                    color: 'var(--ink-soft)',
                    fontSize: 13,
                    margin: '0 0 16px 0',
                  }}
                >
                  All available pages are connected.
                </p>
                <Btn
                  kind="primary"
                  iconRight="arrow-right"
                  onClick={() => navigate(consumeMetaOAuthReturn(true))}
                >
                  Back to Connections
                </Btn>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
