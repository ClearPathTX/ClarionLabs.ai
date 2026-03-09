import { test, expect } from '../../fixtures/auth.fixture';

test.describe('Dashboard', () => {
  test('renders all KPI cards with correct labels', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    // All 6 KPI labels must be present
    await expect(authedPage.getByText('Leads').first()).toBeVisible({ timeout: 5000 });
    await expect(authedPage.getByText('VOB').first()).toBeVisible();
    await expect(authedPage.getByText('Admissions').first()).toBeVisible();
    await expect(authedPage.getByText('Click→Lead').first()).toBeVisible();
    await expect(authedPage.getByText('Cost/Conv').first()).toBeVisible();
    await expect(authedPage.getByText('ROAS').first()).toBeVisible();
  });

  test('renders campaign performance table with correct headers', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    // Section heading
    await expect(authedPage.getByText('Campaign Performance')).toBeVisible({ timeout: 5000 });

    // Table column headers
    await expect(authedPage.getByText('Campaign Name')).toBeVisible();
    await expect(authedPage.getByText('Status').first()).toBeVisible();
    await expect(authedPage.getByText('Impressions').first()).toBeVisible();
    await expect(authedPage.getByText('Clicks').first()).toBeVisible();
    await expect(authedPage.getByText('CTR').first()).toBeVisible();
    await expect(authedPage.getByText('Cost').first()).toBeVisible();
    await expect(authedPage.getByText('Conversions').first()).toBeVisible();
  });

  test('campaign data from API is displayed in the table', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    // Campaign names from mock data should appear in the table
    await expect(authedPage.getByText('Brand Awareness - Detox')).toBeVisible({ timeout: 5000 });
    await expect(authedPage.getByText('Residential Treatment Search')).toBeVisible();
    await expect(authedPage.getByText('IOP - Local')).toBeVisible();
  });

  test('KPI cards show values from API data', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    // KPI values from mock data: leads=142, vob=89, admissions=34
    await expect(authedPage.getByText('142')).toBeVisible({ timeout: 5000 });
  });

  test('export button is available', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    await expect(authedPage.getByRole('button', { name: /export/i })).toBeVisible({ timeout: 5000 });
  });

  test('back to home navigation is present and works', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    // Dashboard should have a back/home navigation element
    const backButton = authedPage.getByText('Back to Home').or(
      authedPage.getByRole('link', { name: /home/i })
    ).or(
      authedPage.locator('a[href="/home"]')
    );

    await expect(backButton.first()).toBeVisible({ timeout: 5000 });
    await backButton.first().click();
    await expect(authedPage).toHaveURL(/\/home/, { timeout: 5000 });
  });

  test('campaign row click navigates to campaign detail', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    await authedPage.getByText('Brand Awareness - Detox').click();
    await expect(authedPage).toHaveURL(/\/campaign/, { timeout: 3000 });
  });
});
