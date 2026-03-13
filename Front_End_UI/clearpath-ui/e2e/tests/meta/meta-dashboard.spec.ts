import { test, expect } from '../../fixtures/auth.fixture';

test.describe('Meta Dashboard', () => {
  test('renders tab navigation with visible labels or accessible names', async ({ authedPage }) => {
    await authedPage.goto('/meta-dashboard');
    await authedPage.waitForLoadState('networkidle');

    // Tab labels should be visible OR have accessible text (aria-label) on all viewports.
    // MetaDashboard.tsx uses "hidden sm:inline" which hides labels on mobile,
    // leaving icon-only tabs with no aria-label — a real accessibility gap if this fails.
    const tabLabels = ['Executive Summary', 'Campaigns & Ads', 'Audience Analysis', 'Creative Analysis'];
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

  test('executive summary shows KPI metrics', async ({ authedPage }) => {
    await authedPage.goto('/meta-dashboard');
    await authedPage.waitForLoadState('networkidle');

    // KPI labels — check for at least the main ones that should render
    // The exact labels depend on the MetaKPIResponse keys
    await expect(authedPage.getByText(/spend/i).first()).toBeVisible({ timeout: 5000 });
    await expect(authedPage.getByText(/leads/i).first()).toBeVisible();
    await expect(authedPage.getByText(/impressions/i).first()).toBeVisible();
  });

  test('campaigns tab renders campaign data', async ({ authedPage }) => {
    await authedPage.goto('/meta-dashboard');
    await authedPage.waitForLoadState('networkidle');

    // Switch to Campaigns tab — try visible text first, then aria-label
    // On mobile, tab labels use "hidden sm:inline" so text may not be visible.
    // If neither works, the tab is not accessible to the user.
    const campaignsTab = authedPage.getByText('Campaigns & Ads').first()
      .or(authedPage.getByRole('button', { name: 'Campaigns & Ads' }));
    await expect(campaignsTab, 'Campaigns tab must be identifiable by visible text or aria-label').toBeVisible({ timeout: 5000 });
    await campaignsTab.click();
    await authedPage.waitForTimeout(500);

    // Should show campaign names from mock data or a campaign table/list
    const hasCampaignContent =
      (await authedPage.getByText('Meta - Detox Awareness').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText('Meta - IOP Campaign').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.locator('table').isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasCampaignContent, 'Campaigns tab should display campaign data from API').toBe(true);
  });

  test('tables have horizontal scroll on mobile', async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto('/meta-dashboard');
    await authedPage.waitForLoadState('networkidle');

    const tables = authedPage.locator('table');
    const tableCount = await tables.count();

    for (let i = 0; i < tableCount; i++) {
      const table = tables.nth(i);
      if (!(await table.isVisible())) continue;

      const hasScrollWrapper = await table.evaluate((el) => {
        let current: HTMLElement | null = el.parentElement;
        while (current && current !== document.body) {
          const style = window.getComputedStyle(current);
          if (style.overflowX === 'auto' || style.overflowX === 'scroll') {
            return true;
          }
          current = current.parentElement;
        }
        return false;
      });

      const tableBox = await table.boundingBox();
      const viewportWidth = authedPage.viewportSize()?.width ?? 0;

      // If table is wider than viewport, it MUST have a scrollable wrapper
      if (tableBox && tableBox.width > viewportWidth) {
        expect(
          hasScrollWrapper,
          `Table ${i} is ${Math.round(tableBox.width)}px wide but viewport is ${viewportWidth}px — missing overflow-x scroll wrapper`
        ).toBe(true);
      }
    }
  });
});
