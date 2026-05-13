import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { RecentRunsSection } from '../RecentRunsSection'
import { ToastProvider } from '../../../components/ui/Toast'
import type { TemplateRun, Template } from '../../../services/templatesApi'

const navigateMock = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom')
  return {
    ...actual,
    useNavigate: () => navigateMock,
  }
})

const listRunsMock = vi.fn()
const listTemplatesMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    listTemplateRuns: (...args: unknown[]) => listRunsMock(...args),
    listTemplates: (...args: unknown[]) => listTemplatesMock(...args),
  },
}))


function makeRun(partial: Partial<TemplateRun> = {}): TemplateRun {
  return {
    id: 1,
    template_id: 100,
    schedule_id: null,
    scheduled_at: new Date(Date.now() - 10 * 60_000).toISOString(),
    started_at: null,
    finished_at: null,
    seed_question: 'How did Phoenix Search perform last week?',
    result_blocks: null,
    result_text: null,
    tool_call_log: null,
    error_message: null,
    status: 'succeeded',
    created_at: new Date().toISOString(),
    ...partial,
  }
}

function makeTemplate(partial: Partial<Template> = {}): Template {
  return {
    id: 100,
    name: 'Phoenix Search Weekly',
    description: null,
    seed_message: 'how did phoenix do?',
    system_prompt_addendum: null,
    default_params: {},
    frozen_block_kinds: null,
    project_id: null,
    source_conversation_id: null,
    source_message_id: null,
    created_at: '',
    updated_at: '',
    archived_at: null,
    ...partial,
  }
}

function renderWithRouter(ui: React.ReactNode) {
  // ToastProvider is required because RecentRunsSection calls useToast()
  // for terminal-status transition toasts (Day 3 expansion).
  return render(
    <MemoryRouter>
      <ToastProvider>{ui}</ToastProvider>
    </MemoryRouter>
  )
}

describe('RecentRunsSection', () => {
  beforeEach(() => {
    navigateMock.mockClear()
    listRunsMock.mockReset()
    listTemplatesMock.mockReset()
    listTemplatesMock.mockResolvedValue([])
  })

  it('shows empty state when no runs exist', async () => {
    listRunsMock.mockResolvedValue([])
    renderWithRouter(<RecentRunsSection />)
    await waitFor(() => expect(screen.getByText('No recent runs.')).toBeInTheDocument())
    expect(screen.queryByTestId('recent-runs-count')).not.toBeInTheDocument()
  })

  it('renders one row per run with status pill + relative time', async () => {
    listRunsMock.mockResolvedValue([
      makeRun({ id: 1, status: 'succeeded' }),
      makeRun({ id: 2, status: 'failed' }),
      makeRun({ id: 3, status: 'running' }),
    ])
    listTemplatesMock.mockResolvedValue([makeTemplate()])
    renderWithRouter(<RecentRunsSection />)
    await waitFor(() => expect(screen.getByTestId('recent-run-1')).toBeInTheDocument())
    expect(screen.getByTestId('recent-run-2')).toBeInTheDocument()
    expect(screen.getByTestId('recent-run-3')).toBeInTheDocument()
    expect(screen.getByTestId('recent-run-status-1')).toHaveTextContent('Done')
    expect(screen.getByTestId('recent-run-status-2')).toHaveTextContent('Failed')
    expect(screen.getByTestId('recent-run-status-3')).toHaveTextContent('Running')
  })

  it('hydrates template names from listTemplates', async () => {
    listRunsMock.mockResolvedValue([makeRun({ id: 1, template_id: 100 })])
    listTemplatesMock.mockResolvedValue([
      makeTemplate({ id: 100, name: 'Phoenix Search Weekly' }),
    ])
    renderWithRouter(<RecentRunsSection />)
    await waitFor(() =>
      expect(screen.getByText('Phoenix Search Weekly')).toBeInTheDocument(),
    )
  })

  it('falls back to "Template #<id>" when name lookup fails', async () => {
    listRunsMock.mockResolvedValue([makeRun({ id: 1, template_id: 77 })])
    listTemplatesMock.mockRejectedValue(new Error('boom'))
    renderWithRouter(<RecentRunsSection />)
    await waitFor(() =>
      expect(screen.getByText('Template #77')).toBeInTheDocument(),
    )
  })

  it('navigates to /analyst/template-runs/<id> on row click', async () => {
    const user = userEvent.setup()
    listRunsMock.mockResolvedValue([makeRun({ id: 42 })])
    renderWithRouter(<RecentRunsSection />)
    await waitFor(() => expect(screen.getByTestId('recent-run-42')).toBeInTheDocument())
    await user.click(screen.getByTestId('recent-run-42'))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    expect(String(navigateMock.mock.calls[0][0])).toBe('/analyst/template-runs/42')
  })

  it('row is keyboard-activatable via Enter', async () => {
    const user = userEvent.setup()
    listRunsMock.mockResolvedValue([makeRun({ id: 42 })])
    renderWithRouter(<RecentRunsSection />)
    await waitFor(() => expect(screen.getByTestId('recent-run-42')).toBeInTheDocument())
    screen.getByTestId('recent-run-42').focus()
    await user.keyboard('{Enter}')
    expect(navigateMock).toHaveBeenCalled()
  })

  it('refreshToken bump triggers a re-fetch', async () => {
    listRunsMock.mockResolvedValue([])
    // Wrap once at the top; rerender swaps the child prop in-place so the
    // section's `useEffect` re-fires on the refreshToken dep without
    // unmounting/remounting the surrounding providers. We assert "called
    // more than once" rather than an exact count because `fetchRuns` is
    // also a dependency of the polling effect — when `namesById` resolves,
    // `fetchRuns` identity changes and the effect re-fires once more on
    // top of the bump-triggered call. The behavior under test is "a bump
    // triggers another fetch," and a strict count would be flaky against
    // that intentional cascade.
    const { rerender } = render(
      <MemoryRouter>
        <ToastProvider>
          <RecentRunsSection refreshToken={1} />
        </ToastProvider>
      </MemoryRouter>,
    )
    await waitFor(() => expect(listRunsMock).toHaveBeenCalled())
    const baseline = listRunsMock.mock.calls.length
    rerender(
      <MemoryRouter>
        <ToastProvider>
          <RecentRunsSection refreshToken={2} />
        </ToastProvider>
      </MemoryRouter>,
    )
    await waitFor(() =>
      expect(listRunsMock.mock.calls.length).toBeGreaterThan(baseline),
    )
  })
})
