/**
 * Smoke tests for the dialer redesign verification pass (Agent F).
 *
 * Goals:
 *  1. Load the dialer route in light + dark themes for the default tab and a
 *     couple of representative subtabs (history, search).
 *  2. Watch the browser console for runtime errors / unhandled rejections.
 *  3. Watch the network for failed (non-mocked) requests.
 *  4. Capture a screenshot per scenario for spot-check by a human reviewer.
 *
 * NOTE: Auth + API mocking are handled by the existing `authedPage` fixture in
 * `e2e/fixtures/auth.fixture.ts`, which seeds localStorage and stubs every
 * known API route. We do NOT exercise admin/facilities/reports tabs here —
 * those need rep-admin scoped mocks that aren't worth wiring up just for
 * smoke coverage.
 */
import { test, expect } from '../../fixtures/auth.fixture';
import type { ConsoleMessage, Page } from '@playwright/test';

type CapturedError = {
  type: 'console' | 'pageerror' | 'requestfailed';
  text: string;
};

function attachErrorCollectors(page: Page): CapturedError[] {
  const errors: CapturedError[] = [];

  page.on('console', (msg: ConsoleMessage) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      // Filter known noise: dev-only React Router future-flag warnings, Vite HMR
      if (/React Router Future Flag|Download the React DevTools|\[vite\]/i.test(text)) {
        return;
      }
      errors.push({ type: 'console', text });
    }
  });

  page.on('pageerror', (err) => {
    errors.push({ type: 'pageerror', text: err.message });
  });

  page.on('requestfailed', (req) => {
    const url = req.url();
    // Ignore favicon / source-map / analytics / external CDN noise
    if (/\.(ico|map)$/i.test(url)) return;
    if (/google-analytics|googletagmanager|sentry|posthog/i.test(url)) return;
    errors.push({ type: 'requestfailed', text: `${req.method()} ${url} — ${req.failure()?.errorText ?? 'unknown'}` });
  });

  return errors;
}

async function setTheme(page: Page, theme: 'light' | 'dark') {
  // The repo uses a `useAuthPalette` hook that toggles `data-theme` on <html>.
  // For a smoke test we just force the attribute directly so we don't have to
  // hunt the toggle in the GlobalNav.
  await page.evaluate((t) => {
    document.documentElement.setAttribute('data-theme', t);
    document.documentElement.classList.toggle('dark', t === 'dark');
    try {
      localStorage.setItem('clarion_theme', t);
    } catch {
      /* ignore */
    }
  }, theme);
  // Allow Recharts to re-resolve CSS-variable colors after the theme flip.
  await page.waitForTimeout(150);
}

const ROUTES: Array<{ name: string; path: string }> = [
  { name: 'dialer-default', path: '/auto-dialer' },
  { name: 'dialer-history', path: '/auto-dialer?tab=history' },
  { name: 'dialer-search',  path: '/auto-dialer?tab=search' },
];

const THEMES: Array<'light' | 'dark'> = ['light', 'dark'];

test.describe('Dialer redesign smoke', () => {
  for (const route of ROUTES) {
    for (const theme of THEMES) {
      test(`${route.name} renders cleanly in ${theme} mode`, async ({ authedPage }) => {
        const errors = attachErrorCollectors(authedPage);

        await authedPage.goto(route.path);
        await authedPage.waitForLoadState('domcontentloaded');
        await setTheme(authedPage, theme);
        // Settle: dialer fans out a lot of data fetches on mount.
        await authedPage.waitForTimeout(2500);

        // The dialer-app root should be present regardless of tab.
        const dialerApp = authedPage.locator('.dialer-app').first();
        await expect(dialerApp, '`.dialer-app` root should mount').toBeVisible({ timeout: 10000 });

        // GlobalNav should be the canonical header.
        const globalNav = authedPage.locator('[data-testid="global-nav"], nav').first();
        await expect(globalNav, 'GlobalNav (or a top-level <nav>) should render').toBeVisible();

        // Snapshot for a human reviewer to spot-check.
        await authedPage.screenshot({
          path: `test-results/dialer-redesign/${route.name}-${theme}.png`,
          fullPage: false,
        });

        // Fail loudly on any captured runtime/network error.
        if (errors.length > 0) {
          const summary = errors
            .map((e) => `  [${e.type}] ${e.text}`)
            .join('\n');
          throw new Error(`Captured ${errors.length} error(s) on ${route.path} (${theme}):\n${summary}`);
        }
      });
    }
  }

  test('MiniCallBar is not rendered on the dialer page itself', async ({ authedPage }) => {
    // Per CLAUDE memory: MiniCallBar is a global surface mounted in App.tsx and
    // is intentionally hidden when the rep is on /auto-dialer.
    await authedPage.goto('/auto-dialer');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(1500);

    const miniBar = authedPage.locator('.mini-call-bar, [data-testid="mini-call-bar"]');
    await expect(miniBar, 'MiniCallBar should NOT be visible on the dialer page').toHaveCount(0);
  });
});
