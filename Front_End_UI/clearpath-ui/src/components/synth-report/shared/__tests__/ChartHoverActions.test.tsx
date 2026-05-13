import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import type { ReactNode } from 'react'
import { ChartHoverActions } from '../ChartHoverActions'

// Mock useNavigate the same way AskClarionButton's own test suite does — we
// want to assert the URL the wrapper produces without standing up a full
// Routes tree.
const navigateMock = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return {
    ...actual,
    useNavigate: () => navigateMock,
  }
})

function renderWithRouter(ui: ReactNode) {
  return render(<MemoryRouter>{ui}</MemoryRouter>)
}

const baseProps = {
  reportType: 'Meta Ads weekly synth report',
  chartLabel: 'CPL trend',
  window: 'the last 30 days',
}

describe('ChartHoverActions', () => {
  beforeEach(() => {
    navigateMock.mockClear()
  })

  it('renders children unchanged inside the host', () => {
    renderWithRouter(
      <ChartHoverActions {...baseProps}>
        <div data-testid="chart-child">Chart goes here</div>
      </ChartHoverActions>,
    )
    expect(screen.getByTestId('chart-child')).toHaveTextContent('Chart goes here')
  })

  it('stamps the cla-chart-host class on the wrapping element', () => {
    const { container } = renderWithRouter(
      <ChartHoverActions {...baseProps}>
        <div data-testid="chart-child">child</div>
      </ChartHoverActions>,
    )
    const host = container.querySelector('.cla-chart-host')
    expect(host).not.toBeNull()
    // The host must contain the chart child so the overlay has somewhere to anchor.
    expect(host?.querySelector('[data-testid="chart-child"]')).not.toBeNull()
  })

  it('renders an Ask Clarion button with the overlay variant', () => {
    renderWithRouter(
      <ChartHoverActions {...baseProps}>
        <div>child</div>
      </ChartHoverActions>,
    )
    const btn = screen.getByRole('button', { name: /Ask Clarion/i })
    expect(btn.className).toContain('cla-ask-clarion--overlay')
  })

  it('navigates to /analyst with an encoded seed and NO row context id on click', async () => {
    const user = userEvent.setup()
    renderWithRouter(
      <ChartHoverActions {...baseProps}>
        <div>child</div>
      </ChartHoverActions>,
    )
    await user.click(screen.getByRole('button', { name: /Ask Clarion/i }))

    expect(navigateMock).toHaveBeenCalledTimes(1)
    const url = String(navigateMock.mock.calls[0][0])
    expect(url.startsWith('/analyst?')).toBe(true)
    expect(url).toContain('q=')
    // Phase 6 decision D5: chart instances aren't persisted, so the URL must
    // never carry a brief / takeaway / notification row id.
    expect(url).not.toContain('context_brief_id')
    expect(url).not.toContain('context_takeaway_id')
    expect(url).not.toContain('context_notification_id')
  })

  it('uses the default seed template when seed is not supplied', async () => {
    const user = userEvent.setup()
    renderWithRouter(
      <ChartHoverActions {...baseProps}>
        <div>child</div>
      </ChartHoverActions>,
    )
    await user.click(screen.getByRole('button', { name: /Ask Clarion/i }))

    const url = String(navigateMock.mock.calls[0][0])
    const params = new URLSearchParams(url.split('?')[1])
    const q = params.get('q') ?? ''
    expect(q).toContain('CPL trend')
    expect(q).toContain('the last 30 days')
    expect(q).toContain('Meta Ads weekly synth report')
  })

  it('honors a custom seed override', async () => {
    const user = userEvent.setup()
    const customSeed = 'Why did CPL spike on the 12th?'
    renderWithRouter(
      <ChartHoverActions {...baseProps} seed={customSeed}>
        <div>child</div>
      </ChartHoverActions>,
    )
    await user.click(screen.getByRole('button', { name: /Ask Clarion/i }))

    const url = String(navigateMock.mock.calls[0][0])
    const params = new URLSearchParams(url.split('?')[1])
    expect(params.get('q')).toBe(customSeed)
    // The default-template chrome must NOT leak through when the caller overrides.
    expect(params.get('q')).not.toContain('Tell me about the CPL trend')
  })

  it('respects the analystPath prop', async () => {
    const user = userEvent.setup()
    renderWithRouter(
      <ChartHoverActions {...baseProps} analystPath="/saas/analyst">
        <div>child</div>
      </ChartHoverActions>,
    )
    await user.click(screen.getByRole('button', { name: /Ask Clarion/i }))

    const url = String(navigateMock.mock.calls[0][0])
    expect(url.startsWith('/saas/analyst?')).toBe(true)
  })

  it('forwards a custom className to the host while preserving cla-chart-host', () => {
    const { container } = renderWithRouter(
      <ChartHoverActions {...baseProps} className="my-extra-class">
        <div>child</div>
      </ChartHoverActions>,
    )
    const host = container.querySelector('.cla-chart-host')
    expect(host?.className).toContain('cla-chart-host')
    expect(host?.className).toContain('my-extra-class')
  })
})
