import { useState, useRef, useEffect, useCallback, lazy, Suspense } from 'react'
import { X, Send, StopCircle, RotateCcw, Loader2 } from 'lucide-react'
import { ClarionMark } from './brand/ClarionMark'
import { useAnalystWidget, type WidgetMessage } from '../contexts/AnalystWidgetContext'
import { useLauncherIdle } from '../hooks/useLauncherIdle'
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

  const isIdle = useLauncherIdle()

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
          to the right when closed via translateX(480px). The launcher pill
          sticks to the right edge of the viewport, vertically centered,
          and is the only thing visible when the drawer is closed. */}
      <div
        className={`clarion-widget fixed top-0 right-0 h-screen z-50 transition-transform duration-300 ease-in-out ${
          isOpen ? 'translate-x-0' : 'translate-x-[460px]'
        }`}
      >
        {/* Launcher — small vertical pill flush to the right edge, sized to
            stay out of the way of page content. Hidden when the drawer is
            open (the X button in the header takes over). */}
        <button
          onClick={() => setIsOpen(true)}
          aria-label="Open Clarion"
          aria-hidden={isOpen}
          className={`clarion-launcher ${isOpen ? 'clarion-launcher--hidden' : ''} ${!isOpen && isIdle ? 'clarion-launcher--idle' : ''}`}
        >
          <span className="clarion-launcher__dot" aria-hidden />
          <span className="clarion-launcher__label">Clarion</span>
        </button>

        {/* Chat Panel — fills the drawer */}
        <div className="clarion-panel">
          {/* Header */}
          <div className="clarion-panel__header">
            <div className="clarion-panel__heading">
              <ClarionMark size={22} />
              <div className="clarion-panel__title-block">
                <span className="clarion-panel__eyebrow">Clarion · AI Analyst</span>
                <h3 className="clarion-panel__title">
                  Clarion
                  {moduleName && (
                    <span className="clarion-panel__module-pill">{moduleName}</span>
                  )}
                </h3>
              </div>
            </div>
            <div className="clarion-panel__actions">
              {messages.length > 0 && (
                <button
                  onClick={resetConversation}
                  title="New conversation"
                  className="clarion-icon-btn"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                </button>
              )}
              <button
                onClick={() => setIsOpen(false)}
                title="Close"
                className="clarion-icon-btn"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Messages Area */}
          <div className="clarion-panel__body">
            {messages.length === 0 ? (
              /* Empty state with suggested queries */
              <div className="clarion-empty">
                <div className="clarion-empty__mark" aria-hidden>
                  <ClarionMark size={36} />
                </div>
                <p className="clarion-empty__title">
                  Ask me anything about your{moduleName ? ` ${moduleName.toLowerCase()}` : ''} data
                </p>
                <p className="clarion-empty__sub">
                  Spend, voice, opportunities — anomalies, trends, or whatever's on your mind.
                </p>
                {suggestedQueries.length > 0 && (
                  <div className="clarion-suggested">
                    <p className="clarion-suggested__label">Suggested</p>
                    {suggestedQueries.map((query, i) => (
                      <button
                        key={i}
                        onClick={() => handleSend(query)}
                        className="clarion-suggested__btn"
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
                  className={`clarion-msg-row clarion-msg-row--${msg.role}`}
                >
                  <div
                    className={`clarion-msg clarion-msg--${msg.role}${msg.error ? ' clarion-msg--error' : ''}`}
                  >
                    {msg.role === 'assistant' && msg.content ? (
                      /* Tool-fetching status or streaming indicator */
                      msg.content.startsWith('Fetching') || msg.content === 'Analyzing results...' ? (
                        <div className="clarion-msg__status">
                          <Loader2 className="w-3 h-3 animate-spin" />
                          <span>{msg.content}</span>
                        </div>
                      ) : (
                        <Suspense fallback={<span className="clarion-msg__plain">{msg.content}</span>}>
                          <div className="clarion-msg__md">
                            <ReactMarkdown remarkPlugins={remarkGfmPlugin ? [remarkGfmPlugin] : []}>
                              {msg.content}
                            </ReactMarkdown>
                          </div>
                        </Suspense>
                      )
                    ) : msg.role === 'assistant' && !msg.content ? (
                      <div className="clarion-msg__status">
                        <Loader2 className="w-3 h-3 animate-spin" />
                        <span>Thinking…</span>
                      </div>
                    ) : (
                      <span className="clarion-msg__plain">{msg.content}</span>
                    )}
                  </div>
                </div>
              ))
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Input Area */}
          <div className="clarion-panel__footer">
            <div className="clarion-input-row">
              <textarea
                ref={inputRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={isStreaming ? 'Waiting for response…' : 'Ask Clarion anything…'}
                disabled={isStreaming}
                rows={1}
                className="clarion-input"
              />
              {isStreaming ? (
                <button
                  onClick={handleAbort}
                  className="clarion-send clarion-send--stop"
                  title="Stop"
                >
                  <StopCircle className="w-4 h-4" />
                </button>
              ) : (
                <button
                  onClick={() => handleSend()}
                  disabled={!input.trim()}
                  className="clarion-send"
                  title="Send"
                >
                  <Send className="w-4 h-4" />
                </button>
              )}
            </div>
            <p className="clarion-footnote">
              Press <kbd>Enter</kbd> to send · <kbd>Shift+Enter</kbd> for newline · <kbd>Esc</kbd> to close
            </p>
          </div>
        </div>
      </div>
    </>
  )
}
