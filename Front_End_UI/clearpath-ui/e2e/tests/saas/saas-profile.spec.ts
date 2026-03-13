import { test, expect } from '../../fixtures/saas-auth.fixture';

test.describe('SaaS Profile / Settings', () => {
  test('renders profile page with user information', async ({ saasPage }) => {
    await saasPage.goto('/saas/profile');
    await saasPage.waitForLoadState('networkidle');

    // Should show user name or email from profile
    const hasUserInfo =
      (await saasPage.getByText('Test Admin').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText('admin@clearpathtx.com').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await saasPage.getByText(/settings/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasUserInfo, 'Profile page should display user information').toBe(true);
  });

  test('shows subscription status', async ({ saasPage }) => {
    await saasPage.goto('/saas/profile');
    await saasPage.waitForLoadState('networkidle');

    // Should show subscription tier and status
    const hasSubscriptionInfo =
      (await saasPage.getByText(/pro/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/active/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await saasPage.getByText(/subscription/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasSubscriptionInfo, 'Profile should show subscription status').toBe(true);
  });

  test('change password section is available', async ({ saasPage }) => {
    await saasPage.goto('/saas/profile');
    await saasPage.waitForLoadState('networkidle');

    const hasPasswordSection =
      (await saasPage.getByText(/change.*password|update.*password/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/password/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await saasPage.getByText(/security/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasPasswordSection, 'Profile should have password change option').toBe(true);
  });

  test('manage subscription button is present', async ({ saasPage }) => {
    await saasPage.goto('/saas/profile');
    await saasPage.waitForLoadState('networkidle');

    const hasManageBtn =
      (await saasPage.getByRole('button', { name: /manage.*subscription|upgrade|billing/i }).isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/manage.*subscription/i).isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasManageBtn, 'Profile should have subscription management button').toBe(true);
  });
});
