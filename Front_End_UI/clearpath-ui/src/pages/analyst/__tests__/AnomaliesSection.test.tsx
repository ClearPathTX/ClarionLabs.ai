import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { AnomaliesSection } from '../AnomaliesSection'
import type { Notification } from '../../../services/notificationApi'

// Capture navigations without spinning up a full Routes tree. Mirrors the
// AskClarionButton.test.tsx pattern.
const navigateMock = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return {
    ...actual,
    useNavigate: () => navigateMock,
  }
})

// Mock the notification API surface this component touches. We intentionally
// only mock the methods we call so an accidental new dependency surfaces in
// the test report.
const listAnomaliesMock = vi.fn()
const markNotificationReadMock = vi.fn()
vi.mock('../../../services/notificationApi', () => ({
  default: {
    listAnomalies: (...args: unknown[]) => listAnomaliesMock(...args),
    markNotificationRead: (...args: unknown[]) => markNotificationReadMock(...args),
  },
}))

function makeAnomaly(partial: Partial<Notification> = {}): Notification {
  return {
    id: 1,
    title: 'Meta CPM jumped 12% on Phoenix Search',
    message: 'CPM rose from $14.20 to $15.92 over the last 24 hours.',
    notification_type: 'anomaly_detected',
    severity: 'warning',
    is_read: false,
    extra_data: {
      platform: 'meta',
      metric_label: 'CPM',
      seed_prompt: 'Why did Meta CPM on Phoenix Search jump 12% overnight?',
      suggested_investigation:
        'Check audience saturation and frequency on Phoenix Search ads over the last 14 days.',
    },
    created_at: new Date(Date.now() - 5 * 60_000).toISOString(),
    ...partial,
  }
}

function renderWithRouter(ui: React.ReactNode) {
  return render(<MemoryRouter>{ui}</MemoryRouter>)
}

describe('AnomaliesSection', () => {
  beforeEach(() => {
    navigateMock.mockClear()
    listAnomaliesMock.mockReset()
    markNotificationReadMock.mockReset()
    markNotificationReadMock.mockResolvedValue({} as Notification)
  })

  it('renders empty state when API returns no anomalies', async () => {
    listAnomaliesMock.mockResolvedValue([])
    renderWithRouter(<AnomaliesSection />)
    await waitFor(() =>
      expect(screen.getByText(/Clarion's quiet right now/i)).toBeInTheDocument()
    )
    expect(screen.queryByTestId('anomalies-count')).not.toBeInTheDocument()
  })

  it('renders one row per unread anomaly with title + suggested investigation', async () => {
    listAnomaliesMock.mockResolvedValue([
      makeAnomaly({ id: 1, title: 'Headline A' }),
      makeAnomaly({
        id: 2,
        title: 'Headline B',
        extra_data: {
          ...makeAnomaly().extra_data,
          suggested_investigation: 'Look at frequency for the new ads.',
          seed_prompt: 'why?',
        },
      }),
    ])
    renderWithRouter(<AnomaliesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('anomalies-row-1')).toBeInTheDocument()
    )
    expect(screen.getByTestId('anomalies-row-2')).toBeInTheDocument()
    expect(screen.getByText('Headline A')).toBeInTheDocument()
    expect(screen.getByText('Headline B')).toBeInTheDocument()
    expect(
      screen.getByText(/Check audience saturation and frequency/i)
    ).toBeInTheDocument()
    expect(
      screen.getByText('Look at frequency for the new ads.')
    ).toBeInTheDocument()
    // Header badge should reflect the count of unread rows.
    expect(screen.getByTestId('anomalies-count')).toHaveTextContent('2')
  })

  it('navigates with seed-encoded q + context_notification_id on row click', async () => {
    const user = userEvent.setup()
    listAnomaliesMock.mockResolvedValue([
      makeAnomaly({
        id: 42,
        extra_data: {
          seed_prompt: 'Why did Meta CPM jump 12%?',
          suggested_investigation: 'Check frequency.',
        },
      }),
    ])
    renderWithRouter(<AnomaliesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('anomalies-row-42')).toBeInTheDocument()
    )
    await user.click(screen.getByTestId('anomalies-row-42'))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    const url = String(navigateMock.mock.calls[0][0])
    expect(url).toMatch(/^\/analyst\?/)
    expect(url).toContain('context_notification_id=42')
    // The seed prompt is URL-encoded — `URLSearchParams` uses `+` for spaces.
    expect(url).toContain('q=Why+did+Meta+CPM+jump+12')
  })

  it('dismiss × marks the notification read and removes the row', async () => {
    const user = userEvent.setup()
    listAnomaliesMock.mockResolvedValue([makeAnomaly({ id: 7 })])
    renderWithRouter(<AnomaliesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('anomalies-row-7')).toBeInTheDocument()
    )
    const row = screen.getByTestId('anomalies-row-7')
    const dismiss = within(row).getByRole('button', { name: 'Dismiss' })
    await user.click(dismiss)
    expect(markNotificationReadMock).toHaveBeenCalledWith(7)
    await waitFor(() =>
      expect(screen.queryByTestId('anomalies-row-7')).not.toBeInTheDocument()
    )
    // Dismiss must not navigate.
    expect(navigateMock).not.toHaveBeenCalled()
  })

  it('hides anomalies that are already read', async () => {
    listAnomaliesMock.mockResolvedValue([
      makeAnomaly({ id: 1, title: 'Unread one', is_read: false }),
      makeAnomaly({ id: 2, title: 'Already read', is_read: true }),
    ])
    renderWithRouter(<AnomaliesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('anomalies-row-1')).toBeInTheDocument()
    )
    expect(screen.queryByTestId('anomalies-row-2')).not.toBeInTheDocument()
    expect(screen.queryByText('Already read')).not.toBeInTheDocument()
  })

  it('applies severity modifier classes for info / warning / critical rows', async () => {
    listAnomaliesMock.mockResolvedValue([
      makeAnomaly({ id: 1, severity: 'info' }),
      makeAnomaly({ id: 2, severity: 'warning' }),
      makeAnomaly({ id: 3, severity: 'critical' }),
    ])
    renderWithRouter(<AnomaliesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('anomalies-row-1')).toBeInTheDocument()
    )
    expect(screen.getByTestId('anomalies-row-1').className).toContain(
      'cla-anomalies-row--info'
    )
    expect(screen.getByTestId('anomalies-row-2').className).toContain(
      'cla-anomalies-row--warning'
    )
    expect(screen.getByTestId('anomalies-row-3').className).toContain(
      'cla-anomalies-row--critical'
    )
  })

  it('collapsed mode shows only the inbox icon + badge; list is hidden', async () => {
    listAnomaliesMock.mockResolvedValue([
      makeAnomaly({ id: 1 }),
      makeAnomaly({ id: 2 }),
    ])
    const onExpand = vi.fn()
    renderWithRouter(
      <AnomaliesSection collapsed onExpand={onExpand} />
    )
    const btn = await screen.findByRole('button', {
      name: /Anomalies \(2 unread\)/,
    })
    expect(btn).toBeInTheDocument()
    // Expanded list and empty state are NOT rendered in rail mode.
    expect(screen.queryByTestId('anomalies-section')).not.toBeInTheDocument()
    expect(screen.queryByTestId('anomalies-row-1')).not.toBeInTheDocument()
    // Click the icon → onExpand fires.
    const user = userEvent.setup()
    await user.click(btn)
    expect(onExpand).toHaveBeenCalledTimes(1)
  })

  it('collapsed mode renders nothing when there are no unread anomalies', async () => {
    listAnomaliesMock.mockResolvedValue([])
    const { container } = renderWithRouter(
      <AnomaliesSection collapsed onExpand={vi.fn()} />
    )
    // Wait for the initial fetch to resolve.
    await waitFor(() => expect(listAnomaliesMock).toHaveBeenCalled())
    // Nothing renders in the rail when the inbox is empty.
    expect(container.firstChild).toBeNull()
  })
})
