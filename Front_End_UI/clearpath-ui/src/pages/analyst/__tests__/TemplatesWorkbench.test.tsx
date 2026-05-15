/**
 * Tests for the Phase D templates workbench shell.
 *
 * Asserts URL-params → pane-rendering matrix and the lift-state callbacks
 * the panes invoke (rail click updates ?template_id; run row click updates
 * ?run_id; selecting a new template clears run_id; etc.).
 *
 * The pane internals are stubbed so the test stays focused on the shell's
 * orchestration logic.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { TemplatesWorkbench } from '../TemplatesWorkbench'
import type {
  TemplateSummary,
} from '../../../services/templatesApi'
import type { Project } from '../../../services/projectsApi'

const listTemplateSummaryMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    listTemplateSummary: (...args: unknown[]) =>
      listTemplateSummaryMock(...args),
  },
}))

const projectsListMock = vi.fn()
vi.mock('../../../services/projectsApi', () => ({
  projectsApi: {
    list: (...args: unknown[]) => projectsListMock(...args),
  },
}))

// Stub the heavy panes — we're testing the shell's orchestration, not the
// pane bodies (those are tested separately).
vi.mock('../workbench/TemplateDetailPane', () => ({
  TemplateDetailPane: ({
    templateId,
    onRunSelected,
    onTemplateDuplicated,
    onTemplateArchived,
  }: {
    templateId: number
    onRunSelected: (id: number) => void
    onTemplateDuplicated: (id: number) => void
    onTemplateArchived: () => void
  }) => (
    <div data-testid={`stub-detail-pane-${templateId}`}>
      <button onClick={() => onRunSelected(987)}>fire-run</button>
      <button onClick={() => onTemplateDuplicated(123)}>fire-dup</button>
      <button onClick={() => onTemplateArchived()}>fire-archive</button>
    </div>
  ),
}))

vi.mock('../workbench/TemplateRunDetailPane', () => ({
  TemplateRunDetailPane: ({
    runId,
    onSelectRun,
    onEditTemplate,
  }: {
    runId: number
    onSelectRun: (id: number) => void
    onEditTemplate: () => void
  }) => (
    <div data-testid={`stub-run-pane-${runId}`}>
      <button onClick={() => onSelectRun(555)}>fire-select-run</button>
      <button onClick={() => onEditTemplate()}>fire-edit</button>
    </div>
  ),
}))

vi.mock('../workbench/TemplateRunsListPane', () => ({
  TemplateRunsListPane: ({
    templateId,
    onSelectRun,
  }: {
    templateId: number
    onSelectRun: (id: number) => void
  }) => (
    <div data-testid={`stub-runs-list-${templateId}`}>
      <button onClick={() => onSelectRun(777)}>fire-pick-run</button>
    </div>
  ),
}))

// GlobalNav is unrelated to the test surface and pulls auth / theme deps.
vi.mock('../../../components/navigation/GlobalNav', () => ({
  GlobalNav: () => null,
}))


function makeSummary(partial: Partial<TemplateSummary> = {}): TemplateSummary {
  return {
    template_id: 1,
    name: 'Phoenix CPL',
    description: null,
    project_id: null,
    schedule_count: 0,
    enabled_schedule_count: 0,
    next_run_at: null,
    last_run: null,
    in_flight_count: 0,
    last_5_statuses: [],
    ...partial,
  }
}


function makeProject(partial: Partial<Project> = {}): Project {
  return {
    id: 1,
    name: 'Phoenix',
    color: null,
    icon: null,
    context_instructions: null,
    is_archived: false,
    sort_order: 1,
    created_at: '',
    updated_at: '',
    thread_count: 0,
    artifact_count: 0,
    ...partial,
  }
}


function mountAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <TemplatesWorkbench />
    </MemoryRouter>,
  )
}


describe('TemplatesWorkbench', () => {
  beforeEach(() => {
    listTemplateSummaryMock.mockReset()
    projectsListMock.mockReset()
    listTemplateSummaryMock.mockResolvedValue([])
    projectsListMock.mockResolvedValue([])
  })

  it('renders the empty workbench when there are no templates', async () => {
    mountAt('/analyst/templates')
    await waitFor(() =>
      expect(screen.getByTestId('templates-workbench')).toBeInTheDocument(),
    )
    // Rail shows the icon-led empty state CTA when summary is empty.
    expect(screen.getByTestId('workbench-empty-cta')).toBeInTheDocument()
  })

  it('renders the rail with templates + the middle empty state when no template is selected', async () => {
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1, name: 'Phoenix CPL' }),
      makeSummary({ template_id: 2, name: 'Funnel Weekly' }),
    ])
    mountAt('/analyst/templates')
    await waitFor(() =>
      expect(screen.getByTestId('workbench-rail-row-1')).toBeInTheDocument(),
    )
    expect(screen.getByTestId('workbench-rail-row-2')).toBeInTheDocument()
    // No template_id in the URL → middle pane shows the "Pick a template"
    // empty state. The detail pane stub is NOT mounted.
    expect(screen.queryByTestId(/stub-detail-pane/)).toBeNull()
  })

  it('mounts the detail + runs-list panes when ?template_id is set', async () => {
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1, name: 'Phoenix CPL' }),
    ])
    mountAt('/analyst/templates?template_id=1')
    await waitFor(() =>
      expect(screen.getByTestId('stub-detail-pane-1')).toBeInTheDocument(),
    )
    expect(screen.getByTestId('stub-runs-list-1')).toBeInTheDocument()
    expect(screen.queryByTestId(/stub-run-pane/)).toBeNull()
  })

  it('mounts the run-detail pane when ?run_id is set', async () => {
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1 }),
    ])
    mountAt('/analyst/templates?template_id=1&run_id=42')
    await waitFor(() =>
      expect(screen.getByTestId('stub-detail-pane-1')).toBeInTheDocument(),
    )
    expect(screen.getByTestId('stub-run-pane-42')).toBeInTheDocument()
    expect(screen.queryByTestId(/stub-runs-list/)).toBeNull()
  })

  it('rail click sets ?template_id and clears any existing ?run_id', async () => {
    const user = userEvent.setup()
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1, name: 'One' }),
      makeSummary({ template_id: 2, name: 'Two' }),
    ])
    mountAt('/analyst/templates?template_id=1&run_id=42')
    await waitFor(() =>
      expect(screen.getByTestId('workbench-rail-row-2')).toBeInTheDocument(),
    )
    await user.click(screen.getByTestId('workbench-rail-row-2'))
    await waitFor(() =>
      expect(screen.getByTestId('stub-detail-pane-2')).toBeInTheDocument(),
    )
    // run_id should have been dropped when switching templates.
    expect(screen.queryByTestId(/stub-run-pane/)).toBeNull()
    expect(screen.getByTestId('stub-runs-list-2')).toBeInTheDocument()
  })

  it('runs-list row click sets ?run_id without changing ?template_id', async () => {
    const user = userEvent.setup()
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1 }),
    ])
    mountAt('/analyst/templates?template_id=1')
    await waitFor(() =>
      expect(screen.getByTestId('stub-runs-list-1')).toBeInTheDocument(),
    )
    await user.click(screen.getByText('fire-pick-run'))
    await waitFor(() =>
      expect(screen.getByTestId('stub-run-pane-777')).toBeInTheDocument(),
    )
  })

  it('Run-now success bubbles to the shell and selects the new run', async () => {
    const user = userEvent.setup()
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1 }),
    ])
    mountAt('/analyst/templates?template_id=1')
    await waitFor(() =>
      expect(screen.getByTestId('stub-detail-pane-1')).toBeInTheDocument(),
    )
    await user.click(screen.getByText('fire-run'))
    await waitFor(() =>
      expect(screen.getByTestId('stub-run-pane-987')).toBeInTheDocument(),
    )
  })

  it('Duplicate bubbles up and selects the new template', async () => {
    const user = userEvent.setup()
    // Two calls: first the initial load with one template, then after
    // duplicate we expect a re-fetch with both. The shell uses
    // summaryToken to drive that.
    listTemplateSummaryMock
      .mockResolvedValueOnce([makeSummary({ template_id: 1 })])
      .mockResolvedValueOnce([
        makeSummary({ template_id: 1 }),
        makeSummary({ template_id: 123, name: 'Copy' }),
      ])
    mountAt('/analyst/templates?template_id=1')
    await waitFor(() =>
      expect(screen.getByTestId('stub-detail-pane-1')).toBeInTheDocument(),
    )
    await user.click(screen.getByText('fire-dup'))
    await waitFor(() =>
      expect(screen.getByTestId('stub-detail-pane-123')).toBeInTheDocument(),
    )
  })

  it('Archive clears the URL selection and returns the panes to empty', async () => {
    const user = userEvent.setup()
    listTemplateSummaryMock
      .mockResolvedValueOnce([makeSummary({ template_id: 1 })])
      .mockResolvedValueOnce([]) // after archive, summary is empty
    mountAt('/analyst/templates?template_id=1')
    await waitFor(() =>
      expect(screen.getByTestId('stub-detail-pane-1')).toBeInTheDocument(),
    )
    await user.click(screen.getByText('fire-archive'))
    await waitFor(() =>
      expect(screen.queryByTestId('stub-detail-pane-1')).toBeNull(),
    )
  })

  it('Edit-template from an empty run clears ?run_id', async () => {
    const user = userEvent.setup()
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1 }),
    ])
    mountAt('/analyst/templates?template_id=1&run_id=42')
    await waitFor(() =>
      expect(screen.getByTestId('stub-run-pane-42')).toBeInTheDocument(),
    )
    await user.click(screen.getByText('fire-edit'))
    await waitFor(() =>
      expect(screen.getByTestId('stub-runs-list-1')).toBeInTheDocument(),
    )
    expect(screen.queryByTestId(/stub-run-pane/)).toBeNull()
  })

  it('drops a stale ?template_id silently when the template is unknown', async () => {
    listTemplateSummaryMock.mockResolvedValue([
      makeSummary({ template_id: 1 }),
    ])
    mountAt('/analyst/templates?template_id=99999')
    await waitFor(() =>
      expect(screen.getByTestId('workbench-rail-row-1')).toBeInTheDocument(),
    )
    // The staleness-check effect runs after `loaded` flips true; wait
    // for the unknown id to be dropped before asserting the absence of
    // the detail pane.
    await waitFor(() =>
      expect(screen.queryByTestId('stub-detail-pane-99999')).toBeNull(),
    )
  })
})
