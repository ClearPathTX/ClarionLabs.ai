import React from 'react'
import { FONT, useAuthPalette } from '../../lib/clarion-tokens'
import { AuthLockup } from '../../components/auth/AuthLockup'
import { AccountPicker } from '../../components/saas/AccountPicker'
import { Btn } from '../../components/auth/AuthPrimitives'

/* ============================================================
 * Dev preview — AccountPicker primitive (Google Ads + GA4 modals)
 * ------------------------------------------------------------
 * Two buttons launch the modal in the two real shapes used inside
 * SaaSConnections.tsx — Google Ads with MCC grouping, GA4 with
 * account grouping. Wires fake data so each can be inspected.
 * ============================================================ */

interface MockGoogleAdsAccount {
  customer_id: number
  customer_name: string
  is_manager_account: boolean
  mcc_parent_name?: string
}
// MCC parents are referenced indirectly via `mcc_parent_name` on each child;
// only the children get rendered in the picker (MCC managers can't sync ads
// data themselves so they're filtered out at the call site).
const GOOGLE_ADS_ACCOUNTS: MockGoogleAdsAccount[] = [
  // ClearPath MCC children
  { customer_id: 9912345678, customer_name: 'ClearPath · Brand Search',  is_manager_account: false, mcc_parent_name: 'ClearPath · MCC' },
  { customer_id: 9923456789, customer_name: 'ClearPath · PMax Lead Gen', is_manager_account: false, mcc_parent_name: 'ClearPath · MCC' },
  { customer_id: 9934567890, customer_name: 'ClearPath · Display Q4',    is_manager_account: false, mcc_parent_name: 'ClearPath · MCC' },
  // Flagler MCC children
  { customer_id: 9945678901, customer_name: 'Flagler · Detox Acquisition', is_manager_account: false, mcc_parent_name: 'Flagler Group · MCC' },
  { customer_id: 9956789012, customer_name: 'Flagler · Outpatient',        is_manager_account: false, mcc_parent_name: 'Flagler Group · MCC' },
  // Standalone
  { customer_id: 8801234567, customer_name: 'Personal Test Account',  is_manager_account: false },
  { customer_id: 8812345678, customer_name: 'Legacy Sandbox Account', is_manager_account: false },
]

interface MockGA4Property {
  property_id: string
  property_name: string
  account_id: string
  account_name: string
}
const GA4_PROPERTIES: MockGA4Property[] = [
  { property_id: 'properties/352014881', property_name: 'clearpathtx.com — Production',  account_id: 'accounts/1', account_name: 'ClearPath Behavioral Health' },
  { property_id: 'properties/352014882', property_name: 'clearpathtx.com — Staging',     account_id: 'accounts/1', account_name: 'ClearPath Behavioral Health' },
  { property_id: 'properties/352014883', property_name: 'flagler-detox.com',             account_id: 'accounts/2', account_name: 'Flagler Group Holdings' },
  { property_id: 'properties/352014884', property_name: 'flagler-outpatient.com',        account_id: 'accounts/2', account_name: 'Flagler Group Holdings' },
  { property_id: 'properties/352014885', property_name: 'sandbox.clarion.test',          account_id: 'accounts/3', account_name: 'Internal Sandbox' },
]

const formatCustomerId = (id: number): string => {
  const s = String(id).padStart(10, '0')
  return `${s.slice(0, 3)}-${s.slice(3, 6)}-${s.slice(6)}`
}

export const PreviewAccountPicker = () => {
  const { COLOR, ROLE } = useAuthPalette()
  const [googleOpen, setGoogleOpen] = React.useState(false)
  const [ga4Open, setGa4Open] = React.useState(false)
  const [googleSelected, setGoogleSelected] = React.useState<Set<string>>(
    new Set(['9912345678', '9923456789']),
  )
  const [ga4Selected, setGa4Selected] = React.useState<Set<string>>(
    new Set(['properties/352014881']),
  )

  return (
    <div style={{
      minHeight: '100vh',
      background: 'var(--canvas)',
      color: 'var(--ink)',
      fontFamily: FONT.sans,
    }}>
      <div style={{
        maxWidth: 720, margin: '0 auto', padding: '40px 32px 64px',
      }}>
        <div style={{ marginBottom: 32, display: 'flex', alignItems: 'center', gap: 14 }}>
          <AuthLockup size="sm" ink="var(--ink)" taglineScale={0} />
          <span style={{
            fontFamily: FONT.mono,
            fontSize: 11, fontWeight: 700, letterSpacing: '0.20em',
            textTransform: 'uppercase', color: COLOR.inkMute,
          }}>
            · Account Picker preview
          </span>
        </div>

        <h1 style={{
          margin: 0,
          fontSize: 'clamp(24px, 2.6vw, 32px)', fontWeight: 700,
          letterSpacing: '-0.025em', lineHeight: 1.1,
          color: COLOR.ink,
        }}>
          Shared `&lt;AccountPicker&gt;` modal
        </h1>
        <p style={{
          margin: '12px 0 28px',
          fontSize: 14.5, color: COLOR.inkSoft, lineHeight: 1.55,
          maxWidth: 560,
        }}>
          Used by the Google Ads and GA4 sections of <code>SaaSConnections</code>. Two buttons below open the modal with fake data so you can inspect grouping, multi-select, sticky headers, and the cancel/confirm action bar.
        </p>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12 }}>
          <Btn kind="primary" accent={ROLE.primaryCta} onClick={() => setGoogleOpen(true)}>
            Open Google Ads picker
          </Btn>
          <Btn kind="primary" accent={ROLE.primaryCta} onClick={() => setGa4Open(true)}>
            Open GA4 picker
          </Btn>
        </div>

        <div style={{
          marginTop: 24, padding: 16, borderRadius: 10,
          background: COLOR.cardBg, border: `1px solid ${COLOR.hairline}`,
          fontSize: 12.5, color: COLOR.inkMute, lineHeight: 1.6,
        }}>
          <strong style={{ color: COLOR.inkSoft, fontWeight: 600 }}>Notes:</strong>
          <ul style={{ margin: '8px 0 0', paddingLeft: 18 }}>
            <li>Confirm button calls <code>console.log</code> + closes the modal.</li>
            <li>Selection state persists across opens (so you can verify pre-selection rendering).</li>
            <li>Group headers are sticky — scroll inside the modal to verify.</li>
            <li>Press <kbd>Esc</kbd> or click backdrop to close.</li>
          </ul>
        </div>
      </div>

      <AccountPicker<MockGoogleAdsAccount>
        open={googleOpen}
        title="Choose Google Ads accounts"
        subtitle="Pick which customers to sync. You can change this any time from Settings."
        brandIcon={<img src="/brand/google-ads.svg" alt="" width={20} height={20} />}
        accounts={GOOGLE_ADS_ACCOUNTS}
        selectedIds={googleSelected}
        idOf={(a) => String(a.customer_id)}
        onToggle={(id) => {
          setGoogleSelected((prev) => {
            const next = new Set(prev)
            if (next.has(id)) next.delete(id); else next.add(id)
            return next
          })
        }}
        groupBy={(a) =>
          a.mcc_parent_name
            ? { key: `mcc-${a.mcc_parent_name}`, label: `MCC · ${a.mcc_parent_name}` }
            : { key: 'standalone', label: 'Standalone accounts' }
        }
        renderRow={(a) => (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
            <span style={{
              fontSize: 14, fontWeight: 600, color: 'var(--ink)',
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
            }}>{a.customer_name}</span>
            <span style={{ fontFamily: FONT.mono, fontSize: 11, color: 'var(--ink-mute)' }}>
              {formatCustomerId(a.customer_id)}
            </span>
          </div>
        )}
        confirmLabel={`Activate ${googleSelected.size}`}
        onCancel={() => setGoogleOpen(false)}
        onConfirm={() => {
          console.log('[preview] activate Google Ads', Array.from(googleSelected))
          setGoogleOpen(false)
        }}
        emptyMessage="No Google Ads accounts found on this connection."
      />

      <AccountPicker<MockGA4Property>
        open={ga4Open}
        title="Choose GA4 properties"
        subtitle="Pick which properties to sync into Pulse + SynthReport."
        accounts={GA4_PROPERTIES}
        selectedIds={ga4Selected}
        idOf={(p) => p.property_id}
        onToggle={(id) => {
          setGa4Selected((prev) => {
            const next = new Set(prev)
            if (next.has(id)) next.delete(id); else next.add(id)
            return next
          })
        }}
        groupBy={(p) => ({ key: p.account_id, label: p.account_name })}
        renderRow={(p) => (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
            <span style={{
              fontSize: 14, fontWeight: 600, color: 'var(--ink)',
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
            }}>{p.property_name}</span>
            <span style={{ fontFamily: FONT.mono, fontSize: 11, color: 'var(--ink-mute)' }}>
              {p.property_id.replace('properties/', '')}
            </span>
          </div>
        )}
        confirmLabel={`Activate ${ga4Selected.size}`}
        onCancel={() => setGa4Open(false)}
        onConfirm={() => {
          console.log('[preview] activate GA4', Array.from(ga4Selected))
          setGa4Open(false)
        }}
        emptyMessage="No GA4 properties found on this connection."
      />
    </div>
  )
}

export default PreviewAccountPicker
