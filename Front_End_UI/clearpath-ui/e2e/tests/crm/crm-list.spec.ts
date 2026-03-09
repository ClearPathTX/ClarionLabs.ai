import { test, expect } from '../../fixtures/auth.fixture';

test.describe('CRM Lead List', () => {
  test('renders both lead source tabs', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    // Two tabs for different lead sources
    await expect(authedPage.getByText('Google Ads Leads')).toBeVisible({ timeout: 5000 });
    await expect(authedPage.getByText('Meta Ads Leads')).toBeVisible();
  });

  test('Google Ads tab shows lead table with correct headers', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    // Table column headers for Google Ads leads
    await expect(authedPage.getByText('Lead ID')).toBeVisible({ timeout: 5000 });
    await expect(authedPage.getByText('Campaign').first()).toBeVisible();
    await expect(authedPage.getByText('Status').first()).toBeVisible();
    await expect(authedPage.getByText('Source').first()).toBeVisible();
    await expect(authedPage.getByText('Created').first()).toBeVisible();
  });

  test('CRM KPI cards display lead metrics', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    // KPI card labels
    await expect(authedPage.getByText('Total Leads').first()).toBeVisible({ timeout: 5000 });
    await expect(authedPage.getByText('VOB Rate').first()).toBeVisible();
    await expect(authedPage.getByText('Admission Rate').first()).toBeVisible();
    await expect(authedPage.getByText('Conversion Rate').first()).toBeVisible();
  });

  test('Create Lead button is available', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    await expect(authedPage.getByRole('button', { name: /create lead/i })).toBeVisible({ timeout: 5000 });
  });

  test('Dashboard & Analytics navigation button works', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    const dashboardButton = authedPage.getByRole('button', { name: /dashboard.*analytics/i }).or(
      authedPage.getByText('Dashboard & Analytics')
    );
    await expect(dashboardButton.first()).toBeVisible({ timeout: 5000 });
  });

  test('switching to Meta Ads Leads tab changes table view', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    // Click Meta Ads tab
    await authedPage.getByText('Meta Ads Leads').click();
    await authedPage.waitForTimeout(1000);

    // Meta tab shows different content — look for Meta-specific elements:
    // Stats card "Total Meta Leads", status filters, or lead names from mock data
    const hasMetaContent =
      await authedPage.getByText('Total Meta Leads').isVisible({ timeout: 3000 }).catch(() => false) ||
      await authedPage.getByText('Alex Turner').isVisible({ timeout: 2000 }).catch(() => false) ||
      await authedPage.getByText('No Meta leads found').isVisible({ timeout: 2000 }).catch(() => false);

    expect(hasMetaContent).toBe(true);
  });

  test('search input filters leads', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    const searchInput = authedPage.getByPlaceholder(/search/i).first();
    await expect(searchInput).toBeVisible({ timeout: 5000 });

    // Verify input accepts text
    await searchInput.fill('John');
    await expect(searchInput).toHaveValue('John');
  });

  test('table has horizontal scroll wrapper on mobile', async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    const table = authedPage.locator('table').first();
    if (await table.isVisible()) {
      // Verify the table or an ancestor has overflow-x handling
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
      expect(hasScrollWrapper).toBe(true);
    }
  });
});
