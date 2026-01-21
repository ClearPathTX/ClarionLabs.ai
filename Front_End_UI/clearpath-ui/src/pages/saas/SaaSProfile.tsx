import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { Badge } from '../../components/ui/Badge'
import { saasApi } from '../../services/saasApi'
import type { SaaSUser } from '../../services/saasApi'
import {
  ArrowLeft,
  User,
  Building2,
  Mail,
  Calendar,
  CreditCard,
  Shield,
  Loader2,
  CheckCircle2
} from 'lucide-react'

export const SaaSProfile = () => {
  const navigate = useNavigate()
  const [user, setUser] = useState<SaaSUser | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    loadProfile()
  }, [])

  const loadProfile = async () => {
    try {
      const profile = await saasApi.getProfile()
      setUser(profile)
    } catch (error) {
      console.error('Failed to load profile:', error)
    } finally {
      setLoading(false)
    }
  }

  const formatDate = (dateString?: string) => {
    if (!dateString) return 'N/A'
    return new Date(dateString).toLocaleDateString('en-US', {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    })
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-navy-900 flex items-center justify-center">
        <div className="text-center">
          <Loader2 className="w-12 h-12 text-cyan-500 animate-spin mx-auto mb-4" />
          <p className="text-gray-400">Loading profile...</p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-navy-900">
      {/* Header */}
      <div className="border-b border-navy-700 bg-surface/50 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-4xl mx-auto px-6 py-4">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate('/saas/dashboard')}
              className="p-2 rounded-lg hover:bg-navy-700 transition-colors"
            >
              <ArrowLeft className="w-5 h-5 text-gray-400" />
            </button>
            <div>
              <h1 className="text-2xl font-bold text-white">Profile Settings</h1>
              <p className="text-sm text-gray-400">Manage your account and subscription</p>
            </div>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-4xl mx-auto px-6 py-8 space-y-6">
        {/* Profile Info */}
        <Card className="p-6">
          <div className="flex items-center gap-3 mb-6">
            <div className="p-2 rounded-lg bg-cyan-500/20">
              <User className="w-5 h-5 text-cyan-400" />
            </div>
            <h2 className="text-lg font-semibold text-white">Account Information</h2>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            <div>
              <label className="block text-sm text-gray-400 mb-1">Full Name</label>
              <p className="text-white font-medium">
                {user?.first_name} {user?.last_name}
              </p>
            </div>

            <div>
              <label className="block text-sm text-gray-400 mb-1">Email</label>
              <div className="flex items-center gap-2">
                <Mail className="w-4 h-4 text-gray-500" />
                <p className="text-white">{user?.email}</p>
              </div>
            </div>

            <div>
              <label className="block text-sm text-gray-400 mb-1">Company</label>
              <div className="flex items-center gap-2">
                <Building2 className="w-4 h-4 text-gray-500" />
                <p className="text-white">{user?.company_name}</p>
              </div>
            </div>

            <div>
              <label className="block text-sm text-gray-400 mb-1">Member Since</label>
              <div className="flex items-center gap-2">
                <Calendar className="w-4 h-4 text-gray-500" />
                <p className="text-white">{formatDate(user?.created_at)}</p>
              </div>
            </div>
          </div>
        </Card>

        {/* Subscription Info */}
        <Card className="p-6">
          <div className="flex items-center gap-3 mb-6">
            <div className="p-2 rounded-lg bg-green-500/20">
              <CreditCard className="w-5 h-5 text-green-400" />
            </div>
            <h2 className="text-lg font-semibold text-white">Subscription</h2>
          </div>

          <div className="space-y-4">
            <div className="flex items-center justify-between p-4 bg-navy-800/50 rounded-lg">
              <div>
                <p className="text-sm text-gray-400">Current Plan</p>
                <p className="text-xl font-semibold text-white capitalize">{user?.subscription_tier}</p>
              </div>
              <Badge
                variant={user?.subscription_status === 'active' ? 'success' : 'secondary'}
                className="text-sm"
              >
                {user?.subscription_status}
              </Badge>
            </div>

            <div className="pt-4">
              <h4 className="text-sm font-medium text-gray-300 mb-3">Plan Features</h4>
              <ul className="space-y-2">
                {[
                  'Connect up to 4 data sources',
                  'Real-time data synchronization',
                  'Marketing analytics dashboard',
                  'AI-powered insights (coming soon)'
                ].map((feature, i) => (
                  <li key={i} className="flex items-center gap-2 text-sm text-gray-400">
                    <CheckCircle2 className="w-4 h-4 text-green-400" />
                    {feature}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </Card>

        {/* Security */}
        <Card className="p-6">
          <div className="flex items-center gap-3 mb-6">
            <div className="p-2 rounded-lg bg-purple-500/20">
              <Shield className="w-5 h-5 text-purple-400" />
            </div>
            <h2 className="text-lg font-semibold text-white">Security</h2>
          </div>

          <div className="space-y-4">
            <div className="flex items-center justify-between p-4 bg-navy-800/50 rounded-lg">
              <div>
                <p className="text-white font-medium">Password</p>
                <p className="text-sm text-gray-400">Last changed: Unknown</p>
              </div>
              <Button variant="secondary" size="sm" disabled>
                Change Password
              </Button>
            </div>

            <div className="flex items-center justify-between p-4 bg-navy-800/50 rounded-lg">
              <div>
                <p className="text-white font-medium">Two-Factor Authentication</p>
                <p className="text-sm text-gray-400">Add an extra layer of security</p>
              </div>
              <Badge variant="secondary">Coming Soon</Badge>
            </div>
          </div>
        </Card>

        {/* Danger Zone */}
        <Card className="p-6 border-red-500/30">
          <h2 className="text-lg font-semibold text-red-400 mb-4">Danger Zone</h2>
          <div className="flex items-center justify-between p-4 bg-red-500/10 rounded-lg">
            <div>
              <p className="text-white font-medium">Delete Account</p>
              <p className="text-sm text-gray-400">Permanently delete your account and all data</p>
            </div>
            <Button
              variant="tertiary"
              size="sm"
              className="text-red-400 hover:text-red-300 hover:bg-red-500/20"
              disabled
            >
              Delete Account
            </Button>
          </div>
        </Card>
      </div>
    </div>
  )
}
