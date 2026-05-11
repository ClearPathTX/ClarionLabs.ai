import { PageBar } from '../SettingsShell'
import { Icon, type IconName } from '../Icon'

interface AddOn {
  name: string
  sub: string
  price: string
  cta: string
  status: 'available' | 'locked'
  icon: IconName
}
const ADDONS: AddOn[] = [
  { name: 'B.E.N. (Benefits Eligibility Navigator)', sub: 'Automated insurance verification across 240+ payers',
    price: 'Custom', cta: 'Contact sales', status: 'available', icon: 'shield' },
  { name: 'Media Generator', sub: 'AI-powered ad creative generation & variant testing',
    price: 'Custom', cta: 'Contact sales', status: 'available', icon: 'sparkle' },
  { name: 'Advanced Attribution', sub: 'Multi-touch attribution with custom decay models',
    price: '$1,200/mo', cta: 'Contact sales', status: 'available', icon: 'activity' },
  { name: 'Dedicated CSM', sub: 'Named customer success manager + quarterly business reviews',
    price: 'Included on Enterprise', cta: 'Upgrade plan', status: 'locked', icon: 'crown' },
]

interface Invoice { date: string; num: string; desc: string; amt: string }
const INVOICES: Invoice[] = [
  { date: 'Apr 30, 2026', num: 'INV-2026-04-002', desc: 'Professional tier · Apr 2026', amt: '$2,400.00' },
  { date: 'Mar 30, 2026', num: 'INV-2026-03-014', desc: 'Professional tier · Mar 2026', amt: '$2,400.00' },
  { date: 'Feb 28, 2026', num: 'INV-2026-02-007', desc: 'Professional tier · Feb 2026 + setup', amt: '$3,650.00' },
  { date: 'Jan 30, 2026', num: 'INV-2026-01-011', desc: 'Professional tier · Jan 2026', amt: '$2,400.00' },
  { date: 'Dec 30, 2025', num: 'INV-2025-12-021', desc: 'Onboarding + Dec 2025', amt: '$4,900.00' },
]

export function BillingPage() {
  return (
    <>
      <PageBar
        eyebrow="07 · Plan"
        title="Billing"
        tag="Plan, add-ons, payment, and invoice history."
        preview
        right={
          <>
            <button className="btn btn-secondary btn-sm" disabled>
              <Icon name="download" size={14} /> All invoices
            </button>
            <button className="btn btn-primary btn-sm" disabled>Manage subscription</button>
          </>
        }
      />

      {/* HERO */}
      <div className="bill-hero">
        <div className="bill-hero-band">
          <div className="bill-hero-eye">
            <span className="bill-hero-eye-dot" /> Current plan · Active · sample data
          </div>
        </div>
        <div className="bill-hero-grid">
          <div>
            <div className="bill-hero-name">
              Professional<span className="dot">.</span>
            </div>
            <p className="bill-hero-tag">
              Full attribution suite, Salesforce sync, Pulse insights, and unlimited dashboards.
            </p>
            <div className="bill-hero-stats">
              <div>
                <div className="bill-hero-stat-eye">Billed</div>
                <div className="bill-hero-stat-val">$2,400<span>/mo</span></div>
              </div>
              <div>
                <div className="bill-hero-stat-eye">Renews</div>
                <div className="bill-hero-stat-val">May 30<span>, 2026</span></div>
              </div>
              <div>
                <div className="bill-hero-stat-eye">Trial</div>
                <div className="bill-hero-stat-val">—</div>
              </div>
              <div>
                <div className="bill-hero-stat-eye">Seats</div>
                <div className="bill-hero-stat-val">—<span> / unlimited</span></div>
              </div>
            </div>
          </div>
          <div>
            <div className="bill-hero-aside-card">
              <div className="bill-hero-aside-eye"><Icon name="bolt" size={12} />This cycle</div>
              <div className="bill-hero-aside-val">$2,405.68</div>
              <div className="bill-hero-aside-sub">Base $2,400 + usage $5.68</div>
              <div className="bill-hero-progress">
                <div className="bill-hero-progress-fill" style={{ width: '67%' }} />
              </div>
              <div className="bill-hero-progress-meta">
                <span>Day 20 of 30</span>
                <span><b>$3,608</b> projected</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Tiers */}
      <div className="bill-tiers">
        <div className="bill-tier">
          <div className="bill-tier-eye">Starter</div>
          <div className="bill-tier-price">$600<span>/mo</span></div>
          <ul className="bill-tier-features">
            <li>3 ad platform connections</li>
            <li>Salesforce sync (one-way)</li>
            <li>5 seats, email support</li>
          </ul>
          <button className="btn btn-ghost btn-sm" disabled>Downgrade</button>
        </div>
        <div className="bill-tier current">
          <div className="bill-tier-eye">
            <span className="bill-tier-dot" /> You are here
          </div>
          <div className="bill-tier-name">Professional</div>
          <div className="bill-tier-price">$2,400<span>/mo</span></div>
          <ul className="bill-tier-features">
            <li>Unlimited connections &amp; seats</li>
            <li>Full bidirectional Salesforce sync</li>
            <li>Pulse insights + custom dashboards</li>
            <li>Priority Slack-shared support</li>
          </ul>
          <button className="btn btn-primary btn-sm" disabled>Current plan</button>
        </div>
        <div className="bill-tier">
          <div className="bill-tier-eye">Enterprise</div>
          <div className="bill-tier-price">Custom</div>
          <ul className="bill-tier-features">
            <li>Dedicated CSM + named SE</li>
            <li>SSO, SCIM, audit log streaming</li>
            <li>Custom data residency · BAA</li>
            <li>99.95% SLA + 24/7 oncall</li>
          </ul>
          <button className="btn btn-secondary btn-sm" disabled><Icon name="crown" size={12} /> Talk to sales</button>
        </div>
      </div>

      {/* Add-ons */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon rose"><Icon name="sparkle" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">B.2 · Modules</div>
            <h3 className="card-title">Add-ons</h3>
            <p className="card-sub">Optional capability modules. Billed alongside your subscription.</p>
          </div>
        </div>
        <div className="bill-addons">
          {ADDONS.map((a) => (
            <div key={a.name} className={`bill-addon${a.status === 'locked' ? ' locked' : ''}`}>
              <div className="bill-addon-icon"><Icon name={a.icon} size={18} /></div>
              <div className="bill-addon-body">
                <div className="bill-addon-name">{a.name}</div>
                <div className="bill-addon-sub">{a.sub}</div>
                <div className="bill-addon-price">{a.price}</div>
              </div>
              <button className={`btn btn-sm ${a.status === 'locked' ? 'btn-ghost' : 'btn-secondary'}`} disabled>
                {a.cta}<Icon name="chevron_r" size={12} />
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Payment + Contact */}
      <div className="acct-split">
        <div className="card">
          <div className="card-head">
            <div className="card-icon"><Icon name="card" size={20} /></div>
            <div className="card-titles">
              <div className="card-eyebrow">B.3 · Payment</div>
              <h3 className="card-title">Method on file</h3>
            </div>
            <div className="card-aside">
              <button className="btn btn-secondary btn-sm" disabled>Update</button>
            </div>
          </div>
          <div className="bill-card">
            <div className="bill-card-chip" />
            <div className="bill-card-num">•••• &nbsp; •••• &nbsp; •••• &nbsp; 4242</div>
            <div className="bill-card-foot">
              <div>
                <div className="bill-card-eye">Cardholder</div>
                <div className="bill-card-val">Sample Cardholder</div>
              </div>
              <div>
                <div className="bill-card-eye">Expires</div>
                <div className="bill-card-val">08 / 28</div>
              </div>
              <div className="bill-card-brand">VISA</div>
            </div>
          </div>
        </div>

        <div className="card">
          <div className="card-head">
            <div className="card-icon"><Icon name="mail" size={20} /></div>
            <div className="card-titles">
              <div className="card-eyebrow">B.4 · Contact</div>
              <h3 className="card-title">Billing contact</h3>
              <p className="card-sub">Invoices and dunning notices route here.</p>
            </div>
          </div>
          <div className="form-grid">
            <div className="field"><label>Billing email</label><input placeholder="billing@yourco.com" disabled /></div>
            <div className="field"><label>Cost center</label><input placeholder="GROWTH-OPS-04" disabled /></div>
          </div>
        </div>
      </div>

      {/* Invoices */}
      <div className="card">
        <div className="card-head">
          <div className="card-icon"><Icon name="download" size={20} /></div>
          <div className="card-titles">
            <div className="card-eyebrow">B.5 · History</div>
            <h3 className="card-title">Invoices</h3>
            <p className="card-sub">Twelve-month history of charges. Download any invoice as PDF.</p>
          </div>
        </div>
        <div>
          <div className="bill-invoices-head">
            <span>Date</span>
            <span>Invoice</span>
            <span>Description</span>
            <span>Amount</span>
            <span>Status</span>
            <span />
          </div>
          {INVOICES.map((inv) => (
            <div key={inv.num} className="bill-invoice-row">
              <span className="bill-invoice-date">{inv.date}</span>
              <span className="bill-invoice-num">{inv.num}</span>
              <span className="bill-invoice-desc">{inv.desc}</span>
              <span className="bill-invoice-amt">{inv.amt}</span>
              <span><span className="badge badge-ok"><span className="dot" />Paid</span></span>
              <span>
                <button className="btn btn-ghost btn-sm btn-icon" disabled title="Download">
                  <Icon name="download" size={14} />
                </button>
              </span>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
