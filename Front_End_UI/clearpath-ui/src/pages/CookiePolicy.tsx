import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowLeft, Cookie } from 'lucide-react'
import { CookieConsentBanner } from '../components/CookieConsentBanner'

export const CookiePolicy = () => {
  const navigate = useNavigate()
  const [showManageCookies, setShowManageCookies] = useState(false)

  return (
    <div className="min-h-screen bg-gradient-to-br from-navy-950 via-navy-900 to-navy-950">
      {/* Header */}
      <div className="border-b border-navy-700/30 bg-navy-900/50 backdrop-blur-sm">
        <div className="max-w-4xl mx-auto px-6 py-4 flex items-center gap-4">
          <button
            onClick={() => navigate(-1)}
            className="text-slate-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-500 to-blue-600 flex items-center justify-center">
              <span className="text-white font-bold text-sm">C</span>
            </div>
            <span className="text-white font-semibold text-lg">ClarionLabs.ai</span>
          </div>
        </div>
      </div>

      {/* Content */}
      <div className="max-w-4xl mx-auto px-6 py-12">
        <div className="flex items-center gap-3 mb-2">
          <Cookie className="w-7 h-7 text-cyan-400" />
          <h1 className="text-3xl font-bold text-white">Cookie Policy</h1>
        </div>
        <p className="text-slate-400 mb-10">Effective Date: March 23, 2026</p>

        <div className="space-y-8 text-slate-300 leading-relaxed">
          <p>
            ClarionLabs.ai uses cookies and similar technologies on our platform. This Cookie Policy
            explains what cookies are, how we use them, and how you can manage your preferences.
          </p>

          {/* Section 1: What Are Cookies */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">What Are Cookies?</h2>
            <p>
              Cookies are small text files stored on your device when you visit a website. They help
              the website remember your preferences and improve your browsing experience. Cookies may
              be set by the website you are visiting ("first-party cookies") or by third parties
              ("third-party cookies").
            </p>
          </section>

          {/* Section 2: Types of Cookies */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">Types of Cookies We Use</h2>

            <div className="space-y-6">
              {/* Necessary */}
              <div className="bg-navy-800/30 rounded-lg border border-navy-700/30 p-5">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-2 h-2 rounded-full bg-green-400"></div>
                  <h3 className="text-lg font-medium text-cyan-400">1. Strictly Necessary</h3>
                  <span className="ml-auto text-xs bg-cyan-500/10 text-cyan-400 px-2 py-0.5 rounded-full font-medium">
                    Always Active
                  </span>
                </div>
                <p className="text-sm mb-3">
                  Essential for the platform to function. These cannot be disabled.
                </p>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-slate-500 border-b border-navy-700/30">
                        <th className="pb-2 font-medium">Cookie</th>
                        <th className="pb-2 font-medium">Purpose</th>
                        <th className="pb-2 font-medium">Duration</th>
                      </tr>
                    </thead>
                    <tbody className="text-slate-400">
                      <tr className="border-b border-navy-700/20">
                        <td className="py-2 pr-4 text-slate-300">Auth token</td>
                        <td className="py-2 pr-4">Maintains your login session</td>
                        <td className="py-2">7 days</td>
                      </tr>
                      <tr className="border-b border-navy-700/20">
                        <td className="py-2 pr-4 text-slate-300">CLEARPATH_STICKY</td>
                        <td className="py-2 pr-4">Server session consistency</td>
                        <td className="py-2">Session</td>
                      </tr>
                      <tr>
                        <td className="py-2 pr-4 text-slate-300">Cookie consent</td>
                        <td className="py-2 pr-4">Stores your cookie preferences</td>
                        <td className="py-2">1 year</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Analytics */}
              <div className="bg-navy-800/30 rounded-lg border border-navy-700/30 p-5">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-2 h-2 rounded-full bg-blue-400"></div>
                  <h3 className="text-lg font-medium text-cyan-400">2. Analytics</h3>
                  <span className="ml-auto text-xs bg-navy-700/50 text-slate-400 px-2 py-0.5 rounded-full font-medium">
                    Requires Consent
                  </span>
                </div>
                <p className="text-sm mb-3">
                  Help us understand how visitors interact with our platform.
                </p>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-slate-500 border-b border-navy-700/30">
                        <th className="pb-2 font-medium">Cookie</th>
                        <th className="pb-2 font-medium">Purpose</th>
                        <th className="pb-2 font-medium">Duration</th>
                      </tr>
                    </thead>
                    <tbody className="text-slate-400">
                      <tr className="border-b border-navy-700/20">
                        <td className="py-2 pr-4 text-slate-300">Usage analytics</td>
                        <td className="py-2 pr-4">Page views, feature adoption, performance</td>
                        <td className="py-2">30 days</td>
                      </tr>
                      <tr>
                        <td className="py-2 pr-4 text-slate-300">Error tracking</td>
                        <td className="py-2 pr-4">Error reports via Sentry</td>
                        <td className="py-2">Session</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Marketing */}
              <div className="bg-navy-800/30 rounded-lg border border-navy-700/30 p-5">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-2 h-2 rounded-full bg-purple-400"></div>
                  <h3 className="text-lg font-medium text-cyan-400">3. Marketing</h3>
                  <span className="ml-auto text-xs bg-navy-700/50 text-slate-400 px-2 py-0.5 rounded-full font-medium">
                    Requires Consent
                  </span>
                </div>
                <p className="text-sm mb-3">
                  Used to deliver relevant advertising and measure campaign effectiveness.
                </p>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-slate-500 border-b border-navy-700/30">
                        <th className="pb-2 font-medium">Cookie</th>
                        <th className="pb-2 font-medium">Purpose</th>
                        <th className="pb-2 font-medium">Duration</th>
                      </tr>
                    </thead>
                    <tbody className="text-slate-400">
                      <tr className="border-b border-navy-700/20">
                        <td className="py-2 pr-4 text-slate-300">Meta Pixel</td>
                        <td className="py-2 pr-4">Meta ad conversion tracking</td>
                        <td className="py-2">90 days</td>
                      </tr>
                      <tr>
                        <td className="py-2 pr-4 text-slate-300">Google Ads</td>
                        <td className="py-2 pr-4">Google ad conversion tracking</td>
                        <td className="py-2">90 days</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          </section>

          {/* Section 3: Managing Preferences */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">Managing Your Preferences</h2>
            <p className="mb-4">
              You can change your cookie preferences at any time by clicking the button below
              or the "Manage Cookies" link in the footer of any page.
            </p>
            <button
              onClick={() => setShowManageCookies(true)}
              className="px-5 py-2.5 bg-cyan-600 hover:bg-cyan-500 text-white text-sm font-medium rounded-lg transition-colors"
            >
              Manage Cookie Preferences
            </button>
          </section>

          {/* Section 4: Third-Party */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">Third-Party Cookies</h2>
            <p>
              We use services from third-party providers that may set cookies on your device,
              including Sentry (error tracking), Meta/Facebook (advertising measurement), and
              Google (advertising measurement). These providers have their own privacy and cookie
              policies.
            </p>
          </section>

          {/* Section 5: GDPR/CCPA */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">GDPR & CCPA Compliance</h2>
            <p className="mb-3">
              <span className="text-cyan-400 font-medium">For EU/EEA residents (GDPR):</span> We
              obtain explicit consent before setting analytics or marketing cookies. You have the
              right to withdraw consent at any time.
            </p>
            <p>
              <span className="text-cyan-400 font-medium">For California residents (CCPA):</span> You
              have the right to know what personal information is collected via cookies and to opt out
              of the sale of personal information. We do not sell personal information collected
              through cookies.
            </p>
          </section>

          {/* Section 6: Contact */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">Contact Us</h2>
            <p>
              If you have questions about this Cookie Policy, contact us at{' '}
              <a href="mailto:privacy@clarionlabs.ai" className="text-cyan-400 hover:text-cyan-300 underline underline-offset-2">
                privacy@clarionlabs.ai
              </a>
            </p>
          </section>
        </div>

        {/* Footer */}
        <div className="mt-16 pt-8 border-t border-navy-700/30 text-center text-slate-500 text-sm">
          <p>&copy; {new Date().getFullYear()} ClearPath Treatment Solutions. All rights reserved.</p>
        </div>
      </div>

      {/* Manage Cookies overlay */}
      {showManageCookies && (
        <CookieConsentBanner forceOpen onClose={() => setShowManageCookies(false)} />
      )}
    </div>
  )
}
