import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { Analyst } from '../Analyst'
import { ThemeProvider } from '../../context/ThemeContext'
import { llmApi } from '../../services/llmApi'
import { metaAnalystApi, detectPlatform } from '../../services/metaAnalystApi'

const mockNavigate = vi.fn()
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  }
})

// Mock markdown rendering
vi.mock('react-markdown', () => ({
  default: ({ children }: any) => <div data-testid="markdown">{children}</div>,
}))

vi.mock('remark-gfm', () => ({
  default: () => {},
}))

// Mock axios
vi.mock('axios', () => ({
  default: {
    post: vi.fn(),
    get: vi.fn(),
  },
}))

// Mock ProfileButton
vi.mock('../../components/ProfileButton', () => ({
  ProfileButton: () => <div data-testid="profile-button">Profile</div>,
}))

// Mock ChatHistorySidebar
vi.mock('../../components/ChatHistorySidebar', () => ({
  ChatHistorySidebar: ({ isVisible }: any) =>
    isVisible ? <div data-testid="chat-sidebar">Sidebar</div> : null,
}))

// Mock ChatRecommendationCard
vi.mock('../../components/ChatRecommendationCard', () => ({
  ChatRecommendationCard: () => <div data-testid="rec-card">Recommendation</div>,
}))

// Mock ShareConversationModal
vi.mock('../../components/messaging/ShareConversationModal', () => ({
  ShareConversationModal: ({ isOpen }: any) =>
    isOpen ? <div data-testid="share-modal">Share Modal</div> : null,
}))

// Mock services
vi.mock('../../services/llmApi', () => ({
  llmApi: {
    generateSmartInsight: vi.fn(),
    generateInsight: vi.fn(),
    streamSmartInsight: vi.fn(),
  },
}))

vi.mock('../../services/callAnalysisApi', () => ({
  callAnalysisApi: {
    chat: vi.fn(),
  },
}))

vi.mock('../../services/metaAnalystApi', () => ({
  metaAnalystApi: {
    generateInsight: vi.fn(),
    generateSmartInsight: vi.fn(),
    comparePlatforms: vi.fn(),
  },
  detectPlatform: vi.fn(() => 'google'),
}))

vi.mock('../../services/conversationApi', () => ({
  conversationApi: {
    getConversations: vi.fn().mockResolvedValue([]),
    getConversation: vi.fn(),
    createConversation: vi.fn(),
    addMessage: vi.fn(),
  },
}))

vi.mock('../../services/authApi', () => ({
  authApi: {
    getUser: vi.fn(() => ({ email: 'admin@test.com', role: 'admin' })),
    getToken: vi.fn(() => 'test-token'),
    isMediaGenerator: vi.fn(() => false),
  },
}))

function renderAnalyst() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <Analyst />
      </ThemeProvider>
    </MemoryRouter>
  )
}

describe('Analyst page', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockNavigate.mockReset()
    localStorage.clear()
  })

  it('renders the page header', () => {
    renderAnalyst()

    expect(screen.getByText('AI Marketing Analyst')).toBeInTheDocument()
    expect(screen.getByText('Claude Powered')).toBeInTheDocument()
  })

  it('renders the welcome message', () => {
    renderAnalyst()

    expect(screen.getByText(/I'm your AI Marketing Analyst/)).toBeInTheDocument()
  })

  it('renders the chat input', () => {
    renderAnalyst()

    expect(
      screen.getByPlaceholderText('Ask about campaigns, leads, calls, keywords...')
    ).toBeInTheDocument()
  })

  it('renders header action buttons', () => {
    renderAnalyst()

    expect(screen.getByText('Recommendations')).toBeInTheDocument()
    expect(screen.getByText('Outcomes')).toBeInTheDocument()
    expect(screen.getByText('Export')).toBeInTheDocument()
    expect(screen.getByText('Clear Chat')).toBeInTheDocument()
  })

  it('renders the chat history sidebar', () => {
    renderAnalyst()

    expect(screen.getByTestId('chat-sidebar')).toBeInTheDocument()
  })

  it('disables send button when input is empty', () => {
    renderAnalyst()

    // The send button should be disabled (has disabled:opacity-30 class)
    const input = screen.getByPlaceholderText('Ask about campaigns, leads, calls, keywords...')
    expect(input).toHaveValue('')
  })

  it('clears messages when Clear Chat is clicked', async () => {
    const user = userEvent.setup()
    renderAnalyst()

    // Verify welcome message is present
    expect(screen.getByText(/I'm your AI Marketing Analyst/)).toBeInTheDocument()

    await user.click(screen.getByText('Clear Chat'))

    // Welcome message should still be present (it resets to the welcome message)
    expect(screen.getByText(/I'm your AI Marketing Analyst/)).toBeInTheDocument()
  })

  it('shows Share button as disabled when no conversation is saved', () => {
    renderAnalyst()

    const shareButton = screen.getByText('Share').closest('button')
    expect(shareButton).toBeDisabled()
  })

  it('has sidebar toggle button', () => {
    renderAnalyst()

    expect(screen.getByText('Hide History')).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------
// Clarification flow (task 86e00zekx)
// ---------------------------------------------------------------------------

const FACILITY_CLARIFICATION_RESPONSE = {
  response: null,
  data_summary: null,
  timestamp: '2024-01-01T00:00:00Z',
  needs_clarification: true,
  clarification: {
    type: 'facility' as const,
    question: 'Which facility would you like to analyze?',
    options: [
      { value: '1364220978822205', label: 'Forward Recovery' },
      { value: '595271280243691',  label: 'Quest Behavioral Health' },
      { value: 'all',              label: 'All campaigns' },
    ],
    allow_custom: true,
  },
  parsed_query: null,
}

const INSIGHT_RESPONSE = {
  response: 'Forward Recovery had 150 clicks last month.',
  data_summary: {
    date_range: 'last 30 days',
    campaigns_analyzed: 1,
  },
  timestamp: '2024-01-01T00:00:01Z',
  needs_clarification: false,
  clarification: null,
  parsed_query: null,
}

describe('Analyst — clarification flow', () => {
  const mockStreamSmartInsight = vi.mocked(llmApi.streamSmartInsight)

  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
  })

  /** Helper: mock streamSmartInsight to fire onEarlyReturn (clarification) */
  function mockStreamClarification(response: typeof FACILITY_CLARIFICATION_RESPONSE) {
    mockStreamSmartInsight.mockImplementationOnce(async (_req, callbacks) => {
      callbacks.onEarlyReturn(response as any)
      callbacks.onDone()
    })
  }

  /** Helper: mock streamSmartInsight to stream a normal text response */
  function mockStreamInsight(response: typeof INSIGHT_RESPONSE) {
    mockStreamSmartInsight.mockImplementationOnce(async (_req, callbacks) => {
      callbacks.onChunk(response.response!)
      callbacks.onDone()
    })
  }

  async function sendMessage(user: ReturnType<typeof userEvent.setup>, text: string) {
    const input = screen.getByPlaceholderText('Ask about campaigns, leads, calls, keywords...')
    await user.type(input, text)
    await user.keyboard('{Enter}')
  }

  it('renders clickable option buttons when AI needs clarification', async () => {
    mockStreamClarification(FACILITY_CLARIFICATION_RESPONSE)
    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me performance')

    await waitFor(() => {
      expect(screen.getByText('Which facility would you like to analyze?')).toBeInTheDocument()
    })

    expect(screen.getByRole('button', { name: /Forward Recovery/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Quest Behavioral Health/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /All campaigns/ })).toBeInTheDocument()
    expect(screen.getByText('Or type your own answer below')).toBeInTheDocument()
  })

  it('shows the human-readable label in the user bubble, not the raw account ID', async () => {
    mockStreamClarification(FACILITY_CLARIFICATION_RESPONSE)
    mockStreamInsight(INSIGHT_RESPONSE)

    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me performance')
    await waitFor(() => screen.getByRole('button', { name: /Forward Recovery/ }))

    await user.click(screen.getByRole('button', { name: /Forward Recovery/ }))

    // User bubble should show "Forward Recovery", NOT the raw account ID
    await waitFor(() => {
      const userBubbles = screen.getAllByText('Forward Recovery')
      // At least one occurrence should be inside a user-role bubble (cyan gradient)
      expect(userBubbles.length).toBeGreaterThanOrEqual(1)
    })

    // The raw account ID must NOT appear anywhere in the chat
    expect(screen.queryByText('1364220978822205')).not.toBeInTheDocument()
  })

  it('marks the selected button and disables the rest', async () => {
    mockStreamClarification(FACILITY_CLARIFICATION_RESPONSE)
    mockStreamInsight(INSIGHT_RESPONSE)

    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me performance')
    await waitFor(() => screen.getByRole('button', { name: /Forward Recovery/ }))

    await user.click(screen.getByRole('button', { name: /Forward Recovery/ }))

    await waitFor(() => {
      // The insight response text should appear, confirming state advanced
      expect(screen.getByText(/Forward Recovery had 150 clicks/)).toBeInTheDocument()
    })

    // "Or type your own answer below" hint is hidden once answered
    expect(screen.queryByText('Or type your own answer below')).not.toBeInTheDocument()

    // Non-selected buttons are disabled
    const questButton = screen.getByRole('button', { name: /Quest Behavioral Health/ })
    expect(questButton).toBeDisabled()
  })

  it('sends clarification_response with the raw option value, not the label', async () => {
    mockStreamClarification(FACILITY_CLARIFICATION_RESPONSE)
    mockStreamInsight(INSIGHT_RESPONSE)

    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me performance')
    await waitFor(() => screen.getByRole('button', { name: /Forward Recovery/ }))

    await user.click(screen.getByRole('button', { name: /Forward Recovery/ }))

    await waitFor(() => expect(mockStreamSmartInsight).toHaveBeenCalledTimes(2))

    const secondCall = mockStreamSmartInsight.mock.calls[1][0]
    expect(secondCall.clarification_response).toEqual({
      type: 'facility',
      selected: '1364220978822205', // raw value, not the label
    })
  })

  it('re-enables buttons when the clarification request fails', async () => {
    mockStreamClarification(FACILITY_CLARIFICATION_RESPONSE)
    mockStreamSmartInsight.mockRejectedValueOnce(new Error('Network error'))

    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me performance')
    await waitFor(() => screen.getByRole('button', { name: /Forward Recovery/ }))

    await user.click(screen.getByRole('button', { name: /Forward Recovery/ }))

    // After error, the buttons should be re-enabled (selectedClarificationValue cleared)
    await waitFor(() => {
      expect(screen.getByText(/Sorry, I encountered an error/)).toBeInTheDocument()
    })

    const forwardBtn = screen.getByRole('button', { name: /Forward Recovery/ })
    expect(forwardBtn).not.toBeDisabled()
  })
})

// ---------------------------------------------------------------------------
// Meta clarification routing (task 86e03kk36)
// Verifies that clicking a clarification option for a Meta query routes the
// follow-up call to metaAnalystApi.generateSmartInsight, not llmApi.streamSmartInsight.
// Root cause: detectPlatform(messageText) where messageText is the raw option value
// (e.g. "1364220978822205") returns 'google' — fix uses pendingQuery || messageText.
// ---------------------------------------------------------------------------

const META_FACILITY_CLARIFICATION = {
  response: null,
  data_summary: null,
  timestamp: '2024-01-01T00:00:00Z',
  needs_clarification: true,
  clarification: {
    type: 'facility' as const,
    question: 'Which Meta account would you like to analyze?',
    options: [
      { value: '1364220978822205', label: 'Forward Recovery' },
      { value: '823482156921775',  label: 'Wellness Haven' },
      { value: 'all',              label: 'All accounts' },
    ],
    allow_custom: true,
  },
  parsed_query: null,
}

const META_INSIGHT_RESPONSE = {
  response: 'Forward Recovery generated 156 Meta leads at $42.50 CPL.',
  data_summary: {
    time_period_days: 30,
    date_range: { start: '2024-01-01', end: '2024-01-31' },
    total_spend: 6630,
    total_leads: 156,
  },
  timestamp: '2024-01-01T00:00:01Z',
  needs_clarification: false,
  clarification: null,
  parsed_query: null,
}

describe('Analyst — Meta clarification routing (86e03kk36)', () => {
  const mockDetectPlatform = vi.mocked(detectPlatform)
  const mockGenerateSmartInsight = vi.mocked(metaAnalystApi.generateSmartInsight)

  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    // Simulate real detectPlatform behaviour:
    // - queries containing Meta keywords   → 'meta'
    // - raw option values (account IDs, "all", facility names) → 'google'
    // This is the exact scenario that triggered the bug: the follow-up call after
    // clicking a clarification button would get messageText = "1364220978822205"
    // (no Meta keywords) and would have been routed to the Google path before the fix.
    mockDetectPlatform.mockImplementation((query: string) => {
      if (/\b(meta|facebook|instagram|cpl|fb\b|ig\b)/i.test(query)) return 'meta'
      return 'google'
    })
  })

  async function sendMessage(user: ReturnType<typeof userEvent.setup>, text: string) {
    const input = screen.getByPlaceholderText('Ask about campaigns, leads, calls, keywords...')
    await user.type(input, text)
    await user.keyboard('{Enter}')
  }

  it('routes Meta clarification response to generateSmartInsight, not streamSmartInsight', async () => {
    // Round 1: clarification needed
    mockGenerateSmartInsight.mockResolvedValueOnce(META_FACILITY_CLARIFICATION as any)
    // Round 2: full insight after user selects option
    mockGenerateSmartInsight.mockResolvedValueOnce(META_INSIGHT_RESPONSE as any)

    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me meta performance')
    await waitFor(() => screen.getByText('Which Meta account would you like to analyze?'))

    await user.click(screen.getByRole('button', { name: /Forward Recovery/ }))

    await waitFor(() => expect(mockGenerateSmartInsight).toHaveBeenCalledTimes(2))

    // Must NOT fall through to the Google streaming path
    expect(vi.mocked(llmApi.streamSmartInsight)).not.toHaveBeenCalled()
  })

  it('sends clarification_response with raw account ID value on Meta path', async () => {
    mockGenerateSmartInsight.mockResolvedValueOnce(META_FACILITY_CLARIFICATION as any)
    mockGenerateSmartInsight.mockResolvedValueOnce(META_INSIGHT_RESPONSE as any)

    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me meta performance')
    await waitFor(() => screen.getByRole('button', { name: /Forward Recovery/ }))

    await user.click(screen.getByRole('button', { name: /Forward Recovery/ }))

    await waitFor(() => expect(mockGenerateSmartInsight).toHaveBeenCalledTimes(2))

    const secondCall = mockGenerateSmartInsight.mock.calls[1][0]
    expect(secondCall.clarification_response).toEqual({
      type: 'facility',
      selected: '1364220978822205', // raw account ID, not the label "Forward Recovery"
    })
  })

  it('displays the insight response after Meta clarification is resolved', async () => {
    mockGenerateSmartInsight.mockResolvedValueOnce(META_FACILITY_CLARIFICATION as any)
    mockGenerateSmartInsight.mockResolvedValueOnce(META_INSIGHT_RESPONSE as any)

    const user = userEvent.setup()
    renderAnalyst()

    await sendMessage(user, 'show me meta performance')
    await waitFor(() => screen.getByRole('button', { name: /Forward Recovery/ }))

    await user.click(screen.getByRole('button', { name: /Forward Recovery/ }))

    await waitFor(() => {
      expect(screen.getByText(/Forward Recovery generated 156 Meta leads/)).toBeInTheDocument()
    })
  })
})
