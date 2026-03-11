import { useNavigate } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'

export const PrivacyPolicy = () => {
  const navigate = useNavigate()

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
        <h1 className="text-3xl font-bold text-white mb-2">Privacy Policy</h1>
        <p className="text-slate-400 mb-10">Effective Date: March 10, 2026</p>

        <div className="space-y-8 text-slate-300 leading-relaxed">
          {/* Intro */}
          <p>
            ClarionLabs.ai, a product of ClearPath Treatment Solutions ("ClearPath," "ClarionLabs," "we," "us," or "our"),
            values your privacy and is committed to protecting your personal information. This Privacy Policy explains how
            we collect, use, store, share, and protect information obtained through our platform at clarionlabs.ai,
            including information collected via integrated third-party advertising platforms such as Google Ads, Google
            Analytics, Meta (Facebook and Instagram), and Salesforce.
          </p>

          {/* Section 1 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">1. Information We Collect</h2>

            <h3 className="text-lg font-medium text-cyan-400 mb-2">Account Information</h3>
            <p className="mb-4">
              When you register for and use ClarionLabs.ai, we collect:
            </p>
            <ul className="list-disc list-inside space-y-1 mb-6 ml-4">
              <li>Full name and email address</li>
              <li>Company or organization name</li>
              <li>Password (stored securely using industry-standard hashing)</li>
              <li>Role and team membership within your organization</li>
            </ul>

            <h3 className="text-lg font-medium text-cyan-400 mb-2">Information Collected via Third-Party Integrations</h3>
            <p className="mb-4">
              When you connect advertising and analytics accounts through our platform, we access data from those services
              on your behalf, including:
            </p>
            <ul className="list-disc list-inside space-y-1 mb-4 ml-4">
              <li><span className="text-white font-medium">Google Ads:</span> Campaign performance data, ad metrics, account structure, and conversion data</li>
              <li><span className="text-white font-medium">Google Analytics (GA4):</span> Website traffic, user behavior, property configurations, and conversion events</li>
              <li><span className="text-white font-medium">Meta (Facebook & Instagram):</span> Ad campaign data, lead form submissions (including name, phone, email, location), ad creative performance, and audience insights</li>
              <li><span className="text-white font-medium">Salesforce:</span> Lead records, contact information, opportunity data, and activity history</li>
              <li><span className="text-white font-medium">CallTrackingMetrics (CTM):</span> Call records, call recordings, caller information, and call tracking data</li>
            </ul>
            <p className="mb-6">
              We access this data using OAuth 2.0 authorization. You grant permission through each platform's consent
              screen, and you may revoke access at any time through your ClarionLabs.ai account settings or directly
              through the third-party platform.
            </p>

            <h3 className="text-lg font-medium text-cyan-400 mb-2">Lead and CRM Data</h3>
            <p className="mb-4">
              Through integrated lead management and CRM features, we may process:
            </p>
            <ul className="list-disc list-inside space-y-1 mb-6 ml-4">
              <li>Full name, phone number, and email address of prospective clients</li>
              <li>Location (city/state)</li>
              <li>Information related to service inquiries (e.g., substance use treatment)</li>
              <li>Call notes, SMS messages, and communication history</li>
            </ul>

            <h3 className="text-lg font-medium text-cyan-400 mb-2">Usage and Technical Data</h3>
            <ul className="list-disc list-inside space-y-1 ml-4">
              <li>IP address, browser type, device information</li>
              <li>Pages visited and features used within the platform</li>
              <li>Cookies and similar tracking technologies</li>
              <li>Analytics data for platform performance and improvement</li>
            </ul>
          </section>

          {/* Section 2 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">2. How We Use Your Information</h2>
            <p className="mb-4">We use the information collected for the following purposes:</p>
            <ul className="list-disc list-inside space-y-1 ml-4">
              <li>Providing and operating the ClarionLabs.ai platform and its features</li>
              <li>Syncing and displaying advertising campaign data from connected accounts</li>
              <li>Generating AI-powered analytics, insights, and recommendations</li>
              <li>Managing leads through CRM and auto-dialer workflows</li>
              <li>Facilitating communications including calls, SMS, and messaging</li>
              <li>Matching individuals with appropriate treatment facilities (for behavioral health clients)</li>
              <li>Quality assurance, internal reporting, and platform improvement</li>
              <li>Account management, billing, and customer support</li>
              <li>Ensuring platform security and preventing unauthorized access</li>
            </ul>
            <p className="mt-4">
              Some features involve automated processing, such as AI-driven campaign analysis, call routing, automated
              dialing, predictive lead scoring, and SMS follow-ups.
            </p>
          </section>

          {/* Section 3 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">3. How We Share Your Information</h2>
            <p className="mb-4">We may share your information with:</p>
            <ul className="list-disc list-inside space-y-2 ml-4">
              <li>
                <span className="text-white font-medium">Within your organization:</span> Team members and administrators
                within your ClarionLabs.ai organization account
              </li>
              <li>
                <span className="text-white font-medium">Licensed treatment centers and healthcare providers</span> (for
                behavioral health lead management)
              </li>
              <li>
                <span className="text-white font-medium">Third-party service providers</span> that support our operations,
                including:
                <ul className="list-disc list-inside ml-6 mt-1 space-y-1">
                  <li>Cloud infrastructure providers (Amazon Web Services)</li>
                  <li>AI and language model services (Anthropic)</li>
                  <li>Payment processing (Stripe)</li>
                  <li>Communication platforms (Twilio, SendBlue)</li>
                  <li>Email services (Amazon SES)</li>
                </ul>
              </li>
            </ul>
            <p className="mt-4">
              We do <span className="text-white font-medium">not</span> sell, rent, or trade personal information to third
              parties for their marketing purposes. All third-party partners are contractually required to safeguard
              personal data and use it only for approved purposes.
            </p>
          </section>

          {/* Section 4 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">4. Data Security</h2>
            <p className="mb-4">
              We implement administrative, technical, and physical safeguards to protect personal information, including:
            </p>
            <ul className="list-disc list-inside space-y-1 ml-4">
              <li>Encryption of data in transit (TLS/SSL) and at rest</li>
              <li>Encryption of OAuth tokens and sensitive credentials using AES-256</li>
              <li>Row-level security (RLS) for multi-tenant data isolation at the database layer</li>
              <li>Role-based access controls and authentication via JWT tokens</li>
              <li>Rate limiting and brute force protection on authentication endpoints</li>
              <li>Regular security monitoring and logging</li>
              <li>Infrastructure hosted on AWS with industry-standard security practices</li>
            </ul>
            <p className="mt-4">
              When applicable, ClarionLabs.ai follows HIPAA-aligned data protection practices for handling
              healthcare-related information. Use of the platform does not establish a provider-patient relationship.
            </p>
          </section>

          {/* Section 5 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">5. Data Retention</h2>
            <p className="mb-4">We retain personal information only as long as necessary to:</p>
            <ul className="list-disc list-inside space-y-1 ml-4">
              <li>Provide the requested services and platform features</li>
              <li>Comply with legal, regulatory, and contractual obligations</li>
              <li>Maintain records for healthcare, operational, and audit purposes</li>
            </ul>
            <p className="mt-4">
              Data is securely deleted or anonymized when it is no longer needed. You may request deletion of your account
              and associated data at any time.
            </p>
          </section>

          {/* Section 6 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">6. Your Privacy Rights</h2>
            <p className="mb-4">You have the right to:</p>
            <ul className="list-disc list-inside space-y-1 ml-4">
              <li>Request access to your personal data</li>
              <li>Request correction or deletion of your data</li>
              <li>Withdraw consent for communications at any time</li>
              <li>Disconnect third-party accounts and revoke OAuth access</li>
              <li>Export your data in a portable format</li>
              <li>Opt out of automated decision-making where applicable</li>
            </ul>
            <p className="mt-4">
              To exercise your rights, please contact us using the information below.
            </p>
          </section>

          {/* Section 7 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">7. Third-Party Platform Compliance</h2>
            <p className="mb-4">
              ClarionLabs.ai integrates with third-party platforms including Google, Meta, and Salesforce. Our use of data
              received from these platforms complies with their respective developer policies:
            </p>
            <ul className="list-disc list-inside space-y-1 ml-4">
              <li>
                <span className="text-white font-medium">Google API Services:</span> Our use and transfer of information
                received from Google APIs adheres to the{' '}
                <a
                  href="https://developers.google.com/terms/api-services-user-data-policy"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-cyan-400 hover:text-cyan-300 underline"
                >
                  Google API Services User Data Policy
                </a>
                , including the Limited Use requirements.
              </li>
              <li>
                <span className="text-white font-medium">Meta Platform:</span> We comply with Meta's Platform Terms and
                Developer Policies regarding the use of data obtained through Meta APIs.
              </li>
              <li>
                <span className="text-white font-medium">Salesforce:</span> Data accessed through Salesforce integrations
                is handled in accordance with Salesforce's API usage policies.
              </li>
            </ul>
          </section>

          {/* Section 8 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">8. Cookies & Tracking Technologies</h2>
            <p className="mb-4">We use cookies and similar technologies to:</p>
            <ul className="list-disc list-inside space-y-1 ml-4">
              <li>Maintain your authentication session</li>
              <li>Improve platform performance and user experience</li>
              <li>Analyze usage patterns and feature adoption</li>
            </ul>
            <p className="mt-4">You may disable cookies through your browser settings.</p>
          </section>

          {/* Section 9 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">9. Contact Information</h2>
            <p className="mb-4">
              If you have questions about this Privacy Policy or wish to submit a data request, please contact:
            </p>
            <div className="bg-navy-800/50 border border-navy-700/30 rounded-xl p-6">
              <p className="text-white font-semibold mb-2">ClearPath Treatment Solutions</p>
              <p>1150 NW 72ND AVE</p>
              <p>TOWER 1 STE 455 #16269</p>
              <p>MIAMI, FL 33126</p>
              <p className="mt-3">
                Email:{' '}
                <a href="mailto:support@clearpathtx.com" className="text-cyan-400 hover:text-cyan-300 underline">
                  support@clearpathtx.com
                </a>
              </p>
            </div>
          </section>

          {/* Section 10 */}
          <section>
            <h2 className="text-xl font-semibold text-white mb-4">10. Policy Updates</h2>
            <p>
              We may update this Privacy Policy from time to time. Changes will be posted on this page with an updated
              effective date. We encourage you to review this policy periodically.
            </p>
          </section>
        </div>

        {/* Footer */}
        <div className="mt-16 pt-8 border-t border-navy-700/30 text-center text-slate-500 text-sm">
          <p>&copy; {new Date().getFullYear()} ClarionLabs.ai &mdash; A ClearPath Treatment Solutions Product</p>
        </div>
      </div>
    </div>
  )
}