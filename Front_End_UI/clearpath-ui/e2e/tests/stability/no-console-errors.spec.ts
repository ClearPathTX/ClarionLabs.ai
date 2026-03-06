/**
 * Verifies that pages load without JavaScript runtime errors.
 * Catches uncaught exceptions, unhandled promise rejections, and
 * critical console errors across all browser/viewport combinations.
 *
 * This test WILL FAIL if any page throws a JS error — unlike the
 * deleted debug-console.spec.ts which always passed with expect(true).toBe(true).
 */
import { test, expect } from '../../fixtures/auth.fixture';

const pages = [
  { name: 'Home', path: '/home' },
  { name: 'Dashboard', path: '/dashboard' },
  { name: 'CRM', path: '/crm' },
  { name: 'Analyst', path: '/analyst' },
  { name: 'Auto Dialer', path: '/auto-dialer' },
  { name: 'Meta Dashboard', path: '/meta-dashboard' },
  { name: 'SMS Inbox', path: '/sms-inbox' },
  { name: 'Activity', path: '/activity' },
  { name: 'Settings', path: '/settings' },
];

for (const { name, path } of pages) {
  test(`no JS errors on ${name} (${path})`, async ({ authedPage }) => {
    const pageErrors: string[] = [];

    // Capture uncaught exceptions and unhandled promise rejections
    authedPage.on('pageerror', (error) => {
      pageErrors.push(`[pageerror] ${error.message}`);
    });

    // Capture critical console errors (filter out noisy third-party warnings)
    authedPage.on('console', (msg) => {
      if (msg.type() === 'error') {
        const text = msg.text();
        // Ignore common non-actionable errors
        const ignorable = [
          'Failed to load resource',   // Expected for mocked routes that 404
          'net::ERR_',                  // Network errors from blocked requests
          'favicon.ico',               // Missing favicon
          'ResizeObserver',            // Benign ResizeObserver warnings
          'VITE_API_KEY',             // Not set in test/preview builds — expected
        ];
        if (!ignorable.some((pattern) => text.includes(pattern))) {
          pageErrors.push(`[console.error] ${text}`);
        }
      }
    });

    await authedPage.goto(path);
    await authedPage.waitForLoadState('networkidle');

    // Wait for async errors to surface (lazy-loaded components, delayed API calls)
    await authedPage.waitForTimeout(3000);

    expect(
      pageErrors,
      `${name} page has JS errors:\n${pageErrors.join('\n')}`
    ).toHaveLength(0);
  });
}

test('login page loads without JS errors (unauthenticated)', async ({ page }) => {
  const pageErrors: string[] = [];

  page.on('pageerror', (error) => {
    pageErrors.push(`[pageerror] ${error.message}`);
  });

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      const ignorable = ['Failed to load resource', 'net::ERR_', 'favicon.ico', 'ResizeObserver', 'VITE_API_KEY'];
      if (!ignorable.some((pattern) => text.includes(pattern))) {
        pageErrors.push(`[console.error] ${text}`);
      }
    }
  });

  await page.goto('/login');
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(3000);

  expect(
    pageErrors,
    `Login page has JS errors:\n${pageErrors.join('\n')}`
  ).toHaveLength(0);
});
