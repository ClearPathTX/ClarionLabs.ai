import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle } from 'lucide-react'

/**
 * Boundary around the Changes tab so a synchronous throw from the API client
 * or one of the sub-panels doesn't take down the whole dashboard.
 *
 * The tab is information-dense and pulls from many endpoints; any one of them
 * sneaking an exception past its async catch (e.g. a JSON-shape mismatch
 * caught inside a useMemo, a missing field accessed without a guard) would
 * otherwise crash the entire MetaDashboard. The boundary catches the throw,
 * renders an in-place notice with a Retry button, and lets the rest of the
 * dashboard keep working.
 *
 * Why a class component: React's error-boundary lifecycle hooks
 * (componentDidCatch / getDerivedStateFromError) only exist on class
 * components. There's no functional equivalent shipping yet.
 */
interface Props {
  children: ReactNode
}

interface State {
  error: Error | null
}

export class ChangesTabErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Log to the console so the error is discoverable during dev / pre-prod.
    // Production-side telemetry would flow through a Sentry hookup here.
    // eslint-disable-next-line no-console
    console.error('[ChangesTabErrorBoundary] caught:', error, info.componentStack)
  }

  reset = () => this.setState({ error: null })

  render() {
    if (this.state.error) {
      return (
        <div
          role="alert"
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: 12,
            padding: 24,
            margin: '16px 0',
            borderRadius: 8,
            border: '1px solid #fca5a5',
            background: '#fef2f2',
            color: '#7f1d1d',
          }}
        >
          <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
            <AlertTriangle size={20} style={{ flexShrink: 0, marginTop: 2 }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>
                The Changes tab hit an unexpected error.
              </div>
              <div style={{ fontSize: 13, opacity: 0.85 }}>
                {this.state.error.message || 'Unknown error.'}
              </div>
              <div style={{ fontSize: 12, opacity: 0.7, marginTop: 8 }}>
                The rest of the Meta dashboard is still working. Try the
                Reload button below — if it keeps failing, the issue is
                likely a transient API or data-shape problem and refreshing
                the page should clear it.
              </div>
            </div>
          </div>
          <div>
            <button
              type="button"
              onClick={this.reset}
              style={{
                border: '1px solid #7f1d1d',
                background: 'transparent',
                color: '#7f1d1d',
                padding: '6px 16px',
                borderRadius: 6,
                fontSize: 13,
                fontWeight: 500,
                cursor: 'pointer',
              }}
            >
              Reload Changes tab
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
