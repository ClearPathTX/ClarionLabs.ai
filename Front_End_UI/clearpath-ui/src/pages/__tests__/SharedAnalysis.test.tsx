import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { SharedAnalysis } from '../SharedAnalysis'
import type { SharedAnalysis as SharedAnalysisPayload } from '../../services/analysisShareApi'

const getSharedMock = vi.fn()

vi.mock('../../services/analysisShareApi', () => ({
  default: {
    listShareLinksForMessage: vi.fn(),
    createShareLink: vi.fn(),
    revokeShareLink: vi.fn(),
    getSharedAnalysis: (...args: unknown[]) => getSharedMock(...args),
  },
}))

function makePayload(partial: Partial<SharedAnalysisPayload> = {}): SharedAnalysisPayload {
  return {
    message_id: 100,
    role: 'assistant',
    content: '## Summary\n\nSpend was up 12% week over week.',
    data_summary: { spend_total: '$1,234', leads_total: 56 },
    recommendations: [{ title: 'Pause underperforming ad set', rationale: 'CAC > target' }],
    methodology_callouts: [{ message: 'Spend includes ABO + CBO ad sets.' }],
    confidence_reasoning: null,
    time_window: { start: '2026-01-01', end: '2026-01-08' },
    created_at: '2026-01-15T12:00:00Z',
    conversation_title: 'Weekly review',
    project_name: 'North America',
    ...partial,
  }
}

function renderWithRouter(token: string) {
  return render(
    <MemoryRouter initialEntries={[`/shared/analysis/${token}`]}>
      <Routes>
        <Route path="/shared/analysis/:token" element={<SharedAnalysis />} />
      </Routes>
    </MemoryRouter>
  )
}

describe('SharedAnalysis page', () => {
  beforeEach(() => {
    getSharedMock.mockReset()
  })

  it('renders the loading state on first paint', () => {
    getSharedMock.mockReturnValue(new Promise(() => {}))
    renderWithRouter('abc123')
    expect(screen.getByTestId('shared-loading')).toBeInTheDocument()
  })

  it('renders the unavailable state when the API throws', async () => {
    getSharedMock.mockRejectedValueOnce(new Error('Not found'))
    renderWithRouter('expired-token')
    expect(await screen.findByTestId('shared-unavailable')).toBeInTheDocument()
    expect(screen.getByText(/no longer available/i)).toBeInTheDocument()
  })

  it('renders the full article on success', async () => {
    getSharedMock.mockResolvedValueOnce(makePayload())
    renderWithRouter('valid-token')
    expect(await screen.findByTestId('shared-article')).toBeInTheDocument()
    // Title
    expect(screen.getByRole('heading', { level: 1, name: /weekly review/i })).toBeInTheDocument()
    // Eyebrow
    expect(screen.getByText('North America')).toBeInTheDocument()
    // Prose markdown rendered
    expect(screen.getByText(/spend was up 12%/i)).toBeInTheDocument()
    // Data summary surfaced
    expect(screen.getByText('spend_total')).toBeInTheDocument()
    expect(screen.getByText('$1,234')).toBeInTheDocument()
    // Recommendation surfaced
    expect(screen.getByText(/pause underperforming ad set/i)).toBeInTheDocument()
    // Methodology surfaced
    expect(screen.getByText(/spend includes abo \+ cbo ad sets/i)).toBeInTheDocument()
    // Footer CTA
    expect(screen.getByRole('link', { name: /sign up to ask follow-ups/i })).toBeInTheDocument()
  })

  it('handles a payload with no project name (no eyebrow)', async () => {
    getSharedMock.mockResolvedValueOnce(makePayload({ project_name: null }))
    renderWithRouter('valid-token-2')
    await screen.findByTestId('shared-article')
    expect(screen.queryByText('North America')).not.toBeInTheDocument()
  })

  it('handles an empty content string with the no-prose hint', async () => {
    getSharedMock.mockResolvedValueOnce(
      makePayload({ content: '', recommendations: [], methodology_callouts: [], data_summary: null })
    )
    renderWithRouter('valid-token-3')
    await screen.findByTestId('shared-article')
    expect(screen.getByText(/no prose for this analysis/i)).toBeInTheDocument()
  })

  it('calls getSharedAnalysis with the URL token', async () => {
    getSharedMock.mockResolvedValueOnce(makePayload())
    renderWithRouter('xyz-789')
    await waitFor(() => expect(getSharedMock).toHaveBeenCalledWith('xyz-789'))
  })
})
