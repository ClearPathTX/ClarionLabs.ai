/* ============================================================
 * McFooter — Mission Control footer strip
 * ------------------------------------------------------------
 * Ports Footer() from mission-control/mc-app.jsx.
 * ============================================================ */

export interface McFooterProps {
  /** Default 9 */
  sourceCount?: number
  /** Default 1 */
  clientCount?: number
  /** Default 'v 4.2 · regional' */
  versionLabel?: string
}

export function McFooter({
  sourceCount = 9,
  clientCount = 1,
  versionLabel = 'v 4.2 · regional',
}: McFooterProps) {
  return (
    <footer className="mc-footer">
      <div className="mc-footer-l">
        <span>
          <b>{sourceCount}</b> sources
        </span>
        <span>
          <b>{clientCount}</b> clients
        </span>
        <span>Live</span>
      </div>
      <div className="mc-footer-r">
        <span>{versionLabel}</span>
        <span>
          Press <b>?</b> for shortcuts
        </span>
      </div>
    </footer>
  )
}

export default McFooter
