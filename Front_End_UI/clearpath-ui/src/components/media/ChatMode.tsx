import { useState as useLocalState } from 'react'
import {
  Send, Upload, X, Lightbulb,
  Brain, TrendingUp, Type, Copy, Check,
} from 'lucide-react'
import { Button } from '../ui/Button'
import { Badge } from '../ui/Badge'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '../ui/Select'
import type { ChatMessage, MetaAccount } from './types'

export interface ChatModeProps {
  messages: ChatMessage[]
  chatInput: string
  isGenerating: boolean
  selectedAccount: string | null
  accounts: MetaAccount[]
  logoPreview: string | null
  chatEndRef: React.RefObject<HTMLDivElement | null>
  chatLogoInputRef: React.RefObject<HTMLInputElement | null>
  onSendMessage: (overrideMessage?: string) => void
  onChatInputChange: (v: string) => void
  onAccountChange: (accountId: string) => void
  onChatLogoUpload: (e: React.ChangeEvent<HTMLInputElement>) => void
  onRemoveLogo: () => void
  resolveMediaUrl: (url: string) => string
}

const CopyAdCopyButton = ({ settings }: { settings?: { primary_text?: string; overlay_text?: string; cta_text?: string } }) => {
  const [copied, setCopied] = useLocalState(false)
  if (!settings) return null

  const copyText = [
    settings.primary_text && `Primary Text: ${settings.primary_text}`,
    settings.overlay_text && `Headline: ${settings.overlay_text}`,
    settings.cta_text && `CTA: ${settings.cta_text}`,
  ].filter(Boolean).join('\n')

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(copyText)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch { /* clipboard may fail in insecure context */ }
  }

  return (
    <button
      onClick={handleCopy}
      className="mx-auto flex items-center gap-1.5 px-4 py-2 bg-navy-800/60 hover:bg-navy-700/60 border border-navy-600/50 rounded-lg text-xs text-gray-400 hover:text-white transition-all"
    >
      {copied ? <><Check className="w-3.5 h-3.5 text-emerald-400" /><span className="text-emerald-400">Copied!</span></> : <><Copy className="w-3.5 h-3.5" />Copy ad text</>}
    </button>
  )
}

export const ChatMode = ({
  messages,
  chatInput,
  isGenerating,
  selectedAccount,
  accounts,
  logoPreview,
  chatEndRef,
  chatLogoInputRef,
  onSendMessage,
  onChatInputChange,
  onAccountChange,
  onChatLogoUpload,
  onRemoveLogo,
  resolveMediaUrl,
}: ChatModeProps) => {
  return (
    <>
      {/* Chat Header with Account Selector */}
      <div className="bg-navy-900/60 backdrop-blur-xl border-b border-white/[0.06] px-6 py-3 flex-shrink-0">
        <div className="max-w-3xl mx-auto flex items-center justify-between">
          <div className="flex items-center gap-3">
            <Brain className="w-5 h-5 text-emerald-400" />
            <span className="text-sm text-gray-300">AI Learning:</span>
            <Select
              value={selectedAccount || '__all__'}
              onValueChange={(val) => onAccountChange(val === '__all__' ? '' : val)}
            >
              <SelectTrigger className="px-3 py-1.5 text-sm bg-navy-700/60 border border-navy-600/50 rounded-lg text-white focus:outline-none focus:border-emerald-500/50 cursor-pointer">
                <SelectValue placeholder="All Accounts" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__all__">All Accounts</SelectItem>
                {accounts.map((account) => (
                  <SelectItem key={account.account_id} value={account.account_id}>
                    {account.account_name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {selectedAccount && (
            <div className="flex items-center gap-2 text-xs text-emerald-400">
              <TrendingUp className="w-3.5 h-3.5" />
              <span>Using account-specific patterns</span>
            </div>
          )}
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-6 sleek-scrollbar">
        <div className="max-w-3xl mx-auto space-y-6">
          {messages.map((message) => (
            <div
              key={message.id}
              className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'} animate-fadeIn`}
            >
              <div
                className={`max-w-[85%] rounded-2xl px-6 py-5 transition-all duration-300 ${
                  message.role === 'user'
                    ? 'bg-gradient-to-br from-rose-500 via-pink-500 to-rose-600 text-white shadow-lg shadow-rose-500/20 hover:shadow-xl hover:shadow-rose-500/30 border border-pink-400/20'
                    : 'bg-gradient-to-br from-navy-800/90 via-navy-850/90 to-navy-900/90 border border-rose-500/20 backdrop-blur-md shadow-xl hover:border-rose-500/40 hover:shadow-2xl hover:shadow-rose-500/10'
                }`}
              >
                <div className="flex items-center gap-2.5 mb-3">
                  <div className={`w-1.5 h-1.5 rounded-full ${message.role === 'user' ? 'bg-white/80' : 'bg-rose-400 animate-pulse'}`}></div>
                  <Badge
                    variant={message.role === 'user' ? 'default' : 'success'}
                    className={`text-xs font-semibold px-3 py-1 ${message.role === 'assistant' ? 'bg-gradient-to-r from-rose-500/20 to-pink-500/20 border-rose-500/30' : ''}`}
                  >
                    {message.role === 'user' ? 'You' : 'Creative AI'}
                  </Badge>
                  <span className={`text-xs ${message.role === 'user' ? 'text-white/70' : 'text-gray-500'} font-medium`}>
                    {message.timestamp.toLocaleTimeString()}
                  </span>
                </div>

                <div className={`text-[15px] leading-relaxed whitespace-pre-wrap ${message.role === 'user' ? 'text-white font-medium' : 'text-gray-200'}`}>
                  {message.content.split('**').map((part, i) =>
                    i % 2 === 1 ? <strong key={i} className="text-white">{part}</strong> : part
                  )}
                </div>

                {/* Generated Ad Preview with Copy */}
                {message.media && (
                  <div className="mt-4 space-y-3">
                    {/* Primary Text (Body) - appears above image like in Meta feed */}
                    {message.suggestedSettings?.primary_text && (
                      <div className="bg-navy-900/60 rounded-lg px-4 py-3 border border-navy-700/50">
                        <div className="flex items-center gap-2 mb-2">
                          <Type className="w-3.5 h-3.5 text-emerald-400" />
                          <span className="text-xs font-semibold text-emerald-400 uppercase tracking-wide">Primary Text</span>
                        </div>
                        <p className="text-sm text-gray-200 leading-relaxed">{message.suggestedSettings.primary_text}</p>
                      </div>
                    )}

                    {/* Generated Image/Video */}
                    <div className="rounded-xl overflow-hidden border border-rose-500/30 shadow-lg">
                      {message.media.type === 'image' ? (
                        <img src={resolveMediaUrl(message.media.url)} alt="Generated" className="w-full" />
                      ) : (
                        <video src={resolveMediaUrl(message.media.url)} controls className="w-full" />
                      )}
                    </div>

                    {/* Headline and CTA - appears below image like in Meta feed */}
                    {(message.suggestedSettings?.overlay_text || message.suggestedSettings?.cta_text) && (
                      <div className="bg-navy-900/60 rounded-lg px-4 py-3 border border-navy-700/50">
                        {message.suggestedSettings?.overlay_text && (
                          <div className="mb-2">
                            <div className="flex items-center gap-2 mb-1">
                              <Type className="w-3.5 h-3.5 text-amber-400" />
                              <span className="text-xs font-semibold text-amber-400 uppercase tracking-wide">Headline</span>
                            </div>
                            <p className="text-base font-bold text-white">{message.suggestedSettings.overlay_text}</p>
                          </div>
                        )}
                        {message.suggestedSettings?.cta_text && (
                          <div className="flex items-center gap-2 mt-2">
                            <span className="px-4 py-2 bg-gradient-to-r from-rose-500 to-pink-600 text-white text-sm font-semibold rounded-lg shadow-lg">
                              {message.suggestedSettings.cta_text}
                            </span>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Copy to clipboard */}
                    {(message.suggestedSettings?.primary_text || message.suggestedSettings?.overlay_text) && (
                      <CopyAdCopyButton settings={message.suggestedSettings} />
                    )}
                  </div>
                )}
              </div>
            </div>
          ))}

          {isGenerating && (
            <div className="flex justify-start animate-fadeIn">
              <div className="bg-gradient-to-br from-navy-800/90 via-navy-850/90 to-navy-900/90 border border-rose-500/30 backdrop-blur-md shadow-xl rounded-2xl px-6 py-5">
                <div className="flex items-center gap-4">
                  <div className="flex gap-1.5">
                    <div className="w-2.5 h-2.5 bg-rose-400 rounded-full animate-bounce shadow-lg shadow-rose-400/50" style={{ animationDelay: '0ms' }}></div>
                    <div className="w-2.5 h-2.5 bg-rose-400 rounded-full animate-bounce shadow-lg shadow-rose-400/50" style={{ animationDelay: '150ms' }}></div>
                    <div className="w-2.5 h-2.5 bg-rose-400 rounded-full animate-bounce shadow-lg shadow-rose-400/50" style={{ animationDelay: '300ms' }}></div>
                  </div>
                  <span className="text-sm text-gray-200 font-medium">Creating your masterpiece...</span>
                </div>
              </div>
            </div>
          )}
          <div ref={chatEndRef} />
        </div>
      </div>

      {/* Input Area */}
      <div className="bg-navy-900/80 backdrop-blur-2xl px-6 py-4 flex-shrink-0 border-t border-white/[0.06]">
        <div className="max-w-3xl mx-auto space-y-3">
          {/* Logo indicator - shows when logo is uploaded */}
          {logoPreview && (
            <div className="flex items-center gap-2 px-4 py-2 bg-emerald-500/10 border border-emerald-500/30 rounded-full w-fit animate-fadeIn">
              <img src={logoPreview} alt="Logo" className="h-6 w-auto rounded" />
              <span className="text-xs text-emerald-400 font-medium">Logo attached</span>
              <button
                onClick={onRemoveLogo}
                className="ml-1 p-0.5 hover:bg-red-500/20 rounded-full transition-all hover:scale-110 active:scale-95"
                title="Remove logo"
              >
                <X className="w-3 h-3 text-gray-400 hover:text-red-400" />
              </button>
            </div>
          )}

          <div className="relative flex items-center gap-4 bg-white/[0.04] border border-white/[0.08] rounded-2xl px-5 py-3 shadow-xl shadow-black/20 hover:border-rose-500/30 transition-all duration-300 focus-within:border-rose-500/40 focus-within:ring-1 focus-within:ring-rose-500/20">
            {/* Hidden file input for chat logo upload */}
            <input
              ref={chatLogoInputRef}
              type="file"
              accept="image/*"
              onChange={onChatLogoUpload}
              className="hidden"
            />

            {/* Logo upload button */}
            <button
              onClick={() => chatLogoInputRef.current?.click()}
              className={`p-3 rounded-full transition-all duration-200 ${
                logoPreview
                  ? 'bg-emerald-500/20 text-emerald-400 hover:bg-emerald-500/30'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50'
              }`}
              title={logoPreview ? "Change logo" : "Upload logo"}
            >
              <Upload className="w-6 h-6" />
            </button>

            <input
              type="text"
              value={chatInput}
              onChange={(e) => onChatInputChange(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && !e.shiftKey && onSendMessage()}
              placeholder={logoPreview ? "Describe your ad..." : "Upload a logo and describe your ad..."}
              className="flex-1 bg-transparent text-white placeholder-gray-500 focus:outline-none text-base py-2"
            />
            <Button
              data-send-btn
              onClick={() => onSendMessage()}
              disabled={isGenerating || !chatInput.trim()}
              size="lg"
              className="rounded-full !bg-gradient-to-r !from-rose-500 !to-pink-600 hover:!from-rose-600 hover:!to-pink-700 !px-8 shadow-lg shadow-rose-500/30 hover:shadow-xl hover:shadow-rose-500/40 hover:scale-105 active:scale-95 transition-all duration-200"
            >
              <Send className="w-6 h-6" />
            </Button>
          </div>

          {/* Quick actions */}
          <div className="flex items-center justify-center gap-4">
            <button
              onClick={() => onSendMessage("Give me some ad recommendations based on my best performers")}
              disabled={isGenerating}
              className="flex items-center gap-2 px-5 py-2.5 text-sm font-medium text-amber-400 bg-amber-500/10 hover:bg-amber-500/20 border border-amber-500/30 rounded-full transition-all hover:scale-105 active:scale-95 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Lightbulb className="w-5 h-5" />
              Get AI Recommendations
            </button>
            <p className="text-sm text-gray-500">
              {logoPreview
                ? "Logo attached - ready to generate"
                : "Upload logo for branded ads"}
            </p>
          </div>
        </div>
      </div>
    </>
  )
}
