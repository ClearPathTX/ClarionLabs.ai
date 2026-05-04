import { useEffect, useMemo } from 'react'
import type React from 'react'
import { X } from 'lucide-react'
import { FONT } from '../../lib/clarion-tokens'

/**
 * AccountPicker — generic, design-system styled multi-select modal used to
 * choose accounts/properties/etc. across SaaS connection flows.
 *
 * Originally extracted from SaaSConnections.tsx where the Google Ads and
 * GA4 modals shared ~150 lines of nearly-identical chrome. Caller supplies
 * the items, a row renderer, and an optional grouping function — this
 * component owns the dialog frame, scroll body, group headers, checkboxes,
 * footer, ESC + backdrop dismissal.
 *
 * Uses raw CSS variables (--surface, --accent, --ink, etc.) so it works
 * outside the auth palette context.
 */

export interface AccountPickerProps<T> {
  open: boolean
  title: string
  /** Optional second line under the title. */
  subtitle?: string
  /** e.g. <img src="/brand/google-ads.svg" /> or a lucide icon. Sized 24x24
   *  within a 36x36 surface-2 tile. */
  brandIcon?: React.ReactNode
  accounts: T[]
  selectedIds: Set<string>
  onToggle: (id: string) => void
  /** Optional grouping. Items returning the same `key` are rendered under
   *  one sticky header labelled `label`. */
  groupBy?: (item: T) => { key: string; label: string }
  /** Render the body of one row (everything inside the row except the
   *  checkbox). Caller decides what fields to show. */
  renderRow: (item: T, isSelected: boolean) => React.ReactNode
  /** Stable id per item for selection keying. */
  idOf: (item: T) => string
  onCancel: () => void
  onConfirm: () => void | Promise<void>
  /** Label on the confirm button. Defaults to "Activate {N}". */
  confirmLabel?: string
  /** Disable the confirm button (e.g. while saving). */
  confirmBusy?: boolean
  /** Empty-state message when accounts.length === 0. */
  emptyMessage?: string
}

export function AccountPicker<T>(props: AccountPickerProps<T>): React.JSX.Element | null {
  const {
    open,
    title,
    subtitle,
    brandIcon,
    accounts,
    selectedIds,
    onToggle,
    groupBy,
    renderRow,
    idOf,
    onCancel,
    onConfirm,
    confirmLabel,
    confirmBusy = false,
    emptyMessage = 'No accounts to choose from.',
  } = props

  /* ESC to close --------------------------------------------------------- */
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onCancel()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onCancel])

  /* Stable group ordering (insertion order from accounts) ---------------- */
  const groups = useMemo(() => {
    if (!groupBy) {
      return [{ key: '__nogroup__', label: '', items: accounts }]
    }
    const map = new Map<string, { key: string; label: string; items: T[] }>()
    for (const item of accounts) {
      const { key, label } = groupBy(item)
      const existing = map.get(key)
      if (existing) {
        existing.items.push(item)
      } else {
        map.set(key, { key, label, items: [item] })
      }
    }
    return Array.from(map.values())
  }, [accounts, groupBy])

  if (!open) return null

  const selectedCount = selectedIds.size
  const totalCount = accounts.length
  const finalConfirmLabel = confirmLabel ?? `Activate ${selectedCount}`

  /* ---------------------------------------------------------------- */
  /* Inline style blocks — kept here so the component is self-contained */
  /* ---------------------------------------------------------------- */
  const backdrop: React.CSSProperties = {
    position: 'fixed',
    inset: 0,
    background: 'rgba(0,0,0,0.5)',
    zIndex: 50,
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
    padding: 24,
  }

  const dialog: React.CSSProperties = {
    width: '100%',
    maxWidth: 560,
    maxHeight: '88vh',
    background: 'var(--surface)',
    border: '1px solid var(--hairline)',
    borderRadius: 14,
    display: 'flex',
    flexDirection: 'column',
    overflow: 'hidden',
    boxShadow: '0 20px 60px rgba(0,0,0,0.35)',
  }

  const headerStyle: React.CSSProperties = {
    padding: '20px 24px',
    borderBottom: '1px solid var(--hairline)',
    display: 'flex',
    alignItems: 'flex-start',
    gap: 14,
  }

  const brandTile: React.CSSProperties = {
    width: 36,
    height: 36,
    flexShrink: 0,
    borderRadius: 10,
    background: 'var(--surface-2)',
    border: '1px solid var(--hairline)',
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    color: 'var(--ink)',
  }

  const eyebrowStyle: React.CSSProperties = {
    fontFamily: FONT.mono,
    fontSize: 10.5,
    fontWeight: 700,
    letterSpacing: '0.18em',
    textTransform: 'uppercase',
    color: 'var(--ink-mute)',
    marginBottom: 4,
  }

  const titleStyle: React.CSSProperties = {
    fontFamily: FONT.sans,
    fontSize: 'clamp(18px, 1.8vw, 22px)',
    fontWeight: 600,
    letterSpacing: '-0.01em',
    color: 'var(--ink)',
    margin: 0,
    lineHeight: 1.2,
  }

  const subtitleStyle: React.CSSProperties = {
    fontSize: 13,
    color: 'var(--ink-soft)',
    marginTop: 4,
    margin: 0,
    lineHeight: 1.4,
  }

  const closeBtn: React.CSSProperties = {
    marginLeft: 'auto',
    width: 32,
    height: 32,
    borderRadius: 8,
    background: 'transparent',
    border: '1px solid transparent',
    color: 'var(--ink-mute)',
    cursor: 'pointer',
    display: 'inline-flex',
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
    transition: '160ms ease',
  }

  const listStyle: React.CSSProperties = {
    flex: 1,
    overflowY: 'auto',
    padding: '12px 12px 0',
    minHeight: 0,
  }

  const groupHeaderStyle: React.CSSProperties = {
    position: 'sticky',
    top: 0,
    zIndex: 1,
    background: 'var(--surface-2)',
    fontFamily: FONT.mono,
    fontSize: 10.5,
    fontWeight: 700,
    letterSpacing: '0.18em',
    textTransform: 'uppercase',
    color: 'var(--ink-mute)',
    padding: '10px 12px',
    borderBottom: '1px solid var(--hairline)',
    marginBottom: 8,
  }

  const footer: React.CSSProperties = {
    padding: '14px 20px',
    borderTop: '1px solid var(--hairline)',
    display: 'flex',
    alignItems: 'center',
    gap: 12,
  }

  const counterStyle: React.CSSProperties = {
    fontSize: 12,
    color: 'var(--ink-mute)',
  }

  const btnBase: React.CSSProperties = {
    padding: '10px 18px',
    borderRadius: 10,
    fontFamily: FONT.sans,
    fontSize: 13,
    fontWeight: 600,
    cursor: 'pointer',
    transition: '160ms ease',
    border: '1px solid transparent',
  }

  const btnSecondary: React.CSSProperties = {
    ...btnBase,
    background: 'transparent',
    color: 'var(--ink)',
    border: '1px solid var(--hairline)',
  }

  const btnPrimary: React.CSSProperties = {
    ...btnBase,
    background: confirmBusy || selectedCount === 0 ? 'var(--surface-2)' : 'var(--accent)',
    color: confirmBusy || selectedCount === 0 ? 'var(--ink-mute)' : 'var(--ink-on-accent, #fff)',
    border: confirmBusy || selectedCount === 0 ? '1px solid var(--hairline)' : '1px solid var(--accent)',
    cursor: confirmBusy || selectedCount === 0 ? 'not-allowed' : 'pointer',
  }

  /* ---------------------------------------------------------------- */
  return (
    <div
      style={backdrop}
      onClick={onCancel}
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div
        style={dialog}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header --------------------------------------------------- */}
        <div style={headerStyle}>
          {brandIcon ? (
            <span style={brandTile} aria-hidden="true">
              <span style={{ display: 'inline-flex', width: 24, height: 24, alignItems: 'center', justifyContent: 'center' }}>
                {brandIcon}
              </span>
            </span>
          ) : null}
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={eyebrowStyle}>
              Choose accounts · {selectedCount} selected
            </div>
            <h2 style={titleStyle}>{title}</h2>
            {subtitle ? <p style={subtitleStyle}>{subtitle}</p> : null}
          </div>
          <button
            type="button"
            onClick={onCancel}
            style={closeBtn}
            aria-label="Close"
            onMouseEnter={(e) => {
              e.currentTarget.style.background = 'var(--surface-2)'
              e.currentTarget.style.color = 'var(--ink)'
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = 'transparent'
              e.currentTarget.style.color = 'var(--ink-mute)'
            }}
          >
            <X size={16} />
          </button>
        </div>

        {/* List body ----------------------------------------------- */}
        <div style={listStyle}>
          {totalCount === 0 ? (
            <div style={{ padding: '40px 16px', textAlign: 'center', color: 'var(--ink-mute)', fontSize: 13 }}>
              {emptyMessage}
            </div>
          ) : (
            groups.map((group) => (
              <div key={group.key}>
                {groupBy && group.label ? (
                  <div style={groupHeaderStyle}>{group.label}</div>
                ) : null}
                {group.items.map((item) => {
                  const id = idOf(item)
                  const isSelected = selectedIds.has(id)
                  return (
                    <div
                      key={id}
                      role="button"
                      tabIndex={0}
                      onClick={() => onToggle(id)}
                      onKeyDown={(e) => {
                        if (e.key === ' ' || e.key === 'Enter') {
                          e.preventDefault()
                          onToggle(id)
                        }
                      }}
                      style={{
                        background: isSelected ? 'var(--accent-soft)' : 'var(--surface-2)',
                        border: `1px solid ${isSelected ? 'var(--accent-line)' : 'var(--hairline)'}`,
                        borderRadius: 10,
                        padding: '12px 14px',
                        marginBottom: 8,
                        display: 'flex',
                        alignItems: 'center',
                        gap: 12,
                        cursor: 'pointer',
                        transition: '120ms ease',
                      }}
                    >
                      <span
                        aria-hidden="true"
                        style={{
                          width: 18,
                          height: 18,
                          flexShrink: 0,
                          borderRadius: 5,
                          border: `1.5px solid ${isSelected ? 'var(--accent)' : 'var(--hairline-2, var(--hairline))'}`,
                          background: isSelected ? 'var(--accent)' : 'transparent',
                          display: 'inline-flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          transition: '120ms ease',
                        }}
                      >
                        {isSelected ? (
                          <svg width="11" height="11" viewBox="0 0 12 12" fill="none" aria-hidden="true">
                            <path
                              d="M2.5 6.2L4.8 8.5L9.5 3.5"
                              stroke="var(--ink-on-accent, #fff)"
                              strokeWidth="2"
                              strokeLinecap="round"
                              strokeLinejoin="round"
                            />
                          </svg>
                        ) : null}
                      </span>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        {renderRow(item, isSelected)}
                      </div>
                    </div>
                  )
                })}
              </div>
            ))
          )}
        </div>

        {/* Footer -------------------------------------------------- */}
        <div style={footer}>
          <span style={counterStyle}>
            {selectedCount} of {totalCount} selected
          </span>
          <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
            <button
              type="button"
              onClick={onCancel}
              style={btnSecondary}
              onMouseEnter={(e) => {
                e.currentTarget.style.background = 'var(--surface-2)'
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.background = 'transparent'
              }}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => {
                if (confirmBusy || selectedCount === 0) return
                void onConfirm()
              }}
              disabled={confirmBusy || selectedCount === 0}
              style={btnPrimary}
              onMouseEnter={(e) => {
                if (!confirmBusy && selectedCount > 0) {
                  e.currentTarget.style.filter = 'brightness(1.08)'
                }
              }}
              onMouseLeave={(e) => {
                e.currentTarget.style.filter = 'none'
              }}
            >
              {confirmBusy ? 'Saving…' : finalConfirmLabel}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
