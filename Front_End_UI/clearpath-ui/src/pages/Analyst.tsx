import { useState, useRef, useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Send, Trash2, AlertCircle, Copy, RefreshCw, Download, PanelLeft, PanelLeftClose, TrendingUp, Award, StopCircle, Paperclip, X, Check, Share2, Calendar, Building, BarChart3, Users, Phone, Key, AlertTriangle } from 'lucide-react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import axios from 'axios'
import { Button } from '../components/ui/Button'
import { Badge } from '../components/ui/Badge'
import { ChatHistorySidebar } from '../components/ChatHistorySidebar'
import { GlobalNav } from '../components/navigation/GlobalNav'
import { ChatRecommendationCard } from '../components/ChatRecommendationCard'
import { ShareConversationModal } from '../components/messaging/ShareConversationModal'
import { llmApi } from '../services/llmApi'
import { callAnalysisApi } from '../services/callAnalysisApi'
import { metaAnalystApi, detectPlatform, type SmartMetaInsightResponse } from '../services/metaAnalystApi'
import { analystApi, type AnalystDataSummary } from '../services/analystApi'
import { conversationApi, type Message as ApiMessage } from '../services/conversationApi'
import { authApi } from '../services/authApi'
import type { InsightResponse, ClarificationRequest, ClarificationOption } from '../services/llmApi'
import { API_URL } from '../config'

// Feature flag: when true, uses the agentic analyst endpoint where Claude
// decides when to fetch data via tools. When false, uses the legacy
// gate-based Google/Meta routing.
const USE_AGENTIC_ANALYST = true

interface Recommendation {
  id?: number
  text: string
  type: string
  campaignId?: number
  campaignName?: string
  status?: 'pending' | 'implemented' | 'rejected'
}

interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: Date
  data?: InsightResponse['data_summary']
  error?: boolean
  recommendations?: Recommendation[]
  savedRecommendationIds?: number[]
  // For clarification UI
  clarificationOptions?: ClarificationOption[]
  clarificationType?: 'facility' | 'date' | 'metric' | 'intent'
  selectedClarificationValue?: string
  // Attribution disclaimer for cross-platform comparisons
  attributionDisclaimer?: { google: string; meta: string; note: string }
  // ChatGPT-style follow-up suggestions shown after the response
  followUpSuggestions?: string[]
}

const WELCOME_MESSAGE: Message = {
  id: '1',
  role: 'assistant',
  content: 'Hello! I\'m your Clarion powered by Claude. I can analyze your campaign data across **Google Ads** and **Meta (Facebook/Instagram) Ads**.\n\n**NEW: Meta Ads Analysis**\nI can now analyze your Facebook and Instagram ad performance including CPL, demographics, and creative effectiveness!\n\n**Cross-Platform Comparison**\nCompare Google vs Meta performance with attribution-aware insights.\n\n**Tip:** Mention the platform or campaign name in your query.\n\nTry asking:\n• "How are my Facebook ads performing for Forward Recovery?"\n• "Compare Meta vs Google for Forward Recovery"\n• "What\'s our CPL on Instagram this month?"\n• "Forward Recovery cost nov 3-7" (Google Ads)\n• "Which keywords are wasting money with no calls?"\n• "What\'s the admission rate for last month?"',
  timestamp: new Date(),
}

// Welcome message for media_generator users (Meta-only access)
const MEDIA_GENERATOR_WELCOME_MESSAGE: Message = {
  id: '1',
  role: 'assistant',
  content: 'Hello! I\'m your Clarion powered by Claude. I can analyze your **Meta (Facebook/Instagram) Ads** data.\n\n**Meta Ads Analysis**\nI can analyze your Facebook and Instagram ad performance including:\n• Cost per Lead (CPL)\n• Demographics breakdown\n• Creative effectiveness\n• Campaign performance trends\n\n**Tip:** Mention the campaign or facility name in your query for more specific insights.\n\nTry asking:\n• "How are my Facebook ads performing?"\n• "What\'s our CPL on Instagram this month?"\n• "Show me demographic breakdown for Meta ads"\n• "Which Meta campaigns have the best performance?"',
  timestamp: new Date(),
}

// Suggested starter queries shown as chips when the conversation is fresh
export const SUGGESTED_QUERIES = [
  "How are all facilities doing this month?",
  "Which keywords are wasting money with no calls?",
  "Compare Meta vs Google for Forward Recovery",
  "What's our CPL on Instagram this month?",
  "What's the admission rate for last month?",
  "Which campaigns have the worst performance?",
]

export const MEDIA_GENERATOR_SUGGESTED_QUERIES = [
  "How are my Facebook ads performing?",
  "How are my Instagram story ads performing?",
  "Show me demographic breakdown for Meta ads",
  "Which Meta campaigns have the best performance?",
  "What's our cost per lead this week?",
  "Which Meta creatives are driving the most leads?",
]

// Generate contextual follow-up suggestions based on the assistant's response content
function generateFollowUpSuggestions(content: string, prevQuery: string): string[] {
  const c = content.toLowerCase()
  const q = prevQuery.toLowerCase()
  const suggestions: string[] = []

  const hasKeywords = c.includes('keyword') || c.includes('search term')
  const hasSpend = c.includes('spend') || c.includes('cost') || c.includes('budget')
  const hasCampaigns = c.includes('campaign')
  const hasCalls = c.includes(' call') || c.includes('admission')
  const hasConversions = c.includes('conversion') || c.includes(' cpa') || c.includes('cost per conversion')
  const hasMeta = c.includes('meta') || c.includes('facebook') || c.includes('instagram') || (c.includes('lead') && !c.includes('keyword'))
  const hasGoogle = c.includes('google ads') || c.includes('impression') || c.includes(' ctr')
  const hasZeroConv = c.includes('zero') || c.includes('wast') || c.includes('no conversion')

  if (hasKeywords && hasZeroConv) {
    if (!q.includes('pause')) suggestions.push('Which of these should I pause immediately?')
    if (!q.includes('budget') && !q.includes('reallocate')) suggestions.push('Where should I reallocate this wasted spend?')
    if (!q.includes('broad') && !q.includes('match type')) suggestions.push('Should I switch these to exact match instead?')
  } else if (hasKeywords) {
    if (!q.includes('top') && !q.includes('best')) suggestions.push('Which keywords have the highest conversion rate?')
    if (!q.includes('zero') && !q.includes('wast')) suggestions.push('Which keywords have zero conversions this month?')
    if (!q.includes('quality score') && !q.includes('qs')) suggestions.push('Show me Quality Score breakdown by keyword')
  }

  if (hasSpend && hasCampaigns && !hasKeywords) {
    if (!q.includes('compare') && !q.includes('last month') && !q.includes('previous')) {
      suggestions.push('How does this compare to last month?')
    }
    if (!q.includes('efficient') && !q.includes('best campaign')) {
      suggestions.push('Which campaign is the most cost-efficient?')
    }
    if (!q.includes('week') && !q.includes('trend') && !q.includes('day')) {
      suggestions.push('Show me week-over-week spend trends')
    }
  }

  if (hasCalls && !hasKeywords) {
    if (!q.includes('admission') && !q.includes('admit')) {
      suggestions.push("What's the admission rate from these calls?")
    }
    if (!q.includes('campaign') || q.includes('call')) {
      suggestions.push('Which campaigns are driving the most calls?')
    }
    if (!q.includes('duration') && !q.includes('length')) {
      suggestions.push('What is the average call duration this month?')
    }
  }

  if (hasConversions && !hasKeywords && !hasCalls) {
    if (!q.includes('keyword')) suggestions.push('Which keywords are driving these conversions?')
    if (!q.includes('trend') && !q.includes('over time')) suggestions.push('Show me the conversion trend over the last 30 days')
  }

  if (hasMeta && !hasGoogle) {
    if (!q.includes('creative') && !q.includes(' ad ') && !q.includes('image')) {
      suggestions.push('Which Meta creatives are driving the most leads?')
    }
    if (!q.includes('demographic') && !q.includes('age') && !q.includes('gender')) {
      suggestions.push('Show me demographic breakdown for these ads')
    }
    if (!q.includes('compare') && !q.includes('google')) {
      suggestions.push('How does Meta CPL compare to Google?')
    }
  }

  if (hasGoogle && hasMeta) {
    if (!q.includes('better') && !q.includes('which platform')) {
      suggestions.push('Which platform has the better cost per lead?')
    }
  }

  // Universal fallback: time comparison (always useful if no better options)
  if (suggestions.length < 2 && !q.includes('compare') && !q.includes('previous')) {
    suggestions.push('Compare this to the previous period')
  }
  if (suggestions.length < 2 && hasCampaigns && !q.includes('scale') && !q.includes('increase budget')) {
    suggestions.push('Which campaigns should I scale up?')
  }

  return [...new Set(suggestions)].slice(0, 3)
}

// Parse recommendations from AI response and save them
const parseAndSaveRecommendations = async (
  responseText: string,
  userQuestion: string,
  dataSummary?: InsightResponse['data_summary']
): Promise<{ count: number; recommendations: Recommendation[]; savedIds: number[] }> => {
  const token = authApi.getToken()
  if (!token) return { count: 0, recommendations: [], savedIds: [] }

  let savedCount = 0
  const savedIds: number[] = []
  const parsedRecommendations: Recommendation[] = []
  const recommendations: Array<{text: string, type: string, data?: any}> = []

  // Extract campaign info from multiple sources
  let campaignId = dataSummary?.matched_campaigns?.[0]?.campaign_id || null
  let campaignName = dataSummary?.matched_campaigns?.[0]?.campaign_name || null

  // If no campaign from dataSummary, use the facility name for display only (no ID lookup)
  const facilitiesRequested = dataSummary?.facilities_requested
  const isSingleFacilityQuery = facilitiesRequested && facilitiesRequested.length === 1
  if (!campaignName && isSingleFacilityQuery) {
    campaignName = facilitiesRequested[0]
    // campaignId remains null — we only save recommendations when we have a real campaign_id
  }

  // Priority 1: Find numbered recommendations (1., 2., 3., etc.)
  const numberedPattern = /^\s*(\d+)\.\s+(.+?)(?=\n\s*\d+\.|$)/gms
  let numberedMatch
  while ((numberedMatch = numberedPattern.exec(responseText)) !== null) {
    const recText = numberedMatch[2].trim().replace(/\*+/g, '').trim()
    if (recText.length > 20 && recText.length < 1000 && isRecommendation(recText)) {
      recommendations.push({
        text: recText,
        type: determineRecommendationType(recText),
        data: extractDataFromText(recText)
      })
    }
  }

  // Priority 2: Look for Key Recommendations or Recommendations sections
  const sectionPatterns = [
    /Key\s+Recommendations?:?\s*\n([\s\S]*?)(?=\n\n[A-Z]|\n## |$)/gi,
    /(?:Immediate\s+)?Recommendations?:?\s*\n([\s\S]*?)(?=\n\n[A-Z]|\n## |$)/gi
  ]

  for (const pattern of sectionPatterns) {
    const matches = responseText.matchAll(pattern)
    for (const match of matches) {
      const section = match[1]
      // Process both numbered and bulleted items in the section
      const itemPatterns = [
        /^\s*\d+\.\s*(.+)$/gm,
        /^\s*[-•*]\s*(.+)$/gm
      ]

      for (const itemPattern of itemPatterns) {
        const items = section.matchAll(itemPattern)
        for (const item of items) {
          const recText = item[1].trim().replace(/\*+/g, '').trim()
          if (recText.length > 20 && recText.length < 1000 && isRecommendation(recText)) {
            // Check for duplicates
            const isDupe = recommendations.some(r =>
              r.text.toLowerCase().includes(recText.toLowerCase().substring(0, 30)) ||
              recText.toLowerCase().includes(r.text.toLowerCase().substring(0, 30))
            )
            if (!isDupe) {
              recommendations.push({
                text: recText,
                type: determineRecommendationType(recText),
                data: extractDataFromText(recText)
              })
            }
          }
        }
      }
    }
  }

  // Priority 3: Look for action verbs in CAPS - capture until end of sentence or line
  // Handle markdown bold (**) and dollar amounts properly
  const capsPattern = /\b(PAUSE|INCREASE|DECREASE|STOP|SCALE|SHIFT|INVESTIGATE|AUDIT|EXPAND|REVIEW|IMMEDIATELY\s+\w+)\b[\s\S]*?(?:[.!?](?=\s|$|\n)|(?=\n\n)|$)/gi
  let capsMatch
  while ((capsMatch = capsPattern.exec(responseText)) !== null) {
    let recText = capsMatch[0].trim()

    // Clean up markdown formatting
    recText = recText.replace(/\*\*/g, '').replace(/\*/g, '')

    // Skip if it's too short or looks like a fragment
    if (recText.length < 20) continue

    // If recommendation mentions "5 underperformers", "Those 5 major underperformers", etc., find the actual keyword list
    const numberMatch = recText.match(/(?:top\s+)?(?:those\s+)?(\d+)\s+(?:major\s+)?(underperformers?|underperforming\s+keywords?|keywords?)/i)
    if (numberMatch) {
      const count = parseInt(numberMatch[1])
      console.log(`Found recommendation mentioning ${count} keywords/underperformers in: "${recText}"`)

      // Look for "Top X Budget Drains" section in the full response
      const budgetDrainsPattern = new RegExp(`Top\\s+${count}\\s+Budget\\s+Drains[^:]*:([\\s\\S]*?)(?=\\n\\n|🎯|❌|✅|$)`, 'i')
      const budgetDrainsMatch = responseText.match(budgetDrainsPattern)

      if (budgetDrainsMatch) {
        console.log('Found Budget Drains section:', budgetDrainsMatch[0].substring(0, 100) + '...')
        // Extract keyword names from the budget drains section
        const keywordSection = budgetDrainsMatch[1]

        // Match keywords in brackets or quotes
        const keywordMatches = [...keywordSection.matchAll(/["'\[]([^\]"']+)["'\]]/g)]
        console.log(`Found ${keywordMatches.length} keyword matches:`, keywordMatches.map(m => m[0]))

        if (keywordMatches.length >= count) {
          // Get the full matched strings (with brackets/quotes)
          const keywordList = keywordMatches.slice(0, count).map(m => m[0]).join(', ')
          console.log(`Replacing vague reference with: ${keywordList}`)

          // Replace the vague reference with specific keywords
          recText = recText.replace(
            /(?:the\s+)?(?:top\s+)?(?:those\s+)?(\d+)\s+(?:major\s+)?(underperformers?|underperforming\s+keywords?|keywords?)/gi,
            `these keywords: ${keywordList}`
          )
          console.log('Updated recommendation text:', recText)
        } else {
          console.log(`Not enough keywords found (${keywordMatches.length} < ${count})`)
        }
      } else {
        console.log('Could not find Budget Drains section')
      }
    }

    // If recommendation mentions "[heroin addiction treatment]" or similar specific keywords, keep them
    // The text already contains the specific keyword, so we're good

    if (recText.length > 30 && recText.length < 800 && !recText.match(/^\$[\d,]+|^\d+%/)) {
      const isDupe = recommendations.some(r =>
        r.text.toLowerCase().includes(recText.toLowerCase().substring(0, 30))
      )
      if (!isDupe) {
        recommendations.push({
          text: recText,
          type: determineRecommendationType(recText),
          data: extractDataFromText(recText)
        })
      }
    }
  }

  // Limit to top 10 recommendations
  const finalRecs = recommendations.slice(0, 10)

  if (finalRecs.length === 0) {
    console.log('No recommendations found in response')
    return { count: 0, recommendations: [], savedIds: [] }
  }

  console.log(`📋 Found ${finalRecs.length} recommendations to save`)

  // Save each recommendation
  for (const rec of finalRecs) {
    // Skip DB save if we don't have the user's own campaign_id — never use another org's ID
    if (!campaignId) {
      parsedRecommendations.push({
        text: rec.text,
        type: rec.type,
        campaignId: undefined,
        campaignName: campaignName || undefined,
        status: 'pending'
      })
      continue
    }
    try {
      const payload = {
        campaign_id: campaignId,
        campaign_name: campaignName || undefined,
        source_question: userQuestion,
        recommendation_type: rec.type,
        recommendation_text: rec.text,
        recommendation_data: rec.data,
        confidence_score: 0.85,
      }

      const response = await axios.post(
        `${API_URL}/recommendations/feedback`,
        payload,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      )

      savedCount++
      const savedId = response.data.id
      savedIds.push(savedId)

      // Add to parsed recommendations for display
      parsedRecommendations.push({
        id: savedId,
        text: rec.text,
        type: rec.type,
        campaignId: campaignId || undefined,
        campaignName: campaignName || undefined,
        status: 'pending'
      })

      console.log('Saved:', rec.text.substring(0, 60) + '...')
    } catch (error: any) {
      console.error('Failed to save:', error.response?.data?.detail || error.message)
      // Still add to parsed recommendations even if save failed
      parsedRecommendations.push({
        text: rec.text,
        type: rec.type,
        campaignId: campaignId || undefined,
        campaignName: campaignName || undefined,
        status: 'pending'
      })
    }
  }

  if (savedCount > 0) {
    console.log(`Successfully saved ${savedCount} recommendations to database`)
  }

  return { count: savedCount, recommendations: parsedRecommendations, savedIds }
}

// Helper functions
const isRecommendation = (text: string): boolean => {
  const actionVerbs = [
    'increase', 'decrease', 'pause', 'stop', 'add', 'remove', 'adjust',
    'optimize', 'shift', 'focus', 'test', 'create', 'implement', 'scale',
    'reduce', 'immediately', 'investigate', 'reallocate', 'monitor',
    'expand', 'prioritize', 'consolidate', 'target'
  ]

  const lowerText = text.toLowerCase()
  const hasActionVerb = actionVerbs.some(verb => lowerText.includes(verb))
  const isNotQuestion = !text.endsWith('?')
  const isNotHeader = !text.endsWith(':')

  return hasActionVerb && isNotQuestion && isNotHeader
}

const determineRecommendationType = (text: string): string => {
  const lowerText = text.toLowerCase()

  if (lowerText.includes('pause') || lowerText.includes('stop')) return 'pause_keyword'
  if (lowerText.includes('increase budget') || lowerText.includes('scale')) return 'scale_budget'
  if (lowerText.includes('decrease budget') || lowerText.includes('reduce budget')) return 'reduce_budget'
  if (lowerText.includes('bid')) return 'bid_adjustment'
  if (lowerText.includes('landing page') || lowerText.includes('ad copy')) return 'creative_optimization'
  if (lowerText.includes('investigate') || lowerText.includes('analyze')) return 'investigation'
  if (lowerText.includes('keyword')) return 'keyword_optimization'
  if (lowerText.includes('reallocate') || lowerText.includes('shift')) return 'budget_reallocation'

  return 'general'
}

const extractDataFromText = (text: string): any => {
  const data: any = {}

  // Extract keywords in brackets
  const keywordMatch = text.match(/\[([^\]]+)\]/g)
  if (keywordMatch) {
    data.keywords = keywordMatch.map(k => k.replace(/[\[\]]/g, ''))
  }

  // Extract dollar amounts
  const dollarMatch = text.match(/\$[\d,]+(?:\.\d{2})?/g)
  if (dollarMatch) {
    data.amounts = dollarMatch.map(d => parseFloat(d.replace(/[$,]/g, '')))
  }

  // Extract percentages
  const percentMatch = text.match(/\d+(?:\.\d+)?%/g)
  if (percentMatch) {
    data.percentages = percentMatch.map(p => parseFloat(p.replace('%', '')))
  }

  return Object.keys(data).length > 0 ? data : undefined
}

export const Analyst = () => {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()

  // Check if user is media_generator (Meta-only access)
  const isMediaGenerator = authApi.isMediaGenerator()
  const isSaaSUser = localStorage.getItem('is_saas_user') === 'true'
  const initialWelcomeMessage = isMediaGenerator ? MEDIA_GENERATOR_WELCOME_MESSAGE : WELCOME_MESSAGE

  const [messages, setMessages] = useState<Message[]>([initialWelcomeMessage])
  const [input, setInput] = useState('')
  const [isTyping, setIsTyping] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [currentConversationId, setCurrentConversationId] = useState<number | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [sidebarVisible, setSidebarVisible] = useState(true)
  const [attachedFiles, setAttachedFiles] = useState<File[]>([])
  const [showShareModal, setShowShareModal] = useState(false)
  const [copiedMessageId, setCopiedMessageId] = useState<string | null>(null)
  const [pendingClarification, setPendingClarification] = useState<ClarificationRequest | null>(null)
  const [pendingQuery, setPendingQuery] = useState<string | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const abortControllerRef = useRef<AbortController | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const lastMessageRef = useRef<HTMLDivElement>(null)
  const lastMessageCountRef = useRef(0)
  // Holds context ids from the URL (?context_brief_id=, ?context_takeaway_id=)
  // for the *first* send only — once attached to the initial chat call we
  // clear it so subsequent messages in the same conversation don't keep
  // re-injecting the grounding artifact.
  const pendingGroundingRef = useRef<{ briefId?: number; takeawayId?: number } | null>(null)
  // Guard so the auto-submit effect fires exactly once per page mount.
  const didAutoSubmitRef = useRef(false)

  useEffect(() => {
    if (messages.length > lastMessageCountRef.current) {
      // New message added — scroll to show the top of it, not the bottom of the page
      lastMessageCountRef.current = messages.length
      setTimeout(() => {
        lastMessageRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }, 50)
    }
    // During streaming (content updates, count unchanged), don't scroll
  }, [messages])

  // Load conversation from localStorage on mount
  useEffect(() => {
    const savedConvId = localStorage.getItem('currentConversationId')
    if (savedConvId) {
      loadConversation(parseInt(savedConvId))
    }
  }, [])

  // ── Auto-seed from URL (?q=, ?context_brief_id=, ?context_takeaway_id=) ──
  // Surfaces like the dashboard signal preview, Pulse cards, starter chips,
  // and ribbon chips all build a URL of the form
  //     /analyst?q=<encoded-question>[&context_brief_id=N][&context_takeaway_id=N]
  // when the user clicks them. Until this effect existed, the param was
  // silently dropped and the analyst landed on the welcome screen — making
  // every "Ask Clarion" click feel broken. We now read the params on mount,
  // capture the optional grounding ids into a ref, clear the URL (so a
  // refresh doesn't re-fire), and submit the question through the same
  // handleSend pipeline the textarea Submit button uses.
  useEffect(() => {
    if (didAutoSubmitRef.current) return
    const q = (searchParams.get('q') || '').trim()
    if (!q) return
    didAutoSubmitRef.current = true

    const briefIdRaw = searchParams.get('context_brief_id')
    const takeawayIdRaw = searchParams.get('context_takeaway_id')
    const briefId = briefIdRaw ? parseInt(briefIdRaw, 10) : NaN
    const takeawayId = takeawayIdRaw ? parseInt(takeawayIdRaw, 10) : NaN
    pendingGroundingRef.current = {
      briefId: Number.isFinite(briefId) ? briefId : undefined,
      takeawayId: Number.isFinite(takeawayId) ? takeawayId : undefined,
    }

    // Clear the URL params so a refresh doesn't re-submit the same question
    // (replace, not push, to keep the back button useful).
    setSearchParams({}, { replace: true })

    // Send through the standard pipeline. Slight defer lets state settle
    // (loadConversation effect, welcome message render) before the user
    // message arrives.
    setTimeout(() => {
      handleSend(q)
    }, 50)
  }, [searchParams, setSearchParams])

  const saveConversationToDb = async (newMessages: Message[]) => {
    try {
      setIsSaving(true)

      // Filter out the initial welcome message if it's the only one or first one
      const messagesToSave = newMessages.filter(msg => msg.id !== '1')

      if (messagesToSave.length === 0) {
        return
      }

      // Convert messages to API format
      const apiMessages: ApiMessage[] = messagesToSave.map(msg => ({
        role: msg.role,
        content: msg.content,
        data_summary: msg.data,
        error: msg.error || false
      }))

      if (currentConversationId) {
        // Add new messages to existing conversation
        // Get the last 2 messages (user + assistant) that aren't already saved
        const newMessages = messagesToSave.slice(-2)

        for (const msg of newMessages) {
          await conversationApi.addMessage(currentConversationId, {
            role: msg.role,
            content: msg.content,
            data_summary: msg.data,
            error: msg.error || false
          })
        }
      } else {
        // Create new conversation
        const firstUserMsg = messagesToSave.find(msg => msg.role === 'user')
        const title = firstUserMsg ? firstUserMsg.content.substring(0, 60) : 'New Conversation'

        const conversation = await conversationApi.createConversation({
          title,
          messages: apiMessages
        })

        setCurrentConversationId(conversation.id)
        localStorage.setItem('currentConversationId', conversation.id.toString())
      }
    } catch (err) {
      console.error('Error saving conversation:', err)
      console.error('Error details:', err instanceof Error ? err.message : String(err))
      // Don't show error to user, just log it
      // Conversations are backed up in localStorage anyway
    } finally {
      setIsSaving(false)
    }
  }

  // Save to localStorage as backup
  useEffect(() => {
    if (messages.length > 1) {  // More than just welcome message
      localStorage.setItem('chatMessages', JSON.stringify(messages))
    }
  }, [messages])

  const loadConversation = async (conversationId: number) => {
    try {
      const conversation = await conversationApi.getConversation(conversationId)

      const loadedMessages: Message[] = (Array.isArray(conversation.messages) ? conversation.messages : []).map(msg => ({
        id: msg.id?.toString() || Date.now().toString(),
        role: msg.role,
        content: msg.content,
        timestamp: msg.created_at ? new Date(msg.created_at) : new Date(),
        data: msg.data_summary,
        error: msg.error
      }))

      setMessages(loadedMessages.length > 0 ? loadedMessages : [WELCOME_MESSAGE])
      setCurrentConversationId(conversationId)
      localStorage.setItem('currentConversationId', conversationId.toString())
      setError(null)
    } catch (err) {
      console.error('Error loading conversation:', err)
      // If conversation not found (deleted or wrong user), clear stale state and start fresh
      setCurrentConversationId(null)
      localStorage.removeItem('currentConversationId')
      setMessages([WELCOME_MESSAGE])
    }
  }

  const handleNewChat = () => {
    setMessages([initialWelcomeMessage])
    setCurrentConversationId(null)
    localStorage.removeItem('currentConversationId')
    localStorage.removeItem('chatMessages')
    setError(null)
  }

  const handleConversationSelect = async (conversationId: number) => {
    await loadConversation(conversationId)
  }

  const handleStop = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
      abortControllerRef.current = null
    }
    setIsTyping(false)
  }

  const handleFileSelect = (event: React.ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files
    if (files) {
      setAttachedFiles(prev => [...prev, ...Array.from(files)])
    }
  }

  const handleRemoveFile = (index: number) => {
    setAttachedFiles(prev => prev.filter((_, i) => i !== index))
  }

  const handleAttachClick = () => {
    fileInputRef.current?.click()
  }

  // Handle clarification option selection
  // value is sent to the backend; label is shown in the user message bubble
  const handleClarificationSelect = (optionValue: string, optionLabel: string, messageId: string) => {
    handleSend(optionValue, optionLabel, { messageId, selectedValue: optionValue })
  }

  const handleSend = async (
    directInput?: string,
    displayText?: string,
    clarificationMark?: { messageId: string; selectedValue: string }
  ) => {
    const messageText = directInput || input
    if (!messageText.trim() || isTyping) return

    // For media_generator users, validate that query is Meta-only
    if (isMediaGenerator) {
      const platform = detectPlatform(messageText)

      // Check for restricted keywords (Google, calls, cross-platform)
      const restrictedKeywords = ['google', 'adwords', 'keywords', 'quality score', 'call', 'phone', 'admission', 'crm', 'lead tracking']
      const hasRestrictedKeyword = restrictedKeywords.some(keyword => messageText.toLowerCase().includes(keyword))

      if (platform === 'google' || platform === 'both' || hasRestrictedKeyword) {
        setError('Your account can only analyze Meta (Facebook/Instagram) Ads data. Please ask questions about Meta campaigns, CPL, demographics, or creative performance.')
        return
      }
    }

    // Add user message — show human-readable label if from a clarification button click
    const userMessage: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: displayText || messageText,
      timestamp: new Date(),
    }

    // Apply the clarification stamp in the same state update as the new user message
    // so React batching doesn't clobber the selectedClarificationValue
    const baseMessages = clarificationMark
      ? messages.map(msg =>
          msg.id === clarificationMark.messageId
            ? { ...msg, selectedClarificationValue: clarificationMark.selectedValue }
            : msg
        )
      : messages
    const updatedMessages = [...baseMessages, userMessage]
    setMessages(updatedMessages)
    setInput('')
    setAttachedFiles([]) // Clear attached files after sending
    setIsTyping(true)
    setError(null)

    // Create abort controller for this request
    const abortController = new AbortController()
    abortControllerRef.current = abortController

    try {
      // Detect if this is a call notes / admission barriers question (RAG-powered)
      // NOTE: admits/admissions are CONTEXTUAL — they could be ad attribution
      // (cost per admit, admit rate by campaign) or call content analysis
      // (why patients aren't admitted, barriers). We check context to decide.
      const msgLower = messageText.toLowerCase()

      // Primary call notes keywords (unambiguously call content)
      const primaryCallNotesKeywords = [
        'call note', 'barrier', 'voicemail', 'lvm',
        'substance', 'alcohol', 'meth', 'cocaine', 'marijuana', 'opioid', 'benzo',
        'medicaid', 'insurance problem', 'cost concern', 'mental health',
        'not interested', 'call analysis', 'call pattern',
      ]
      const hasPrimaryCallNotes = primaryCallNotesKeywords.some(k => msgLower.includes(k))

      // Contextual keywords (admits — need disambiguation)
      const hasAdmitKeyword = /\badmission|admit/i.test(msgLower)
      // Ad performance context signals that admits = attribution metric
      const adPerformanceKeywords = [
        'cost per', 'cpa', 'cpl', 'spend', 'budget', 'campaign',
        'ad ', 'ads ', 'adset', 'roas', 'roi', 'performance',
        'by campaign', 'per campaign',
      ]
      const hasAdPerformance = adPerformanceKeywords.some(k => msgLower.includes(k))
      const hasMetaKeyword = /\bmeta\b|facebook|instagram|\bfb\b|\big\b/i.test(msgLower)
      // Call content context signals that admits = qualitative analysis
      const callContentKeywords = ['why', 'blocking', 'preventing', 'pattern', 'reason', 'call']
      const hasCallContent = callContentKeywords.some(k => msgLower.includes(k))

      // Decision: admits + ad/meta context → NOT call notes; admits + call content → call notes
      let isCallNotesQuestion = false
      if (hasPrimaryCallNotes) {
        isCallNotesQuestion = true
      } else if (hasAdmitKeyword) {
        if (hasAdPerformance || hasMetaKeyword) {
          isCallNotesQuestion = false // Ad attribution query
        } else if (hasCallContent) {
          isCallNotesQuestion = true // Call content query
        } else {
          isCallNotesQuestion = false // Default: let backend handle via ad analyzer
        }
      }

      // Detect if this is a call-related question (ML call prediction)
      const callKeywords = ['call', 'phone', 'wasting money', 'waste', 'wasted', 'increase calls', 'generate calls', 'call generation', 'call performance', 'underperform', 'money-wasting']
      // Keyword analysis queries must go to Google Ads endpoint even if they contain "waste" etc.
      const hasKeywordIntent = /\bkeywords?\b/i.test(messageText)
      // Call count/volume queries ("how many calls", "total calls") belong to Google Ads endpoint (call_level_data in context)
      const isCallCountQuestion = /how many calls|total calls|call (count|volume|number|total)|calls (did|have|received|got|were|i get)/i.test(messageText)
      const isCallQuestion = callKeywords.some(keyword => messageText.toLowerCase().includes(keyword)) && !isCallNotesQuestion && !hasKeywordIntent && !isCallCountQuestion

      // Detect platform (google, meta, or both for cross-platform comparison)
      // When responding to a clarification, messageText is the raw option value (e.g. "1364220978822205")
      // which contains no platform keywords — use pendingQuery (original question) instead.
      // Mirrors the same pattern used for dateSourceText on the line below.
      const platform = detectPlatform(pendingQuery || messageText)

      // Extract lookback days from question (e.g., "last 30 days", "last week", etc)
      // When responding to a clarification, use the original query (pendingQuery) for date
      // extraction — messageText is the button value (e.g. "all") which contains no date.
      const dateSourceText = pendingQuery || messageText
      let lookbackDays = 30 // default (changed from 14 to 30 for better data)
      const daysMatch = dateSourceText.match(/(?:last|past)\s+(\d+)\s+days?/i)
      if (daysMatch) {
        lookbackDays = parseInt(daysMatch[1])
      } else if (dateSourceText.match(/\byesterday\b/i)) {
        lookbackDays = 1
      } else if (dateSourceText.match(/\btoday\b|\bright now\b/i)) {
        lookbackDays = 1
      } else if (dateSourceText.match(/last\s+week/i)) {
        lookbackDays = 7
      } else if (dateSourceText.match(/last\s+month/i)) {
        lookbackDays = 30
      }

      // Get conversation history (last 10 messages, excluding welcome)
      const conversationHistory = messages
        .filter(msg => msg.id !== '1')
        .slice(-10)
        .map(msg => ({
          role: msg.role,
          content: msg.content,
        }))

      let assistantMessage: Message

      if (USE_AGENTIC_ANALYST) {
        // Agentic path: Claude decides when to fetch data via tools.
        // No platform detection needed — single unified endpoint.
        console.log('Agentic analyst — Claude decides tool usage')
        const streamId = (Date.now() + 1).toString()
        let streamedContent = ''
        let streamDataSummary: AnalystDataSummary | undefined

        // Show empty placeholder immediately
        setMessages([...updatedMessages, {
          id: streamId,
          role: 'assistant' as const,
          content: '',
          timestamp: new Date(),
        }])

        // First-message-only: attach any grounding ids captured from the
        // URL (?context_brief_id=, ?context_takeaway_id=) so the backend
        // injects the original Clarion artifact into the system prompt.
        // Cleared after consumption so subsequent sends in the same
        // conversation don't keep re-attaching it.
        const grounding = pendingGroundingRef.current
        pendingGroundingRef.current = null

        await analystApi.streamChat(
          {
            message: pendingQuery || messageText,
            conversation_history: conversationHistory,
            conversation_id: currentConversationId || undefined,
            context_brief_id: grounding?.briefId,
            context_takeaway_id: grounding?.takeawayId,
          },
          {
            onToolCall: (toolName, status, parallel) => {
              // Show a status indicator while tools execute
              const toolLabels: Record<string, string> = {
                fetch_google_ads_data: 'Google Ads',
                fetch_meta_ads_data: 'Meta Ads',
                fetch_salesforce_data: 'Salesforce CRM',
                fetch_ga4_website_data: 'GA4 Website',
                search_call_notes: 'Call Notes',
                get_available_ad_accounts: 'Ad Accounts',
              }
              const label = toolLabels[toolName] || toolName.replace(/_/g, ' ').replace('fetch ', '')
              if (status === 'fetching') {
                setMessages(prev => prev.map(m => {
                  if (m.id !== streamId) return m
                  // Append to existing fetching message if parallel
                  const existing = m.content || ''
                  if (parallel && existing.startsWith('Fetching')) {
                    return { ...m, content: `${existing.replace('...', '')}, ${label}...` }
                  }
                  return { ...m, content: `Fetching ${label} data...` }
                }))
              } else if (status === 'done') {
                setMessages(prev => prev.map(m =>
                  m.id === streamId ? { ...m, content: 'Analyzing results...' } : m
                ))
              }
            },
            onDataSummary: (data) => {
              streamDataSummary = data
            },
            onChunk: (text) => {
              streamedContent += text
              setMessages(prev => prev.map(m =>
                m.id === streamId ? { ...m, content: streamedContent } : m
              ))
            },
            onDone: () => {},
            onError: (message) => {
              streamedContent = message
              setMessages(prev => prev.map(m =>
                m.id === streamId ? { ...m, content: message, error: true } : m
              ))
            },
          },
          abortController.signal
        )

        // Clear any pending clarification state (agentic endpoint handles this naturally)
        setPendingClarification(null)
        setPendingQuery(null)

        assistantMessage = {
          id: streamId,
          role: 'assistant',
          content: streamedContent,
          timestamp: new Date(),
          data: streamDataSummary ? {
            date_range: streamDataSummary.date_ranges?.[0]
              ? `${streamDataSummary.date_ranges[0].start} to ${streamDataSummary.date_ranges[0].end}`
              : '',
            data_sources_used: streamDataSummary.platforms_queried,
            metrics: streamDataSummary.platform_summaries?.[streamDataSummary.platforms_queried?.[0]] as Record<string, unknown> || {},
          } as InsightResponse['data_summary'] : undefined,
        }
      } else if (isCallNotesQuestion) {
        // Use RAG-powered call notes analyzer for barriers and admission insights
        console.log('Call notes/barriers question detected - using RAG')
        const response = await metaAnalystApi.generateSmartInsight({
          message: messageText,
          days: lookbackDays,
          conversation_history: conversationHistory,
        }, abortController.signal)

        assistantMessage = {
          id: (Date.now() + 1).toString(),
          role: 'assistant',
          content: response.response ?? '',
          timestamp: new Date(),
          data: response.data_summary as unknown as InsightResponse['data_summary'],
        }
      } else if (isCallQuestion) {
        // Use ML-powered call analysis API for Google Ads call performance questions
        // Backend will automatically detect which campaign from the question
        const response = await callAnalysisApi.chat({
          question: messageText,
          lookback_days: lookbackDays
        }, abortController.signal)

        assistantMessage = {
          id: (Date.now() + 1).toString(),
          role: 'assistant',
          content: response.answer,
          timestamp: new Date(),
        }
      } else if (platform === 'both') {
        // Cross-platform comparison (Google vs Meta)
        console.log('🔄 Cross-platform comparison detected')
        const response = await metaAnalystApi.comparePlatforms({
          message: messageText,
          days: lookbackDays,
          conversation_history: conversationHistory,
        }, abortController.signal)

        assistantMessage = {
          id: (Date.now() + 1).toString(),
          role: 'assistant',
          content: response.response,
          timestamp: new Date(),
          data: {
            date_range: response.data_summary.date_range ? `${response.data_summary.date_range.start} to ${response.data_summary.date_range.end}` : '',
            days_analyzed: response.data_summary.time_period_days,
            campaigns_analyzed: (response.data_summary.platforms_compared.meta?.campaigns || 0) +
                               (response.data_summary.platforms_compared.google?.campaigns || 0),
            facilities_requested: response.data_summary.facilities_analyzed,
            data_sources_used: response.data_summary.comparison_summary.platforms_available,
            metrics: {
              total_cost: (response.data_summary.platforms_compared.meta?.total_spend || 0) +
                         (response.data_summary.platforms_compared.google?.total_spend || 0),
            }
          } as InsightResponse['data_summary'],
          attributionDisclaimer: response.attribution_disclaimer,
        }
      } else if (platform === 'meta') {
        // Meta (Facebook/Instagram) Ads analysis — streaming smart endpoint
        console.log('Meta Ads query detected — streaming')
        const streamId = (Date.now() + 1).toString()
        let streamedContent = ''
        let streamDataSummary: SmartMetaInsightResponse['data_summary'] | undefined

        // Show empty placeholder immediately so the user sees activity
        setMessages([...updatedMessages, {
          id: streamId,
          role: 'assistant' as const,
          content: '',
          timestamp: new Date(),
        }])

        await metaAnalystApi.streamSmartInsight(
          {
            message: pendingQuery || messageText,
            days: lookbackDays,
            conversation_history: conversationHistory,
            clarification_response: pendingClarification ? {
              type: pendingClarification.type,
              selected: messageText
            } : undefined,
          },
          {
            onDataSummary: (data) => {
              streamDataSummary = data
            },
            onChunk: (text) => {
              streamedContent += text
              setMessages(prev => prev.map(m =>
                m.id === streamId ? { ...m, content: streamedContent } : m
              ))
            },
            onEarlyReturn: (data) => {
              if (data.needs_clarification && data.clarification) {
                console.log('🤔 Meta clarification needed:', data.clarification.question)
                setPendingClarification(data.clarification)
                setPendingQuery(messageText)
                streamedContent = data.clarification.question
                setMessages(prev => prev.map(m =>
                  m.id === streamId ? {
                    ...m,
                    content: data.clarification!.question,
                    clarificationOptions: data.clarification!.options,
                    clarificationType: data.clarification!.type,
                  } : m
                ))
              } else {
                setPendingClarification(null)
                setPendingQuery(null)
                streamedContent = data.response || 'No response generated.'
                setMessages(prev => prev.map(m =>
                  m.id === streamId ? { ...m, content: streamedContent } : m
                ))
              }
            },
            onDone: () => {},
            onError: (message) => {
              streamedContent = message
              setMessages(prev => prev.map(m =>
                m.id === streamId ? { ...m, content: message, error: true } : m
              ))
            },
          },
          abortController.signal
        )

        const ds = streamDataSummary
        assistantMessage = {
          id: streamId,
          role: 'assistant',
          content: streamedContent,
          timestamp: new Date(),
          data: ds ? {
            date_range: ds.date_range ? `${ds.date_range.start} to ${ds.date_range.end}` : '',
            days_analyzed: ds.time_period_days,
            campaigns_analyzed: ds.campaigns_analyzed,
            total_leads: ds.total_leads,
            data_sources_used: ['Meta Ads Campaigns', 'Meta Ads Insights', 'Meta Ads Demographics'],
            metrics: {
              total_cost: ds.total_spend,
              total_impressions: ds.total_impressions,
              total_clicks: ds.total_clicks,
              overall_ctr: ds.overall_ctr,
            }
          } as InsightResponse['data_summary'] : undefined,
        }
      } else {
        // Google Ads analysis (default) — streaming smart endpoint
        // Only fetch keyword data when the query actually involves keywords (saves ~0.5-2s DB time)
        const streamId = (Date.now() + 1).toString()
        let streamedContent = ''
        let streamDataSummary: InsightResponse['data_summary'] | undefined

        // Show empty placeholder immediately so the user sees activity
        setMessages([...updatedMessages, {
          id: streamId,
          role: 'assistant' as const,
          content: '',
          timestamp: new Date(),
        }])

        await llmApi.streamSmartInsight(
          {
            message: pendingQuery || messageText,
            conversation_history: conversationHistory,
            days: lookbackDays,
            include_keywords: hasKeywordIntent,
            clarification_response: pendingClarification ? {
              type: pendingClarification.type,
              selected: messageText
            } : undefined,
          },
          {
            onDataSummary: (data) => {
              streamDataSummary = data as InsightResponse['data_summary']
            },
            onChunk: (text) => {
              streamedContent += text
              setMessages(prev => prev.map(m =>
                m.id === streamId ? { ...m, content: streamedContent } : m
              ))
            },
            onEarlyReturn: (data) => {
              if (data.needs_clarification && data.clarification) {
                console.log('🤔 Clarification needed:', data.clarification.question)
                setPendingClarification(data.clarification)
                setPendingQuery(messageText)
                streamedContent = data.clarification.question
                setMessages(prev => prev.map(m =>
                  m.id === streamId ? {
                    ...m,
                    content: data.clarification!.question,
                    clarificationOptions: data.clarification!.options,
                    clarificationType: data.clarification!.type,
                  } : m
                ))
              } else {
                setPendingClarification(null)
                setPendingQuery(null)
                streamedContent = data.response || 'No response generated.'
                setMessages(prev => prev.map(m =>
                  m.id === streamId ? { ...m, content: streamedContent } : m
                ))
              }
            },
            onDone: () => {},
            onError: (message) => {
              streamedContent = message
              setMessages(prev => prev.map(m =>
                m.id === streamId ? { ...m, content: message, error: true } : m
              ))
            },
          },
          abortController.signal
        )

        assistantMessage = {
          id: streamId,
          role: 'assistant',
          content: streamedContent,
          timestamp: new Date(),
          data: streamDataSummary,
        }
      }

      const finalMessages = [...updatedMessages, assistantMessage]

      // For non-streaming paths, add the message to state now.
      // For the streaming path it was already added incrementally above —
      // merge to preserve clarification fields set by onEarlyReturn.
      setMessages(prev => {
        const existing = prev.find(m => m.id === assistantMessage.id)
        if (existing) {
          return prev.map(m => m.id === assistantMessage.id ? { ...m, ...assistantMessage } : m)
        }
        return finalMessages
      })

      // Auto-save conversation
      await saveConversationToDb(finalMessages)

      // Parse and save any recommendations from the response
      const recResult = await parseAndSaveRecommendations(
        assistantMessage.content,
        messageText,
        assistantMessage.data
      )

      // Add recommendations to the message if found
      if (recResult.recommendations.length > 0) {
        assistantMessage.recommendations = recResult.recommendations
        assistantMessage.savedRecommendationIds = recResult.savedIds
      }

      // Generate follow-up suggestions based on the response content
      if (assistantMessage.content && !assistantMessage.error) {
        const suggestions = generateFollowUpSuggestions(assistantMessage.content, messageText)
        if (suggestions.length > 0) {
          assistantMessage.followUpSuggestions = suggestions
        }
      }

      // Update messages with recommendations + follow-up suggestions
      // Merge to preserve clarification fields set by onEarlyReturn in the streaming path.
      setMessages(prev => {
        if (prev.find(m => m.id === assistantMessage.id)) {
          return prev.map(m => m.id === assistantMessage.id ? { ...m, ...assistantMessage } : m)
        }
        return [...updatedMessages, assistantMessage]
      })
    } catch (err) {
      // Check if the request was aborted
      if (err instanceof Error && err.name === 'AbortError') {
        console.log('Request was stopped by user')
        // Don't show error message, just stop typing
      } else {
        console.error('Error getting insight:', err)

        const errorMessage: Message = {
          id: (Date.now() + 1).toString(),
          role: 'assistant',
          content: `Sorry, I encountered an error: ${err instanceof Error ? err.message : 'Unknown error'}. Please try again or rephrase your question.`,
          timestamp: new Date(),
          error: true,
        }

        // Revert clarification stamp so buttons re-enable and user can retry
        const finalMessages = clarificationMark
          ? [...updatedMessages.map(msg =>
              msg.id === clarificationMark.messageId
                ? { ...msg, selectedClarificationValue: undefined }
                : msg
            ), errorMessage]
          : [...updatedMessages, errorMessage]
        setMessages(finalMessages)
        setError(err instanceof Error ? err.message : 'Unknown error')

        // Save even error messages
        await saveConversationToDb(finalMessages)
      }
    } finally {
      setIsTyping(false)
      abortControllerRef.current = null
    }
  }

  const handleClear = () => {
    handleNewChat()
  }

  const handleCopyMessage = (content: string, messageId: string) => {
    const copyWithFallback = () => {
      // Fallback method that works on HTTP
      const textArea = document.createElement('textarea')
      textArea.value = content
      textArea.style.position = 'fixed'
      textArea.style.left = '-9999px'
      textArea.style.top = '0'
      document.body.appendChild(textArea)
      textArea.focus()
      textArea.select()
      try {
        document.execCommand('copy')
        setCopiedMessageId(messageId)
        setTimeout(() => setCopiedMessageId(null), 2000)
      } catch (err) {
        console.error('Copy failed:', err)
      }
      document.body.removeChild(textArea)
    }

    // Try modern API first, fall back if it fails (e.g., on HTTP)
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(content).then(() => {
        setCopiedMessageId(messageId)
        setTimeout(() => setCopiedMessageId(null), 2000)
      }).catch(() => {
        copyWithFallback()
      })
    } else {
      copyWithFallback()
    }
  }

  const handleRegenerateResponse = async () => {
    // Find last user message
    let lastUserMsgIndex = -1
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === 'user') {
        lastUserMsgIndex = i
        break
      }
    }

    if (lastUserMsgIndex === -1) return

    const lastUserMessage = messages[lastUserMsgIndex]

    // Remove messages after the last user message
    const trimmedMessages = messages.slice(0, lastUserMsgIndex + 1)
    setMessages(trimmedMessages)
    setInput(lastUserMessage.content)

    // Trigger send with the message content directly to avoid race conditions
    setTimeout(() => {
      handleSend(lastUserMessage.content)
    }, 100)
  }

  const handleExportText = () => {
    const text = messages
      .filter(msg => msg.id !== '1')
      .map(msg => {
        const timestamp = msg.timestamp.toLocaleString()
        const role = msg.role === 'user' ? 'You' : 'Clarion'
        return `[${timestamp}] ${role}:\n${msg.content}\n`
      })
      .join('\n')

    const blob = new Blob([text], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `conversation-${new Date().toISOString().split('T')[0]}.txt`
    a.click()
    URL.revokeObjectURL(url)
  }

  const formatDataSummary = (data: InsightResponse['data_summary']): React.ReactNode[] => {
    const items: React.ReactNode[] = []

    if (data.date_range) {
      const dr = data.date_range as unknown
      const dateStr = typeof dr === 'object' && dr !== null && 'start' in dr
        ? `${(dr as {start: string; end: string}).start} to ${(dr as {start: string; end: string}).end}`
        : String(dr)
      items.push(<span key="date" className="flex items-center gap-1"><Calendar className="w-3.5 h-3.5" />{dateStr}</span>)
    }

    if (data.facilities_requested && data.facilities_requested.length > 0) {
      items.push(<span key="facilities" className="flex items-center gap-1"><Building className="w-3.5 h-3.5" />{data.facilities_requested.join(', ')}</span>)
    }

    if (data.campaigns_analyzed !== undefined) {
      items.push(<span key="campaigns" className="flex items-center gap-1"><BarChart3 className="w-3.5 h-3.5" />{data.campaigns_analyzed} campaigns analyzed</span>)
    }

    if (data.total_leads !== undefined) {
      items.push(<span key="leads" className="flex items-center gap-1"><Users className="w-3.5 h-3.5" />{data.total_leads} leads</span>)
    }

    if (data.total_calls !== undefined) {
      items.push(<span key="calls" className="flex items-center gap-1"><Phone className="w-3.5 h-3.5" />{data.total_calls} calls</span>)
    }

    if (data.keywords_analyzed !== undefined) {
      items.push(<span key="keywords" className="flex items-center gap-1"><Key className="w-3.5 h-3.5" />{data.keywords_analyzed} keywords</span>)
    }

    // Truncation warnings are rendered separately as a banner — not as chips here

    return items
  }

  return (
    <div className="h-screen flex flex-col hexagon-bg">
      <GlobalNav
        module={{ title: 'Clarion' }}
        actions={
          <>
            {isSaving && (
              <span className="text-xs text-gray-500 animate-pulse">Saving...</span>
            )}
            {!isMediaGenerator && (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => navigate(isSaaSUser ? '/saas/recommendations' : '/recommendations')}
                  className="rounded-full hover:shadow-lg hover:shadow-blue-500/40 hover:scale-105 active:scale-95 transition-all duration-200"
                >
                  <TrendingUp className="w-4 h-4 mr-2" />
                  Recommendations
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => navigate(isSaaSUser ? '/saas/outcomes' : '/outcomes')}
                  className="rounded-full hover:shadow-lg hover:shadow-green-500/40 hover:scale-105 active:scale-95 transition-all duration-200"
                >
                  <Award className="w-4 h-4 mr-2" />
                  Outcomes
                </Button>
              </>
            )}
            <Button
              variant="tertiary"
              size="sm"
              onClick={() => setSidebarVisible(!sidebarVisible)}
              title={sidebarVisible ? 'Hide sidebar' : 'Show sidebar'}
              className="rounded-full hover:shadow-lg hover:shadow-cyan-500/40 hover:scale-105 active:scale-95 transition-all duration-200"
            >
              {sidebarVisible ? <PanelLeftClose className="w-4 h-4 mr-2" /> : <PanelLeft className="w-4 h-4 mr-2" />}
              {sidebarVisible ? 'Hide' : 'Show'} History
            </Button>
            <Button variant="tertiary" size="sm" onClick={handleExportText} title="Export conversation" className="rounded-full hover:shadow-lg hover:shadow-cyan-500/40 hover:scale-105 active:scale-95 transition-all duration-200">
              <Download className="w-4 h-4 mr-2" />
              Export
            </Button>
            <Button
              variant="tertiary"
              size="sm"
              onClick={() => setShowShareModal(true)}
              disabled={!currentConversationId}
              title={currentConversationId ? "Share conversation with team" : "Save conversation first to share"}
              className="rounded-full hover:shadow-lg hover:shadow-violet-500/40 hover:scale-105 active:scale-95 transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Share2 className="w-4 h-4 mr-2" />
              Share
            </Button>
            <Button variant="tertiary" size="sm" onClick={handleClear} className="rounded-full hover:shadow-lg hover:shadow-red-500/40 hover:scale-105 active:scale-95 transition-all duration-200">
              <Trash2 className="w-4 h-4 mr-2" />
              Clear Chat
            </Button>
          </>
        }
      />

      <div className="flex-1 flex overflow-hidden">
        {/* Chat History Sidebar */}
        <ChatHistorySidebar
          currentConversationId={currentConversationId}
          onConversationSelect={handleConversationSelect}
          onNewChat={handleNewChat}
          onConversationDeleted={(id) => {
            if (id === currentConversationId) {
              handleNewChat()
            }
          }}
          isVisible={sidebarVisible}
        />

        {/* Chat Area */}
        <main className="flex-1 flex flex-col overflow-hidden" data-tour="analyst-chat-area">
          {/* Messages */}
          <div className="flex-1 overflow-y-auto px-6 py-6">
            <div className="max-w-4xl mx-auto space-y-6">
              {messages.map((message, index) => (
                <div
                  key={message.id}
                  ref={index === messages.length - 1 ? lastMessageRef : undefined}
                  className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'} group animate-fadeIn`}
                >
                  <div
                    className={`max-w-[85%] rounded-2xl px-6 py-5 transition-all duration-300 ${
                      message.role === 'user'
                        ? 'bg-gradient-to-br from-cyan-500 via-primary-500 to-blue-600 text-white shadow-lg shadow-cyan-500/20 hover:shadow-xl hover:shadow-cyan-500/30'
                        : message.error
                        ? 'bg-gradient-to-br from-red-900/30 to-red-950/40 border-2 border-red-500/40 shadow-lg shadow-red-500/10'
                        : 'bg-gradient-to-br from-navy-800/90 via-navy-850/90 to-navy-900/90 border border-cyan-500/20 backdrop-blur-md shadow-xl hover:border-cyan-500/40 hover:shadow-2xl hover:shadow-cyan-500/10'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-3 mb-4">
                      <div className="flex items-center gap-2.5">
                        <div className={`w-1.5 h-1.5 rounded-full ${message.role === 'user' ? 'bg-white/80' : message.error ? 'bg-red-400' : 'bg-cyan-400 animate-pulse'}`}></div>
                        <Badge variant={message.role === 'user' ? 'default' : message.error ? 'error' : 'success'} className="text-xs font-semibold px-3 py-1">
                          {message.role === 'user' ? 'You' : message.error ? 'Error' : 'Clarion'}
                        </Badge>
                        <span className={`text-xs ${message.role === 'user' ? 'text-white/70' : 'text-gray-500'} font-medium`}>
                          {message.timestamp.toLocaleTimeString()}
                        </span>
                      </div>

                      {/* Message Actions */}
                      <div className="flex items-center gap-1">
                        <button
                          onClick={() => handleCopyMessage(message.content, message.id)}
                          className={`p-2 rounded-lg transition-all duration-200 ${
                            message.role === 'user'
                              ? 'hover:bg-white/20 hover:shadow-lg hover:shadow-white/20'
                              : 'hover:bg-navy-700/60 hover:shadow-lg hover:shadow-cyan-400/30'
                          }`}
                          title={copiedMessageId === message.id ? "Copied!" : "Copy message"}
                        >
                          {copiedMessageId === message.id ? (
                            <Check className={`w-4 h-4 ${message.role === 'user' ? 'text-green-300' : 'text-green-400'}`} />
                          ) : (
                            <Copy className={`w-4 h-4 ${message.role === 'user' ? 'text-white/70 hover:text-white' : 'text-gray-400 hover:text-cyan-400'}`} />
                          )}
                        </button>
                        {message.role === 'assistant' && !message.error && index === messages.length - 1 && (
                          <button
                            onClick={handleRegenerateResponse}
                            className="p-2 rounded-lg hover:bg-navy-700/60 hover:shadow-lg hover:shadow-cyan-400/30 opacity-0 group-hover:opacity-100 transition-all duration-200"
                            title="Regenerate response"
                            disabled={isTyping}
                          >
                            <RefreshCw className="w-4 h-4 text-gray-400 hover:text-cyan-400" />
                          </button>
                        )}
                      </div>
                    </div>

                    {message.role === 'assistant' && !message.error && message.content === '' ? (
                      <div className="flex items-center gap-3 py-1">
                        <div className="typing-spinner"></div>
                        <span className="text-sm text-gray-400">Analyzing your data...</span>
                      </div>
                    ) : message.role === 'assistant' && !message.error ? (
                      <div className="text-[15px] leading-relaxed prose prose-invert prose-base max-w-none
                        prose-headings:text-cyan-300 prose-headings:font-bold prose-headings:tracking-tight
                        prose-h1:text-3xl prose-h1:mb-6 prose-h1:mt-8 prose-h1:border-b prose-h1:border-cyan-500/30 prose-h1:pb-3
                        prose-h2:text-2xl prose-h2:mb-4 prose-h2:mt-6 prose-h2:border-b prose-h2:border-cyan-500/20 prose-h2:pb-2
                        prose-h3:text-xl prose-h3:mb-3 prose-h3:mt-5
                        prose-p:text-gray-100 prose-p:my-3 prose-p:leading-7
                        prose-strong:text-white prose-strong:font-bold
                        prose-ul:my-3 prose-ul:list-disc prose-ul:pl-6 prose-ul:space-y-2
                        prose-ol:my-3 prose-ol:list-decimal prose-ol:pl-6 prose-ol:space-y-2
                        prose-li:text-gray-100 prose-li:leading-7
                        prose-a:text-cyan-400 prose-a:no-underline hover:prose-a:underline hover:prose-a:text-cyan-300
                        prose-code:text-cyan-300 prose-code:bg-cyan-950/40 prose-code:px-2 prose-code:py-1 prose-code:rounded prose-code:text-sm prose-code:font-mono
                        prose-pre:bg-navy-800 prose-pre:border prose-pre:border-cyan-500/30 prose-pre:rounded-lg prose-pre:p-4 prose-pre:my-4
                        prose-blockquote:border-l-4 prose-blockquote:border-cyan-500 prose-blockquote:pl-4 prose-blockquote:italic prose-blockquote:text-gray-300 prose-blockquote:my-4
                        prose-table:w-full prose-table:border-collapse prose-table:my-6 prose-table:shadow-lg prose-table:shadow-cyan-900/30 prose-table:rounded-lg prose-table:overflow-hidden prose-table:border prose-table:border-cyan-500/40
                        prose-thead:bg-gradient-to-r prose-thead:from-cyan-900/90 prose-thead:to-cyan-800/70 prose-thead:border-b-2 prose-thead:border-cyan-500/50
                        prose-th:text-cyan-200 prose-th:font-bold prose-th:text-left prose-th:px-4 prose-th:py-3 prose-th:border-r prose-th:border-cyan-500/40 prose-th:last:border-r-0 prose-th:text-sm prose-th:uppercase prose-th:tracking-wide
                        prose-tbody:bg-navy-900/50
                        prose-tr:border-b prose-tr:border-cyan-500/30 prose-tr:transition-colors
                        prose-tbody:prose-tr:hover:bg-cyan-900/30
                        prose-td:px-4 prose-td:py-3 prose-td:text-gray-100 prose-td:border-r prose-td:border-cyan-500/20 prose-td:last:border-r-0
                        prose-hr:border-cyan-500/30 prose-hr:my-6">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
                      </div>
                    ) : (
                      <div className={`text-[15px] leading-relaxed whitespace-pre-wrap ${message.role === 'user' ? 'text-white font-medium' : 'text-red-200'}`}>
                        {message.content}
                      </div>
                    )}

                    {/* Clarification Options - Clickable Buttons */}
                    {Array.isArray(message.clarificationOptions) && message.clarificationOptions.length > 0 && (
                      <div className="mt-4 space-y-2">
                        <span className="text-xs font-bold text-cyan-300 uppercase tracking-wider block mb-3">Select an option:</span>
                        <div className="flex flex-wrap gap-2">
                          {message.clarificationOptions.map((option, idx) => {
                            const isSelected = message.selectedClarificationValue === option.value
                            const isAnswered = !!message.selectedClarificationValue
                            return (
                              <button
                                key={idx}
                                onClick={() => handleClarificationSelect(option.value, option.label, message.id)}
                                disabled={isTyping || isAnswered}
                                className={`px-4 py-2.5 rounded-lg text-sm font-medium transition-all duration-200 active:scale-95 ${
                                  isSelected
                                    ? 'bg-gradient-to-r from-cyan-500/60 to-blue-500/60 border-2 border-cyan-400 text-white shadow-lg shadow-cyan-500/30'
                                    : isAnswered
                                    ? 'bg-navy-800/40 border border-navy-600/40 text-gray-500 cursor-not-allowed opacity-50'
                                    : 'bg-gradient-to-r from-cyan-600/30 to-blue-600/30 hover:from-cyan-500/50 hover:to-blue-500/50 border border-cyan-500/40 hover:border-cyan-400/60 text-white hover:shadow-lg hover:shadow-cyan-500/20'
                                }`}
                              >
                                <span className="font-semibold flex items-center gap-1.5">
                                  {isSelected && <Check className="w-3.5 h-3.5 text-cyan-300" />}
                                  {option.label}
                                </span>
                                {option.description && (
                                  <span className="text-cyan-300/70 text-xs block mt-0.5">{option.description}</span>
                                )}
                              </button>
                            )
                          })}
                        </div>
                        {!message.selectedClarificationValue && (
                          <p className="text-xs text-gray-500 mt-2 italic">Or type your own answer below</p>
                        )}
                      </div>
                    )}

                    {/* Data Summary */}
                    {message.attributionDisclaimer && !message.error && (
                      <div className="mt-4 bg-amber-950/40 border border-amber-500/40 rounded-xl p-4 flex gap-3">
                        <AlertTriangle className="w-4 h-4 text-amber-400 mt-0.5 shrink-0" />
                        <div>
                          <p className="text-xs font-bold text-amber-300 uppercase tracking-wider mb-1">Attribution Window Difference</p>
                          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-amber-200/80 mb-1.5">
                            <span><span className="font-semibold text-amber-300">Google:</span> {message.attributionDisclaimer.google}</span>
                            <span><span className="font-semibold text-amber-300">Meta:</span> {message.attributionDisclaimer.meta}</span>
                          </div>
                          <p className="text-xs text-amber-200/60">{message.attributionDisclaimer.note}</p>
                        </div>
                      </div>
                    )}

                    {message.data && !message.error && Object.keys(message.data).some(k => k !== 'context_memory') && (
                      <div className="mt-5 bg-gradient-to-br from-cyan-900/30 to-navy-900/40 rounded-xl p-5 border border-cyan-500/40 backdrop-blur-sm shadow-lg">
                        <div className="flex items-center justify-between gap-2 mb-4">
                          <div className="flex items-center gap-2">
                            <div className="w-1 h-4 bg-gradient-to-b from-cyan-400 to-blue-500 rounded-full"></div>
                            <span className="text-xs font-bold text-cyan-300 uppercase tracking-wider">Data Summary</span>
                          </div>
                          {/* Confidence Badge */}
                          {message.data.confidence_score && (() => {
                            const cs = message.data.confidence_score!
                            const colorMap = {
                              High: 'bg-green-500/20 border-green-500/40 text-green-300',
                              Medium: 'bg-cyan-500/20 border-cyan-500/40 text-cyan-300',
                              Low: 'bg-amber-500/20 border-amber-500/40 text-amber-300',
                            }
                            const iconMap = {
                              High: '✓',
                              Medium: '~',
                              Low: '!',
                            }
                            return (
                              <div className="relative group">
                                <span className={`text-xs font-bold px-2.5 py-1 rounded-lg border ${colorMap[cs.level]} cursor-default`}>
                                  {iconMap[cs.level]} {cs.label}
                                </span>
                                {/* Tooltip with factors */}
                                {Array.isArray(cs.factors) && cs.factors.length > 0 && (
                                  <div className="absolute right-0 top-7 z-10 hidden group-hover:block w-52 bg-navy-900 border border-cyan-500/30 rounded-lg p-3 shadow-xl">
                                    <p className="text-xs font-bold text-cyan-300 mb-2">Based on:</p>
                                    <ul className="space-y-1">
                                      {cs.factors.map((f, i) => (
                                        <li key={i} className="text-xs text-gray-300 flex items-center gap-1.5">
                                          <span className="w-1 h-1 bg-cyan-400 rounded-full flex-shrink-0"></span>
                                          {f}
                                        </li>
                                      ))}
                                    </ul>
                                  </div>
                                )}
                              </div>
                            )
                          })()}
                        </div>
                        {/* Truncation warnings — distinct amber banner, separate from metadata chips */}
                        {(() => {
                          const truncWarnings = (message.data as Record<string, unknown>).truncation_warnings as string[] | undefined
                            || (message.data as Record<string, unknown>).data_warnings as string[] | undefined
                          if (!truncWarnings || truncWarnings.length === 0) return null
                          return (
                            <div className="mb-2 flex flex-col gap-1.5">
                              {truncWarnings.map((w, i) => (
                                <div key={`trunc-${i}`} className="flex items-start gap-2 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2 text-xs text-amber-300">
                                  <svg className="w-3.5 h-3.5 flex-shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
                                  </svg>
                                  <span><strong>Partial data:</strong> {w}</span>
                                </div>
                              ))}
                            </div>
                          )
                        })()}
                        <div className="flex flex-wrap gap-2 text-xs">
                          {(formatDataSummary(message.data) || []).map((item, idx) => (
                            <span key={idx} className="flex items-center gap-1.5 bg-navy-800/80 border border-navy-600/50 px-3 py-1.5 rounded-lg text-gray-200 font-medium hover:bg-navy-700/80 hover:border-cyan-500/30 hover:shadow-lg hover:shadow-cyan-400/20 transition-all duration-200">
                              {item}
                            </span>
                          ))}
                        </div>

                        {/* Matched Campaigns */}
                        {Array.isArray(message.data.matched_campaigns) && message.data.matched_campaigns.length > 0 && (
                          <div className="mt-4 pt-4 border-t border-cyan-500/20">
                            <span className="text-xs font-bold text-cyan-300 uppercase tracking-wider">Matched Facilities:</span>
                            <div className="mt-2 space-y-2">
                              {message.data.matched_campaigns.map((campaign, idx) => (
                                <div key={idx} className="text-xs bg-navy-800/60 border border-navy-600/40 rounded-lg px-3 py-2 flex items-center justify-between hover:bg-navy-700/60 hover:border-cyan-500/30 hover:shadow-lg hover:shadow-cyan-400/20 transition-all duration-200">
                                  <div className="flex items-center gap-2">
                                    <div className="w-1.5 h-1.5 bg-green-400 rounded-full shadow-lg shadow-green-400/50"></div>
                                    <span className="text-gray-200 font-medium">{campaign.campaign_name}</span>
                                  </div>
                                  <Badge variant="default" className="text-xs font-bold bg-gradient-to-r from-green-500/20 to-emerald-500/20 border border-green-500/30 hover:shadow-lg hover:shadow-green-400/30 transition-all duration-200">
                                    {Math.round(campaign.confidence * 100)}% match
                                  </Badge>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Anomaly Detection Warning */}
                        {message.data.anomaly_detection_available === false && message.data.anomaly_detection_warning && (
                          <div className="mt-4 pt-4 border-t border-cyan-500/20">
                            <div className="flex items-start gap-2 bg-amber-900/20 border border-amber-500/30 rounded-lg px-3 py-2.5">
                              <AlertTriangle className="w-3.5 h-3.5 text-amber-400 mt-0.5 flex-shrink-0" />
                              <span className="text-xs text-amber-300">{message.data.anomaly_detection_warning}</span>
                            </div>
                          </div>
                        )}

                        {/* Metrics */}
                        {message.data.metrics && (
                          <div className="mt-4 pt-4 border-t border-cyan-500/20 grid grid-cols-2 gap-3">
                            {message.data.metrics.total_cost && (
                              <div className="bg-navy-800/60 border border-navy-600/40 rounded-lg px-3 py-2 hover:bg-navy-700/60 hover:border-green-500/30 hover:shadow-xl hover:shadow-green-400/30 transition-all duration-200">
                                <span className="text-xs text-gray-400 font-medium block mb-1">Total Cost</span>
                                <span className="text-sm text-green-400 font-bold">${message.data.metrics.total_cost.toLocaleString()}</span>
                              </div>
                            )}
                            {message.data.metrics.overall_roas && (
                              <div className="bg-navy-800/60 border border-navy-600/40 rounded-lg px-3 py-2 hover:bg-navy-700/60 hover:border-cyan-500/30 hover:shadow-xl hover:shadow-cyan-400/30 transition-all duration-200">
                                <span className="text-xs text-gray-400 font-medium block mb-1">ROAS</span>
                                <span className="text-sm text-cyan-400 font-bold">{message.data.metrics.overall_roas}x</span>
                              </div>
                            )}
                            {message.data.metrics.total_conversions && (
                              <div className="bg-navy-800/60 border border-navy-600/40 rounded-lg px-3 py-2 hover:bg-navy-700/60 hover:border-purple-500/30 hover:shadow-xl hover:shadow-purple-400/30 transition-all duration-200">
                                <span className="text-xs text-gray-400 font-medium block mb-1">Conversions</span>
                                <span className="text-sm text-purple-400 font-bold">{message.data.metrics.total_conversions}</span>
                              </div>
                            )}
                            {message.data.metrics.admission_rate && (
                              <div className="bg-navy-800/60 border border-navy-600/40 rounded-lg px-3 py-2 hover:bg-navy-700/60 hover:border-green-500/30 hover:shadow-xl hover:shadow-green-400/30 transition-all duration-200">
                                <span className="text-xs text-gray-400 font-medium block mb-1">Admission Rate</span>
                                <span className="text-sm text-green-400 font-bold">{message.data.metrics.admission_rate.toFixed(1)}%</span>
                              </div>
                            )}
                          </div>
                        )}

                        {/* Data Sources Used */}
                        {Array.isArray(message.data.data_sources_used) && message.data.data_sources_used.length > 0 && (
                          <div className="mt-4 pt-4 border-t border-cyan-500/20">
                            <span className="text-xs font-bold text-cyan-300 uppercase tracking-wider block mb-2">Data Sources:</span>
                            <div className="flex flex-wrap gap-2">
                              {message.data.data_sources_used.map((source, idx) => (
                                <Badge key={idx} variant="default" className="text-xs font-medium bg-gradient-to-r from-cyan-500/20 to-blue-500/20 border border-cyan-500/30 hover:from-cyan-500/30 hover:to-blue-500/30 hover:shadow-lg hover:shadow-cyan-400/30 transition-all duration-200">
                                  {source.split('(')[0].trim()}
                                </Badge>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Data Freshness Indicator */}
                        {message.data.data_freshness && (
                          <div className="mt-4 pt-4 border-t border-cyan-500/20">
                            <span className="text-xs font-bold text-cyan-300 uppercase tracking-wider block mb-2">Data Freshness:</span>
                            <div className="flex items-center gap-3 flex-wrap">
                              {/* Status pill */}
                              {message.data.data_freshness.freshness_status === 'fresh' && (
                                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-green-500/15 border border-green-500/40 text-green-300">
                                  <span className="w-1.5 h-1.5 rounded-full bg-green-400 shadow-[0_0_6px_rgba(74,222,128,0.8)]"></span>
                                  Synced today
                                </span>
                              )}
                              {message.data.data_freshness.freshness_status === 'stale' && (
                                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/15 border border-amber-500/40 text-amber-300">
                                  <span className="w-1.5 h-1.5 rounded-full bg-amber-400"></span>
                                  {message.data.data_freshness.freshness_warning ?? 'Data may be stale'}
                                </span>
                              )}
                              {message.data.data_freshness.freshness_status === 'very_stale' && (
                                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-red-500/15 border border-red-500/40 text-red-300">
                                  <span className="w-1.5 h-1.5 rounded-full bg-red-400"></span>
                                  {message.data.data_freshness.freshness_warning ?? 'Data is very stale'}
                                </span>
                              )}
                              {message.data.data_freshness.freshness_status === 'unknown' && (
                                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-gray-500/15 border border-gray-500/40 text-gray-400">
                                  <span className="w-1.5 h-1.5 rounded-full bg-gray-500"></span>
                                  Freshness unknown
                                </span>
                              )}
                              {/* Last synced timestamp */}
                              {message.data.data_freshness.latest_data_date && (
                                <span className="text-xs text-gray-500">
                                  Latest data: {message.data.data_freshness.latest_data_date}
                                </span>
                              )}
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Recommendations Display */}
                    {Array.isArray(message.recommendations) && message.recommendations.length > 0 && (
                      <div className="mt-5 space-y-3">
                        <div className="flex items-center gap-2 mb-3">
                          <div className="w-1 h-4 bg-gradient-to-b from-green-400 to-cyan-500 rounded-full"></div>
                          <span className="text-sm font-bold text-green-300 uppercase tracking-wider">
                            📋 {message.recommendations.length} Recommendation{message.recommendations.length > 1 ? 's' : ''} Found
                          </span>
                          <a
                            href={isSaaSUser ? '/saas/recommendations' : '/recommendations'}
                            className="ml-auto text-xs text-cyan-400 hover:text-cyan-300 hover:underline"
                          >
                            View All →
                          </a>
                        </div>
                        <div className="space-y-2">
                          {message.recommendations.map((rec, idx) => (
                            <ChatRecommendationCard
                              key={rec.id || idx}
                              recommendation={rec}
                              onStatusChange={() => {
                                // Refresh recommendations if needed
                                console.log('Recommendation status changed')
                              }}
                            />
                          ))}
                        </div>
                        {message.savedRecommendationIds && message.savedRecommendationIds.length > 0 && (
                          <div className="mt-3 text-xs text-green-400 flex items-center gap-2">
                            <Check className="w-3 h-3" />
                            <span>{message.savedRecommendationIds.length} recommendations saved to database</span>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Follow-up Suggestions — only on the last assistant message, not while typing */}
                    {message.role === 'assistant' && !message.error && Array.isArray(message.followUpSuggestions) && message.followUpSuggestions.length > 0 && index === messages.length - 1 && !isTyping && (
                      <div className="mt-4 pt-3 border-t border-cyan-500/15">
                        <span className="text-xs text-gray-500 mb-2 block">Suggested follow-ups</span>
                        <div className="flex flex-wrap gap-2">
                          {message.followUpSuggestions.map((suggestion) => (
                            <button
                              key={suggestion}
                              onClick={() => handleSend(suggestion)}
                              className="px-3 py-1.5 text-xs text-cyan-300/80 bg-navy-800/50 border border-cyan-500/20 rounded-full hover:border-cyan-500/50 hover:bg-cyan-500/10 hover:text-cyan-200 transition-all duration-200"
                            >
                              {suggestion}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              ))}

              {/* Typing indicator removed — the message bubble handles loading state */}
              <div ref={messagesEndRef} />
            </div>
          </div>

          {/* Input Area */}
          <div className="bg-surface/80 backdrop-blur-md px-6 py-4 flex-shrink-0">
            <div className="max-w-4xl mx-auto">
              {/* Error Banner */}
              {error && (
                <div className="mb-3 p-3 bg-red-900/20 border border-red-500/30 rounded-brand flex items-start gap-2">
                  <AlertCircle className="w-4 h-4 text-red-400 flex-shrink-0 mt-0.5" />
                  <div className="text-xs text-red-300">
                    <strong>Error:</strong> {error}
                  </div>
                </div>
              )}

              {/* Attached Files Display */}
              {attachedFiles.length > 0 && (
                <div className="mb-3 flex flex-wrap gap-2">
                  {attachedFiles.map((file, index) => (
                    <div key={index} className="flex items-center gap-2 px-3 py-2 bg-navy-800/80 border border-cyan-500/30 rounded-lg text-xs text-gray-300 hover:border-cyan-500/50 transition-all duration-200 shadow-lg">
                      <Paperclip className="w-3.5 h-3.5 text-cyan-400" />
                      <span className="font-medium max-w-[150px] truncate">{file.name}</span>
                      <span className="text-gray-500">({(file.size / 1024).toFixed(1)} KB)</span>
                      <button
                        onClick={() => handleRemoveFile(index)}
                        className="ml-1 p-0.5 hover:bg-red-500/20 rounded transition-colors"
                        title="Remove file"
                      >
                        <X className="w-3.5 h-3.5 text-gray-400 hover:text-red-400" />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {/* Suggested Query Chips — visible only on a fresh conversation */}
              {messages.length === 1 && !isTyping && (
                <div className="mb-3 flex flex-wrap gap-2" data-tour="analyst-suggestions">
                  {(isMediaGenerator ? MEDIA_GENERATOR_SUGGESTED_QUERIES : SUGGESTED_QUERIES).map((suggestion) => (
                    <button
                      key={suggestion}
                      onClick={() => handleSend(suggestion)}
                      className="px-3 py-1.5 text-xs text-cyan-300 bg-navy-800/60 border border-cyan-500/25 rounded-full hover:border-cyan-500/60 hover:bg-cyan-500/10 hover:text-cyan-200 transition-all duration-200 truncate max-w-[260px]"
                      title={suggestion}
                    >
                      {suggestion}
                    </button>
                  ))}
                </div>
              )}

              {/* Input Pill */}
              <div data-tour="analyst-input" className="relative flex items-center gap-3 bg-navy-800/80 border border-navy-700/60 rounded-full px-6 py-4 shadow-xl shadow-cyan-500/10 hover:shadow-2xl hover:shadow-cyan-500/20 hover:border-cyan-500/40 transition-all duration-300 focus-within:border-cyan-500/50 focus-within:ring-2 focus-within:ring-cyan-500/30">
                {/* Hidden file input */}
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  onChange={handleFileSelect}
                  className="hidden"
                  accept=".pdf,.doc,.docx,.txt,.csv,.xlsx,.xls,.png,.jpg,.jpeg"
                />

                {/* Attach button */}
                <button
                  onClick={handleAttachClick}
                  disabled={isTyping}
                  className="p-2 hover:bg-navy-700/40 rounded-full transition-all duration-200 text-gray-400 hover:text-gray-200 disabled:opacity-40 flex-shrink-0"
                  title="Attach files"
                >
                  <Paperclip className="w-4.5 h-4.5" />
                </button>

                {/* Input field */}
                <input
                  type="text"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault()
                      handleSend()
                    }
                  }}
                  placeholder="Ask about campaigns, leads, calls, keywords..."
                  className="flex-1 bg-transparent text-white placeholder:text-gray-500 outline-none text-sm px-1"
                  disabled={isTyping}
                />

                {/* Action buttons */}
                <div className="flex items-center gap-2 flex-shrink-0">
                  {isTyping ? (
                    <button
                      onClick={handleStop}
                      className="p-2.5 hover:bg-red-500/20 rounded-full transition-all duration-200 text-red-400 hover:text-red-300"
                      title="Stop"
                    >
                      <StopCircle className="w-4.5 h-4.5" />
                    </button>
                  ) : (
                    <button
                      onClick={() => handleSend()}
                      disabled={!input.trim()}
                      className="p-2.5 hover:bg-cyan-500/20 rounded-full transition-all duration-200 text-cyan-400 hover:text-cyan-300 disabled:opacity-30 disabled:cursor-not-allowed hover:scale-110 active:scale-95"
                      title="Send"
                    >
                      <Send className="w-4.5 h-4.5" />
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>

      {/* Share Conversation Modal */}
      {currentConversationId && (
        <ShareConversationModal
          isOpen={showShareModal}
          onClose={() => setShowShareModal(false)}
          conversationId={currentConversationId}
          conversationTitle={messages.find(m => m.role === 'user')?.content.substring(0, 60) || 'Conversation'}
        />
      )}
    </div>
  )
}
