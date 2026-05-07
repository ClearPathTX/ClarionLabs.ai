/**
 * Sticky top bar — Clarion mark + B.E.N. brand block, centered tab-set,
 * action cluster, and theme switch.
 *
 * Wire `view` / `setView` to the page-level state that picks between
 * Verifications and Dashboard. Wire action callbacks to your modal openers.
 */

import { BENMark } from '../brand/BENMark'
import { ClarionMark } from '../brand/ClarionMark'
import { I } from './Icons'
import { ArrowLeft } from 'lucide-react'

export type View = 'list' | 'dashboard' | 'results'
export type Mode = 'dark' | 'light'

interface TopBarProps {
  view: View
  setView: (v: View) => void
  mode: Mode
  setMode: (m: Mode) => void
  totalCount?: number
  saas?: boolean
  onHome: () => void
  onBatch: () => void
  onQuickVerify: () => void
  onDiscover: () => void
  onNewSearch: () => void
}

export const TopBar = ({
  view,
  setView,
  mode,
  setMode,
  totalCount = 0,
  saas = false,
  onHome,
  onBatch,
  onQuickVerify,
  onDiscover,
  onNewSearch,
}: TopBarProps) => (
  <div className="ben-topbar">
    <div className="ben-shell ben-topbar-row">
      {/* Brand lockup */}
      <div className="ben-brand-block">
        {saas ? (
          <button
            onClick={onHome}
            className="ben-btn-icon"
            style={{ border: 'none', width: 36, color: 'var(--ink-soft)' }}
            aria-label="Back"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
        ) : (
          <button
            onClick={onHome}
            className="ben-btn-icon"
            style={{ border: 'none', width: 36, color: 'var(--ink-soft)' }}
            aria-label="Home"
          >
            <ClarionMark size={26} />
          </button>
        )}
        <div className="ben-brand-divider" />
        <div className="ben-brand-mark-box">
          <BENMark size={28} />
        </div>
        <div className="ben-brand-text">
          <div className="ben-wordmark">
            B<span className="dot">.</span>E<span className="dot">.</span>N<span className="dot">.</span>
          </div>
          <div className="ben-brand-tag">Benefits Eligibility Navigator</div>
        </div>
      </div>

      {/* Centered tabs */}
      <div className="ben-topbar-tabs">
        <div className="ben-tab-set" role="tablist">
          <button
            className={'ben-tab ' + (view === 'list' ? 'active' : '')}
            onClick={() => setView('list')}
          >
            {I.list} <span className="ben-btn-label">Verifications</span>
            {totalCount > 0 && <span className="ben-tab-count">{totalCount.toLocaleString()}</span>}
          </button>
          <button
            className={'ben-tab ' + (view === 'dashboard' ? 'active' : '')}
            onClick={() => setView('dashboard')}
          >
            {I.chart} <span className="ben-btn-label">Dashboard</span>
          </button>
        </div>
      </div>

      {/* Action buttons */}
      <div className="ben-actions">
        <button onClick={onBatch} className="ben-btn ben-btn-ghost" title="Batch upload">
          {I.layers} <span className="ben-btn-label">Batch</span>
        </button>
        <button onClick={onQuickVerify} className="ben-btn ben-btn-secondary" title="Quick verify">
          {I.bolt} <span className="ben-btn-label">Quick verify</span>
        </button>
        <button onClick={onDiscover} className="ben-btn ben-btn-secondary" title="Insurance discovery">
          {I.search2} <span className="ben-btn-label">Discover</span>
        </button>
        <button onClick={onNewSearch} className="ben-btn ben-btn-primary">
          {I.plus} <span className="ben-btn-label">New search</span>
        </button>

        <div style={{ width: 1, height: 28, background: 'var(--hairline)', margin: '0 4px' }} />

        <button className="ben-btn-icon" aria-label="Notifications">{I.bell}</button>

        <div className="ben-mode-switch" role="tablist" aria-label="Theme">
          <button className={mode === 'dark' ? 'active' : ''} onClick={() => setMode('dark')}>Dark</button>
          <button className={mode === 'light' ? 'active' : ''} onClick={() => setMode('light')}>Light</button>
        </div>
      </div>
    </div>
  </div>
)
