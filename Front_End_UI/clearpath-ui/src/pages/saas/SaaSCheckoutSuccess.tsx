/**
 * SaaS Checkout Success Page
 *
 * Displayed after successful Stripe Checkout completion.
 * Polls subscription status to confirm activation (webhooks may have slight delay).
 */
import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { CheckCircle, Loader2, AlertCircle, ArrowRight, Link as LinkIcon } from 'lucide-react'
import { saasApi } from '../../services/saasApi'

type SubscriptionState = 'loading' | 'active' | 'pending' | 'error'

export default function SaaSCheckoutSuccess() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const sessionId = searchParams.get('session_id')

  const [state, setState] = useState<SubscriptionState>('loading')
  const [pollCount, setPollCount] = useState(0)
  const maxPolls = 10

  useEffect(() => {
    const checkSubscription = async () => {
      try {
        const status = await saasApi.getSubscriptionStatus()

        if (status.subscription_status === 'active') {
          setState('active')
          // Refresh user profile to get updated subscription info
          await saasApi.getProfile()
        } else if (pollCount < maxPolls) {
          // Webhook might not have processed yet, poll again
          setState('pending')
          setPollCount((prev) => prev + 1)
          setTimeout(checkSubscription, 2000) // Poll every 2 seconds
        } else {
          // Max polls reached, show pending state
          setState('pending')
        }
      } catch (error) {
        console.error('Error checking subscription:', error)
        if (pollCount < maxPolls) {
          setPollCount((prev) => prev + 1)
          setTimeout(checkSubscription, 2000)
        } else {
          setState('error')
        }
      }
    }

    checkSubscription()
  }, [])

  const renderContent = () => {
    switch (state) {
      case 'loading':
        return (
          <div className="text-center">
            <div className="mx-auto w-16 h-16 bg-blue-100 rounded-full flex items-center justify-center mb-6">
              <Loader2 className="w-8 h-8 text-blue-600 animate-spin" />
            </div>
            <h1 className="text-2xl font-bold text-gray-900 mb-2">Processing your subscription...</h1>
            <p className="text-gray-600">Please wait while we activate your account.</p>
          </div>
        )

      case 'active':
        return (
          <div className="text-center">
            <div className="mx-auto w-16 h-16 bg-green-100 rounded-full flex items-center justify-center mb-6">
              <CheckCircle className="w-8 h-8 text-green-600" />
            </div>
            <h1 className="text-2xl font-bold text-gray-900 mb-2">Welcome to ClarionLabs!</h1>
            <p className="text-gray-600 mb-8">
              Your Professional subscription is now active. You have full access to all features.
            </p>

            <div className="space-y-4">
              <button
                onClick={() => navigate('/saas/settings?tab=connections')}
                className="w-full flex items-center justify-center gap-2 px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors font-medium"
              >
                <LinkIcon className="w-5 h-5" />
                Connect Your Data Sources
              </button>

              <button
                onClick={() => navigate('/saas/dashboard')}
                className="w-full flex items-center justify-center gap-2 px-6 py-3 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50 transition-colors font-medium"
              >
                Go to Dashboard
                <ArrowRight className="w-5 h-5" />
              </button>
            </div>
          </div>
        )

      case 'pending':
        return (
          <div className="text-center">
            <div className="mx-auto w-16 h-16 bg-yellow-100 rounded-full flex items-center justify-center mb-6">
              <Loader2 className="w-8 h-8 text-yellow-600 animate-spin" />
            </div>
            <h1 className="text-2xl font-bold text-gray-900 mb-2">Almost there!</h1>
            <p className="text-gray-600 mb-4">
              Your payment was successful. We're activating your subscription now.
            </p>
            <p className="text-sm text-gray-500 mb-8">
              This usually takes just a few seconds. You can continue to the dashboard while we finish processing.
            </p>

            <div className="space-y-4">
              <button
                onClick={() => navigate('/saas/dashboard')}
                className="w-full flex items-center justify-center gap-2 px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors font-medium"
              >
                Continue to Dashboard
                <ArrowRight className="w-5 h-5" />
              </button>
            </div>
          </div>
        )

      case 'error':
        return (
          <div className="text-center">
            <div className="mx-auto w-16 h-16 bg-red-100 rounded-full flex items-center justify-center mb-6">
              <AlertCircle className="w-8 h-8 text-red-600" />
            </div>
            <h1 className="text-2xl font-bold text-gray-900 mb-2">Something went wrong</h1>
            <p className="text-gray-600 mb-8">
              We couldn't verify your subscription status. Don't worry - if your payment went through,
              your subscription will be activated shortly.
            </p>

            <div className="space-y-4">
              <button
                onClick={() => window.location.reload()}
                className="w-full flex items-center justify-center gap-2 px-6 py-3 bg-blue-600 text-white rounded-lg hover:bg-blue-700 transition-colors font-medium"
              >
                Try Again
              </button>

              <button
                onClick={() => navigate('/saas/dashboard')}
                className="w-full flex items-center justify-center gap-2 px-6 py-3 border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50 transition-colors font-medium"
              >
                Go to Dashboard
                <ArrowRight className="w-5 h-5" />
              </button>
            </div>
          </div>
        )
    }
  }

  return (
    <div className="min-h-screen bg-gray-50 flex items-center justify-center p-4">
      <div className="max-w-md w-full bg-white rounded-xl shadow-lg p-8">
        {renderContent()}

        {sessionId && (
          <p className="mt-8 text-xs text-gray-400 text-center">
            Session: {sessionId.slice(0, 20)}...
          </p>
        )}
      </div>
    </div>
  )
}
