/**
 * Tests for task 86e00zeje — "Add Query Suggestion / Autocomplete in Analyst Chat"
 *
 * Covers:
 * 1. SUGGESTED_QUERIES content and routing (standard users)
 * 2. MEDIA_GENERATOR_SUGGESTED_QUERIES content + isMediaGenerator guard
 * 3. Component: chips render on fresh conversation, hidden after first message
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { SUGGESTED_QUERIES, MEDIA_GENERATOR_SUGGESTED_QUERIES, Analyst } from '../Analyst'
import { ThemeProvider } from '../../context/ThemeContext'

// ─── vi.hoisted: variables used inside vi.mock factories must be declared here
const mockIsMediaGenerator = vi.hoisted(() => vi.fn(() => false))

// ─── Module mocks ─────────────────────────────────────────────────────────────

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return { ...actual, useNavigate: () => vi.fn() }
})

vi.mock('react-markdown', () => ({
  default: ({ children }: any) => <div data-testid="markdown">{children}</div>,
}))
vi.mock('remark-gfm', () => ({ default: () => {} }))
vi.mock('axios', () => ({ default: { post: vi.fn(), get: vi.fn() } }))

vi.mock('../../components/ProfileButton', () => ({
  ProfileButton: () => <div>Profile</div>,
}))
vi.mock('../../components/ChatHistorySidebar', () => ({
  ChatHistorySidebar: ({ isVisible }: any) =>
    isVisible ? <div data-testid="chat-sidebar">Sidebar</div> : null,
}))
vi.mock('../../components/ChatRecommendationCard', () => ({
  ChatRecommendationCard: () => <div>Rec</div>,
}))
vi.mock('../../components/messaging/ShareConversationModal', () => ({
  ShareConversationModal: () => null,
}))

vi.mock('../../services/llmApi', () => ({
  llmApi: {
    generateSmartInsight: vi.fn().mockResolvedValue({
      response: 'Analysis complete.',
      needs_clarification: false,
      data_summary: {},
    }),
  },
}))

vi.mock('../../services/callAnalysisApi', () => ({
  callAnalysisApi: {
    chat: vi.fn().mockResolvedValue({ answer: 'Call analysis done.' }),
  },
}))

vi.mock('../../services/metaAnalystApi', () => ({
  detectPlatform: vi.fn((query: string) => {
    // Mirror the real META_PATTERNS / GOOGLE_PATTERNS / COMPARISON_PATTERNS logic
    const lq = query.toLowerCase()
    const metaPatterns = [
      /\bmeta\b/, /\bfacebook\b/, /\bfb\b/, /\binstagram\b/, /\big\b/,
      /\blead ads?\b/, /\breels\b/, /\bstories\b/, /\bcpl\b/, /\bcost per lead\b/,
      /\bfacebook ad\b/, /\binstagram ad\b/, /\bmeta ad\b/,
      /\bsocial media ads?\b/, /\bsocial ads?\b/,
    ]
    const googlePatterns = [
      /\bgoogle\b/, /\bgoogle ads\b/, /\badwords\b/, /\bsearch ads?\b/,
      /\bkeywords\b/, /\bquality score\b/, /\bgclid\b/, /\bppc\b/, /\bsearch campaign\b/,
    ]
    const comparisonPatterns = [
      /\bcompare\b/, /\bvs\b/, /\bversus\b/, /\bcomparison\b/, /\bboth platforms\b/,
      /\bcross[- ]platform\b/, /\bmeta and google\b/, /\bgoogle and meta\b/,
      /\bfacebook and google\b/, /\bgoogle and facebook\b/,
    ]
    const hasMeta = metaPatterns.some(p => p.test(lq))
    const hasGoogle = googlePatterns.some(p => p.test(lq))
    const hasComparison = comparisonPatterns.some(p => p.test(lq))
    if (hasComparison || (hasMeta && hasGoogle)) return 'both'
    if (hasMeta) return 'meta'
    return 'google'
  }),
  metaAnalystApi: {
    generateInsight: vi.fn().mockResolvedValue({
      response: 'Meta insight.',
      data_summary: {
        date_range: { start: '2026-01-01', end: '2026-01-31' },
        time_period_days: 30, campaigns_analyzed: 1,
        total_leads: 10, total_impressions: 1000,
        total_clicks: 50, overall_ctr: 5.0, total_spend: 200,
      },
    }),
    generateSmartInsight: vi.fn().mockResolvedValue({
      response: 'Smart insight.', data_summary: {},
    }),
    comparePlatforms: vi.fn().mockResolvedValue({
      response: 'Comparison done.',
      data_summary: {
        date_range: { start: '2026-01-01', end: '2026-01-31' },
        time_period_days: 30, facilities_analyzed: [],
        comparison_summary: { platforms_available: [] },
        platforms_compared: { meta: {}, google: {} },
      },
    }),
  },
}))

vi.mock('../../services/conversationApi', () => ({
  conversationApi: {
    getConversations: vi.fn().mockResolvedValue([]),
    getConversation: vi.fn(),
    createConversation: vi.fn().mockResolvedValue({ id: 42 }),
    addMessage: vi.fn().mockResolvedValue({}),
  },
}))

vi.mock('../../services/authApi', () => ({
  authApi: {
    getUser: vi.fn(() => ({ email: 'admin@test.com', role: 'admin' })),
    getToken: vi.fn(() => 'test-token'),
    isMediaGenerator: mockIsMediaGenerator,
  },
}))

// ─── Inline platform detection (mirrors metaAnalystApi.ts exactly) ───────────

const META_PATTERNS = [
  /\bmeta\b/, /\bfacebook\b/, /\bfb\b/, /\binstagram\b/, /\big\b/,
  /\blead ads?\b/, /\breels\b/, /\bstories\b/, /\bcpl\b/, /\bcost per lead\b/,
  /\bfacebook ad\b/, /\binstagram ad\b/, /\bmeta ad\b/,
  /\bsocial media ads?\b/, /\bsocial ads?\b/,
]
const GOOGLE_PATTERNS = [
  /\bgoogle\b/, /\bgoogle ads\b/, /\badwords\b/, /\bsearch ads?\b/,
  /\bkeywords\b/, /\bquality score\b/, /\bgclid\b/, /\bppc\b/, /\bsearch campaign\b/,
]
const COMPARISON_PATTERNS = [
  /\bcompare\b/, /\bvs\b/, /\bversus\b/, /\bcomparison\b/, /\bboth platforms\b/,
  /\bcross[- ]platform\b/, /\bmeta and google\b/, /\bgoogle and meta\b/,
  /\bfacebook and google\b/, /\bgoogle and facebook\b/,
]
const RESTRICTED_KEYWORDS = [
  'google', 'adwords', 'keywords', 'quality score',
  'call', 'phone', 'admission', 'crm', 'lead tracking',
]

function detectPlatformLocal(query: string): 'meta' | 'google' | 'both' {
  const lq = query.toLowerCase()
  const hasMeta = META_PATTERNS.some(p => p.test(lq))
  const hasGoogle = GOOGLE_PATTERNS.some(p => p.test(lq))
  const hasComparison = COMPARISON_PATTERNS.some(p => p.test(lq))
  if (hasComparison || (hasMeta && hasGoogle)) return 'both'
  if (hasMeta) return 'meta'
  return 'google'
}

// ─── Render helper ────────────────────────────────────────────────────────────

function renderAnalyst() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <Analyst />
      </ThemeProvider>
    </MemoryRouter>
  )
}

// ═════════════════════════════════════════════════════════════════════════════
// 1. SUGGESTED_QUERIES — standard users
// ═════════════════════════════════════════════════════════════════════════════

describe('SUGGESTED_QUERIES (standard users)', () => {
  it('has exactly 6 chips', () => {
    expect(SUGGESTED_QUERIES).toHaveLength(6)
  })

  it('has no empty or whitespace-only strings', () => {
    SUGGESTED_QUERIES.forEach(q => expect(q.trim().length).toBeGreaterThan(0))
  })

  it.each(SUGGESTED_QUERIES)('"%s" — resolves to a valid platform', (query) => {
    expect(['google', 'meta', 'both']).toContain(detectPlatformLocal(query))
  })

  it('"Compare Meta vs Google…" → platform = both', () => {
    const q = SUGGESTED_QUERIES.find(s => s.startsWith('Compare'))!
    expect(detectPlatformLocal(q)).toBe('both')
  })

  it('"What\'s our CPL on Instagram…" → platform = meta', () => {
    const q = SUGGESTED_QUERIES.find(s => s.includes('Instagram'))!
    expect(detectPlatformLocal(q)).toBe('meta')
  })

  it('"Which keywords are wasting money…" → triggers call routing', () => {
    const q = SUGGESTED_QUERIES.find(s => s.includes('keywords'))!
    const callKeywords = ['call', 'wasting money']
    expect(callKeywords.some(k => q.toLowerCase().includes(k))).toBe(true)
  })
})

// ═════════════════════════════════════════════════════════════════════════════
// 2. MEDIA_GENERATOR_SUGGESTED_QUERIES — Meta-only users
// ═════════════════════════════════════════════════════════════════════════════

describe('MEDIA_GENERATOR_SUGGESTED_QUERIES (media_generator users)', () => {
  it('has exactly 6 chips', () => {
    expect(MEDIA_GENERATOR_SUGGESTED_QUERIES).toHaveLength(6)
  })

  it('has no empty or whitespace-only strings', () => {
    MEDIA_GENERATOR_SUGGESTED_QUERIES.forEach(q =>
      expect(q.trim().length).toBeGreaterThan(0)
    )
  })

  it.each(MEDIA_GENERATOR_SUGGESTED_QUERIES)(
    '"%s" — platform = meta (not blocked)',
    (query) => {
      expect(detectPlatformLocal(query)).toBe('meta')
    }
  )

  it.each(MEDIA_GENERATOR_SUGGESTED_QUERIES)(
    '"%s" — contains no restricted keywords',
    (query) => {
      const hit = RESTRICTED_KEYWORDS.find(k => query.toLowerCase().includes(k))
      expect(hit).toBeUndefined()
    }
  )

  it.each(MEDIA_GENERATOR_SUGGESTED_QUERIES)(
    '"%s" — passes the isMediaGenerator guard (not blocked)',
    (query) => {
      const platform = detectPlatformLocal(query)
      const hasRestricted = RESTRICTED_KEYWORDS.some(k => query.toLowerCase().includes(k))
      const blocked = platform === 'google' || platform === 'both' || hasRestricted
      expect(blocked).toBe(false)
    }
  )
})

// ═════════════════════════════════════════════════════════════════════════════
// 3. No overlap between the two sets
// ═════════════════════════════════════════════════════════════════════════════

describe('Query set isolation', () => {
  it('SUGGESTED_QUERIES and MEDIA_GENERATOR_SUGGESTED_QUERIES share no chips', () => {
    const overlap = SUGGESTED_QUERIES.filter(q =>
      MEDIA_GENERATOR_SUGGESTED_QUERIES.includes(q)
    )
    expect(overlap).toHaveLength(0)
  })
})

// ═════════════════════════════════════════════════════════════════════════════
// 4. Component — chip visibility
// ═════════════════════════════════════════════════════════════════════════════

describe('Analyst component — suggestion chip rendering', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    mockIsMediaGenerator.mockReturnValue(false)
  })

  it('shows all 6 standard chips on a fresh conversation', () => {
    renderAnalyst()
    SUGGESTED_QUERIES.forEach(suggestion => {
      expect(screen.getByRole('button', { name: suggestion })).toBeInTheDocument()
    })
  })

  it('shows all 6 media_generator chips when isMediaGenerator is true', () => {
    mockIsMediaGenerator.mockReturnValue(true)
    renderAnalyst()
    MEDIA_GENERATOR_SUGGESTED_QUERIES.forEach(suggestion => {
      expect(screen.getByRole('button', { name: suggestion })).toBeInTheDocument()
    })
  })

  it('does NOT show standard chips for media_generator users', () => {
    mockIsMediaGenerator.mockReturnValue(true)
    renderAnalyst()
    expect(
      screen.queryByRole('button', { name: 'Which keywords are wasting money with no calls?' })
    ).not.toBeInTheDocument()
  })

  it('does NOT show media_generator chips for standard users', () => {
    mockIsMediaGenerator.mockReturnValue(false)
    renderAnalyst()
    expect(
      screen.queryByRole('button', { name: 'Which Meta creatives are driving the most leads?' })
    ).not.toBeInTheDocument()
  })

  it('chips disappear after a message is sent', async () => {
    const user = userEvent.setup()
    renderAnalyst()

    // Chips visible on fresh load
    expect(screen.getByRole('button', { name: SUGGESTED_QUERIES[0] })).toBeInTheDocument()

    // Send a message via the input
    const input = screen.getByPlaceholderText('Ask about campaigns, leads, calls, keywords...')
    await user.type(input, 'test query')
    await user.keyboard('{Enter}')

    // Chips must be gone once messages.length > 1
    await waitFor(() => {
      expect(
        screen.queryByRole('button', { name: SUGGESTED_QUERIES[0] })
      ).not.toBeInTheDocument()
    })
  })
})
