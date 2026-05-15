import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SaveAsTemplateModal } from '../SaveAsTemplateModal'
import type {
  SaveAsTemplateDraft,
  Template,
} from '../../../services/templatesApi'

const saveConversationAsTemplateMock = vi.fn()
const createTemplateMock = vi.fn()
vi.mock('../../../services/templatesApi', () => ({
  default: {
    saveConversationAsTemplate: (...args: unknown[]) =>
      saveConversationAsTemplateMock(...args),
    createTemplate: (...args: unknown[]) => createTemplateMock(...args),
  },
}))

function makeDraft(partial: Partial<SaveAsTemplateDraft> = {}): SaveAsTemplateDraft {
  return {
    name: 'CPL trend last 7 days',
    seed_message: 'How did CPL trend in the {{date_range}}?',
    detected_date_range: 'last 7 days',
    source_conversation_id: 9,
    source_message_id: 42,
    ...partial,
  }
}

function makeTemplate(partial: Partial<Template> = {}): Template {
  return {
    id: 100,
    name: 'CPL trend',
    description: null,
    seed_message: 'How did CPL trend?',
    system_prompt_addendum: null,
    default_params: { date_range: 'last_7_days' },
    frozen_block_kinds: null,
    project_id: null,
    source_conversation_id: 9,
    source_message_id: 42,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    archived_at: null,
    ...partial,
  }
}

describe('SaveAsTemplateModal', () => {
  beforeEach(() => {
    saveConversationAsTemplateMock.mockReset()
    createTemplateMock.mockReset()
  })

  it('renders nothing when isOpen is false', () => {
    const { container } = render(
      <SaveAsTemplateModal
        isOpen={false}
        onClose={vi.fn()}
        conversationId={1}
      />
    )
    expect(container.firstChild).toBeNull()
  })

  it('fetches the draft on open and pre-fills name + seed', async () => {
    const draft = makeDraft({ name: 'My CPL', seed_message: 'Why?' })
    saveConversationAsTemplateMock.mockResolvedValue(draft)
    render(
      <SaveAsTemplateModal isOpen onClose={vi.fn()} conversationId={9} />
    )
    await waitFor(() =>
      expect(saveConversationAsTemplateMock).toHaveBeenCalledWith(9)
    )
    const nameInput = await screen.findByTestId('save-as-template-name')
    expect((nameInput as HTMLInputElement).value).toBe('My CPL')
    const seedInput = screen.getByTestId('save-as-template-seed')
    expect((seedInput as HTMLTextAreaElement).value).toBe('Why?')
  })

  it('renders the detected-date-range hint when the backend flagged one', async () => {
    saveConversationAsTemplateMock.mockResolvedValue(
      makeDraft({ detected_date_range: 'last 14 days' })
    )
    render(
      <SaveAsTemplateModal isOpen onClose={vi.fn()} conversationId={1} />
    )
    const hint = await screen.findByTestId('save-as-template-detected-hint')
    expect(hint.textContent).toMatch(/last 14 days/)
    expect(hint.textContent).toMatch(/\{\{date_range\}\}/)
  })

  it('hides the hint when the backend did not detect a date range', async () => {
    saveConversationAsTemplateMock.mockResolvedValue(
      makeDraft({ detected_date_range: null })
    )
    render(
      <SaveAsTemplateModal isOpen onClose={vi.fn()} conversationId={1} />
    )
    await screen.findByTestId('save-as-template-name')
    expect(
      screen.queryByTestId('save-as-template-detected-hint')
    ).not.toBeInTheDocument()
  })

  it('Save calls createTemplate with edited fields and the draft pointers', async () => {
    const user = userEvent.setup()
    saveConversationAsTemplateMock.mockResolvedValue(
      makeDraft({ source_conversation_id: 9, source_message_id: 42 })
    )
    createTemplateMock.mockResolvedValue(makeTemplate({ id: 100 }))
    const onSaved = vi.fn()
    const onClose = vi.fn()
    render(
      <SaveAsTemplateModal
        isOpen
        onClose={onClose}
        conversationId={9}
        onSaved={onSaved}
      />
    )
    const nameInput = (await screen.findByTestId(
      'save-as-template-name'
    )) as HTMLInputElement
    await user.clear(nameInput)
    await user.type(nameInput, 'Edited name')
    // Switch to a different date range so the payload shows the edit.
    const select = screen.getByTestId(
      'save-as-template-date-range'
    ) as HTMLSelectElement
    await user.selectOptions(select, 'last_30_days')
    await user.click(screen.getByTestId('save-as-template-save-btn'))

    await waitFor(() => expect(createTemplateMock).toHaveBeenCalledTimes(1))
    const payload = createTemplateMock.mock.calls[0][0]
    expect(payload.name).toBe('Edited name')
    expect(payload.default_params.date_range).toBe('last_30_days')
    expect(payload.source_conversation_id).toBe(9)
    expect(payload.source_message_id).toBe(42)
    expect(onSaved).toHaveBeenCalledTimes(1)
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('renders an inline error if createTemplate throws', async () => {
    const user = userEvent.setup()
    saveConversationAsTemplateMock.mockResolvedValue(makeDraft())
    createTemplateMock.mockRejectedValue(new Error('Validation: name required'))
    render(
      <SaveAsTemplateModal isOpen onClose={vi.fn()} conversationId={1} />
    )
    await screen.findByTestId('save-as-template-name')
    await user.click(screen.getByTestId('save-as-template-save-btn'))
    const err = await screen.findByTestId('save-as-template-error')
    expect(err.textContent).toMatch(/Validation: name required/)
  })

  it('clicking the backdrop closes the modal', async () => {
    const user = userEvent.setup()
    saveConversationAsTemplateMock.mockResolvedValue(makeDraft())
    const onClose = vi.fn()
    render(
      <SaveAsTemplateModal isOpen onClose={onClose} conversationId={1} />
    )
    await screen.findByTestId('save-as-template-name')
    const backdrop = screen.getByTestId('save-as-template-modal')
    await user.click(backdrop)
    expect(onClose).toHaveBeenCalled()
  })

  it('using the test draft prop bypasses the API for fast rendering', () => {
    const draft = makeDraft({ name: 'Pre-filled' })
    render(
      <SaveAsTemplateModal
        isOpen
        onClose={vi.fn()}
        conversationId={1}
        __testDraft={draft}
      />
    )
    expect(saveConversationAsTemplateMock).not.toHaveBeenCalled()
    expect(
      (screen.getByTestId('save-as-template-name') as HTMLInputElement).value
    ).toBe('Pre-filled')
  })
})
