import { FileText } from 'lucide-react'
import type { VOBDetailResponse } from '../../services/crmApi'

// Policy & coverage details (auto-filled by VOB PDF parser, migration 193).
// Read-only surface for the ~30 fields the parser writes to dedicated columns
// on CRMVOBRecord. Rendered section-by-section so the drawer mirrors the
// source Salesforce form: Policy → Patient Responsibility → Auth → Coverage
// by level-of-care → Reference.
//
// A field renders only when its value is non-empty; an entire sub-block hides
// when all of its fields are empty so legacy rows without parsed data don't
// show empty scaffolding.
//
// Two surfaces consume this:
//   - components/saas/biller/BillerVOBDrawer.tsx (slate-themed biller portal):
//       uses <PolicyDetailsSection /> — provides its own outer chrome.
//   - components/crm/VOBDetailDrawer.tsx (CSS-var-themed manager drawer):
//       wraps the inner content in a <CollapsibleSection /> and renders
//       <PolicyDetailsBlocks /> instead so the chrome matches the rest of
//       the manager drawer.
//
// hasPolicyData() is the single source of truth for "should the section
// even render" — both call sites use it to gate the wrapper they choose.

interface PolicyDetailsSectionProps {
  detail: VOBDetailResponse
}

export function hasPolicyData(detail: VOBDetailResponse): boolean {
  const policyFields: Array<string | number | null> = [
    detail.effective_date, detail.term_date, detail.group_number,
    detail.payer_id, detail.funding_type, detail.insurance_phone,
    detail.claims_address, detail.policy_comments,
    detail.remaining_deductible, detail.remaining_oop, detail.total_remaining_pr,
    detail.pr_comments,
    detail.auth_required, detail.auth_phone_number, detail.authorization_dept,
    detail.day_limits, detail.pre_cert_penalty,
    detail.coverage_detox, detail.coverage_detox_details,
    detail.coverage_residential, detail.coverage_residential_details,
    detail.coverage_php, detail.coverage_php_details,
    detail.coverage_iop, detail.coverage_iop_details,
    detail.coverage_op, detail.coverage_op_details, detail.coverage_comments,
    detail.insurance_rep, detail.reference_number, detail.verified_by,
    detail.verified_date_time,
    // Migration 195 fields — also surface in the gate so legacy rows without
    // migration-193 data but with parsed 195-era values still render.
    detail.subscriber_ssn, detail.subscriber_relationship, detail.subscriber_address,
    detail.pharmacy_vendor, detail.pharmacy_vendor_phone, detail.date_of_last_cob,
    detail.aob_ptp, detail.is_primary_policy, detail.cobra,
    detail.plan_through_employer, detail.month_to_month_plan, detail.aca_plan,
    detail.vob_complete, detail.ded_applies_to_oop, detail.coins_apply_to_oop,
    detail.ua_covered, detail.freestanding_facility_covered,
    detail.plan_year_calendar_year, detail.individual_family_plan,
    detail.oon_fee_schedule, detail.preexisting_exclusions, detail.third_party_pricing,
    detail.dollar_limits, detail.ua_limits_restrictions, detail.ua_code_80305,
    detail.state_restrictions,
  ]
  return policyFields.some((v) => v !== null && v !== '' && v !== undefined)
}

const fmtDate = (s: string | null) => {
  if (!s) return null
  // Backend emits ISO 'YYYY-MM-DD'. Render as MM/DD/YYYY since that's how
  // billers and closers read insurance dates.
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s)
  return m ? `${m[2]}/${m[3]}/${m[1]}` : s
}

const fmtMoney = (n: number | null) =>
  n == null
    ? null
    : `$${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

/**
 * Bare-content version — caller supplies the outer section/chrome. Use this
 * when the surrounding drawer already has its own section wrapper convention
 * (e.g. CollapsibleSection in the manager VOBDetailDrawer). The component
 * returns null if no data is present, so call sites can render it
 * unconditionally and still avoid empty scaffolding.
 *
 * Theme: uses ``text-(--ink-*)`` / ``border-(--hairline-*)`` CSS variables so
 * the colors track the host page's theme rather than locking to the biller
 * portal's slate palette.
 */
export function PolicyDetailsBlocks({ detail }: PolicyDetailsSectionProps) {
  if (!hasPolicyData(detail)) return null

  const policy: Array<[string, string | null]> = [
    ['Effective',       fmtDate(detail.effective_date)],
    ['Termination',     fmtDate(detail.term_date)],
    ['Group Number',    detail.group_number],
    ['Payer ID',        detail.payer_id],
    ['Funding Type',    detail.funding_type],
    ['Insurance Phone', detail.insurance_phone],
    ['Claims Address',  detail.claims_address],
  ]

  const responsibility: Array<[string, string | null]> = [
    ['Remaining Deductible', fmtMoney(detail.remaining_deductible)],
    ['Remaining OOP',        fmtMoney(detail.remaining_oop)],
    ['Total Remaining PR',   fmtMoney(detail.total_remaining_pr)],
  ]

  const auth: Array<[string, string | null]> = [
    ['Auth Required',    detail.auth_required],
    ['Auth Phone',       detail.auth_phone_number],
    ['Auth Dept',        detail.authorization_dept],
    ['Day Limits',       detail.day_limits],
    ['Pre-Cert Penalty', detail.pre_cert_penalty],
  ]

  type LOCRow = { label: string; covered: string | null; details: string | null }
  const locRows: LOCRow[] = [
    { label: 'Detox',       covered: detail.coverage_detox,       details: detail.coverage_detox_details },
    { label: 'Residential', covered: detail.coverage_residential, details: detail.coverage_residential_details },
    { label: 'PHP',         covered: detail.coverage_php,         details: detail.coverage_php_details },
    { label: 'IOP',         covered: detail.coverage_iop,         details: detail.coverage_iop_details },
    { label: 'OP',          covered: detail.coverage_op,          details: detail.coverage_op_details },
  ].filter((r) => r.covered || r.details)

  const reference: Array<[string, string | null]> = [
    ['Insurance Rep', detail.insurance_rep],
    ['Reference #',   detail.reference_number],
    ['Verified By',   detail.verified_by],
    ['Verified At',   detail.verified_date_time],
  ]

  // ── Migration 195 fields — additional parser output ───────────────
  const subscriber: Array<[string, string | null]> = [
    ['SSN (masked)',  detail.subscriber_ssn],
    ['Relationship',  detail.subscriber_relationship],
    ['Address',       detail.subscriber_address],
  ]
  const pharmacy: Array<[string, string | null]> = [
    ['Vendor',        detail.pharmacy_vendor],
    ['Phone',         detail.pharmacy_vendor_phone],
  ]
  const planFlags: Array<[string, string | null]> = [
    ['VOB Complete',     detail.vob_complete],
    ['AOB / PTP',        detail.aob_ptp],
    ['Primary Policy',   detail.is_primary_policy],
    ['COBRA',            detail.cobra],
    ['Through Employer', detail.plan_through_employer],
    ['Month-to-Month',   detail.month_to_month_plan],
    ['ACA Plan',         detail.aca_plan],
    ['Ded → OOP',        detail.ded_applies_to_oop],
    ['Coins → OOP',      detail.coins_apply_to_oop],
    ['UA Covered',       detail.ua_covered],
    ['Freestanding OK',  detail.freestanding_facility_covered],
  ]
  const planAttrs: Array<[string, string | null]> = [
    ['Plan Year Type', detail.plan_year_calendar_year],
    ['Ind / Family',   detail.individual_family_plan],
    ['Last COB Date',  fmtDate(detail.date_of_last_cob)],
  ]
  const costShare: Array<[string, string | null]> = [
    ['OON Fee Schedule',  detail.oon_fee_schedule],
    ['3rd-Party Pricing', detail.third_party_pricing],
  ]
  const ua: Array<[string, string | null]> = [
    ['Dollar Limits', detail.dollar_limits],
    ['Code 80305',    detail.ua_code_80305],
  ]

  const anyPolicy     = policy.some(([, v]) => v) || !!detail.policy_comments
  const anyAuth       = auth.some(([, v]) => v)
  const anyResp       = responsibility.some(([, v]) => v) || !!detail.pr_comments
  const anyCoverage   = locRows.length > 0 || !!detail.coverage_comments
  const anyRef        = reference.some(([, v]) => v)
  const anySubscriber = subscriber.some(([, v]) => v)
  const anyPharmacy   = pharmacy.some(([, v]) => v)
  const anyPlanFlags  = planFlags.some(([, v]) => v)
  const anyPlanAttrs  = planAttrs.some(([, v]) => v)
  const anyCostShare  = costShare.some(([, v]) => v)
    || !!detail.preexisting_exclusions
  const anyUA         = ua.some(([, v]) => v) || !!detail.ua_limits_restrictions
  const anyOther      = !!detail.state_restrictions

  return (
    <div className="space-y-4 text-sm">
      {anyPolicy && (
        <Block title="Policy">
          <KeyedRows rows={policy} />
          {detail.policy_comments && <Comment text={detail.policy_comments} />}
        </Block>
      )}

      {anyResp && (
        <Block title="Patient Responsibility (Remaining)">
          <KeyedRows rows={responsibility} />
          {detail.pr_comments && <Comment text={detail.pr_comments} />}
        </Block>
      )}

      {anyAuth && (
        <Block title="Authorization">
          <KeyedRows rows={auth} />
        </Block>
      )}

      {anyCoverage && (
        <Block title="Coverage by Level of Care">
          <table className="w-full text-xs">
            <thead className="text-xs uppercase tracking-wider text-(--ink-mute)">
              <tr>
                <th className="pb-1 text-left font-medium">LoC</th>
                <th className="pb-1 text-left font-medium">Covered</th>
                <th className="pb-1 text-left font-medium">Details</th>
              </tr>
            </thead>
            <tbody>
              {locRows.map((r) => (
                <tr key={r.label} className="border-t border-(--hairline-2)/30">
                  <td className="py-1 pr-2 font-medium text-(--ink)">{r.label}</td>
                  <td className="py-1 pr-2 text-(--ink)">{r.covered || '—'}</td>
                  <td className="py-1 text-(--ink-soft)">{r.details || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {detail.coverage_comments && <Comment text={detail.coverage_comments} />}
        </Block>
      )}

      {anyRef && (
        <Block title="Verification Reference">
          <KeyedRows rows={reference} />
        </Block>
      )}

      {/* ── Migration 195 fields ─────────────────────────────────── */}

      {anySubscriber && (
        <Block title="Subscriber Details">
          <KeyedRows rows={subscriber} />
        </Block>
      )}

      {anyPharmacy && (
        <Block title="Pharmacy">
          <KeyedRows rows={pharmacy} />
        </Block>
      )}

      {anyPlanFlags && (
        <Block title="Plan Flags">
          <KeyedRows rows={planFlags} />
        </Block>
      )}

      {anyPlanAttrs && (
        <Block title="Plan Attributes">
          <KeyedRows rows={planAttrs} />
        </Block>
      )}

      {anyCostShare && (
        <Block title="Cost-Share Rules">
          <KeyedRows rows={costShare} />
          {detail.preexisting_exclusions && (
            <Comment text={`Preexisting exclusions: ${detail.preexisting_exclusions}`} />
          )}
        </Block>
      )}

      {anyUA && (
        <Block title="Drug Screen / UA">
          <KeyedRows rows={ua} />
          {detail.ua_limits_restrictions && (
            <Comment text={`UA restrictions: ${detail.ua_limits_restrictions}`} />
          )}
        </Block>
      )}

      {anyOther && detail.state_restrictions && (
        <Block title="Other">
          <Comment text={`State restrictions: ${detail.state_restrictions}`} />
        </Block>
      )}
    </div>
  )
}

/**
 * Standalone version — wraps PolicyDetailsBlocks in a slate-themed section
 * card matching the surrounding biller-portal drawer chrome. Use this in the
 * biller portal; managers should use PolicyDetailsBlocks inside their own
 * CollapsibleSection wrapper.
 */
export function PolicyDetailsSection({ detail }: PolicyDetailsSectionProps) {
  if (!hasPolicyData(detail)) return null

  // Theme-aware chrome — uses the same CSS vars as the rest of the app
  // (resolved via body.mode-light / body.mode-dark in ThemeContext) so the
  // card switches color in light mode instead of staying dark-slate. The
  // previous hardcoded slate-200/slate-900 left dark-on-dark text in light
  // mode after a VOB PDF was applied.
  return (
    <section className="rounded-lg border border-(--hairline) bg-(--surface-2) p-4">
      <div className="mb-3 flex items-start gap-2">
        <FileText className="mt-0.5 h-4 w-4 text-(--accent)" />
        <div>
          <h3 className="text-sm font-semibold text-(--ink)">Policy &amp; Coverage Details</h3>
          <p className="text-xs text-(--ink-mute)">Auto-populated from the uploaded billing-company PDF</p>
        </div>
      </div>
      <PolicyDetailsBlocks detail={detail} />
    </section>
  )
}

const Block = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <div>
    <h4 className="mb-1.5 text-xs uppercase tracking-wider text-(--ink-mute)">{title}</h4>
    {children}
  </div>
)

const KeyedRows = ({ rows }: { rows: Array<[string, string | null]> }) => (
  <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
    {rows
      .filter(([, v]) => v)
      .map(([label, value]) => (
        <div key={label} className="flex flex-col">
          <dt className="text-xs uppercase tracking-wider text-(--ink-mute)">{label}</dt>
          <dd className="text-(--ink)">{value}</dd>
        </div>
      ))}
  </dl>
)

const Comment = ({ text }: { text: string }) => (
  <p className="mt-2 rounded-md border border-(--hairline-2)/30 bg-(--surface-2) px-3 py-2 text-xs text-(--ink-soft)">
    {text}
  </p>
)
