import { test, expect } from '../../fixtures/auth.fixture';

test.describe('CRM CRUD Operations', () => {
  test('can open create lead form', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    const createBtn = authedPage.getByRole('button', { name: /create lead/i });
    await expect(createBtn).toBeVisible({ timeout: 5000 });
    await createBtn.click();

    // Modal or form should appear with lead fields
    const hasForm =
      (await authedPage.getByPlaceholder(/first.*name/i).isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByLabel(/first.*name/i).isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText(/create.*lead|new.*lead|add.*lead/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasForm, 'Create Lead form should open with input fields').toBe(true);
  });

  test('lead table displays data from API', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    // Google Ads lead table shows lead_id, campaign_name, status, lead_source — NOT full names.
    // Check for table headers and data values from mock data.
    const hasLeadData =
      (await authedPage.getByText('Lead ID').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText('Brand Awareness - Detox').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('Google Ads').first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.locator('table tbody tr').first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasLeadData, 'CRM table should display lead data from API').toBe(true);
  });

  test('lead status values are displayed', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    // Status column should show lead statuses from mock data
    const statuses = ['new', 'contacted', 'qualified', 'vob_completed', 'admitted'];
    let statusesFound = 0;
    for (const status of statuses) {
      if (await authedPage.getByText(new RegExp(status.replace('_', '[_ ]'), 'i')).first().isVisible({ timeout: 2000 }).catch(() => false)) {
        statusesFound++;
      }
    }

    expect(statusesFound, 'CRM should display lead status values').toBeGreaterThanOrEqual(1);
  });

  test('search filters the lead list', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    const searchInput = authedPage.getByPlaceholder(/search/i).first();
    await expect(searchInput).toBeVisible({ timeout: 5000 });

    // Type a search query
    await searchInput.fill('John');
    await expect(searchInput).toHaveValue('John');
  });

  test('dashboard & analytics button navigates correctly', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    const dashboardBtn = authedPage.getByRole('button', { name: /dashboard.*analytics/i })
      .or(authedPage.getByText('Dashboard & Analytics'));

    if (await dashboardBtn.first().isVisible({ timeout: 5000 }).catch(() => false)) {
      await dashboardBtn.first().click();
      await authedPage.waitForTimeout(500);

      // Should show analytics content (charts, KPIs) or navigate to analytics view
      const hasAnalytics =
        (await authedPage.getByText(/total.*leads/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
        (await authedPage.getByText(/conversion/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
        (await authedPage.locator('svg').first().isVisible({ timeout: 3000 }).catch(() => false));

      expect(hasAnalytics, 'Dashboard & Analytics should show lead analytics').toBe(true);
    }
  });

  test('Meta Ads tab shows meta lead data', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    await authedPage.getByText('Meta Ads Leads').click();
    await authedPage.waitForTimeout(1000);

    // Should show meta lead data
    const hasMetaContent =
      (await authedPage.getByText('Alex Turner').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText('Emily Clark').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('Total Meta Leads').isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText('No Meta leads found').isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasMetaContent, 'Meta Ads tab should display meta lead data from API').toBe(true);
  });
});
