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
