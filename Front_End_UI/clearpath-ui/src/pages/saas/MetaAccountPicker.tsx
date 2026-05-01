import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { saasApi } from '../../services/saasApi'
import type { MetaAdAccount, MetaBusiness } from '../../services/saasApi'
import { FONT, ROLE } from '../../lib/clarion-tokens'
import { consumeMetaOAuthReturn } from '../../lib/metaOAuthReturn'
import { AuthLockup } from '../../components/auth/AuthLockup'
import { Btn } from '../../components/auth/AuthPrimitives'
import { useAuthCompact } from '../../components/auth/AuthFrame'
import {
  CheckCircle2,
  Building2,
  Loader2,
  AlertCircle,
  ArrowRight,
  CheckSquare,
  Square,
} from 'lucide-react'

/* ============================================================
 * ClarionLabs · Meta Ad-Account Picker (post-OAuth bounce)
 * ------------------------------------------------------------
 * Visual harmonization to the Clarion design system. Behavior,
 * API surface, and routing are unchanged from the legacy Tailwind
 * version — see git history for the prior skin.
 *
 * Tokens come from `var(--canvas|surface|surface-2|ink|...)` so
 * the page auto-flips with `body.mode-dark/.mode-light`.
 * ============================================================ */

const STATUS_BADGE_OK: React.CSSProperties = {
  background: 'rgba(0, 195, 180, 0.14)',
  color: 'var(--accent)',
  border: '1px solid var(--accent-line)',
}
const STATUS_BADGE_BAD: React.CSSProperties = {
  background: 'rgba(255, 71, 137, 0.10)',
  color: 'var(--accent-2)',
  border: '1px solid var(--accent-2-line)',
}

const ID_TEXT: React.CSSProperties = {
  fontFamily: FONT.mono,
  fontSize: 11,
  color: 'var(--ink-mute)',
}

// ============================================================
// Preview-mode mock data (?preview=1). Used by /dev/preview/*
// to inspect the redesign without running through OAuth.
// ============================================================
const MOCK_META_BUSINESSES: MetaBusiness[] = [
  { id: 'biz_4815162342', name: 'ClearPath Behavioral Health', accounts_count: 3 },
  { id: 'biz_7188491234', name: 'Flagler Group Holdings', accounts_count: 2 },
]
const MOCK_META_ACCOUNTS: MetaAdAccount[] = [
  // ClearPath Behavioral Health
  { id: 'act_330114003456789', name: 'ClearPath · Brand Search', business_id: 'biz_4815162342', business_name: 'ClearPath Behavioral Health', currency: 'USD', status: 'active', is_selected: true },
  { id: 'act_330114007654321', name: 'ClearPath · Lead Gen', business_id: 'biz_4815162342', business_name: 'ClearPath Behavioral Health', currency: 'USD', status: 'active', is_selected: true },
  { id: 'act_330114009876543', name: 'ClearPath · Awareness Q4', business_id: 'biz_4815162342', business_name: 'ClearPath Behavioral Health', currency: 'USD', status: 'inactive', is_selected: false },
  // Flagler Group Holdings
  { id: 'act_550229001234567', name: 'Flagler · Detox Acquisition', business_id: 'biz_7188491234', business_name: 'Flagler Group Holdings', currency: 'USD', status: 'active', is_selected: false },
  { id: 'act_550229003456789', name: 'Flagler · Outpatient Programs', business_id: 'biz_7188491234', business_name: 'Flagler Group Holdings', currency: 'USD', status: 'active', is_selected: false },
  // Standalone (no Business Manager)
  { id: 'act_660330005678901', name: 'Personal Test Account', business_id: null, currency: 'USD', status: 'active', is_selected: false },
  { id: 'act_660330007890123', name: 'Legacy Campaign Sandbox', business_id: null, currency: 'USD', status: 'inactive', is_selected: false },
]

export const MetaAccountPicker = () => {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [accounts, setAccounts] = useState<MetaAdAccount[]>([])
  const [businesses, setBusinesses] = useState<MetaBusiness[]>([])
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const compact = useAuthCompact()

  const isNewConnection = searchParams.get('connected') === 'true'
  const accountCount = searchParams.get('count')
  const connectionId = searchParams.get('connection_id') || undefined

  useEffect(() => {
    loadAccounts()
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const loadAccounts = async () => {
    // ?preview=1 — render with mock data (no auth, no network). Used by
    // the dev preview routes so the redesign can be inspected without
    // running through OAuth.
    if (searchParams.get('preview') === '1') {
      setAccounts(MOCK_META_ACCOUNTS)
      setBusinesses(MOCK_META_BUSINESSES)
      setSelectedIds(new Set(['act_330114003456789', 'act_330114007654321']))
      setLoading(false)
      return
    }
    try {
      setError(null)
      const data = await saasApi.getMetaAdAccounts(connectionId)
      setAccounts(data.accounts)
      setBusinesses(data.businesses || [])
      // Pre-select active accounts if any were previously selected
      const preSelected = data.accounts
        .filter(a => a.is_selected)
        .map(a => a.id)
      if (preSelected.length > 0) {
        setSelectedIds(new Set(preSelected))
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to load accounts'
      setError(message)
    } finally {
      setLoading(false)
    }
  }

  const toggleAccount = (id: string) => {
    setSelectedIds(prev => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  const activeAccounts = accounts.filter(a => a.status === 'active')

  const toggleAll = () => {
    if (selectedIds.size === activeAccounts.length) {
      setSelectedIds(new Set())
    } else {
      setSelectedIds(new Set(activeAccounts.map(a => a.id)))
    }
  }

  const handleSelectAccounts = async () => {
    if (selectedIds.size === 0) return

    setSaving(true)
    setError(null)

    try {
      await saasApi.selectMetaAdAccounts(Array.from(selectedIds), connectionId)
      // Chain into page selection for lead retrieval
      const params = new URLSearchParams()
      if (connectionId) params.set('connection_id', connectionId)
      navigate(`/saas/meta-pages${params.toString() ? '?' + params.toString() : ''}`)
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to select accounts'
      setError(message)
      setSaving(false)
    }
  }

  /* ------------------------------------------------------------
   * Loading state
   * ------------------------------------------------------------ */
  if (loading) {
    return (
      <div
        style={{
          minHeight: '100vh',
          background: 'var(--canvas)',
          color: 'var(--ink)',
          fontFamily: FONT.sans,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <div style={{ textAlign: 'center' }}>
          <Loader2
            style={{
              width: 44,
              height: 44,
              color: 'var(--accent)',
              margin: '0 auto 16px',
            }}
            className="animate-spin"
          />
          <p style={{ color: 'var(--ink-soft)', fontSize: 14 }}>
            Loading your ad accounts...
          </p>
        </div>
      </div>
    )
  }

  const allSelected = activeAccounts.length > 0 && selectedIds.size === activeAccounts.length

  // Group accounts by Business Manager
  const getAccountsForBusiness = (bmId: string) =>
    accounts.filter(a => a.business_id === bmId)
  const standaloneAccounts = accounts.filter(a => !a.business_id)
  const hasGrouping = businesses.length > 0

  /* ------------------------------------------------------------
   * Account row — selectable card
   * ------------------------------------------------------------ */
  const renderAccountCard = (account: MetaAdAccount) => {
    const isSelected = selectedIds.has(account.id)
    const isActive = account.status === 'active'

    const cardBase: React.CSSProperties = {
      padding: 16,
      borderRadius: 12,
      transition: '160ms ease',
      cursor: isActive ? 'pointer' : 'not-allowed',
      opacity: isActive ? 1 : 0.5,
      background: isSelected ? 'var(--accent-soft)' : 'var(--surface)',
      border: `1px solid ${isSelected ? 'var(--accent-line)' : 'var(--hairline)'}`,
      boxShadow: isSelected ? '0 0 0 1px var(--accent-line) inset' : 'none',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'space-between',
      gap: 12,
    }

    return (
      <div
        key={account.id}
        style={cardBase}
        onClick={() => isActive && toggleAccount(account.id)}
        role="button"
        tabIndex={isActive ? 0 : -1}
        aria-pressed={isSelected}
        onKeyDown={(e) => {
          if (!isActive) return
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault()
            toggleAccount(account.id)
          }
        }}
        onMouseEnter={(e) => {
          if (!isActive || isSelected) return
          ;(e.currentTarget as HTMLDivElement).style.background = 'var(--surface-2)'
        }}
        onMouseLeave={(e) => {
          if (!isActive || isSelected) return
          ;(e.currentTarget as HTMLDivElement).style.background = 'var(--surface)'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 14, minWidth: 0 }}>
          <div
            style={{
              width: 40,
              height: 40,
              borderRadius: 10,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              flexShrink: 0,
              background: isSelected ? 'rgba(0, 195, 180, 0.18)' : 'var(--surface-2)',
              border: `1px solid ${isSelected ? 'var(--accent-line)' : 'var(--hairline)'}`,
            }}
          >
            {isSelected ? (
              <CheckCircle2 style={{ width: 20, height: 20, color: 'var(--accent)' }} />
            ) : (
              <Building2 style={{ width: 20, height: 20, color: 'var(--ink-soft)' }} />
            )}
          </div>
          <div style={{ minWidth: 0 }}>
            <h3
              style={{
                fontFamily: FONT.sans,
                fontWeight: 600,
                fontSize: 14,
                color: 'var(--ink)',
                margin: 0,
                lineHeight: 1.3,
                letterSpacing: '-0.005em',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {account.name}
            </h3>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                marginTop: 4,
              }}
            >
              {account.currency && (
                <span style={{ fontSize: 12, color: 'var(--ink-soft)' }}>
                  {account.currency}
                </span>
              )}
              <span style={ID_TEXT}>ID: {account.id.replace('act_', '')}</span>
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
          <span
            style={{
              padding: '4px 10px',
              borderRadius: 999,
              fontSize: 11,
              fontWeight: 600,
              textTransform: 'capitalize',
              letterSpacing: '0.02em',
              ...(account.status === 'active' ? STATUS_BADGE_OK : STATUS_BADGE_BAD),
            }}
          >
            {account.status}
          </span>
        </div>
      </div>
    )
  }

  /* ------------------------------------------------------------
   * BM section header (Business Manager / Standalone)
   * ------------------------------------------------------------ */
  const renderGroupHeader = (label: string, name: string, count: number, kind: 'bm' | 'standalone') => {
    const tagBg = kind === 'bm' ? 'var(--accent-soft)' : 'rgba(0, 195, 180, 0.08)'
    const tagInk = 'var(--accent)'
    const tagBorder = 'var(--accent-line)'
    return (
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          marginBottom: 12,
          padding: '0 4px',
        }}
      >
        <span
          style={{
            padding: '4px 10px',
            borderRadius: 6,
            fontFamily: FONT.mono,
            fontSize: 11,
            fontWeight: 700,
            letterSpacing: '0.06em',
            textTransform: 'uppercase',
            background: tagBg,
            color: tagInk,
            border: `1px solid ${tagBorder}`,
          }}
        >
          {label}
        </span>
        <span
          style={{
            fontSize: 14,
            fontWeight: 500,
            color: 'var(--ink)',
            letterSpacing: '-0.005em',
          }}
        >
          {name}
        </span>
        <span
          style={{
            marginLeft: 'auto',
            fontSize: 12,
            color: 'var(--ink-mute)',
          }}
        >
          {count} account{count !== 1 ? 's' : ''}
        </span>
      </div>
    )
  }

  /* ------------------------------------------------------------
   * Render
   * ------------------------------------------------------------ */
  const headlineSize = 'clamp(22px, 2.2vw, 32px)'
  const wrapperPadding = compact ? '20px 16px' : '32px 40px'

  return (
    <div
      style={{
        minHeight: '100vh',
        background: 'var(--canvas)',
        color: 'var(--ink)',
        fontFamily: FONT.sans,
      }}
    >
      <div
        style={{
          maxWidth: 880,
          margin: '0 auto',
          padding: wrapperPadding,
          boxSizing: 'border-box',
        }}
      >
        {/* Top brand bar */}
        <div style={{ marginBottom: compact ? 24 : 32 }}>
          <AuthLockup size="sm" ink="var(--ink)" taglineScale={0} />
        </div>

        {/* Header — eyebrow / headline / subtitle */}
        <header
          style={{
            marginBottom: compact ? 24 : 36,
            paddingBottom: compact ? 20 : 28,
            borderBottom: '1px solid var(--hairline)',
          }}
        >
          <div
            style={{
              fontFamily: FONT.mono,
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: '0.20em',
              textTransform: 'uppercase',
              color: 'var(--ink-mute)',
              marginBottom: 12,
            }}
          >
            STEP 3 · CONNECT
          </div>
          <h1
            style={{
              fontFamily: FONT.sans,
              fontSize: headlineSize,
              fontWeight: 700,
              letterSpacing: '-0.025em',
              color: 'var(--ink)',
              margin: 0,
              lineHeight: 1.1,
            }}
          >
            Choose your Meta Ads accounts
          </h1>
          <p
            style={{
              marginTop: 12,
              fontSize: 15,
              lineHeight: 1.5,
              color: 'var(--ink-soft)',
              maxWidth: 640,
            }}
          >
            {isNewConnection
              ? `Found ${accountCount || accounts.length} ad account${accounts.length !== 1 ? 's' : ''}. Pick the ones you want ClarionLabs to sync — you can change this later in connection settings.`
              : 'Pick the Meta ad accounts you want ClarionLabs to sync. You can revisit this list anytime from connection settings.'}
          </p>
        </header>

        {/* Error Alert */}
        {error && (
          <div
            style={{
              marginBottom: 24,
              padding: 16,
              borderRadius: 12,
              background: 'rgba(255, 71, 137, 0.08)',
              border: '1px solid var(--accent-2-line)',
              display: 'flex',
              alignItems: 'flex-start',
              gap: 12,
            }}
          >
            <AlertCircle
              style={{
                width: 20,
                height: 20,
                color: 'var(--accent-2)',
                flexShrink: 0,
                marginTop: 2,
              }}
            />
            <div>
              <p style={{ color: 'var(--accent-2)', fontWeight: 600, margin: 0, fontSize: 14 }}>
                Error
              </p>
              <p style={{ color: 'var(--ink-soft)', fontSize: 13, marginTop: 4, marginBottom: 0 }}>
                {error}
              </p>
            </div>
          </div>
        )}

        {accounts.length === 0 ? (
          <div
            style={{
              padding: 32,
              textAlign: 'center',
              borderRadius: 16,
              background: 'var(--surface)',
              border: '1px solid var(--hairline)',
            }}
          >
            <AlertCircle
              style={{
                width: 44,
                height: 44,
                color: 'var(--accent-2)',
                margin: '0 auto 16px',
              }}
            />
            <h3
              style={{
                fontSize: 18,
                fontWeight: 600,
                color: 'var(--ink)',
                margin: 0,
                marginBottom: 8,
                letterSpacing: '-0.01em',
              }}
            >
              No Ad Accounts Found
            </h3>
            <p
              style={{
                color: 'var(--ink-soft)',
                fontSize: 14,
                lineHeight: 1.5,
                margin: 0,
                marginBottom: 24,
              }}
            >
              We couldn't find any active ad accounts connected to your Meta account.
              Make sure you have access to at least one ad account.
            </p>
            <Btn kind="secondary" onClick={() => navigate(consumeMetaOAuthReturn(true))}>
              Back to Connections
            </Btn>
          </div>
        ) : (
          <>
            {/* Select All */}
            {activeAccounts.length > 1 && (
              <div
                style={{
                  marginBottom: 16,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                }}
              >
                <button
                  onClick={toggleAll}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 8,
                    padding: '6px 12px',
                    borderRadius: 8,
                    fontSize: 13,
                    fontWeight: 500,
                    color: 'var(--ink-soft)',
                    background: 'transparent',
                    border: '1px solid var(--hairline)',
                    cursor: 'pointer',
                    transition: '160ms ease',
                    fontFamily: FONT.sans,
                  }}
                  onMouseEnter={(e) => {
                    ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--ink)'
                    ;(e.currentTarget as HTMLButtonElement).style.background = 'var(--surface-2)'
                  }}
                  onMouseLeave={(e) => {
                    ;(e.currentTarget as HTMLButtonElement).style.color = 'var(--ink-soft)'
                    ;(e.currentTarget as HTMLButtonElement).style.background = 'transparent'
                  }}
                >
                  {allSelected ? (
                    <CheckSquare style={{ width: 16, height: 16, color: 'var(--accent)' }} />
                  ) : (
                    <Square style={{ width: 16, height: 16, color: 'var(--ink-mute)' }} />
                  )}
                  {allSelected ? 'Deselect All' : 'Select All'}
                </button>
                <span style={{ fontSize: 13, color: 'var(--ink-mute)' }}>
                  {selectedIds.size} of {activeAccounts.length} selected
                </span>
              </div>
            )}

            {/* Account List — grouped by Business Manager */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 24, marginBottom: 32 }}>
              {hasGrouping ? (
                <>
                  {/* Business Manager groups */}
                  {businesses.map(biz => {
                    const bmAccounts = getAccountsForBusiness(biz.id)
                    if (bmAccounts.length === 0) return null
                    return (
                      <div key={biz.id}>
                        {renderGroupHeader('Business Manager', biz.name, bmAccounts.length, 'bm')}
                        <div
                          style={{
                            display: 'flex',
                            flexDirection: 'column',
                            gap: 12,
                            marginLeft: 12,
                            paddingLeft: 12,
                            borderLeft: '2px solid var(--accent-line)',
                          }}
                        >
                          {bmAccounts.map(renderAccountCard)}
                        </div>
                      </div>
                    )
                  })}

                  {/* Standalone accounts */}
                  {standaloneAccounts.length > 0 && (
                    <div>
                      {renderGroupHeader(
                        'Standalone',
                        'Direct access accounts',
                        standaloneAccounts.length,
                        'standalone',
                      )}
                      <div
                        style={{
                          display: 'flex',
                          flexDirection: 'column',
                          gap: 12,
                          marginLeft: 12,
                          paddingLeft: 12,
                          borderLeft: '2px solid var(--hairline-2, var(--hairline))',
                        }}
                      >
                        {standaloneAccounts.map(renderAccountCard)}
                      </div>
                    </div>
                  )}
                </>
              ) : (
                /* No BMs found — flat list (backwards compat) */
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                  {accounts.map(renderAccountCard)}
                </div>
              )}
            </div>

            {/* Action Buttons */}
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <div style={{ flex: 1, minWidth: 200 }}>
                <Btn
                  kind="secondary"
                  full
                  onClick={() => {
                    const params = new URLSearchParams()
                    if (connectionId) params.set('connection_id', connectionId)
                    navigate(
                      `/saas/meta-pages${params.toString() ? '?' + params.toString() : ''}`,
                    )
                  }}
                >
                  Skip to Page Selection
                </Btn>
              </div>
              <div style={{ flex: 1, minWidth: 200 }}>
                <Btn
                  kind="primary"
                  full
                  accent={ROLE.primaryCta}
                  onClick={() => {
                    if (selectedIds.size === 0 || saving) return
                    void handleSelectAccounts()
                  }}
                  iconRight={undefined}
                >
                  {saving ? (
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 8,
                      }}
                    >
                      <Loader2
                        style={{ width: 16, height: 16 }}
                        className="animate-spin"
                      />
                      Connecting…
                    </span>
                  ) : (
                    <span
                      style={{
                        display: 'inline-flex',
                        alignItems: 'center',
                        gap: 8,
                      }}
                    >
                      Connect {selectedIds.size} Account{selectedIds.size !== 1 ? 's' : ''}
                      <ArrowRight style={{ width: 16, height: 16 }} />
                    </span>
                  )}
                </Btn>
              </div>
            </div>

            {/* Help Text */}
            <p
              style={{
                textAlign: 'center',
                fontSize: 13,
                color: 'var(--ink-mute)',
                marginTop: 24,
                marginBottom: 0,
              }}
            >
              You can change this selection later in your connection settings.
            </p>
          </>
        )}
      </div>
    </div>
  )
}
