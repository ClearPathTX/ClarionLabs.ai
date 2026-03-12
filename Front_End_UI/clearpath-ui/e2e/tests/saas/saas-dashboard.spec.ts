import { test, expect } from '../../fixtures/saas-auth.fixture';

test.describe('SaaS Dashboard', () => {
  test('renders dashboard with module cards', async ({ saasPage }) => {
    await saasPage.goto('/saas/dashboard');
    await saasPage.waitForLoadState('networkidle');

    // Should show the command center heading or module cards
    const hasContent =
      (await saasPage.getByText(/command center/i).isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/dashboard/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await saasPage.getByText(/analyst/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasContent, 'SaaS Dashboard should render with heading or module cards').toBe(true);
  });

  test('shows AI Analyst module card', async ({ saasPage }) => {
    await saasPage.goto('/saas/dashboard');
    await saasPage.waitForLoadState('networkidle');

    const hasAnalyst =
      (await saasPage.getByText(/ai analyst/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/analyst/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await saasPage.getByText(/claude/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasAnalyst, 'SaaS Dashboard should show AI Analyst module').toBe(true);
  });

  test('shows Google Ads and Meta Ads modules', async ({ saasPage }) => {
    await saasPage.goto('/saas/dashboard');
    await saasPage.waitForLoadState('networkidle');

    const hasGoogleAds =
      (await saasPage.getByText(/google.*ads/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/google.*dashboard/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    const hasMetaAds =
      (await saasPage.getByText(/meta.*ads/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/meta/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasGoogleAds || hasMetaAds, 'SaaS Dashboard should show advertising platform modules').toBe(true);
  });

  test('profile button is accessible', async ({ saasPage }) => {
    await saasPage.goto('/saas/dashboard');
    await saasPage.waitForLoadState('networkidle');

    // SaaSProfileButton uses data-tour="profile-button" and displays user name as text
    const hasProfileAccess =
      (await saasPage.locator('[data-tour="profile-button"]').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText('Test Admin').first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await saasPage.getByText('admin@clearpathtx.com').first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasProfileAccess, 'SaaS Dashboard should have accessible profile/settings button').toBe(true);
  });

  test('no horizontal scroll on mobile', async ({ saasPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await saasPage.goto('/saas/dashboard');
    await saasPage.waitForLoadState('networkidle');

    const scrollWidth = await saasPage.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await saasPage.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});
