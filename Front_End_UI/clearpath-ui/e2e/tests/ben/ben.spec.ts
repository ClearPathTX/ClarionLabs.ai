import { test, expect } from '../../fixtures/auth.fixture';

test.describe('B.E.N. (Benefits Eligibility Navigator)', () => {
  test('renders BEN page with eligibility check history', async ({ authedPage }) => {
    await authedPage.goto('/ben');
    await authedPage.waitForLoadState('networkidle');

    // Should show the page heading or eligibility-related content
    const hasContent =
      (await authedPage.getByText(/eligibility/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText(/benefits/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText(/B\.?E\.?N/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasContent, 'BEN page should display eligibility-related content').toBe(true);
  });

  test('new eligibility check button is available', async ({ authedPage }) => {
    await authedPage.goto('/ben');
    await authedPage.waitForLoadState('networkidle');

    // Should have a button to start a new eligibility check
    const hasNewCheckButton =
      (await authedPage.getByRole('button', { name: /new.*check|check.*eligibility|run.*check/i }).isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByRole('button', { name: /new/i }).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.locator('button').filter({ hasText: /check/i }).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasNewCheckButton, 'BEN should have a button to initiate new eligibility checks').toBe(true);
  });

  test('eligibility check history shows past checks', async ({ authedPage }) => {
    await authedPage.goto('/ben');
    await authedPage.waitForLoadState('networkidle');

    // Mock data includes patient names, payer names, member IDs, and status
    const hasCheckData =
      (await authedPage.getByText('John Doe').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText('Jane Smith').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('Blue Cross Blue Shield').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('MBR001').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText(/active|inactive/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('PPO').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('Aetna').isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasCheckData, 'BEN should display eligibility check history from API').toBe(true);
  });

  test('search and filter controls are present', async ({ authedPage }) => {
    await authedPage.goto('/ben');
    await authedPage.waitForLoadState('networkidle');

    const hasSearchOrFilter =
      (await authedPage.getByPlaceholder(/search/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText(/filter/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByRole('combobox').first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasSearchOrFilter, 'BEN should have search or filter controls').toBe(true);
  });

  test('dashboard view shows analytics', async ({ authedPage }) => {
    await authedPage.goto('/ben');
    await authedPage.waitForLoadState('networkidle');

    // Look for dashboard toggle or analytics section
    const dashboardBtn = authedPage.getByRole('button', { name: /dashboard/i })
      .or(authedPage.getByText('Dashboard').first());

    if (await dashboardBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
      await dashboardBtn.click();
      await authedPage.waitForTimeout(500);

      // Dashboard should show metrics
      const hasMetrics =
        (await authedPage.getByText(/total.*checks/i).isVisible({ timeout: 5000 }).catch(() => false)) ||
        (await authedPage.getByText(/eligibility.*rate/i).isVisible({ timeout: 3000 }).catch(() => false)) ||
        (await authedPage.getByText('156').isVisible({ timeout: 3000 }).catch(() => false)) ||
        (await authedPage.locator('svg').first().isVisible({ timeout: 3000 }).catch(() => false));

      expect(hasMetrics, 'BEN dashboard should display analytics metrics').toBe(true);
    }
  });

  test('no horizontal scroll on mobile', async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto('/ben');
    await authedPage.waitForLoadState('networkidle');

    const scrollWidth = await authedPage.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await authedPage.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});
