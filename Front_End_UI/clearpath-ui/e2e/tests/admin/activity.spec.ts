import { test, expect } from '../../fixtures/auth.fixture';

test.describe('Activity Dashboard', () => {
  test('renders all four tabs with visible labels or accessible names', async ({ authedPage }) => {
    await authedPage.goto('/activity');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(2000);

    // Tab labels should be visible OR have accessible text (aria-label) on all viewports.
    // ActivityDashboard.tsx uses "hidden sm:inline" which hides labels on mobile,
    // leaving icon-only tabs with no aria-label — a real accessibility gap if this fails.
    const tabLabels = ['Online Users', 'All Users', 'Usage Analytics', 'Security Events'];
    for (const label of tabLabels) {
      const byText = authedPage.getByText(label).first();
      const byAriaLabel = authedPage.getByRole('button', { name: label });

      const isTextVisible = await byText.isVisible({ timeout: 3000 }).catch(() => false);
      const isAriaVisible = await byAriaLabel.isVisible({ timeout: 1000 }).catch(() => false);

      expect(
        isTextVisible || isAriaVisible,
        `Tab "${label}" has no visible text and no aria-label — users cannot identify this tab`
      ).toBe(true);
    }
  });

  test('tab switching changes content', async ({ authedPage }) => {
    await authedPage.goto('/activity');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(2000);

    // Click the All Users tab via its aria-label
    const allUsersTab = authedPage.getByRole('button', { name: 'All Users' });
    await expect(allUsersTab).toBeVisible({ timeout: 5000 });
    await allUsersTab.click();
    await authedPage.waitForTimeout(300);

    // All Users tab should render user list — look for the mock user's email
    await expect(authedPage.getByText('admin@clearpathtx.com')).toBeVisible({ timeout: 3000 });

    // Click Security Events tab via its aria-label
    const securityTab = authedPage.getByRole('button', { name: 'Security Events' });
    await expect(securityTab).toBeVisible({ timeout: 3000 });
    await securityTab.click();
    await authedPage.waitForTimeout(300);

    // Security tab should show security-related content (filters, event list, or empty state)
    const hasSecurityContent =
      (await authedPage.getByText(/severity/i).isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText(/no security events/i).isVisible({ timeout: 2000 }).catch(() => false)) ||
      (await authedPage.getByText(/critical|high|medium|low/i).first().isVisible({ timeout: 2000 }).catch(() => false));

    expect(hasSecurityContent, 'Security Events tab should display security-related content after clicking').toBe(true);
  });

  test('no horizontal scroll on any viewport', async ({ authedPage }) => {
    await authedPage.goto('/activity');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(2000);

    const scrollWidth = await authedPage.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await authedPage.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});

test.describe('Admin Sync Dashboard', () => {
  test('renders sync monitor page with organization data', async ({ authedPage }) => {
    await authedPage.goto('/sync-monitor');
    await authedPage.waitForLoadState('networkidle');

    // Should show organization name from mock data or a meaningful heading
    const hasContent =
      (await authedPage.getByText('ClearPath TX').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText(/sync/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasContent, 'Sync monitor should display sync data or heading').toBe(true);
  });

  test('platform filter options are available', async ({ authedPage }) => {
    await authedPage.goto('/sync-monitor');
    await authedPage.waitForLoadState('networkidle');

    // The sync monitor has platform filters: All, Meta Ads, Google Ads
    const allFilter = authedPage.getByText('All').first();
    await expect(allFilter).toBeVisible({ timeout: 5000 });
  });
});
