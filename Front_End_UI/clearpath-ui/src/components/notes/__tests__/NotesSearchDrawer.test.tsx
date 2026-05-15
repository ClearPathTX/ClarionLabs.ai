import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { NotesSearchDrawer } from '../NotesSearchDrawer'
import type { NoteSearchHit } from '../../../services/notesApi'
import type { Conversation } from '../../../services/conversationApi'

const searchNotesMock = vi.fn()
vi.mock('../../../services/notesApi', () => ({
  default: {
    listNotesForMessage: vi.fn(),
    createNote: vi.fn(),
    updateNote: vi.fn(),
    deleteNote: vi.fn(),
    searchNotes: (...args: unknown[]) => searchNotesMock(...args),
  },
}))

const getConversationsMock = vi.fn()
vi.mock('../../../services/conversationApi', () => ({
  conversationApi: {
    getConversations: (...args: unknown[]) => getConversationsMock(...args),
  },
}))

function makeHit(partial: Partial<NoteSearchHit> = {}): NoteSearchHit {
  return {
    id: 1,
    message_id: 200,
    conversation_id: 50,
    note_text: 'CPL spike worth investigating next week',
    rank: 0.5,
    created_at: new Date(Date.now() - 60_000).toISOString(),
    snippet: '<mark>CPL</mark> spike worth investigating next week',
    ...partial,
  }
}

function makeConv(partial: Partial<Conversation> = {}): Conversation {
  return {
    id: 50,
    title: 'Phoenix CPL review',
    is_pinned: false,
    is_archived: false,
    tags: [],
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
    message_count: 5,
    ...partial,
  }
}

describe('NotesSearchDrawer', () => {
  beforeEach(() => {
    searchNotesMock.mockReset()
    getConversationsMock.mockReset()
    getConversationsMock.mockResolvedValue([makeConv()])
  })

  afterEach(() => {
    // Defensive: a fake-timer test that times out can leave the harness in
    // fake-timer mode, which freezes every subsequent debounced test.
    vi.useRealTimers()
  })

  it('shows the empty-state copy when the query is blank', () => {
    render(
      <NotesSearchDrawer query="" onSelectConversation={vi.fn()} />
    )
    expect(
      screen.getByText(/Start typing to search your notes/i)
    ).toBeInTheDocument()
    expect(searchNotesMock).not.toHaveBeenCalled()
  })

  it('debounces the query and only calls searchNotes once for the final value', async () => {
    searchNotesMock.mockResolvedValue([])
    const { rerender } = render(
      <NotesSearchDrawer query="c" onSelectConversation={vi.fn()} />
    )
    rerender(<NotesSearchDrawer query="cp" onSelectConversation={vi.fn()} />)
    rerender(<NotesSearchDrawer query="cpl" onSelectConversation={vi.fn()} />)
    // After the 300ms debounce, exactly one search fires for the latest value.
    await waitFor(() =>
      expect(searchNotesMock).toHaveBeenCalledTimes(1)
    )
    expect(searchNotesMock).toHaveBeenCalledWith({
      q: 'cpl',
      projectId: undefined,
      limit: 20,
    })
  })

  it('renders one row per hit with the conversation title and a "View in thread" link', async () => {
    searchNotesMock.mockResolvedValue([
      makeHit({ id: 1, conversation_id: 50, note_text: 'Phoenix CPL' }),
    ])
    render(
      <NotesSearchDrawer query="phoenix" onSelectConversation={vi.fn()} />
    )
    await waitFor(() => {
      expect(screen.getByText('Phoenix CPL')).toBeInTheDocument()
    })
    expect(screen.getByText('Phoenix CPL review')).toBeInTheDocument()
    expect(screen.getByText('View in thread')).toBeInTheDocument()
  })

  it('clicking a result fires onSelectConversation with conv + message ids', async () => {
    const user = userEvent.setup()
    const onSelect = vi.fn()
    searchNotesMock.mockResolvedValue([
      makeHit({ id: 1, message_id: 200, conversation_id: 50 }),
    ])
    render(
      <NotesSearchDrawer query="phoenix" onSelectConversation={onSelect} />
    )
    await waitFor(() => screen.getByText(/View in thread/i))
    await user.click(screen.getByRole('button', { name: /View note in/i }))
    expect(onSelect).toHaveBeenCalledWith(50, 200)
  })

  it('renders the no-hits empty state', async () => {
    searchNotesMock.mockResolvedValue([])
    render(
      <NotesSearchDrawer query="zzznomatch" onSelectConversation={vi.fn()} />
    )
    await waitFor(() => {
      expect(
        screen.getByText(/No notes match — try fewer words/i)
      ).toBeInTheDocument()
    })
  })

  it('renders the error state when the search throws', async () => {
    searchNotesMock.mockRejectedValue(new Error('network down'))
    render(
      <NotesSearchDrawer query="anything" onSelectConversation={vi.fn()} />
    )
    await waitFor(() => {
      expect(screen.getByText(/Search failed/i)).toBeInTheDocument()
    })
  })

  it('truncates note text longer than 200 chars with an ellipsis', async () => {
    const long = 'A'.repeat(250)
    searchNotesMock.mockResolvedValue([
      makeHit({ id: 1, note_text: long }),
    ])
    render(
      <NotesSearchDrawer query="aaa" onSelectConversation={vi.fn()} />
    )
    await waitFor(() => {
      const truncated = screen.getByText(/A{200}…/)
      expect(truncated).toBeInTheDocument()
    })
  })

  it('does NOT render the raw <mark> markup in the snippet (v1 ignores highlights)', async () => {
    searchNotesMock.mockResolvedValue([
      makeHit({
        id: 1,
        note_text: 'CPL spike',
        snippet: '<mark>CPL</mark> spike',
      }),
    ])
    const { container } = render(
      <NotesSearchDrawer query="cpl" onSelectConversation={vi.fn()} />
    )
    await waitFor(() => screen.getByText('CPL spike'))
    expect(container.querySelector('mark')).toBeNull()
  })
})
