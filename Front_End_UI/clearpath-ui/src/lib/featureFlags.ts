/* Feature flags resolved at build time from Vite env vars.
 *
 * BILLING_ENABLED — gates every Stripe touchpoint in the app:
 *   - SaaSRegister Step 3 (payment) and the createSubscription() API call
 *   - Settings → Billing tab upgrade / manage-subscription buttons
 *   - TrialBanner upgrade CTA wiring (the banner itself stays visible)
 * Flip `VITE_BILLING_ENABLED=true` once the Stripe merchant account and
 * STRIPE_* env vars are in place. The backend has a matching server-side
 * `BILLING_ENABLED` setting that returns 503 from mutating /saas/billing/*
 * endpoints, so a stale frontend can't fire Stripe API calls.
 */
export const BILLING_ENABLED =
  import.meta.env.VITE_BILLING_ENABLED === 'true'

/* ----------------------------------------------------------------------
 * Analyst Phase 2 — inverted-pyramid sort, intent-aware hero, and the
 * three new block views (KeyTakeaways slab, ComparisonSummary hero,
 * TrendSummary hero). Defaults ON in dev/staging so reviewers see the
 * new behavior; flip `VITE_ANALYST_PHASE2=false` in production until
 * the backend half is fully shipped.
 *
 * The flag is read in two ways across the codebase:
 *   import { ANALYST_PHASE2 } from '../../lib/featureFlags'
 *   import { featureFlags } from '../../lib/featureFlags'   // .analystPhase2
 * Both resolve to the same boolean — the namespaced form keeps the
 * Phase 2 call sites readable without forcing a rename.
 * -------------------------------------------------------------------- */
const PROD = import.meta.env.PROD === true
const ANALYST_PHASE2_OVERRIDE = import.meta.env.VITE_ANALYST_PHASE2
export const ANALYST_PHASE2: boolean =
  ANALYST_PHASE2_OVERRIDE === 'true'
    ? true
    : ANALYST_PHASE2_OVERRIDE === 'false'
      ? false
      : !PROD

/** Namespaced accessor mirroring the per-module pattern other Phase 2
 * files import. Read-only. Mutating this object has no effect on the
 * underlying constants — flip the env var instead. */
export const featureFlags = {
  analystPhase2: ANALYST_PHASE2,
} as const
