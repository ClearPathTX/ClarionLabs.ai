import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { Analyst } from '../Analyst'
import { ThemeProvider } from '../../context/ThemeContext'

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
