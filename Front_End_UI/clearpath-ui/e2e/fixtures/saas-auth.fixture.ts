/**
 * Custom Playwright fixture that injects SaaS authentication into localStorage
 * before any page JS runs, and sets up API route mocking.
 */
import { test as base, type Page } from '@playwright/test';
import { mockAllApiRoutes } from '../mocks/api-routes';
import { FAKE_JWT, mockSaasProfile } from './mock-data';

export const test = base.extend<{ saasPage: Page }>({
  saasPage: async ({ page }, use) => {
    // Mock all API routes
    await mockAllApiRoutes(page);

    // Inject SaaS auth tokens BEFORE any page JS executes
    await page.addInitScript(
      ({ token, profile }) => {
        localStorage.setItem('saas_token', token);
        localStorage.setItem('saas_refresh_token', token);
        localStorage.setItem('saas_user', JSON.stringify(profile));
        localStorage.setItem('is_saas_user', 'true');
      },
      { token: FAKE_JWT, profile: mockSaasProfile }
    );

    // Disable CSS animations for test stability
    await page.addStyleTag({
      content: `*, *::before, *::after {
        animation-duration: 0s !important;
        animation-delay: 0s !important;
        transition-duration: 0s !important;
        transition-delay: 0s !important;
      }`,
    });

    await use(page);
  },
});

export { expect } from '@playwright/test';
