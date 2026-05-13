import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MessageNoteComposer } from '../MessageNoteComposer'
import type { MessageNote } from '../../../services/notesApi'

const createNoteMock = vi.fn()
vi.mock('../../../services/notesApi', () => ({
  default: {
    listNotesForMessage: vi.fn(),
    createNote: (...args: unknown[]) => createNoteMock(...args),
    updateNote: vi.fn(),
    deleteNote: vi.fn(),
    searchNotes: vi.fn(),
  },
}))

function makeNote(partial: Partial<MessageNote> = {}): MessageNote {
  return {
    id: 1,
    message_id: 100,
    author_user_id: 1,
    note_text: 'A note',
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    ...partial,
  }
}

describe('MessageNoteComposer', () => {
  beforeEach(() => {
    createNoteMock.mockReset()
  })

  it('starts collapsed and shows the "Add note" affordance', () => {
    render(<MessageNoteComposer messageId={42} />)
    expect(
      screen.getByRole('button', { name: /add a note to this message/i })
    ).toBeInTheDocument()
    expect(
      screen.queryByRole('textbox', { name: /new note text/i })
    ).not.toBeInTheDocument()
  })

  it('expands the textarea on click', async () => {
    const user = userEvent.setup()
    render(<MessageNoteComposer messageId={42} />)
    await user.click(screen.getByRole('button', { name: /add a note/i }))
    expect(
      screen.getByRole('textbox', { name: /new note text/i })
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  })

  it('Save click calls createNote and fires onCreated', async () => {
    const user = userEvent.setup()
    const onCreated = vi.fn()
    createNoteMock.mockResolvedValue(makeNote({ note_text: 'Hello world' }))
    render(<MessageNoteComposer messageId={42} onCreated={onCreated} />)
    await user.click(screen.getByRole('button', { name: /add a note/i }))
    const ta = screen.getByRole('textbox', { name: /new note text/i })
    await user.type(ta, 'Hello world')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(createNoteMock).toHaveBeenCalledWith(42, 'Hello world')
    )
    expect(onCreated).toHaveBeenCalledTimes(1)
    // collapsed back to the affordance after success
    expect(
      screen.getByRole('button', { name: /add a note/i })
    ).toBeInTheDocument()
  })

  it('auto-saves on blur when the draft is non-empty', async () => {
    const user = userEvent.setup()
    const onCreated = vi.fn()
    createNoteMock.mockResolvedValue(makeNote({ note_text: 'Quick capture' }))
    render(
      <>
        <MessageNoteComposer messageId={7} onCreated={onCreated} />
        <button>Other</button>
      </>
    )
    await user.click(screen.getByRole('button', { name: /add a note/i }))
    await user.type(
      screen.getByRole('textbox', { name: /new note text/i }),
      'Quick capture'
    )
    // Blur the textarea by clicking elsewhere.
    await user.click(screen.getByRole('button', { name: 'Other' }))
    await waitFor(() =>
      expect(createNoteMock).toHaveBeenCalledWith(7, 'Quick capture')
    )
    expect(onCreated).toHaveBeenCalledTimes(1)
  })

  it('does not auto-save on blur when the draft is empty', async () => {
    const user = userEvent.setup()
    render(
      <>
        <MessageNoteComposer messageId={1} />
        <button>Other</button>
      </>
    )
    await user.click(screen.getByRole('button', { name: /add a note/i }))
    // Click outside without typing.
    await user.click(screen.getByRole('button', { name: 'Other' }))
    expect(createNoteMock).not.toHaveBeenCalled()
  })

  it('Cancel resets the draft and collapses', async () => {
    const user = userEvent.setup()
    render(<MessageNoteComposer messageId={1} />)
    await user.click(screen.getByRole('button', { name: /add a note/i }))
    await user.type(
      screen.getByRole('textbox', { name: /new note text/i }),
      'Draft text'
    )
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(createNoteMock).not.toHaveBeenCalled()
    expect(
      screen.getByRole('button', { name: /add a note/i })
    ).toBeInTheDocument()
  })

  it('shows an inline error and keeps the draft when create fails', async () => {
    const user = userEvent.setup()
    createNoteMock.mockRejectedValue(new Error('Server boom'))
    render(<MessageNoteComposer messageId={1} />)
    await user.click(screen.getByRole('button', { name: /add a note/i }))
    const ta = screen.getByRole('textbox', { name: /new note text/i })
    await user.type(ta, 'Will fail')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(/Server boom/i)
    )
    // Draft preserved.
    expect(
      screen.getByRole('textbox', { name: /new note text/i })
    ).toHaveValue('Will fail')
  })
})
