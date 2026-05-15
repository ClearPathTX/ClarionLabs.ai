import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { act } from 'react'
import userEvent from '@testing-library/user-event'
import { MessageNoteList } from '../MessageNoteList'
import type { MessageNote } from '../../../services/notesApi'

const listNotesMock = vi.fn()
const updateNoteMock = vi.fn()
const deleteNoteMock = vi.fn()
const createNoteMock = vi.fn()

vi.mock('../../../services/notesApi', () => ({
  default: {
    listNotesForMessage: (...args: unknown[]) => listNotesMock(...args),
    createNote: (...args: unknown[]) => createNoteMock(...args),
    updateNote: (...args: unknown[]) => updateNoteMock(...args),
    deleteNote: (...args: unknown[]) => deleteNoteMock(...args),
    searchNotes: vi.fn(),
  },
}))

function makeNote(partial: Partial<MessageNote> = {}): MessageNote {
  return {
    id: 1,
    message_id: 100,
    author_user_id: 1,
    note_text: 'My first note',
    created_at: new Date(Date.now() - 5 * 60_000).toISOString(),
    updated_at: new Date(Date.now() - 5 * 60_000).toISOString(),
    ...partial,
  }
}

describe('MessageNoteList', () => {
  beforeEach(() => {
    listNotesMock.mockReset()
    updateNoteMock.mockReset()
    deleteNoteMock.mockReset()
    createNoteMock.mockReset()
  })

  afterEach(() => {
    // Restore real timers if a test forgot or timed out before cleanup.
    vi.useRealTimers()
  })

  it('renders nothing when the API returns zero notes', async () => {
    listNotesMock.mockResolvedValue([])
    const { container } = render(<MessageNoteList messageId={42} />)
    await waitFor(() => expect(listNotesMock).toHaveBeenCalledWith(42))
    expect(container.querySelector('.cla-msg-notes')).toBeNull()
  })

  it('renders one row per note', async () => {
    listNotesMock.mockResolvedValue([
      makeNote({ id: 1, note_text: 'Alpha' }),
      makeNote({ id: 2, note_text: 'Beta' }),
    ])
    render(<MessageNoteList messageId={42} />)
    await waitFor(() => {
      expect(screen.getByText('Alpha')).toBeInTheDocument()
      expect(screen.getByText('Beta')).toBeInTheDocument()
    })
  })

  it('edit pencil swaps the row to a textarea and Save calls updateNote', async () => {
    const user = userEvent.setup()
    listNotesMock.mockResolvedValue([
      makeNote({ id: 1, note_text: 'Original' }),
    ])
    updateNoteMock.mockImplementation(async (id: number, text: string) =>
      makeNote({ id, note_text: text })
    )
    render(<MessageNoteList messageId={42} />)
    await waitFor(() => screen.getByText('Original'))
    await user.click(screen.getByRole('button', { name: /edit note/i }))
    const ta = screen.getByRole('textbox', { name: /edit note text/i })
    await user.clear(ta)
    await user.type(ta, 'Edited!')
    await user.click(screen.getByRole('button', { name: /save note/i }))
    await waitFor(() =>
      expect(updateNoteMock).toHaveBeenCalledWith(1, 'Edited!')
    )
    await waitFor(() => screen.getByText('Edited!'))
  })

  it('Cancel reverts the textarea without calling updateNote', async () => {
    const user = userEvent.setup()
    listNotesMock.mockResolvedValue([makeNote({ id: 1, note_text: 'Hold' })])
    render(<MessageNoteList messageId={42} />)
    await waitFor(() => screen.getByText('Hold'))
    await user.click(screen.getByRole('button', { name: /edit note/i }))
    const ta = screen.getByRole('textbox', { name: /edit note text/i })
    await user.clear(ta)
    await user.type(ta, 'Replacement draft')
    await user.click(screen.getByRole('button', { name: /cancel edit/i }))
    expect(updateNoteMock).not.toHaveBeenCalled()
    expect(screen.getByText('Hold')).toBeInTheDocument()
  })

  it('delete is optimistic: removes the row immediately and calls deleteNote', async () => {
    const user = userEvent.setup()
    listNotesMock.mockResolvedValue([
      makeNote({ id: 9, note_text: 'Goodbye' }),
    ])
    deleteNoteMock.mockResolvedValue(undefined)
    render(<MessageNoteList messageId={42} />)
    await waitFor(() => screen.getByText('Goodbye'))
    await user.click(screen.getByRole('button', { name: /delete note/i }))
    // Row gone immediately (optimistic).
    expect(screen.queryByText('Goodbye')).not.toBeInTheDocument()
    expect(deleteNoteMock).toHaveBeenCalledWith(9)
    // Undo toast visible.
    expect(screen.getByRole('status')).toHaveTextContent(/Note deleted/i)
    expect(screen.getByRole('button', { name: 'Undo' })).toBeInTheDocument()
  })

  it('Undo re-creates the note via createNote with the original text', async () => {
    const user = userEvent.setup()
    listNotesMock.mockResolvedValue([
      makeNote({ id: 9, note_text: 'Recovered text' }),
    ])
    deleteNoteMock.mockResolvedValue(undefined)
    createNoteMock.mockImplementation(async (mid: number, text: string) =>
      makeNote({ id: 99, message_id: mid, note_text: text })
    )
    render(<MessageNoteList messageId={42} />)
    await waitFor(() => screen.getByText('Recovered text'))
    await user.click(screen.getByRole('button', { name: /delete note/i }))
    expect(screen.queryByText('Recovered text')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Undo' }))
    await waitFor(() =>
      expect(createNoteMock).toHaveBeenCalledWith(42, 'Recovered text')
    )
    await waitFor(() => screen.getByText('Recovered text'))
    // Toast dismissed after the undo fires.
    expect(screen.queryByRole('button', { name: 'Undo' })).not.toBeInTheDocument()
  })

  it('Undo toast disappears after the 5-second window elapses', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    listNotesMock.mockResolvedValue([
      makeNote({ id: 9, note_text: 'Vanish' }),
    ])
    deleteNoteMock.mockResolvedValue(undefined)
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    render(<MessageNoteList messageId={42} />)
    await waitFor(() => screen.getByText('Vanish'))
    await user.click(screen.getByRole('button', { name: /delete note/i }))
    expect(screen.getByRole('button', { name: 'Undo' })).toBeInTheDocument()
    await act(async () => {
      vi.advanceTimersByTime(5100)
    })
    expect(
      screen.queryByRole('button', { name: 'Undo' })
    ).not.toBeInTheDocument()
    vi.useRealTimers()
  })

  it('reloads when refreshToken changes', async () => {
    listNotesMock.mockResolvedValue([])
    const { rerender } = render(
      <MessageNoteList messageId={42} refreshToken={0} />
    )
    await waitFor(() => expect(listNotesMock).toHaveBeenCalledTimes(1))
    rerender(<MessageNoteList messageId={42} refreshToken={1} />)
    await waitFor(() => expect(listNotesMock).toHaveBeenCalledTimes(2))
  })
})
