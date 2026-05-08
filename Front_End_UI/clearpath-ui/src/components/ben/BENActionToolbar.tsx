import { I } from './Icons'

/* In-page action cluster for the B.E.N. page. Lives above the
 * Verifications / Dashboard tab strip. Hosts what used to live in
 * the page's custom <TopBar/> action row before that header was
 * replaced with the global <GlobalNav/>. */

export type BENView = 'list' | 'results' | 'dashboard'

interface BENActionToolbarProps {
  view: BENView
  setView: (v: BENView) => void
  totalCount?: number
  onBatch: () => void
  onQuickVerify: () => void
  onDiscover: () => void
  onNewSearch: () => void
}

export const BENActionToolbar = ({
  view,
  setView,
  totalCount = 0,
  onBatch,
  onQuickVerify,
  onDiscover,
  onNewSearch,
}: BENActionToolbarProps) => (
  <div className="ben-action-toolbar">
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
    </div>
  </div>
)

export default BENActionToolbar
