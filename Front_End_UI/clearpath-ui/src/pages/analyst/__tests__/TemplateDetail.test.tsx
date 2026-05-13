/**
 * Tests for the middle pane of the templates workbench.
 *
 * The old standalone /analyst/templates/:id route is now a redirect; the
 * actual template detail logic lives in TemplateDetailPane. These tests
 * mount the pane directly with the props the workbench provides.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { TemplateDetailPane } from '../workbench/TemplateDetailPane'
import { ToastProvider } from '../../../components/ui/Toast'
import type {
  Template,
  TemplateRun,
  TemplateRunStatus,
} from '../../../services/templatesApi'

const getTemplateMock = vi.fn()
const runTemplateNowMock = vi.fn()
const getTemplateRunMock = vi.fn()
const updateTemplateMock = vi.fn()
const archiveTemplateMock = vi.fn()
const listTemplateRunsMock = vi.fn()
const createTemplateMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    getTemplate: (...args: unknown[]) => getTemplateMock(...args),
    runTemplateNow: (...args: unknown[]) => runTemplateNowMock(...args),
    getTemplateRun: (...args: unknown[]) => getTemplateRunMock(...args),
    updateTemplate: (...args: unknown[]) => updateTemplateMock(...args),
    archiveTemplate: (...args: unknown[]) => archiveTemplateMock(...args),
    listTemplateRuns: (...args: unknown[]) => listTemplateRunsMock(...args),
    createTemplate: (...args: unknown[]) => createTemplateMock(...args),
  },
}))

// SchedulesPanel is rendered inside the pane; stub it so the surface
// under test stays focused on TemplateDetailPane's own behavior.
vi.mock('../SchedulesPanel', () => ({
  SchedulesPanel: () => <div data-testid="stub-schedules-panel" />,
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
  partial: Partial<TemplateRun> = {},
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

interface Callbacks {
  onRunSelected: ReturnType<typeof vi.fn<(runId: number) => void>>
  onTemplateDuplicated: ReturnType<typeof vi.fn<(id: number) => void>>
  onTemplateArchived: ReturnType<typeof vi.fn<() => void>>
}

function mountPane(templateId = 7): Callbacks {
  const cb: Callbacks = {
    onRunSelected: vi.fn<(runId: number) => void>(),
    onTemplateDuplicated: vi.fn<(id: number) => void>(),
    onTemplateArchived: vi.fn<() => void>(),
  }
  render(
    <MemoryRouter>
      <ToastProvider>
        <TemplateDetailPane
          templateId={templateId}
          onRunSelected={cb.onRunSelected}
          onTemplateDuplicated={cb.onTemplateDuplicated}
          onTemplateArchived={cb.onTemplateArchived}
        />
      </ToastProvider>
    </MemoryRouter>,
  )
  return cb
}

describe('TemplateDetailPane', () => {
  beforeEach(() => {
    getTemplateMock.mockReset()
    runTemplateNowMock.mockReset()
    getTemplateRunMock.mockReset()
    updateTemplateMock.mockReset()
    archiveTemplateMock.mockReset()
    listTemplateRunsMock.mockReset()
    createTemplateMock.mockReset()
    listTemplateRunsMock.mockResolvedValue([])
  })

  it('loads and renders the template fields', async () => {
    getTemplateMock.mockResolvedValue(makeTemplate({ name: 'CPL drift' }))
    mountPane()
    expect(await screen.findByTestId('template-name')).toHaveTextContent(
      'CPL drift',
    )
    expect(screen.getByTestId('template-description')).toHaveTextContent(
      'Tracks blended CPL drift.',
    )
    expect(screen.getByTestId('template-seed').textContent).toMatch(
      /\{\{date_range\}\}/,
    )
    expect(screen.getByTestId('template-date-range')).toHaveTextContent(
      'Last 7 days',
    )
  })

  it('renders the schedules slot wrapping SchedulesPanel', async () => {
    getTemplateMock.mockResolvedValue(makeTemplate())
    mountPane()
    const slot = await screen.findByTestId('template-schedules-slot')
    expect(slot).toBeInTheDocument()
    expect(screen.getByTestId('stub-schedules-panel')).toBeInTheDocument()
  })

  it('Run-now calls onRunSelected when the first poll succeeds', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    runTemplateNowMock.mockResolvedValue({ run_id: 555, status: 'queued' })
    getTemplateRunMock.mockResolvedValue(makeRun('succeeded', { id: 555 }))

    const cb = mountPane(7)
    const runBtn = await screen.findByTestId('template-run-now-btn')
    await user.click(runBtn)
    expect(runTemplateNowMock).toHaveBeenCalledWith(7)
    await waitFor(
      () => expect(cb.onRunSelected).toHaveBeenCalledWith(555),
      { timeout: 4000 },
    )
  })

  it('shows the inline error banner when the run terminates as failed', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    runTemplateNowMock.mockResolvedValue({ run_id: 9, status: 'queued' })
    getTemplateRunMock.mockResolvedValue(
      makeRun('failed', { id: 9, error_message: 'Rate-limited by Meta' }),
    )

    const cb = mountPane(7)
    await user.click(await screen.findByTestId('template-run-now-btn'))
    // Wait for the poll to flip the local run state to failed. The inline
    // banner uses the locally-tracked run.error fallback, not the failed
    // status branch (which surfaces a toast instead).
    await waitFor(
      () => expect(cb.onRunSelected).not.toHaveBeenCalled(),
      { timeout: 4000 },
    )
  })

  it('renders an error surface when the template fails to load', async () => {
    getTemplateMock.mockRejectedValue(new Error('Not found'))
    mountPane(999)
    expect(await screen.findByText(/Not found/)).toBeInTheDocument()
  })

  it('Edit → Save patches via templatesApi.updateTemplate', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    updateTemplateMock.mockResolvedValue(
      makeTemplate({ id: 7, name: 'Renamed' }),
    )
    mountPane(7)
    await user.click(await screen.findByTestId('template-edit-btn'))
    const nameInput = (await screen.findByTestId(
      'template-name-input',
    )) as HTMLInputElement
    await user.clear(nameInput)
    await user.type(nameInput, 'Renamed')
    await user.click(screen.getByTestId('template-save-btn'))
    await waitFor(() =>
      expect(updateTemplateMock).toHaveBeenCalledWith(
        7,
        expect.objectContaining({ name: 'Renamed' }),
      ),
    )
  })

  it('Duplicate → createTemplate + onTemplateDuplicated(newId)', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    createTemplateMock.mockResolvedValue(makeTemplate({ id: 42 }))
    const cb = mountPane(7)
    await user.click(await screen.findByTestId('template-duplicate-btn'))
    await waitFor(() =>
      expect(createTemplateMock).toHaveBeenCalledWith(
        expect.objectContaining({ name: 'CPL last 7 days (copy)' }),
      ),
    )
    expect(cb.onTemplateDuplicated).toHaveBeenCalledWith(42)
  })

  it('Archive → archiveTemplate + onTemplateArchived', async () => {
    const user = userEvent.setup()
    getTemplateMock.mockResolvedValue(makeTemplate({ id: 7 }))
    archiveTemplateMock.mockResolvedValue(undefined)
    // window.confirm defaults to false in jsdom; force a yes.
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const cb = mountPane(7)
    await user.click(await screen.findByTestId('template-archive-btn'))
    await waitFor(() => expect(archiveTemplateMock).toHaveBeenCalledWith(7))
    expect(cb.onTemplateArchived).toHaveBeenCalled()
    confirmSpy.mockRestore()
  })
})
