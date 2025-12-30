/**
 * DeployModal - Modal for deploying websites to GitHub + Vercel
 *
 * Shows deployment progress and provides links to deployed site.
 */
import { useState, useEffect } from 'react'
import {
  X,
  Rocket,
  Github,
  Globe,
  Loader2,
  Check,
  AlertCircle,
  ExternalLink,
  Copy,
  CheckCircle2,
} from 'lucide-react'
import { Button } from '../ui/Button'
import { websiteBuilderApi } from '../../services/websiteBuilderApi'
import type { WebsiteDeployment } from '../../types/websiteBuilder'

interface DeployModalProps {
  isOpen: boolean
  websiteId: number
  websiteName: string
  onClose: () => void
  onDeployComplete: (deployment: WebsiteDeployment) => void
}

type DeployStep = 'config' | 'deploying' | 'complete' | 'error'

const DEPLOY_STAGES = [
  { key: 'pending', label: 'Preparing...', icon: Loader2 },
  { key: 'creating_repo', label: 'Creating GitHub repository', icon: Github },
  { key: 'pushing_code', label: 'Pushing code to GitHub', icon: Github },
  { key: 'creating_vercel_project', label: 'Setting up Vercel project', icon: Globe },
  { key: 'building', label: 'Building website', icon: Loader2 },
  { key: 'live', label: 'Deployed!', icon: Check },
]

export const DeployModal = ({
  isOpen,
  websiteId,
  websiteName,
  onClose,
  onDeployComplete,
}: DeployModalProps) => {
  const [step, setStep] = useState<DeployStep>('config')
  const [repoName, setRepoName] = useState('')
  const [isPrivate, setIsPrivate] = useState(true)
  const [deployment, setDeployment] = useState<WebsiteDeployment | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [currentStage, setCurrentStage] = useState<string>('pending')
  const [copiedUrl, setCopiedUrl] = useState(false)

  // Initialize repo name from website name
  useEffect(() => {
    if (isOpen && !repoName) {
      setRepoName(websiteName.toLowerCase().replace(/\s+/g, '-').replace(/[^a-z0-9-]/g, ''))
    }
  }, [isOpen, websiteName])

  // Reset state when modal closes
  useEffect(() => {
    if (!isOpen) {
      setStep('config')
      setError(null)
      setDeployment(null)
      setCurrentStage('pending')
      setCopiedUrl(false)
    }
  }, [isOpen])

  // Poll for deployment status updates
  useEffect(() => {
    if (step !== 'deploying' || !deployment) return

    const interval = setInterval(async () => {
      try {
        const status = await websiteBuilderApi.getDeploymentStatus(deployment.id)
        setDeployment(status)
        setCurrentStage(status.status)

        if (status.status === 'live') {
          setStep('complete')
          onDeployComplete(status)
          clearInterval(interval)
        } else if (status.status === 'failed') {
          setStep('error')
          setError(status.build_logs || 'Deployment failed')
          clearInterval(interval)
        }
      } catch (err) {
        // Silently continue polling
      }
    }, 3000)

    return () => clearInterval(interval)
  }, [step, deployment])

  const handleDeploy = async () => {
    setStep('deploying')
    setError(null)
    setCurrentStage('pending')

    try {
      const result = await websiteBuilderApi.deployWebsite(websiteId, {
        repo_name: repoName || undefined,
        private: isPrivate,
      })

      setDeployment(result)
      setCurrentStage(result.status)

      if (result.status === 'live') {
        setStep('complete')
        onDeployComplete(result)
      } else if (result.status === 'failed') {
        setStep('error')
        setError(result.build_logs || 'Deployment failed')
      }
    } catch (err) {
      setStep('error')
      setError(err instanceof Error ? err.message : 'Deployment failed')
    }
  }

  const handleCopyUrl = async () => {
    if (deployment?.production_url || deployment?.preview_url) {
      await navigator.clipboard.writeText(deployment.production_url || deployment.preview_url || '')
      setCopiedUrl(true)
      setTimeout(() => setCopiedUrl(false), 2000)
    }
  }

  const getStageIndex = (stage: string) => {
    return DEPLOY_STAGES.findIndex(s => s.key === stage)
  }

  if (!isOpen) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/70 backdrop-blur-sm"
        onClick={step === 'deploying' ? undefined : onClose}
      />

      {/* Modal */}
      <div className="relative bg-gray-900 rounded-xl shadow-2xl w-full max-w-lg border border-gray-700">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-gray-700">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-gradient-to-br from-lime-500/20 to-amber-500/20 rounded-lg">
              <Rocket className="w-5 h-5 text-lime-400" />
            </div>
            <h2 className="text-lg font-semibold">Deploy Website</h2>
          </div>
          {step !== 'deploying' && (
            <button
              onClick={onClose}
              className="p-2 hover:bg-gray-800 rounded-lg transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Content */}
        <div className="p-6">
          {/* Config Step */}
          {step === 'config' && (
            <div className="space-y-6">
              <p className="text-gray-400">
                Deploy your website to GitHub and Vercel. Your site will be live in minutes!
              </p>

              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-300 mb-2">
                    Repository Name
                  </label>
                  <div className="flex items-center gap-2">
                    <Github className="w-5 h-5 text-gray-500" />
                    <input
                      type="text"
                      value={repoName}
                      onChange={(e) => setRepoName(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ''))}
                      placeholder="my-website"
                      className="flex-1 px-4 py-2 bg-gray-800 border border-gray-700 rounded-lg text-sm focus:border-lime-500 focus:outline-none"
                    />
                  </div>
                  <p className="text-xs text-gray-500 mt-1">
                    Letters, numbers, and hyphens only
                  </p>
                </div>

                <div className="flex items-center justify-between">
                  <div>
                    <div className="font-medium">Private Repository</div>
                    <div className="text-sm text-gray-500">
                      Only you can see the source code
                    </div>
                  </div>
                  <button
                    onClick={() => setIsPrivate(!isPrivate)}
                    className={`relative w-12 h-6 rounded-full transition-colors ${
                      isPrivate ? 'bg-lime-500' : 'bg-gray-600'
                    }`}
                  >
                    <div
                      className={`absolute top-1 w-4 h-4 rounded-full bg-white transition-transform ${
                        isPrivate ? 'left-7' : 'left-1'
                      }`}
                    />
                  </button>
                </div>
              </div>

              <div className="bg-gray-800/50 rounded-lg p-4 space-y-2">
                <h4 className="font-medium flex items-center gap-2">
                  <Globe className="w-4 h-4 text-lime-400" />
                  What happens next?
                </h4>
                <ol className="text-sm text-gray-400 space-y-1 ml-6 list-decimal">
                  <li>Code is generated for your website</li>
                  <li>A GitHub repository is created</li>
                  <li>Vercel deploys your site automatically</li>
                  <li>You get a live URL!</li>
                </ol>
              </div>

              <Button onClick={handleDeploy} className="w-full gap-2">
                <Rocket className="w-4 h-4" />
                Deploy Now
              </Button>
            </div>
          )}

          {/* Deploying Step */}
          {step === 'deploying' && (
            <div className="space-y-6">
              <div className="text-center">
                <Loader2 className="w-12 h-12 animate-spin text-lime-400 mx-auto mb-4" />
                <p className="text-gray-400">Deploying your website...</p>
              </div>

              <div className="space-y-3">
                {DEPLOY_STAGES.map((stage, index) => {
                  const currentIndex = getStageIndex(currentStage)
                  const isComplete = index < currentIndex || currentStage === 'live'
                  const isCurrent = index === currentIndex

                  return (
                    <div
                      key={stage.key}
                      className={`flex items-center gap-3 p-3 rounded-lg transition-colors ${
                        isCurrent ? 'bg-lime-500/10 border border-lime-500/30' :
                        isComplete ? 'bg-green-500/10' : 'bg-gray-800/50'
                      }`}
                    >
                      <div className={`w-8 h-8 rounded-full flex items-center justify-center ${
                        isComplete ? 'bg-green-500' :
                        isCurrent ? 'bg-lime-500/20' : 'bg-gray-700'
                      }`}>
                        {isComplete ? (
                          <Check className="w-4 h-4 text-white" />
                        ) : isCurrent ? (
                          <Loader2 className="w-4 h-4 text-lime-400 animate-spin" />
                        ) : (
                          <stage.icon className="w-4 h-4 text-gray-500" />
                        )}
                      </div>
                      <span className={
                        isComplete ? 'text-green-400' :
                        isCurrent ? 'text-lime-400' : 'text-gray-500'
                      }>
                        {stage.label}
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* Complete Step */}
          {step === 'complete' && deployment && (
            <div className="space-y-6">
              <div className="text-center">
                <div className="w-16 h-16 bg-green-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
                  <CheckCircle2 className="w-8 h-8 text-green-400" />
                </div>
                <h3 className="text-xl font-semibold mb-2">Deployment Successful!</h3>
                <p className="text-gray-400">Your website is now live</p>
              </div>

              <div className="bg-gray-800 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm text-gray-400">Live URL</span>
                  <button
                    onClick={handleCopyUrl}
                    className="text-gray-400 hover:text-white transition-colors"
                  >
                    {copiedUrl ? (
                      <Check className="w-4 h-4 text-green-400" />
                    ) : (
                      <Copy className="w-4 h-4" />
                    )}
                  </button>
                </div>
                <a
                  href={deployment.production_url || deployment.preview_url || '#'}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-2 text-lime-400 hover:text-lime-300 font-medium break-all"
                >
                  {deployment.production_url || deployment.preview_url}
                  <ExternalLink className="w-4 h-4 flex-shrink-0" />
                </a>
              </div>

              {deployment.github_repo && (
                <div className="bg-gray-800 rounded-lg p-4 space-y-2">
                  <span className="text-sm text-gray-400">GitHub Repository</span>
                  <a
                    href={`https://github.com/${deployment.github_repo}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2 text-gray-300 hover:text-white"
                  >
                    <Github className="w-4 h-4" />
                    {deployment.github_repo}
                    <ExternalLink className="w-4 h-4" />
                  </a>
                </div>
              )}

              <div className="flex gap-3">
                <Button variant="secondary" onClick={onClose} className="flex-1">
                  Close
                </Button>
                <Button
                  onClick={() => window.open(deployment.production_url || deployment.preview_url || '#', '_blank')}
                  className="flex-1 gap-2"
                >
                  <ExternalLink className="w-4 h-4" />
                  View Site
                </Button>
              </div>
            </div>
          )}

          {/* Error Step */}
          {step === 'error' && (
            <div className="space-y-6">
              <div className="text-center">
                <div className="w-16 h-16 bg-red-500/20 rounded-full flex items-center justify-center mx-auto mb-4">
                  <AlertCircle className="w-8 h-8 text-red-400" />
                </div>
                <h3 className="text-xl font-semibold mb-2">Deployment Failed</h3>
                <p className="text-gray-400">Something went wrong during deployment</p>
              </div>

              {error && (
                <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-4">
                  <p className="text-sm text-red-400">{error}</p>
                </div>
              )}

              <div className="flex gap-3">
                <Button variant="secondary" onClick={onClose} className="flex-1">
                  Cancel
                </Button>
                <Button onClick={() => setStep('config')} className="flex-1 gap-2">
                  Try Again
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

export default DeployModal
