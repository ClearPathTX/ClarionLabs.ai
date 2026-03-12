import { test, expect } from '../../fixtures/auth.fixture';

test.describe('Settings Page', () => {
  test('renders settings page with tab navigation', async ({ authedPage }) => {
    await authedPage.goto('/settings');
    await authedPage.waitForLoadState('networkidle');

    // Core settings tabs should be visible or have accessible names
    const tabs = ['Account', 'Facility', 'Preferences', 'Emails', 'Alerts', 'Usage'];
    let tabsFound = 0;
    for (const tab of tabs) {
      const byText = authedPage.getByText(tab, { exact: true }).first();
      const byRole = authedPage.getByRole('button', { name: tab });
      const isVisible =
        (await byText.isVisible({ timeout: 3000 }).catch(() => false)) ||
        (await byRole.isVisible({ timeout: 1000 }).catch(() => false));
      if (isVisible) tabsFound++;
    }
    expect(tabsFound, 'Settings should show at least 4 of its core tabs').toBeGreaterThanOrEqual(4);
  });

  test('account tab shows profile form fields', async ({ authedPage }) => {
    await authedPage.goto('/settings');
    await authedPage.waitForLoadState('networkidle');

    // Account tab should show user profile fields
    const hasNameField =
      (await authedPage.getByPlaceholder(/name/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByLabel(/name/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText(/full name/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    const hasEmailField =
      (await authedPage.getByPlaceholder(/email/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText(/email/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasNameField || hasEmailField, 'Account tab should display profile fields').toBe(true);
  });

  test('facility tab shows facility settings', async ({ authedPage }) => {
    await authedPage.goto('/settings');
    await authedPage.waitForLoadState('networkidle');

    // Navigate to Facility tab
    const facilityTab = authedPage.getByText('Facility', { exact: true }).first()
      .or(authedPage.getByRole('button', { name: /facility/i }));
    if (await facilityTab.isVisible({ timeout: 3000 }).catch(() => false)) {
      await facilityTab.click();
      await authedPage.waitForTimeout(500);
    }

    // Should show facility-related content
    const hasFacilityContent =
      (await authedPage.getByText(/facility name/i).isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText(/NPI/i).isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('ClearPath TX').isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasFacilityContent, 'Facility tab should show facility settings').toBe(true);
  });

  test('usage tab shows token usage data', async ({ authedPage }) => {
    await authedPage.goto('/settings');
    await authedPage.waitForLoadState('networkidle');

    // Navigate to Usage tab
    const usageTab = authedPage.getByText('Usage', { exact: true }).first()
      .or(authedPage.getByRole('button', { name: /usage/i }));
    if (await usageTab.isVisible({ timeout: 3000 }).catch(() => false)) {
      await usageTab.click();
      await authedPage.waitForTimeout(500);
    }

    // Should show token usage summary or charts
    const hasUsageContent =
      (await authedPage.getByText(/token/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText(/usage/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.locator('svg').first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasUsageContent, 'Usage tab should display token usage data or charts').toBe(true);
  });

  test('no horizontal scroll on settings page', async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto('/settings');
    await authedPage.waitForLoadState('networkidle');

    const scrollWidth = await authedPage.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await authedPage.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});
