import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileText, Sparkles, Download, Copy, Check, AlertCircle, Loader2, Upload, Save, FolderOpen, Globe } from 'lucide-react'
import DOMPurify from 'dompurify'
import { Button } from '../components/ui/Button'
import { ProfileButton } from '../components/ProfileButton'
import { API_URL } from '../config'

interface CSVAnalysis {
  keywords: string[]
  highValueKeywords: string[]
  lowCompetitionKeywords: string[]
  strategy: string
  metadata: {
    totalKeywords?: number
    avgSearchVolume?: number
    avgDifficulty?: number
    dataColumns?: string[]
    insights?: string
  }
}

interface BlogpostRequest {
  facilityName: string
  facilityWebsite: string
  focusKeyword: string
  secondaryKeywords: string[]
  csvAnalysis?: CSVAnalysis
  title: string
  serpTitle: string
  sources: string[]
  targetAudience: string
  wordCountMin: number
  wordCountMax: number
  subheadings: string[]
}

interface BlogConfig {
  facilityName: string
  facilityWebsite: string
  focusKeyword: string
  secondaryKeywords: string
  title: string
  serpTitle: string
  sources: string
  targetAudience: string
  wordCountMin: number
  wordCountMax: number
  subheadings: string
}

// Helper function to convert HTML to WordPress Gutenberg blocks (proper format)
const markdownToWordPress = (markdown: string): string => {
  const lines = markdown.split('\n')
  const blocks: string[] = []

  let inList = false
  let listItems: string[] = []

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim()

    // Skip empty lines
    if (!line) {
      if (inList) {
        // End list block with proper WordPress class
        blocks.push(`<!-- wp:list -->\n<ul class="wp-block-list">${listItems.map(item => `<li>${item}</li>`).join('')}</ul>\n<!-- /wp:list -->`)
        listItems = []
        inList = false
      }
      continue
    }

    // Handle headers with proper WordPress classes
    if (line.startsWith('# ')) {
      const text = line.replace(/^# /, '')
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\[(.*?)\]\((.*?)\)/g, '<a href="$2">$1</a>')
      blocks.push(`<!-- wp:heading {"level":1} -->\n<h1 class="wp-block-heading">${text}</h1>\n<!-- /wp:heading -->`)
    } else if (line.startsWith('## ')) {
      const text = line.replace(/^## /, '')
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\[(.*?)\]\((.*?)\)/g, '<a href="$2">$1</a>')
      blocks.push(`<!-- wp:heading {"level":2} -->\n<h2 class="wp-block-heading">${text}</h2>\n<!-- /wp:heading -->`)
    } else if (line.startsWith('### ')) {
      const text = line.replace(/^### /, '')
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\[(.*?)\]\((.*?)\)/g, '<a href="$2">$1</a>')
      blocks.push(`<!-- wp:heading {"level":3} -->\n<h3 class="wp-block-heading">${text}</h3>\n<!-- /wp:heading -->`)
    } else if (line.startsWith('#### ')) {
      const text = line.replace(/^#### /, '')
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\[(.*?)\]\((.*?)\)/g, '<a href="$2">$1</a>')
      blocks.push(`<!-- wp:heading {"level":4} -->\n<h4 class="wp-block-heading">${text}</h4>\n<!-- /wp:heading -->`)
    }
    // Handle list items
    else if (line.startsWith('- ') || line.startsWith('* ')) {
      inList = true
      const item = line.replace(/^[*-] /, '')
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\*(.*?)\*/g, '<em>$1</em>')
        .replace(/\[(.*?)\]\((.*?)\)/g, '<a href="$2">$1</a>')
      listItems.push(item)
    }
    // Handle table rows (basic support)
    else if (line.startsWith('|') && line.endsWith('|')) {
      // Tables require special handling - for now just wrap as preformatted
      blocks.push(`<!-- wp:paragraph -->\n<p>${line}</p>\n<!-- /wp:paragraph -->`)
    }
    // Handle paragraphs
    else {
      if (inList) {
        // End list block first with proper WordPress class
        blocks.push(`<!-- wp:list -->\n<ul class="wp-block-list">${listItems.map(item => `<li>${item}</li>`).join('')}</ul>\n<!-- /wp:list -->`)
        listItems = []
        inList = false
      }

      // Skip horizontal rules and separators
      if (line === '---' || line === '***') {
        blocks.push(`<!-- wp:separator -->\n<hr class="wp-block-separator has-alpha-channel-opacity"/>\n<!-- /wp:separator -->`)
        continue
      }

      // Process inline formatting
      let text = line
        .replace(/\*\*\*(.*?)\*\*\*/g, '<strong><em>$1</em></strong>')
        .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
        .replace(/\*(.*?)\*/g, '<em>$1</em>')
        .replace(/\[(.*?)\]\((.*?)\)/g, '<a href="$2">$1</a>')

      blocks.push(`<!-- wp:paragraph -->\n<p>${text}</p>\n<!-- /wp:paragraph -->`)
    }
  }

  // Close any remaining list with proper WordPress class
  if (inList) {
    blocks.push(`<!-- wp:list -->\n<ul class="wp-block-list">${listItems.map(item => `<li>${item}</li>`).join('')}</ul>\n<!-- /wp:list -->`)
  }

  return blocks.join('\n\n')
}

export const BlogpostJournalist = () => {
  const navigate = useNavigate()

  // State
  const [isGenerating, setIsGenerating] = useState(false)
  const [generatedBlog, setGeneratedBlog] = useState<string>('')
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [saved, setSaved] = useState(false)
  const [isAnalyzingCSV, setIsAnalyzingCSV] = useState(false)
  const [csvAnalysis, setCsvAnalysis] = useState<CSVAnalysis | null>(null)
  const [showAnalysisPreview, setShowAnalysisPreview] = useState(false)
  const [generationStatus, setGenerationStatus] = useState<string>('')

  // Form state
  const [facilityName, setFacilityName] = useState('')
  const [facilityWebsite, setFacilityWebsite] = useState('')
  const [focusKeyword, setFocusKeyword] = useState('')
  const [secondaryKeywords, setSecondaryKeywords] = useState('')
  const [title, setTitle] = useState('')
  const [serpTitle, setSerpTitle] = useState('')
  const [sources, setSources] = useState('')
  const [targetAudience, setTargetAudience] = useState('')
  const [wordCountMin, setWordCountMin] = useState(900)
  const [wordCountMax, setWordCountMax] = useState(1500)
  const [subheadings, setSubheadings] = useState('')

  // Load saved configuration on mount
  useEffect(() => {
    const savedConfig = localStorage.getItem('blogpost_config')
    if (savedConfig) {
      try {
        const config: BlogConfig = JSON.parse(savedConfig)
        setFacilityName(config.facilityName || '')
        setFacilityWebsite(config.facilityWebsite || '')
        setFocusKeyword(config.focusKeyword || '')
        setSecondaryKeywords(config.secondaryKeywords || '')
        setTitle(config.title || '')
        setSerpTitle(config.serpTitle || '')
        setSources(config.sources || '')
        setTargetAudience(config.targetAudience || '')
        setWordCountMin(config.wordCountMin || 900)
        setWordCountMax(config.wordCountMax || 1500)
        setSubheadings(config.subheadings || '')
      } catch (err) {
        console.error('Failed to load saved configuration:', err)
      }
    }
  }, [])


  // Save configuration
  const handleSaveConfig = () => {
    const config: BlogConfig = {
      facilityName,
      facilityWebsite,
      focusKeyword,
      secondaryKeywords,
      title,
      serpTitle,
      sources,
      targetAudience,
      wordCountMin,
      wordCountMax,
      subheadings
    }
    localStorage.setItem('blogpost_config', JSON.stringify(config))
    setSaved(true)
    setTimeout(() => setSaved(false), 2000)
  }

  // Load configuration
  const handleLoadConfig = () => {
    const savedConfig = localStorage.getItem('blogpost_config')
    if (savedConfig) {
      try {
        const config: BlogConfig = JSON.parse(savedConfig)
        setFacilityName(config.facilityName || '')
        setFacilityWebsite(config.facilityWebsite || '')
        setFocusKeyword(config.focusKeyword || '')
        setSecondaryKeywords(config.secondaryKeywords || '')
        setTitle(config.title || '')
        setSerpTitle(config.serpTitle || '')
        setSources(config.sources || '')
        setTargetAudience(config.targetAudience || '')
        setWordCountMin(config.wordCountMin || 900)
        setWordCountMax(config.wordCountMax || 1500)
        setSubheadings(config.subheadings || '')
        setError(null)
      } catch (err) {
        setError('Failed to load saved configuration')
      }
    } else {
      setError('No saved configuration found')
    }
  }

  const handleGenerateStreaming = async () => {
    // Validation
    if (!facilityName || !focusKeyword || !title) {
      setError('Please fill in at least Facility Name, Focus Keyword, and Title')
      return
    }

    setIsGenerating(true)
    setError(null)
    setGeneratedBlog('')
    setGenerationStatus('Starting...')

    try {
      const request: BlogpostRequest = {
        facilityName,
        facilityWebsite,
        focusKeyword,
        secondaryKeywords: secondaryKeywords.split(/[,\n]/).map(k => k.trim()).filter(k => k),
        csvAnalysis: csvAnalysis || undefined,
        title,
        serpTitle: serpTitle || title,
        sources: sources.split('\n').filter(s => s.trim()),
        targetAudience,
        wordCountMin,
        wordCountMax,
        subheadings: subheadings.split('\n').filter(s => s.trim())
      }

      const response = await fetch(`${API_URL}/blogpost/generate-stream`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(request)
      })

      if (!response.ok) {
        throw new Error('Failed to start blog post generation')
      }

      const reader = response.body?.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      if (!reader) {
        throw new Error('No response body')
      }

      while (true) {
        const { done, value } = await reader.read()

        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n\n')
        buffer = lines.pop() || ''

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const data = JSON.parse(line.slice(6))

            switch (data.type) {
              case 'status':
                setGenerationStatus(data.message)
                break
              case 'content':
                setGeneratedBlog(prev => prev + data.chunk)
                break
              case 'replace':
                // Replace entire content with post-processed version
                setGeneratedBlog(data.content)
                break
              case 'complete':
                setGenerationStatus(`Complete! Word count: ${data.wordCount}`)
                break
              case 'error':
                throw new Error(data.message)
            }
          }
        }
      }

    } catch (err) {
      console.error('Error generating blog post:', err)
      setError(err instanceof Error ? err.message : 'Failed to generate blog post')
    } finally {
      setIsGenerating(false)
      setGenerationStatus('')
    }
  }

  const handleGenerate = async () => {
    // Use streaming by default
    return handleGenerateStreaming()
  }

  const handleCopy = async () => {
    if (generatedBlog) {
      await navigator.clipboard.writeText(generatedBlog)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  const handleDownload = (format: 'html' | 'wordpress' = 'html') => {
    if (!generatedBlog) return

    const filename = `${facilityName.replace(/\s+/g, '_')}_${focusKeyword.replace(/\s+/g, '_')}`
    let content: string
    let mimeType: string
    let extension: string

    // Extract meta description from the generated content
    const metaDescMatch = generatedBlog.match(/<div class="meta-description">[\s\S]*?<p>(.*?)<\/p>/)
    const metaDescription = metaDescMatch ? metaDescMatch[1] : `Learn about ${focusKeyword} at ${facilityName}`

    switch (format) {
      case 'wordpress':
        // Extract article content for WordPress
        const articleMatch = generatedBlog.match(/<article>([\s\S]*)<\/article>/)
        const articleContent = articleMatch ? articleMatch[1] : generatedBlog
        content = markdownToWordPress(articleContent)
        mimeType = 'text/html'
        extension = 'html'
        break

      case 'html':
      default:
        // Wrap article content in complete HTML document
        content = `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="description" content="${metaDescription}">
    <title>${serpTitle || title} | ${facilityName}</title>
</head>
<body>
${generatedBlog}
</body>
</html>`
        mimeType = 'text/html'
        extension = 'html'
        break
    }

    const blob = new Blob([content], { type: mimeType })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${filename}.${extension}`
    document.body.appendChild(a)
    a.click()
    document.body.removeChild(a)
    URL.revokeObjectURL(url)
  }

  const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return

    const reader = new FileReader()
    reader.onload = async (e) => {
      try {
        const csvContent = e.target?.result as string

        if (!csvContent.trim()) {
          setError('CSV file is empty')
          return
        }

        // Check if focusKeyword is set
        if (!focusKeyword.trim()) {
          setError('Please enter a focus keyword before uploading CSV')
          return
        }

        // Analyze CSV with Claude
        setIsAnalyzingCSV(true)
        setError(null)

        const response = await fetch(`${API_URL}/blogpost/analyze-csv`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            csvContent,
            focusKeyword
          })
        })

        if (!response.ok) {
          const errorData = await response.json()
          throw new Error(errorData.detail || 'Failed to analyze CSV')
        }

        const analysis: CSVAnalysis = await response.json()

        // Store the analysis
        setCsvAnalysis(analysis)

        // Update secondary keywords with all extracted keywords
        setSecondaryKeywords(analysis.keywords.join('\n'))

        // Show analysis preview
        setShowAnalysisPreview(true)

        setIsAnalyzingCSV(false)
        setError(null)

      } catch (err) {
        setIsAnalyzingCSV(false)
        setError(err instanceof Error ? err.message : 'Failed to analyze CSV file')
      }
    }
    reader.onerror = () => {
      setError('Failed to read file. Please try again.')
      setIsAnalyzingCSV(false)
    }
    reader.readAsText(file)

    // Reset the input so the same file can be uploaded again
    event.target.value = ''
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-900 via-navy-800 to-navy-900">
      {/* Header */}
      <header className="bg-gradient-to-r from-navy-900/95 via-navy-800/95 to-navy-900/95 backdrop-blur-xl border-b border-cyan-500/20 px-6 py-4 sticky top-0 z-50 relative shadow-lg shadow-cyan-500/5">
        <div className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/30 to-transparent"></div>

        <div className="max-w-7xl mx-auto">
          <div className="flex items-center justify-between">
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
                  Blog Writer
                </h1>
                <p className="text-xs text-cyan-500/70 font-medium">AI-Powered Content Generation</p>
              </div>
            </div>
            <ProfileButton />
          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-cyan-500/20 to-transparent"></div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-6 py-6">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Input Form */}
          <div className="space-y-6">
            <div className="rounded-2xl border-2 border-cyan-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-cyan-500/10 overflow-hidden">
              <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-cyan-500/10 to-blue-500/10">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="p-2 rounded-lg bg-cyan-500/20 border border-cyan-500/30">
                      <FileText className="w-5 h-5 text-cyan-400" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">Blog Configuration</h3>
                  </div>
                  <div className="flex gap-2">
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={handleSaveConfig}
                    >
                      {saved ? (
                        <>
                          <Check className="w-4 h-4 mr-2" />
                          Saved!
                        </>
                      ) : (
                        <>
                          <Save className="w-4 h-4 mr-2" />
                          Save
                        </>
                      )}
                    </Button>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={handleLoadConfig}
                    >
                      <FolderOpen className="w-4 h-4 mr-2" />
                      Load
                    </Button>
                  </div>
                </div>
              </div>
              <div className="p-6 space-y-4">
                {/* Facility Name */}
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

                {/* Facility Website */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Facility Website
                  </label>
                  <input
                    type="url"
                    value={facilityWebsite}
                    onChange={(e) => setFacilityWebsite(e.target.value)}
                    placeholder="https://forwardrecovery.com"
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                </div>

                {/* Focus Keyword */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Focus Keyword <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="text"
                    value={focusKeyword}
                    onChange={(e) => setFocusKeyword(e.target.value)}
                    placeholder="e.g., rehabs that allow smoking"
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                </div>

                {/* Secondary Keywords */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Secondary Keywords (CSV or one per line)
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
                        Upload CSV File
                      </div>
                    </label>
                  </div>
                  <textarea
                    value={secondaryKeywords}
                    onChange={(e) => setSecondaryKeywords(e.target.value)}
                    placeholder="addiction treatment, substance abuse recovery, rehab programs&#10;Or comma-separated: addiction treatment, substance abuse recovery, rehab programs"
                    rows={3}
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring text-sm"
                  />
                  <p className="text-xs text-gray-500 mt-1">
                    Enter keywords separated by commas or newlines, or upload a CSV file.
                  </p>

                  {/* CSV Analysis Loading State */}
                  {isAnalyzingCSV && (
                    <div className="mt-3 p-3 bg-cyan-500/10 border border-cyan-500/30 rounded-brand">
                      <div className="flex items-center gap-2 text-cyan-400">
                        <Loader2 className="w-4 h-4 animate-spin" />
                        <span className="text-sm">Analyzing CSV with Claude AI...</span>
                      </div>
                    </div>
                  )}

                  {/* CSV Analysis Preview */}
                  {showAnalysisPreview && csvAnalysis && (
                    <div className="mt-3 p-4 bg-gradient-to-br from-cyan-500/10 to-purple-500/10 border border-cyan-500/30 rounded-brand">
                      <div className="flex items-center justify-between mb-3">
                        <h4 className="text-sm font-semibold text-cyan-400 flex items-center gap-2">
                          <Sparkles className="w-4 h-4" />
                          Claude's CSV Analysis
                        </h4>
                        <button
                          onClick={() => setShowAnalysisPreview(false)}
                          className="text-gray-400 hover:text-white text-xs"
                        >
                          Hide
                        </button>
                      </div>

                      {/* Strategy */}
                      <div className="mb-3">
                        <p className="text-xs font-medium text-gray-400 mb-1">Strategic Recommendations:</p>
                        <p className="text-sm text-gray-300 leading-relaxed">{csvAnalysis.strategy}</p>
                      </div>

                      {/* High Value Keywords */}
                      {csvAnalysis.highValueKeywords.length > 0 && (
                        <div className="mb-3">
                          <p className="text-xs font-medium text-gray-400 mb-1">High-Value Keywords:</p>
                          <div className="flex flex-wrap gap-1">
                            {csvAnalysis.highValueKeywords.map((kw, idx) => (
                              <span key={idx} className="px-2 py-1 bg-green-500/20 text-green-400 rounded text-xs">
                                {kw}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Low Competition Keywords */}
                      {csvAnalysis.lowCompetitionKeywords.length > 0 && (
                        <div className="mb-3">
                          <p className="text-xs font-medium text-gray-400 mb-1">Low-Competition Opportunities:</p>
                          <div className="flex flex-wrap gap-1">
                            {csvAnalysis.lowCompetitionKeywords.map((kw, idx) => (
                              <span key={idx} className="px-2 py-1 bg-blue-500/20 text-blue-400 rounded text-xs">
                                {kw}
                              </span>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Metadata */}
                      {csvAnalysis.metadata && (
                        <div className="pt-2 border-t border-gray-700">
                          <div className="grid grid-cols-2 gap-2 text-xs">
                            {csvAnalysis.metadata.totalKeywords && (
                              <div>
                                <span className="text-gray-500">Total Keywords:</span>
                                <span className="ml-1 text-white font-medium">{csvAnalysis.metadata.totalKeywords}</span>
                              </div>
                            )}
                            {csvAnalysis.metadata.avgSearchVolume && (
                              <div>
                                <span className="text-gray-500">Avg Volume:</span>
                                <span className="ml-1 text-white font-medium">{csvAnalysis.metadata.avgSearchVolume.toLocaleString()}</span>
                              </div>
                            )}
                            {csvAnalysis.metadata.avgDifficulty && (
                              <div>
                                <span className="text-gray-500">Avg Difficulty:</span>
                                <span className="ml-1 text-white font-medium">{csvAnalysis.metadata.avgDifficulty}</span>
                              </div>
                            )}
                          </div>
                          {csvAnalysis.metadata.insights && (
                            <p className="text-xs text-gray-400 mt-2 italic">{csvAnalysis.metadata.insights}</p>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {/* Title */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Article Title <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="text"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="e.g., Rehab Facility That Allows Smoking or Vaping E-Cigarettes"
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                </div>

                {/* SERP Title */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    SERP Title (Optional)
                  </label>
                  <input
                    type="text"
                    value={serpTitle}
                    onChange={(e) => setSerpTitle(e.target.value)}
                    placeholder="Leave blank to use Article Title"
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                </div>

                {/* Target Audience */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Target Audience
                  </label>
                  <input
                    type="text"
                    value={targetAudience}
                    onChange={(e) => setTargetAudience(e.target.value)}
                    placeholder="e.g., Individuals struggling with addiction who are seeking help"
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                  />
                </div>

                {/* Word Count */}
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Min Words
                    </label>
                    <input
                      type="number"
                      value={wordCountMin}
                      onChange={(e) => setWordCountMin(Number(e.target.value))}
                      className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                    />
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-300 mb-2">
                      Max Words
                    </label>
                    <input
                      type="number"
                      value={wordCountMax}
                      onChange={(e) => setWordCountMax(Number(e.target.value))}
                      className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring"
                    />
                  </div>
                </div>

                {/* Sources */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Sources (one per line)
                  </label>
                  <textarea
                    value={sources}
                    onChange={(e) => setSources(e.target.value)}
                    placeholder="https://pubmed.ncbi.nlm.nih.gov/11475474&#10;https://pmc.ncbi.nlm.nih.gov/articles/PMC4536174"
                    rows={4}
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring font-mono text-sm"
                  />
                </div>

                {/* Subheadings */}
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Subheadings (one per line)
                  </label>
                  <textarea
                    value={subheadings}
                    onChange={(e) => setSubheadings(e.target.value)}
                    placeholder="Do Rehab Centers Allow Smoking Cigarettes?&#10;Do Rehab Centers Allow Vaping E-Cigarettes?&#10;Health Risks of Smoking in Rehab"
                    rows={6}
                    className="w-full px-4 py-2 bg-navy-800 border border-navy-600 text-white rounded-brand focus-ring text-sm"
                  />
                </div>

                {/* Generate Button */}
                <Button
                  onClick={handleGenerate}
                  disabled={isGenerating}
                  className="w-full bg-gradient-to-r from-purple-500 to-pink-500 hover:from-purple-600 hover:to-pink-600"
                  size="lg"
                >
                  {isGenerating ? (
                    <>
                      <Loader2 className="w-5 h-5 mr-2 animate-spin" />
                      Generating Blog Post...
                    </>
                  ) : (
                    <>
                      <Sparkles className="w-5 h-5 mr-2" />
                      Generate Blog Post
                    </>
                  )}
                </Button>
              </div>
            </div>
          </div>

          {/* Output Preview */}
          <div className="space-y-6">
            <div className="rounded-2xl border-2 border-purple-500/30 bg-gradient-to-br from-navy-800/80 via-navy-800/60 to-navy-900/80 shadow-lg shadow-purple-500/10 overflow-hidden h-full">
              <div className="px-6 py-4 border-b border-navy-500/30 bg-gradient-to-r from-purple-500/10 to-pink-500/10">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <div className="p-2 rounded-lg bg-purple-500/20 border border-purple-500/30">
                      <Sparkles className="w-5 h-5 text-purple-400" />
                    </div>
                    <h3 className="text-lg font-semibold text-white">Generated Content</h3>
                  </div>
                  {generatedBlog && (
                    <div className="flex gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={handleCopy}
                      >
                        {copied ? (
                          <>
                            <Check className="w-4 h-4 mr-2" />
                            Copied!
                          </>
                        ) : (
                          <>
                            <Copy className="w-4 h-4 mr-2" />
                            Copy
                          </>
                        )}
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => handleDownload('html')}
                      >
                        <Download className="w-4 h-4 mr-2" />
                        HTML
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => handleDownload('wordpress')}
                      >
                        <Globe className="w-4 h-4 mr-2" />
                        WP
                      </Button>
                    </div>
                  )}
                </div>
              </div>
              <div className="p-6">
                {/* Error State */}
                {error && (
                  <div className="bg-red-500/10 border border-red-500/30 rounded-brand-lg p-4 mb-4 flex items-center gap-3">
                    <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0" />
                    <div>
                      <p className="text-red-400 font-medium">Error</p>
                      <p className="text-red-300 text-sm mt-1">{error}</p>
                    </div>
                  </div>
                )}

                {/* Loading State - Show progress when generating without content yet */}
                {isGenerating && !generatedBlog && (
                  <div className="bg-surface rounded-brand-lg shadow-glow p-12 border border-navy-500/30 text-center">
                    <div className="inline-block animate-spin rounded-full h-12 w-12 border-b-2 border-purple-500 mb-4"></div>
                    <p className="text-gray-400 text-lg font-medium">
                      {generationStatus || 'Crafting your blog post...'}
                    </p>
                    <p className="text-gray-500 text-sm mt-2">This may take 30-60 seconds</p>
                  </div>
                )}

                {/* Streaming Content - Show content as it's being generated */}
                {isGenerating && generatedBlog && (
                  <div className="space-y-4">
                    <div className="bg-purple-500/10 border border-purple-500/30 rounded-brand-lg p-4 flex items-center gap-3">
                      <Loader2 className="w-5 h-5 text-purple-400 animate-spin" />
                      <div>
                        <p className="text-purple-300 text-sm font-medium">
                          {generationStatus || 'Generating content...'}
                        </p>
                        <p className="text-purple-400/70 text-xs mt-1">Content is appearing in real-time below</p>
                      </div>
                    </div>
                    <div className="prose prose-invert prose-cyan max-w-none">
                      <div className="bg-navy-800/50 rounded-brand-lg p-6 border border-navy-600/50 max-h-[800px] overflow-y-auto">
                        <div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(generatedBlog) }} />
                      </div>
                    </div>
                  </div>
                )}

                {/* Empty State */}
                {!generatedBlog && !isGenerating && !error && (
                  <div className="bg-surface rounded-brand-lg p-12 border border-navy-500/30 text-center">
                    <FileText className="w-16 h-16 text-gray-600 mx-auto mb-4" />
                    <p className="text-gray-400 text-lg">No content generated yet</p>
                    <p className="text-gray-500 text-sm mt-2">Fill in the form and click "Generate Blog Post"</p>
                  </div>
                )}

                {/* Generated Content - Complete */}
                {generatedBlog && !isGenerating && (
                  <div className="prose prose-invert prose-cyan max-w-none">
                    <div className="bg-navy-800/50 rounded-brand-lg p-6 border border-navy-600/50 max-h-[800px] overflow-y-auto">
                      <div dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(generatedBlog) }} />
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
