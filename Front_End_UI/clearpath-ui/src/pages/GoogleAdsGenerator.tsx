import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Megaphone,
  MessageSquare,
  Sparkles,
  Download,
  Copy,
  AlertCircle,
  Loader2,
  Upload
} from 'lucide-react'
import { Button } from '../components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/Card'
import { ProfileButton } from '../components/ProfileButton'
import { API_URL } from '../config'

interface Sitelink {
  title: string
  description1: string
  description2: string
  url: string
  relevanceScore: number
  matchedKeywords: string[]
}

interface AdDescription {
  text: string
  charCount: number
  relevanceScore: number
  matchedKeywords: string[]
}

interface AdHeadline {
  text: string
  charCount: number
  relevanceScore: number
  matchedKeywords: string[]
}

/**
 * Parse a keyword list from raw text (textarea or file upload).
 * - Splits on newlines first (primary separator in the textarea UX)
 * - For lines that contain commas but no surrounding quotes, also splits on commas
 *   so comma-pasted lists still work
 * - Handles CSV-style quoted fields: "compound keyword, with comma" stays as one item
 */
function parseKeywordText(text: string): string[] {
  const keywords: string[] = []

  // Process line by line
  for (const rawLine of text.split('\n')) {
    const line = rawLine.trim()
    if (!line) continue

    // If line contains a quoted field, use CSV-aware parsing
    if (line.includes('"')) {
      const matches = line.match(/"([^"]*)"|([^,]+)/g) ?? []
      for (const m of matches) {
        const kw = m.replace(/^"|"$/g, '').trim()
        if (kw) keywords.push(kw)
      }
    } else if (line.includes(',')) {
      // No quotes — comma-separated values on one line
      for (const part of line.split(',')) {
        const kw = part.trim()
        if (kw) keywords.push(kw)
      }
    } else {
      keywords.push(line)
    }
  }

  return keywords
}

export const GoogleAdsGenerator = () => {
  const navigate = useNavigate()

  // Loading and error states
  const [isGenerating, setIsGenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // ============ Tab Selection ============
  const [activeTab, setActiveTab] = useState<'headlines' | 'descriptions' | 'sitelinks'>('headlines')

  // ============ Shared Fields ============
  const [facilityName, setFacilityName] = useState('')
  const [landingPageUrl, setLandingPageUrl] = useState('')
  const [keywords, setKeywords] = useState('')

  // ============ Headlines ============
  const [headlineCount, setHeadlineCount] = useState(15)
  const [generatedHeadlines, setGeneratedHeadlines] = useState<AdHeadline[]>([])

  // ============ Descriptions ============
  const [descriptionCount, setDescriptionCount] = useState(10)
  const [generatedDescriptions, setGeneratedDescriptions] = useState<AdDescription[]>([])

  // ============ Sitelinks ============
  const [sitelinkCount, setSitelinkCount] = useState(20)
  const [generatedSitelinks, setGeneratedSitelinks] = useState<Sitelink[]>([])

  // File upload handler for keywords
  const handleFileUpload = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return

    const reader = new FileReader()
    reader.onload = (e) => {
      const text = e.target?.result as string
      const parsed = parseKeywordText(text)
      setKeywords(parsed.join('\n'))
    }
    reader.readAsText(file)
  }

  // ============ API Calls ============
  const generateHeadlines = async () => {
    if (!facilityName || !landingPageUrl) {
      setError('Please fill in Facility Name and Website URL')
      return
    }

    setIsGenerating(true)
    setError(null)
    setGeneratedHeadlines([])

    try {
      const keywordList = parseKeywordText(keywords)

      const response = await fetch(`${API_URL}/googleads/generate-headlines`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          facilityName: facilityName,
          facilityWebsite: landingPageUrl,
          keywords: keywordList,
          count: headlineCount
        })
      })

      if (!response.ok) {
        const errorData = await response.json()
        throw new Error(errorData.detail || 'Failed to generate headlines')
      }

      const data = await response.json()
      setGeneratedHeadlines(data.headlines)
    } catch (err) {
      console.error('Error generating headlines:', err)
      setError(err instanceof Error ? err.message : 'Failed to generate headlines')
    } finally {
      setIsGenerating(false)
    }
  }

  const generateDescriptions = async () => {
    if (!facilityName) {
      setError('Please fill in Facility Name')
      return
    }

    setIsGenerating(true)
    setError(null)
    setGeneratedDescriptions([])

    try {
      const keywordList = parseKeywordText(keywords)

      const response = await fetch(`${API_URL}/googleads/generate-uplifting-descriptions`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          facilityName: facilityName,
          landingPageUrl: landingPageUrl || 'https://example.com',
          keywords: keywordList,
          count: descriptionCount
        })
      })

      if (!response.ok) {
        const errorData = await response.json()
        throw new Error(errorData.detail || 'Failed to generate descriptions')
      }

      const data = await response.json()
      setGeneratedDescriptions(data.descriptions)
    } catch (err) {
      console.error('Error generating descriptions:', err)
      setError(err instanceof Error ? err.message : 'Failed to generate descriptions')
    } finally {
      setIsGenerating(false)
    }
  }

  const generateSitelinks = async () => {
    console.log('Generate button clicked!')
    console.log('Facility Name:', facilityName)
    console.log('Landing Page URL:', landingPageUrl)

    if (!facilityName || !landingPageUrl) {
      setError('Please fill in Facility Name and Landing Page URL')
      return
    }

    setIsGenerating(true)
    setError(null)
    setGeneratedSitelinks([])

    try {
      const keywordList = parseKeywordText(keywords)
      console.log('Sending request with:', { facilityName, landingPageUrl, keywords: keywordList, count: sitelinkCount })

      const response = await fetch(`${API_URL}/googleads/generate-sitelinks`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          facilityName: facilityName,
          landingPageUrl: landingPageUrl,
          keywords: keywordList,
          count: sitelinkCount
        })
      })

      console.log('Response status:', response.status)

      if (!response.ok) {
        const errorData = await response.json()
        throw new Error(errorData.detail || 'Failed to generate sitelinks')
      }

      const data = await response.json()
      console.log('Response data:', data)
      setGeneratedSitelinks(data.sitelinks)
      console.log('Sitelinks set:', data.sitelinks)
    } catch (err) {
      console.error('Error generating sitelinks:', err)
      setError(err instanceof Error ? err.message : 'Failed to generate sitelinks')
    } finally {
      setIsGenerating(false)
      console.log('Generation complete')
    }
  }

  // ============ Copy/Download Handlers ============
  const handleCopy = async (text: string) => {
    await navigator.clipboard.writeText(text)
  }

  const handleDownloadHeadlines = () => {
    if (generatedHeadlines.length > 0) {
      const content = generatedHeadlines
        .map((headline, i) =>
          `${i + 1}. ${headline.text} (${headline.charCount} chars)`
        )
        .join('\n')
      const blob = new Blob([content], { type: 'text/plain' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${facilityName.replace(/\s+/g, '_')}_headlines.txt`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    }
  }

  const handleDownloadDescriptions = () => {
    if (generatedDescriptions.length > 0) {
      const content = generatedDescriptions
        .map((desc, i) =>
          `${i + 1}. ${desc.text} (${desc.charCount} chars)`
        )
        .join('\n')
      const blob = new Blob([content], { type: 'text/plain' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${facilityName.replace(/\s+/g, '_')}_descriptions.txt`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    }
  }

  const handleDownloadSitelinks = () => {
    if (generatedSitelinks.length > 0) {
      const content = generatedSitelinks
        .map((link, i) =>
          `${i + 1}. Title: ${link.title} (${link.title.length})\n` +
          `Description 1: ${link.description1} (${link.description1.length})\n` +
          `Description 2: ${link.description2} (${link.description2.length})\n` +
          `URL: ${link.url}\n`
        )
        .join('\n')
      const blob = new Blob([content], { type: 'text/plain' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${facilityName.replace(/\s+/g, '_')}_sitelinks.txt`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
    }
  }

  const renderHeadlinesOutput = () => {
    if (generatedHeadlines.length === 0) {
      return (
        <div className="bg-surface rounded-brand-lg p-12 border border-navy-500/30 text-center">
          <Megaphone className="w-16 h-16 text-gray-600 mx-auto mb-4" />
          <p className="text-gray-400 text-lg">No headlines generated yet</p>
          <p className="text-gray-500 text-sm mt-2">Fill in the form and click Generate</p>
        </div>
      )
    }

    return (
      <div className="space-y-3 max-h-[600px] overflow-y-auto">
        {generatedHeadlines.map((headline, index) => (
          <div
            key={index}
            className="bg-navy-800/50 rounded-brand p-4 border border-navy-600/50"
          >
            <div className="flex items-start justify-between mb-2">
              <span className="text-sm font-semibold text-cyan-400">
                Headline {index + 1}
              </span>
              <div className="flex gap-2">
                <span className={`text-xs px-2 py-0.5 rounded ${
                  headline.charCount <= 30 ? 'bg-green-500/20 text-green-400' :
                  'bg-red-500/20 text-red-400'
                }`}>
                  {headline.charCount}/30
                </span>
                {(headline.matchedKeywords.length > 0 || headline.relevanceScore === 0) && headline.relevanceScore !== 1 && (
                  <span className={`text-xs px-2 py-0.5 rounded ${
                    headline.relevanceScore === 0 ? 'bg-red-500/20 text-red-400' : 'bg-blue-500/20 text-blue-300'
                  }`}
                    title={headline.matchedKeywords.length > 0 ? `Matched: ${headline.matchedKeywords.join(', ')}` : 'No keywords matched'}>
                    {Math.round(headline.relevanceScore * 100)}% kw
                  </span>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => handleCopy(headline.text)}
                >
                  <Copy className="w-3 h-3" />
                </Button>
              </div>
            </div>
            <p className="text-gray-200 text-sm font-medium">{headline.text}</p>
          </div>
        ))}
      </div>
    )
  }

  const renderDescriptionsOutput = () => {
    if (generatedDescriptions.length === 0) {
      return (
        <div className="bg-surface rounded-brand-lg p-12 border border-navy-500/30 text-center">
          <Sparkles className="w-16 h-16 text-gray-600 mx-auto mb-4" />
          <p className="text-gray-400 text-lg">No descriptions generated yet</p>
          <p className="text-gray-500 text-sm mt-2">Fill in the form and click Generate</p>
        </div>
      )
    }

    return (
      <div className="space-y-3 max-h-[600px] overflow-y-auto">
        {generatedDescriptions.map((desc, index) => (
          <div
            key={index}
            className="bg-navy-800/50 rounded-brand p-4 border border-navy-600/50"
          >
            <div className="flex items-start justify-between mb-2">
              <span className="text-sm font-semibold text-cyan-400">
                Description {index + 1}
              </span>
              <div className="flex gap-2">
                <span className={`text-xs px-2 py-0.5 rounded ${
                  desc.charCount === 90 ? 'bg-green-500/20 text-green-400' :
                  desc.charCount >= 85 ? 'bg-yellow-500/20 text-yellow-400' :
                  'bg-red-500/20 text-red-400'
                }`}>
                  {desc.charCount}/90
                </span>
                {(desc.matchedKeywords.length > 0 || desc.relevanceScore === 0) && desc.relevanceScore !== 1 && (
                  <span className={`text-xs px-2 py-0.5 rounded ${
                    desc.relevanceScore === 0 ? 'bg-red-500/20 text-red-400' : 'bg-blue-500/20 text-blue-300'
                  }`}
                    title={desc.matchedKeywords.length > 0 ? `Matched: ${desc.matchedKeywords.join(', ')}` : 'No keywords matched'}>
                    {Math.round(desc.relevanceScore * 100)}% kw
                  </span>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => handleCopy(desc.text)}
                >
                  <Copy className="w-3 h-3" />
                </Button>
              </div>
            </div>
            <p className="text-gray-200 text-sm">{desc.text}</p>
          </div>
        ))}
      </div>
    )
  }

  const renderOutput = () => {
    if (error) {
      return (
        <div className="bg-red-500/10 border border-red-500/30 rounded-brand-lg p-4 flex items-center gap-3">
          <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
          <div>
            <p className="text-red-400 font-medium">Error</p>
            <p className="text-red-300 text-sm mt-1">{error}</p>
          </div>
        </div>
      )
    }

    if (isGenerating) {
      return (
        <div className="bg-surface rounded-brand-lg shadow-glow p-12 border border-navy-500/30 text-center">
          <div className="inline-block animate-spin rounded-full h-12 w-12 border-b-2 border-cyan-500 mb-4"></div>
          <p className="text-gray-400 text-lg font-medium">
            {activeTab === 'headlines' ? 'Generating headlines...' :
             activeTab === 'descriptions' ? 'Generating descriptions...' : 'Generating sitelinks...'}
          </p>
          <p className="text-gray-500 text-sm mt-2">This may take 30-60 seconds</p>
        </div>
      )
    }

    if (activeTab === 'headlines') {
      return renderHeadlinesOutput()
    }

    if (activeTab === 'descriptions') {
      return renderDescriptionsOutput()
    }

    if (generatedSitelinks.length === 0) {
      return (
        <div className="bg-surface rounded-brand-lg p-12 border border-navy-500/30 text-center">
          <Megaphone className="w-16 h-16 text-gray-600 mx-auto mb-4" />
          <p className="text-gray-400 text-lg">No sitelinks generated yet</p>
          <p className="text-gray-500 text-sm mt-2">Fill in the form and click Generate</p>
        </div>
      )
    }

    return (
      <div className="space-y-3 max-h-[600px] overflow-y-auto">
        {generatedSitelinks.map((link, index) => (
          <div
            key={index}
            className="bg-navy-800/50 rounded-brand p-4 border border-navy-600/50"
          >
            <div className="flex items-start justify-between mb-3">
              <span className="text-sm font-semibold text-cyan-400">
                Sitelink {index + 1}
              </span>
              <div className="flex gap-2">
                {(link.matchedKeywords.length > 0 || link.relevanceScore === 0) && link.relevanceScore !== 1 && (
                  <span className={`text-xs px-2 py-0.5 rounded ${
                    link.relevanceScore === 0 ? 'bg-red-500/20 text-red-400' : 'bg-blue-500/20 text-blue-300'
                  }`}
                    title={link.matchedKeywords.length > 0 ? `Matched: ${link.matchedKeywords.join(', ')}` : 'No keywords matched'}>
                    {Math.round(link.relevanceScore * 100)}% kw
                  </span>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => handleCopy(
                    `${link.title}\n${link.description1}\n${link.description2}\n${link.url}`
                  )}
                >
                  <Copy className="w-3 h-3" />
                </Button>
              </div>
            </div>
            <div className="space-y-1 text-sm font-mono">
              <div className="flex items-center justify-between">
                <p className="text-gray-200">{link.title}</p>
                <span className={`text-xs px-2 py-0.5 rounded ml-2 ${
                  link.title.length <= 25 ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
                }`}>
                  {link.title.length}/25
                </span>
              </div>
              <div className="flex items-center justify-between">
                <p className="text-gray-200">{link.description1}</p>
                <span className={`text-xs px-2 py-0.5 rounded ml-2 ${
                  link.description1.length <= 35 ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
                }`}>
                  {link.description1.length}/35
                </span>
              </div>
              <div className="flex items-center justify-between">
                <p className="text-gray-200">{link.description2}</p>
                <span className={`text-xs px-2 py-0.5 rounded ml-2 ${
                  link.description2.length <= 35 ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
                }`}>
                  {link.description2.length}/35
                </span>
              </div>
              <p className="text-cyan-400 text-xs break-all pt-1">{link.url}</p>
            </div>
          </div>
        ))}
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-4">
              <div
                className="relative group cursor-pointer"
                onClick={() => navigate('/home')}
              >
                <div className="absolute -inset-1 bg-gradient-to-r from-cyan-500 to-blue-600 rounded-xl opacity-30 group-hover:opacity-50 blur transition duration-300"></div>
                <img src="/clearpath-logo.png" alt="ClarionLabs.AI Logo" className="relative h-11 w-11 object-contain" />
              </div>
              <div className="flex flex-col">
                <h1 className="text-2xl font-bold bg-gradient-to-r from-white via-cyan-100 to-blue-100 bg-clip-text text-transparent">
                  Google Ads Generator
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">AI-Powered Ad Content Creation</p>
              </div>
            </div>
            <ProfileButton />
          </div>

          {/* Tabs - Inside Header like MetaDashboard */}
          <div className="flex gap-2 bg-navy-800/50 p-1 rounded-2xl border border-cyan-500/20 w-fit">
            <button
              onClick={() => setActiveTab('headlines')}
              className={`flex items-center gap-2 px-5 py-2.5 rounded-xl font-semibold transition-all ${
                activeTab === 'headlines'
                  ? 'bg-gradient-to-r from-cyan-500/30 to-blue-500/30 text-cyan-300 border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <Megaphone className="w-4 h-4" />
              <span>Headlines</span>
            </button>
            <button
              onClick={() => setActiveTab('descriptions')}
              className={`flex items-center gap-2 px-5 py-2.5 rounded-xl font-semibold transition-all ${
                activeTab === 'descriptions'
                  ? 'bg-gradient-to-r from-cyan-500/30 to-blue-500/30 text-cyan-300 border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <Sparkles className="w-4 h-4" />
              <span>Descriptions</span>
            </button>
            <button
              onClick={() => setActiveTab('sitelinks')}
              className={`flex items-center gap-2 px-5 py-2.5 rounded-xl font-semibold transition-all ${
                activeTab === 'sitelinks'
                  ? 'bg-gradient-to-r from-cyan-500/30 to-blue-500/30 text-cyan-300 border-2 border-cyan-500/40 shadow-lg shadow-cyan-500/10'
                  : 'text-gray-400 hover:text-white hover:bg-navy-700/50 border-2 border-transparent'
              }`}
            >
              <MessageSquare className="w-4 h-4" />
              <span>Sitelinks</span>
            </button>
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Input Form */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <MessageSquare className="w-5 h-5 text-cyan-500" />
                {activeTab === 'headlines' ? 'Headline Configuration' :
                 activeTab === 'descriptions' ? 'Description Configuration' : 'Sitelink Configuration'}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-300 mb-2">
                  Facility Name <span className="text-red-400">*</span>
                </label>
                <input
                  type="text"
                  value={facilityName}
                  onChange={(e) => setFacilityName(e.target.value)}
                  placeholder="e.g., Forward Recovery"
                  className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-300 mb-2">
                  {activeTab === 'headlines' ? 'Facility Website URL' : 'Landing Page URL'}
                  {(activeTab === 'headlines' || activeTab === 'sitelinks') && <span className="text-red-400"> *</span>}
                  {activeTab === 'descriptions' && <span className="text-gray-500 text-xs"> (Optional)</span>}
                </label>
                <input
                  type="url"
                  value={landingPageUrl}
                  onChange={(e) => setLandingPageUrl(e.target.value)}
                  placeholder="https://forwardrecovery.com"
                  className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-gray-300 mb-2">
                  Keywords (Optional)
                </label>
                <div className="flex gap-2 mb-2">
                  <label className="flex-1">
                    <input
                      type="file"
                      accept=".csv,.txt"
                      onChange={handleFileUpload}
                      className="hidden"
                      id="csv-upload"
                    />
                    <div
                      onClick={() => document.getElementById('csv-upload')?.click()}
                      className="flex items-center justify-center gap-2 px-4 py-2 bg-navy-700 border border-navy-600 text-gray-300 rounded-brand hover:bg-navy-600 cursor-pointer transition-colors text-sm"
                    >
                      <Upload className="w-4 h-4" />
                      Upload CSV
                    </div>
                  </label>
                </div>
                <textarea
                  value={keywords}
                  onChange={(e) => setKeywords(e.target.value)}
                  placeholder="addiction treatment&#10;mental health care&#10;detox services"
                  rows={3}
                  className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring text-sm"
                />
              </div>

              {activeTab === 'headlines' ? (
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Number of Headlines
                  </label>
                  <input
                    type="number"
                    value={headlineCount}
                    onChange={(e) => setHeadlineCount(Number(e.target.value))}
                    min={1}
                    max={20}
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    30 characters max - must mention recovery/treatment
                  </p>
                </div>
              ) : activeTab === 'descriptions' ? (
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Number of Descriptions
                  </label>
                  <input
                    type="number"
                    value={descriptionCount}
                    onChange={(e) => setDescriptionCount(Number(e.target.value))}
                    min={1}
                    max={20}
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    90 characters each - uplifting, hopeful tone
                  </p>
                </div>
              ) : (
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Number of Sitelinks
                  </label>
                  <input
                    type="number"
                    value={sitelinkCount}
                    onChange={(e) => setSitelinkCount(Number(e.target.value))}
                    min={1}
                    max={25}
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    Title: 25 chars, Descriptions: 35 chars each
                  </p>
                </div>
              )}

              <Button
                onClick={activeTab === 'headlines' ? generateHeadlines :
                         activeTab === 'descriptions' ? generateDescriptions : generateSitelinks}
                disabled={isGenerating}
                className="w-full bg-gradient-to-r from-blue-500 to-cyan-500 hover:from-blue-600 hover:to-cyan-600"
                size="lg"
              >
                {isGenerating ? (
                  <>
                    <Loader2 className="w-5 h-5 mr-2 animate-spin" />
                    Generating...
                  </>
                ) : (
                  <>
                    <Sparkles className="w-5 h-5 mr-2" />
                    {activeTab === 'headlines' ? 'Generate Headlines' :
                     activeTab === 'descriptions' ? 'Generate Descriptions' : 'Generate Sitelinks'}
                  </>
                )}
              </Button>
            </CardContent>
          </Card>

          {/* Output */}
          <Card className="h-full">
            <CardHeader>
              <div className="flex items-center justify-between">
                <CardTitle className="flex items-center gap-2">
                  <MessageSquare className="w-5 h-5 text-blue-500" />
                  {activeTab === 'headlines' ? 'Generated Headlines' :
                   activeTab === 'descriptions' ? 'Generated Descriptions' : 'Generated Sitelinks'}
                </CardTitle>
                {activeTab === 'headlines' && generatedHeadlines.length > 0 && (
                  <Button variant="secondary" size="sm" onClick={handleDownloadHeadlines}>
                    <Download className="w-4 h-4 mr-2" />
                    Download
                  </Button>
                )}
                {activeTab === 'descriptions' && generatedDescriptions.length > 0 && (
                  <Button variant="secondary" size="sm" onClick={handleDownloadDescriptions}>
                    <Download className="w-4 h-4 mr-2" />
                    Download
                  </Button>
                )}
                {activeTab === 'sitelinks' && generatedSitelinks.length > 0 && (
                  <Button variant="secondary" size="sm" onClick={handleDownloadSitelinks}>
                    <Download className="w-4 h-4 mr-2" />
                    Download
                  </Button>
                )}
              </div>
            </CardHeader>
            <CardContent>
              {renderOutput()}
            </CardContent>
          </Card>
        </div>
      </main>
    </div>
  )
}
