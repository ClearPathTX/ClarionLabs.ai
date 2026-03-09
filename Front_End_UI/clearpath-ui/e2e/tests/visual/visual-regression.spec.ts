/**
 * Visual regression tests using Playwright's built-in screenshot comparison.
 *
 * Baselines are stored in the -snapshots/ directory (auto-created per project).
 * Run `npm run test:e2e:update-snapshots` to regenerate baselines.
 */
import { test as base, expect } from '@playwright/test';
import { mockAllApiRoutes } from '../../mocks/api-routes';
import { FAKE_JWT, mockUser } from '../../fixtures/mock-data';

// Setup fixture for visual tests — similar to auth.fixture but with extra stability
const test = base.extend<{ stablePage: import('@playwright/test').Page }>({
  stablePage: async ({ page }, use) => {
    await mockAllApiRoutes(page);

    // Inject auth
    await page.addInitScript(
      ({ token, user }) => {
        localStorage.setItem('auth_token', token);
        localStorage.setItem('auth_user', JSON.stringify(user));
        localStorage.removeItem('is_saas_user');
      },
      { token: FAKE_JWT, user: mockUser }
    );

    // Disable all animations and transitions for deterministic screenshots
    await page.addStyleTag({
      content: `
        *, *::before, *::after {
          animation-duration: 0s !important;
          animation-delay: 0s !important;
          transition-duration: 0s !important;
          transition-delay: 0s !important;
          caret-color: transparent !important;
        }
      `,
    });

    await use(page);
  },
});

const visualPages = [
  { name: 'login', path: '/login', needsAuth: false },
  { name: 'home', path: '/home', needsAuth: true },
  { name: 'dashboard', path: '/dashboard', needsAuth: true },
  { name: 'crm', path: '/crm', needsAuth: true },
  { name: 'analyst', path: '/analyst', needsAuth: true },
  { name: 'auto-dialer', path: '/auto-dialer', needsAuth: true },
  { name: 'sms-inbox', path: '/sms-inbox', needsAuth: true },
  { name: 'meta-dashboard', path: '/meta-dashboard', needsAuth: true },
  { name: 'activity', path: '/activity', needsAuth: true },
  { name: 'settings', path: '/settings', needsAuth: true },
];

for (const { name, path } of visualPages) {
  test(`visual regression: ${name}`, async ({ stablePage }) => {
    // Use domcontentloaded for goto — 'load' can hang when API proxy is unreachable
    await stablePage.goto(path, { waitUntil: 'domcontentloaded' });

    // Wait for rendering to settle (networkidle is unreliable with polling pages)
    await stablePage.waitForTimeout(1500);

    await expect(stablePage).toHaveScreenshot(`${name}.png`, {
      maxDiffPixelRatio: 0.02,
      fullPage: true,
    });
  });
}
