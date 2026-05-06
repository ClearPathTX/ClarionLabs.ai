import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { TemplateDetail } from '../TemplateDetail'
import type {
  Template,
  TemplateRun,
  TemplateRunStatus,
} from '../../../services/templatesApi'

const navigateMock = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>(
    'react-router-dom'
  )
  return {
    ...actual,
    useNavigate: () => navigateMock,
  }
})

const getTemplateMock = vi.fn()
const runTemplateNowMock = vi.fn()
const getTemplateRunMock = vi.fn()
const updateTemplateMock = vi.fn()
const archiveTemplateMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    getTemplate: (...args: unknown[]) => getTemplateMock(...args),
    runTemplateNow: (...args: unknown[]) => runTemplateNowMock(...args),
    getTemplateRun: (...args: unknown[]) => getTemplateRunMock(...args),
    updateTemplate: (...args: unknown[]) => updateTemplateMock(...args),
    archiveTemplate: (...args: unknown[]) => archiveTemplateMock(...args),
  },
}))

// Stub the global nav so we don't drag its module-load deps into the test.
vi.mock('../../../components/navigation/GlobalNav', () => ({
  GlobalNav: () => null,
}))

function makeTemplate(partial: Partial<Template> = {}): Template {
  return {
    id: 7,
    name: 'CPL last 7 days',
    description: 'Tracks blended CPL drift.',
    seed_message: 'How did blended CPL trend in the {{date_range}}?',
    system_prompt_addendum: null,
    default_params: { date_range: 'last_7_days' },
    frozen_block_kinds: null,
    project_id: null,
    source_conversation_id: 1,
    source_message_id: 2,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    archived_at: null,
    ...partial,
  }
}

function makeRun(
  status: TemplateRunStatus,
  partial: Partial<TemplateRun> = {}
): TemplateRun {
  return {
    id: 999,
    template_id: 7,
    schedule_id: null,
    scheduled_at: new Date().toISOString(),
    started_at: null,
    finished_at: null,
    seed_question: 'How did CPL trend?',
    result_blocks: null,
    result_text: null,
    tool_call_log: null,
    error_message: null,
    status,
    created_at: new Date().toISOString(),
    ...partial,
  }
}

function renderAt(id = '7') {
  return render(
    <MemoryRouter initialEntries={[`/analyst/templates/${id}`]}>
      <Routes>
        <Route path="/analyst/templates/:id" element={<TemplateDetail />} />
      </Routes>
    </MemoryRouter>
  )
}

describe('TemplateDetail', () => {
  beforeEach(() => {
    navigateMock.mockClear()
    getTemplateMock.mockReset()
    runTemplateNowMock.mockReset()
    getTemplateRunMock.mockReset()
    updateTemplateMock.mockReset()
    archiveTemplateMock.mockReset()
  })

  it('loads and renders the template fields', async () => {
    getTemplateMock.mockResolvedValue(makeTemplate({ name: 'CPL drift' }))
    renderAt()
    expect(await screen.findByTestId('template-name')).toHaveTextContent(
      'CPL drift'
    )
    expect(screen.getByTestId('template-description')).toHaveTextContent(
      'Tracks blended CPL drift.'
    )
    expect(screen.getByTestId('template-seed').textContent).toMatch(
      /\{\{date_range\}\}/
    )
    expect(screen.getByTestId('template-date-range')).toHaveTextContent(
      'Last 7 days'
    )
  })

  it('renders the schedules slot placeholder for B2 to replace', async () => {
    getTemplateMock.mockResolvedValue(makeTemplate())
    renderAt()
    const slot = await screen.findByTestId('template-schedules-slot')
    expect(slot).toBeInTheDocument()
    expect(slot.textContent).toMatch(/Schedules — loaded by B2/)
  })

  it('Run-now navigates with context_template_run_id when the first poll succeeds', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    runTemplateNowMock.mockResolvedValue({ run_id: 555, status: 'queued' })
    // First and only poll lands on succeeded — keeps the test under the
    // default 5s timeout (poll cadence is 2s in the component).
    getTemplateRunMock.mockResolvedValue(makeRun('succeeded', { id: 555 }))

    renderAt()
    const runBtn = await screen.findByTestId('template-run-now-btn')
    await user.click(runBtn)
    expect(runTemplateNowMock).toHaveBeenCalledWith(7)

    // Wait for the natural poll tick to fire (2s) and the navigation to land.
    await waitFor(
      () =>
        expect(navigateMock).toHaveBeenCalledWith(
          '/analyst?context_template_run_id=555'
        ),
      { timeout: 4000 }
    )
  })

  it('shows the inline error banner when the run terminates as failed', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    runTemplateNowMock.mockResolvedValue({ run_id: 9, status: 'queued' })
    getTemplateRunMock.mockResolvedValue(
      makeRun('failed', { id: 9, error_message: 'Rate-limited by Meta' })
    )

    renderAt()
    await user.click(await screen.findByTestId('template-run-now-btn'))
    const err = await screen.findByTestId('template-run-error', {}, { timeout: 4000 })
    expect(err.textContent).toMatch(/run failed/i)
    expect(navigateMock).not.toHaveBeenCalled()
  })

  it('renders an error surface when the template fails to load', async () => {
    getTemplateMock.mockRejectedValue(new Error('Not found'))
    renderAt('999')
    expect(await screen.findByText(/Not found/)).toBeInTheDocument()
  })

  it('Edit → Save patches via templatesApi.updateTemplate', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    updateTemplateMock.mockResolvedValue(
      makeTemplate({ id: 7, name: 'Renamed' })
    )
    renderAt()
    await user.click(await screen.findByTestId('template-edit-btn'))
    const nameInput = (await screen.findByTestId(
      'template-name-input'
    )) as HTMLInputElement
    await user.clear(nameInput)
    await user.type(nameInput, 'Renamed')
    await user.click(screen.getByTestId('template-save-btn'))
    await waitFor(() =>
      expect(updateTemplateMock).toHaveBeenCalledWith(
        7,
        expect.objectContaining({ name: 'Renamed' })
      )
    )
  })
})
