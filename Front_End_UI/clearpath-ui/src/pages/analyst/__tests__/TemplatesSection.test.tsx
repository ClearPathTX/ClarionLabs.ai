import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { TemplatesSection } from '../TemplatesSection'
import type { Template } from '../../../services/templatesApi'
import type { Project } from '../../../services/projectsApi'

// Mirror the AnomaliesSection test pattern — capture navigations without
// mounting a Routes tree.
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

const listTemplatesMock = vi.fn()
const listTemplateSummaryMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    listTemplates: (...args: unknown[]) => listTemplatesMock(...args),
    listTemplateSummary: (...args: unknown[]) => listTemplateSummaryMock(...args),
  },
}))

const listProjectsMock = vi.fn()
vi.mock('../../../services/projectsApi', () => ({
  projectsApi: {
    list: (...args: unknown[]) => listProjectsMock(...args),
  },
}))

function makeTemplate(partial: Partial<Template> = {}): Template {
  return {
    id: 1,
    name: 'CPL trend last 7 days',
    description: null,
    seed_message: 'How did CPL trend last {{date_range}}?',
    system_prompt_addendum: null,
    default_params: { date_range: 'last_7_days' },
    frozen_block_kinds: null,
    project_id: null,
    source_conversation_id: null,
    source_message_id: null,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    archived_at: null,
    ...partial,
  }
}

function makeProject(partial: Partial<Project> = {}): Project {
  return {
    id: 1,
    name: 'Phoenix Search',
    color: null,
    icon: null,
    context_instructions: null,
    is_archived: false,
    sort_order: 1,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    thread_count: 0,
    artifact_count: 0,
    ...partial,
  }
}

function renderWithRouter(ui: React.ReactNode) {
  return render(<MemoryRouter>{ui}</MemoryRouter>)
}

describe('TemplatesSection', () => {
  beforeEach(() => {
    navigateMock.mockClear()
    listTemplatesMock.mockReset()
    listProjectsMock.mockReset()
    listTemplateSummaryMock.mockReset()
    listProjectsMock.mockResolvedValue([])
    // Summary endpoint is best-effort — tests don't rely on its shape, but
    // it must resolve so the Promise.all() doesn't hang. Default to empty
    // so dot badges stay absent unless a test opts in.
    listTemplateSummaryMock.mockResolvedValue([])
  })

  it('renders the empty-state copy when no templates exist', async () => {
    listTemplatesMock.mockResolvedValue([])
    renderWithRouter(<TemplatesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('templates-empty')).toBeInTheDocument()
    )
    expect(
      screen.getByText(/save any thread to re-run it later/i)
    ).toBeInTheDocument()
  })

  it('groups templates by project name and lists uncategorized last', async () => {
    const phoenix = makeProject({ id: 10, name: 'Phoenix Search' })
    const tempe = makeProject({ id: 11, name: 'Tempe Brand', sort_order: 2 })
    listProjectsMock.mockResolvedValue([phoenix, tempe])
    listTemplatesMock.mockResolvedValue([
      makeTemplate({ id: 1, name: 'Phoenix CPL', project_id: 10 }),
      makeTemplate({ id: 2, name: 'Tempe Brand CPL', project_id: 11 }),
      makeTemplate({ id: 3, name: 'Org-wide drift', project_id: null }),
    ])
    renderWithRouter(<TemplatesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('templates-row-1')).toBeInTheDocument()
    )
    // Each row renders.
    expect(screen.getByTestId('templates-row-1')).toBeInTheDocument()
    expect(screen.getByTestId('templates-row-2')).toBeInTheDocument()
    expect(screen.getByTestId('templates-row-3')).toBeInTheDocument()
    // Project subheaders render as text.
    expect(screen.getByText('Phoenix Search')).toBeInTheDocument()
    expect(screen.getByText('Tempe Brand')).toBeInTheDocument()
    expect(screen.getByText('Uncategorized')).toBeInTheDocument()
    // Uncategorized group is the last group node — appears after Tempe Brand.
    const phoenixGroup = screen.getByTestId('templates-group-10')
    const tempeGroup = screen.getByTestId('templates-group-11')
    const uncategorizedGroup = screen.getByTestId('templates-group-uncategorized')
    expect(
      phoenixGroup.compareDocumentPosition(uncategorizedGroup) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
    expect(
      tempeGroup.compareDocumentPosition(uncategorizedGroup) &
        Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy()
  })

  it('clicking a row navigates to the template detail page', async () => {
    const user = userEvent.setup()
    listTemplatesMock.mockResolvedValue([
      makeTemplate({ id: 42, name: 'Foo' }),
    ])
    renderWithRouter(<TemplatesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('templates-row-42')).toBeInTheDocument()
    )
    await user.click(screen.getByTestId('templates-row-42'))
    expect(navigateMock).toHaveBeenCalledTimes(1)
    // Phase D: sidebar links into the workbench shell via ?template_id=
    // rather than the old /templates/:id route (which is now a redirect).
    expect(navigateMock).toHaveBeenCalledWith(
      '/analyst/templates?template_id=42',
    )
  })

  it('+ button navigates to the templates list page', async () => {
    const user = userEvent.setup()
    listTemplatesMock.mockResolvedValue([
      makeTemplate({ id: 1, name: 'Foo' }),
    ])
    renderWithRouter(<TemplatesSection />)
    await waitFor(() =>
      expect(screen.getByTestId('templates-add-btn')).toBeInTheDocument()
    )
    await user.click(screen.getByTestId('templates-add-btn'))
    expect(navigateMock).toHaveBeenCalledWith('/analyst/templates')
  })

  it('collapsed mode renders just an icon when templates exist', async () => {
    listTemplatesMock.mockResolvedValue([
      makeTemplate({ id: 1 }),
      makeTemplate({ id: 2 }),
    ])
    const onExpand = vi.fn()
    renderWithRouter(<TemplatesSection collapsed onExpand={onExpand} />)
    const btn = await screen.findByRole('button', {
      name: /Templates \(2\)/,
    })
    expect(btn).toBeInTheDocument()
    expect(screen.queryByTestId('templates-section')).not.toBeInTheDocument()
    const user = userEvent.setup()
    await user.click(btn)
    expect(onExpand).toHaveBeenCalledTimes(1)
  })

  it('collapsed mode renders nothing when there are zero templates', async () => {
    listTemplatesMock.mockResolvedValue([])
    const { container } = renderWithRouter(
      <TemplatesSection collapsed onExpand={vi.fn()} />
    )
    await waitFor(() => expect(listTemplatesMock).toHaveBeenCalled())
    expect(container.firstChild).toBeNull()
  })
})
