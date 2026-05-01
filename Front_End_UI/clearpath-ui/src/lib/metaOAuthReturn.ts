/* ============================================================
 * meta_oauth_return — localStorage flag set by SaaSRegister before
 * kicking off Meta OAuth. The Meta backend hard-codes its callback
 * to /saas/meta-accounts (ignoring `redirect_after`), so to bring
 * the user back to registration we stash the original URL in
 * localStorage. The Meta picker pages consume it on every "exit"
 * path (Save, Cancel, Skip, View leads).
 *
 * If absent, the picker pages fall back to /saas/settings or wherever
 * they normally would have gone.
 * ============================================================ */

const KEY = 'meta_oauth_return'

/**
 * Look up the registration-return URL and clear it. Pass `success: true`
 * after a connection completes so the returning page sees `?meta_ads=connected`.
 * If no flag is set, returns the supplied `fallback` URL untouched.
 */
export function consumeMetaOAuthReturn(
  success: boolean,
  fallback = '/saas/settings?tab=connections',
): string {
  let ret: string | null = null
  try {
    ret = localStorage.getItem(KEY)
    if (ret) localStorage.removeItem(KEY)
  } catch {
    /* localStorage unavailable — fallback */
  }
  if (!ret) return fallback
  if (success) {
    const sep = ret.includes('?') ? '&' : '?'
    return `${ret}${sep}meta_ads=connected`
  }
  return ret
}
