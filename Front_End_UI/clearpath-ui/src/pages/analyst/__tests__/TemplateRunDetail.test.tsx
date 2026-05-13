/**
 * Tests for the right pane of the templates workbench (single-run view).
 *
 * The old standalone /analyst/template-runs/:id route is now a redirect;
 * the actual run-detail logic lives in TemplateRunDetailPane. These tests
 * mount the pane directly with the props the workbench provides.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { TemplateRunDetailPane } from '../workbench/TemplateRunDetailPane'
import { ToastProvider } from '../../../components/ui/Toast'
import type { Template, TemplateRun } from '../../../services/templatesApi'

const getRunMock = vi.fn()
const getTemplateMock = vi.fn()
const listSchedulesMock = vi.fn()
const listTemplateRunsMock = vi.fn()
const runTemplateNowMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    getTemplateRun: (...args: unknown[]) => getRunMock(...args),
    getTemplate: (...args: unknown[]) => getTemplateMock(...args),
    listSchedules: (...args: unknown[]) => listSchedulesMock(...args),
    listTemplateRuns: (...args: unknown[]) => listTemplateRunsMock(...args),
    runTemplateNow: (...args: unknown[]) => runTemplateNowMock(...args),
  },
}))

vi.mock('../../../services/authApi', () => ({
  authApi: {
    getUser: () => ({ timezone: 'America/Phoenix' }),
  },
}))

// Stub BlockDispatcher so the test asserts the integration shape (block
// JSON gets passed into something) without depending on individual block
// view internals (which call hooks like useToast etc.).
vi.mock('../blocks/BlockDispatcher', () => ({
  BlockDispatcher: ({
    block,
  }: {
    block: { block_type?: string; block_id?: string }
  }) => (
    <div data-testid={`stub-block-${block.block_type ?? 'unknown'}`}>
      {block.block_id ?? ''}
    </div>
  ),
}))


function makeRun(partial: Partial<TemplateRun> = {}): TemplateRun {
  return {
    id: 1,
    template_id: 42,
    schedule_id: null,
    scheduled_at: '2026-05-05T15:00:00Z',
    started_at: null,
    finished_at: null,
    seed_question: 'Why did Phoenix CPL move?',
    result_blocks: null,
    result_text: null,
    tool_call_log: null,
    error_message: null,
    status: 'succeeded',
    created_at: '2026-05-05T15:00:00Z',
    ...partial,
  }
}

function makeTemplate(partial: Partial<Template> = {}): Template {
  return {
    id: 42,
    name: 'Phoenix CPL Daily',
    description: null,
    seed_message: 'why?',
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


interface Callbacks {
  onSelectRun: ReturnType<typeof vi.fn<(runId: number) => void>>
  onEditTemplate: ReturnType<typeof vi.fn<() => void>>
}


function mountPane(runId = 1): Callbacks {
  const cb: Callbacks = {
    onSelectRun: vi.fn<(runId: number) => void>(),
    onEditTemplate: vi.fn<() => void>(),
  }
  render(
    <MemoryRouter>
      <ToastProvider>
        <TemplateRunDetailPane
          runId={runId}
          onSelectRun={cb.onSelectRun}
          onEditTemplate={cb.onEditTemplate}
        />
      </ToastProvider>
    </MemoryRouter>,
  )
  return cb
}


describe('TemplateRunDetailPane', () => {
  beforeEach(() => {
    getRunMock.mockReset()
    getTemplateMock.mockReset()
    listSchedulesMock.mockReset()
    listTemplateRunsMock.mockReset()
    runTemplateNowMock.mockReset()
    getTemplateMock.mockResolvedValue(makeTemplate())
    listSchedulesMock.mockResolvedValue([])
    listTemplateRunsMock.mockResolvedValue([])
  })

  it('renders the template name + scheduled date + status pill once loaded', async () => {
    getRunMock.mockResolvedValue(makeRun({ status: 'succeeded' }))
    mountPane()
    await waitFor(() =>
      expect(screen.getByText('Phoenix CPL Daily')).toBeInTheDocument(),
    )
    expect(screen.getByTestId('run-detail-status')).toHaveTextContent(
      'Succeeded',
    )
    expect(screen.getByText(/America\/Phoenix/)).toBeInTheDocument()
  })

  it('renders result_text as prose when status=succeeded', async () => {
    getRunMock.mockResolvedValue(
      makeRun({
        status: 'succeeded',
        result_text: 'Phoenix CPL rose 12% week-over-week.',
      }),
    )
    mountPane()
    await waitFor(() =>
      expect(screen.getByTestId('run-detail-prose')).toHaveTextContent(
        /Phoenix CPL rose 12%/,
      ),
    )
  })

  it('forwards stored result_blocks to BlockDispatcher', async () => {
    getRunMock.mockResolvedValue(
      makeRun({
        status: 'succeeded',
        result_blocks: [
          { block_type: 'headline', block_id: 'h1', highlight: '+12%' },
          { block_type: 'kpi', block_id: 'k1' },
        ],
      }),
    )
    mountPane()
    await waitFor(() =>
      expect(screen.getByTestId('run-detail-blocks')).toBeInTheDocument(),
    )
    expect(screen.getByTestId('stub-block-headline')).toBeInTheDocument()
    expect(screen.getByTestId('stub-block-kpi')).toBeInTheDocument()
  })

  it('falls back to JSON dump for blocks without a block_type', async () => {
    getRunMock.mockResolvedValue(
      makeRun({
        status: 'succeeded',
        result_blocks: [{ weird: 'shape' } as unknown],
      }),
    )
    mountPane()
    await waitFor(() =>
      expect(screen.getByTestId('stored-block-json')).toBeInTheDocument(),
    )
    expect(screen.getByTestId('stored-block-json')).toHaveTextContent('weird')
  })

  it('shows the running banner when the run is still in flight', async () => {
    getRunMock.mockResolvedValue(makeRun({ status: 'running' }))
    mountPane()
    await waitFor(() =>
      expect(screen.getByTestId('run-detail-running')).toBeInTheDocument(),
    )
    expect(screen.getByText(/Run in progress/i)).toBeInTheDocument()
  })

  it('shows the failure banner with error_message when status=failed', async () => {
    getRunMock.mockResolvedValue(
      makeRun({ status: 'failed', error_message: 'tool timeout' }),
    )
    mountPane()
    await waitFor(() =>
      expect(screen.getByTestId('run-detail-failed')).toBeInTheDocument(),
    )
    expect(screen.getByText(/tool timeout/)).toBeInTheDocument()
  })

  it('renders the empty-result message on status=empty with no blocks', async () => {
    getRunMock.mockResolvedValue(
      makeRun({ status: 'empty', result_blocks: [] }),
    )
    mountPane()
    await waitFor(() =>
      expect(
        screen.getByText(/completed but produced no data/i),
      ).toBeInTheDocument(),
    )
  })

  it('renders the "Continue this thread" CTA via AskClarionButton', async () => {
    getRunMock.mockResolvedValue(makeRun({ status: 'succeeded' }))
    mountPane()
    await waitFor(() =>
      expect(
        screen.getByRole('button', { name: 'Continue this thread' }),
      ).toBeInTheDocument(),
    )
  })

  it('surfaces an error banner on getTemplateRun failure', async () => {
    getRunMock.mockRejectedValue(new Error('not found'))
    mountPane()
    await waitFor(() =>
      expect(screen.getByTestId('run-detail-error')).toHaveTextContent(
        /not found/,
      ),
    )
  })

  it('rejects an invalid id (non-positive) with the error banner', async () => {
    mountPane(0)
    await waitFor(() =>
      expect(screen.getByTestId('run-detail-error')).toHaveTextContent(
        /Invalid run id/,
      ),
    )
    expect(getRunMock).not.toHaveBeenCalled()
  })
})
