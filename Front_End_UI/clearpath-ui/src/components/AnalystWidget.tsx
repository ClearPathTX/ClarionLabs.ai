import { useState, useRef, useEffect, useCallback, lazy, Suspense } from 'react'
import { Sparkles, X, Send, StopCircle, RotateCcw, Loader2 } from 'lucide-react'
import { useAnalystWidget, type WidgetMessage } from '../contexts/AnalystWidgetContext'
import { analystApi, type ModuleContext } from '../services/analystApi'
import { conversationApi } from '../services/conversationApi'

const ReactMarkdown = lazy(() => import('react-markdown'))

// Tool name → friendly label (matches Analyst.tsx)
const TOOL_LABELS: Record<string, string> = {
  fetch_google_ads_data: 'Google Ads',
  fetch_meta_ads_data: 'Meta Ads',
  fetch_salesforce_data: 'Salesforce CRM',
  fetch_ga4_website_data: 'GA4 Website',
  search_call_notes: 'Call Notes',
  get_available_ad_accounts: 'Ad Accounts',
}

// Module key → display name for the header badge
const MODULE_DISPLAY_NAMES: Record<string, string> = {
  crm: 'CRM',
  crm_dashboard: 'CRM Dashboard',
  meta_dashboard: 'Meta Ads',
  google_dashboard: 'Google Ads',
  synth_report: 'SynthReport',
  ctm_dashboard: 'CTM',
  auto_dialer: 'Auto Dialer',
  sms_inbox: 'SMS Inbox',
  ben: 'B.E.N.',
  call_notes_analytics: 'Call Notes',
  outcomes: 'Outcomes',
}

let idCounter = 0
function nextId() {
  return `widget-msg-${++idCounter}-${Date.now()}`
}

export function AnalystWidget() {
  const {
    module,
    hints,
    suggestedQueries,
    isOpen,
    setIsOpen,
    messages,
    setMessages,
    conversationId,
    setConversationId,
    resetConversation,
  } = useAnalystWidget()

  const [input, setInput] = useState('')
  const [isStreaming, setIsStreaming] = useState(false)
  const [remarkGfmPlugin, setRemarkGfmPlugin] = useState<any>(null)

  const abortRef = useRef<AbortController | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Load remarkGfm plugin on mount
  useEffect(() => {
    import('remark-gfm').then(m => setRemarkGfmPlugin(() => m.default))
  }, [])

  // Scroll to bottom on new messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Focus input when opened
  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 200)
    }
  }, [isOpen])

  // Push page content left when drawer is open.
  // Note: CSS-transition the padding so the shift feels connected to the
  // drawer's translate animation. We clean up on unmount so the padding
  // doesn't linger if the widget is unmounted (e.g., on route change to
  // an excluded page).
  useEffect(() => {
    const DRAWER_WIDTH_PX = 480
    const prevPadding = document.body.style.paddingRight
    const prevTransition = document.body.style.transition
    document.body.style.transition = 'padding-right 300ms ease-in-out'
    document.body.style.paddingRight = isOpen ? `${DRAWER_WIDTH_PX}px` : '0px'
    return () => {
      document.body.style.paddingRight = prevPadding
      document.body.style.transition = prevTransition
    }
  }, [isOpen])

  // Escape to close
  useEffect(() => {
    if (!isOpen) return
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setIsOpen(false)
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [isOpen, setIsOpen])

  const handleAbort = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    setIsStreaming(false)
  }, [])

  /** Save the user + assistant message pair to the conversation DB */
  const saveToConversation = useCallback(async (userContent: string, assistantContent: string) => {
    if (conversationId) {
      // Append both messages to existing conversation
      await conversationApi.addMessage(conversationId, { role: 'user', content: userContent })
      await conversationApi.addMessage(conversationId, { role: 'assistant', content: assistantContent })
    } else {
      // Create new conversation with the first exchange
      const title = userContent.substring(0, 60) + (userContent.length > 60 ? '...' : '')
      const conversation = await conversationApi.createConversation({
        title,
        messages: [
          { role: 'user', content: userContent },
          { role: 'assistant', content: assistantContent },
        ],
      })
      setConversationId(conversation.id)
    }
  }, [conversationId, setConversationId])

  const handleSend = useCallback(async (text?: string) => {
    const messageText = (text ?? input).trim()
    if (!messageText || isStreaming) return

    setInput('')

    // Add user message
    const userMsg: WidgetMessage = {
      id: nextId(),
      role: 'user',
      content: messageText,
      timestamp: new Date(),
    }

    // Add placeholder assistant message
    const assistantId = nextId()
    const assistantMsg: WidgetMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      timestamp: new Date(),
    }

    setMessages(prev => [...prev, userMsg, assistantMsg])
    setIsStreaming(true)

    const controller = new AbortController()
    abortRef.current = controller

    // Build conversation history from existing messages (exclude the placeholder)
    const history = messages
      .filter(m => m.content)
      .map(m => ({ role: m.role, content: m.content }))

    // Build module context
    const moduleContext: ModuleContext | undefined = module
      ? { module, hints: hints.length > 0 ? hints : undefined }
      : undefined

    let streamedContent = ''

    try {
      await analystApi.streamChat(
        {
          message: messageText,
          conversation_history: history.length > 0 ? history : undefined,
          conversation_id: conversationId ?? undefined,
          module_context: moduleContext,
        },
        {
          onToolCall: (toolName, status, parallel) => {
            const label = TOOL_LABELS[toolName] || toolName.replace(/_/g, ' ').replace('fetch ', '')
            if (status === 'fetching') {
              setMessages(prev => prev.map(m => {
                if (m.id !== assistantId) return m
                const existing = m.content || ''
                if (parallel && existing.startsWith('Fetching')) {
                  return { ...m, content: `${existing.replace('...', '')}, ${label}...` }
                }
                return { ...m, content: `Fetching ${label} data...` }
              }))
            } else if (status === 'done') {
              setMessages(prev => prev.map(m =>
                m.id === assistantId ? { ...m, content: 'Analyzing results...' } : m
              ))
            }
          },
          onChunk: (text) => {
            streamedContent += text
            setMessages(prev => prev.map(m =>
              m.id === assistantId ? { ...m, content: streamedContent } : m
            ))
          },
          onDone: () => {
            setIsStreaming(false)
            abortRef.current = null
          },
          onError: (message) => {
            setMessages(prev => prev.map(m =>
              m.id === assistantId
                ? { ...m, content: message || 'Something went wrong. Please try again.', error: true }
                : m
            ))
            setIsStreaming(false)
            abortRef.current = null
          },
        },
        controller.signal,
      )

      // Persist the exchange to the conversation DB after stream completes
      try {
        if (streamedContent) {
          await saveToConversation(messageText, streamedContent)
        }
      } catch (saveErr) {
        console.error('Failed to save widget conversation:', saveErr)
      }
    } catch (err: any) {
      if (err.name === 'AbortError') return
      setMessages(prev => prev.map(m =>
        m.id === assistantId
          ? { ...m, content: 'Connection lost. Please try again.', error: true }
          : m
      ))
      setIsStreaming(false)
      abortRef.current = null
    }
  }, [input, isStreaming, messages, module, hints, conversationId, setMessages, saveToConversation])

  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }, [handleSend])

  const moduleName = module ? MODULE_DISPLAY_NAMES[module] ?? module : null

  return (
    <>
      {/* Drawer container — anchored to the right edge. Slides off-screen
          to the right when closed via translateX(480px). The launcher tab
          sticks out of the drawer's left edge so it's always visible. */}
      <div
        className={`fixed top-0 right-0 h-screen z-50 transition-transform duration-300 ease-in-out ${
          isOpen ? 'translate-x-0' : 'translate-x-[480px]'
        }`}
      >
        {/* Tab / launcher — protrudes to the left of the drawer */}
        <button
          onClick={() => setIsOpen(!isOpen)}
          aria-label={isOpen ? 'Close Clarion' : 'Open Clarion'}
          className="absolute top-1/2 -translate-y-1/2 -left-14 w-14 h-32 rounded-l-xl bg-gradient-to-br from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/30 hover:shadow-cyan-500/50 hover:w-16 hover:-left-16 transition-all duration-200 flex flex-col items-center justify-center gap-2"
        >
          <Sparkles className="w-4 h-4" />
          <span
            className="text-[11px] font-bold tracking-wider uppercase"
            style={{ writingMode: 'vertical-rl' }}
          >
            Clarion
          </span>
        </button>

        {/* Chat Panel — fills the drawer */}
        <div className="w-[480px] h-full bg-navy-900 border-l border-navy-600/50 shadow-2xl shadow-black/40 flex flex-col">
          {/* Header */}
          <div className="px-4 py-3 border-b border-navy-600/30 bg-gradient-to-br from-cyan-500/10 to-blue-500/10 shrink-0 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-cyan-400" />
              <h3 className="text-sm font-bold text-white">Clarion</h3>
              {moduleName && (
                <span className="px-2 py-0.5 text-[10px] font-medium bg-cyan-500/20 text-cyan-300 rounded-full">
                  {moduleName}
                </span>
              )}
            </div>
            <div className="flex items-center gap-1">
              {messages.length > 0 && (
                <button
                  onClick={resetConversation}
                  title="New conversation"
                  className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 transition-colors"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
              )}
              <button
                onClick={() => setIsOpen(false)}
                className="p-1.5 rounded-lg text-gray-400 hover:text-white hover:bg-navy-700/50 transition-colors"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Messages Area */}
          <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3 min-h-[200px]">
            {messages.length === 0 ? (
              /* Empty state with suggested queries */
              <div className="flex flex-col items-center justify-center h-full py-6">
                <Sparkles className="w-8 h-8 text-cyan-400/50 mb-3" />
                <p className="text-xs text-gray-400 text-center mb-4">
                  Ask me anything about your{moduleName ? ` ${moduleName}` : ''} data
                </p>
                {suggestedQueries.length > 0 && (
                  <div className="space-y-2 w-full">
                    {suggestedQueries.map((query, i) => (
                      <button
                        key={i}
                        onClick={() => handleSend(query)}
                        className="w-full text-left px-3 py-2 text-xs text-gray-300 bg-navy-800/60 border border-navy-600/30 rounded-lg hover:bg-navy-700/50 hover:border-cyan-500/30 hover:text-white transition-all"
                      >
                        {query}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              /* Message list */
              messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[85%] rounded-xl px-3 py-2 text-xs leading-relaxed ${
                      msg.role === 'user'
                        ? 'bg-gradient-to-br from-cyan-500 via-primary-500 to-blue-600 text-white shadow-md shadow-cyan-500/20'
                        : msg.error
                          ? 'bg-gradient-to-br from-red-900/30 to-red-950/40 border border-red-500/40 text-red-200'
                          : 'bg-gradient-to-br from-navy-800/90 to-navy-900/90 border border-cyan-500/20'
                    }`}
                  >
                    {msg.role === 'assistant' && msg.content ? (
                      /* Tool-fetching status or streaming indicator */
                      msg.content.startsWith('Fetching') || msg.content === 'Analyzing results...' ? (
                        <div className="flex items-center gap-2 text-cyan-300">
                          <Loader2 className="w-3 h-3 animate-spin" />
                          <span>{msg.content}</span>
                        </div>
                      ) : (
                        <Suspense fallback={<span className="text-gray-100">{msg.content}</span>}>
                          <div className="text-xs leading-relaxed prose prose-invert prose-sm max-w-none
                            prose-headings:text-cyan-300 prose-headings:font-bold
                            prose-h1:text-sm prose-h1:mb-2 prose-h1:mt-3
                            prose-h2:text-xs prose-h2:mb-2 prose-h2:mt-3
                            prose-h3:text-xs prose-h3:mb-1 prose-h3:mt-2
                            prose-p:text-gray-100 prose-p:my-1 prose-p:leading-5
                            prose-strong:text-white prose-strong:font-bold
                            prose-ul:my-1 prose-ul:list-disc prose-ul:pl-4 prose-ul:space-y-0.5
                            prose-ol:my-1 prose-ol:list-decimal prose-ol:pl-4 prose-ol:space-y-0.5
                            prose-li:text-gray-100 prose-li:leading-5
                            prose-a:text-cyan-400 prose-a:no-underline hover:prose-a:underline
                            prose-code:text-cyan-300 prose-code:bg-cyan-950/40 prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-code:text-[10px] prose-code:font-mono
                            prose-pre:bg-navy-800 prose-pre:border prose-pre:border-cyan-500/30 prose-pre:rounded-lg prose-pre:p-2 prose-pre:my-2 prose-pre:text-[10px]
                            prose-blockquote:border-l-2 prose-blockquote:border-cyan-500 prose-blockquote:pl-2 prose-blockquote:italic prose-blockquote:text-gray-300
                            prose-table:w-full prose-table:border-collapse prose-table:my-2 prose-table:border prose-table:border-cyan-500/40 prose-table:rounded-lg prose-table:overflow-hidden
                            prose-thead:bg-gradient-to-r prose-thead:from-cyan-900/90 prose-thead:to-cyan-800/70
                            prose-th:text-cyan-200 prose-th:font-bold prose-th:text-left prose-th:px-2 prose-th:py-1.5 prose-th:text-[10px] prose-th:uppercase prose-th:tracking-wide prose-th:border-r prose-th:border-cyan-500/40 prose-th:last:border-r-0
                            prose-tbody:bg-navy-900/50
                            prose-tr:border-b prose-tr:border-cyan-500/30
                            prose-td:px-2 prose-td:py-1.5 prose-td:text-gray-100 prose-td:text-[10px] prose-td:border-r prose-td:border-cyan-500/20 prose-td:last:border-r-0
                            prose-hr:border-cyan-500/30 prose-hr:my-3">
                            <ReactMarkdown remarkPlugins={remarkGfmPlugin ? [remarkGfmPlugin] : []}>
                              {msg.content}
                            </ReactMarkdown>
                          </div>
                        </Suspense>
                      )
                    ) : msg.role === 'assistant' && !msg.content ? (
                      <div className="flex items-center gap-2 text-cyan-300">
                        <Loader2 className="w-3 h-3 animate-spin" />
                        <span>Thinking...</span>
                      </div>
                    ) : (
                      <span className="text-white font-medium">{msg.content}</span>
                    )}
                  </div>
                </div>
              ))
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Input Area */}
          <div className="px-3 pb-3 pt-2 border-t border-navy-600/20 shrink-0">
            <div className="flex items-end gap-2">
              <textarea
                ref={inputRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={isStreaming ? 'Waiting for response...' : 'Ask a question...'}
                disabled={isStreaming}
                rows={1}
                className="flex-1 resize-none bg-navy-800/60 border border-navy-600/40 rounded-lg px-3 py-2 text-xs text-white placeholder-gray-500 focus:outline-none focus:border-cyan-500/50 transition-colors disabled:opacity-50 max-h-20"
                style={{ minHeight: '36px' }}
              />
              {isStreaming ? (
                <button
                  onClick={handleAbort}
                  className="shrink-0 w-9 h-9 rounded-lg bg-red-500/20 text-red-400 hover:bg-red-500/30 transition-colors flex items-center justify-center"
                  title="Stop"
                >
                  <StopCircle className="w-4 h-4" />
                </button>
              ) : (
                <button
                  onClick={() => handleSend()}
                  disabled={!input.trim()}
                  className="shrink-0 w-9 h-9 rounded-lg bg-cyan-600/30 text-cyan-300 hover:bg-cyan-600/50 hover:text-white transition-colors flex items-center justify-center disabled:opacity-30 disabled:cursor-not-allowed"
                  title="Send"
                >
                  <Send className="w-4 h-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </>
  )
}
