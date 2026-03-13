/**
 * Custom Playwright fixture that injects authentication into localStorage
 * before any page JS runs, and sets up API route mocking.
 */
import { test as base, type Page } from '@playwright/test';
import { mockAllApiRoutes } from '../mocks/api-routes';
import { FAKE_JWT, mockUser } from './mock-data';

export const test = base.extend<{ authedPage: Page }>({
  authedPage: async ({ page }, use) => {
    // Mock all API routes
    await mockAllApiRoutes(page);

    // Inject auth tokens BEFORE any page JS executes
    await page.addInitScript(
      ({ token, user }) => {
        localStorage.setItem('auth_token', token);
        localStorage.setItem('auth_user', JSON.stringify(user));
        // Ensure no SaaS markers
        localStorage.removeItem('is_saas_user');
        localStorage.removeItem('saas_token');
        localStorage.removeItem('saas_user');
      },
      { token: FAKE_JWT, user: mockUser }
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
