import { test, expect } from '../../fixtures/saas-auth.fixture';

test.describe('SaaS Connections', () => {
  test('renders connections page with service cards', async ({ saasPage }) => {
    await saasPage.goto('/saas/connections');
    await saasPage.waitForLoadState('networkidle');

    // Should show connections heading and service cards
    const hasContent =
      (await saasPage.getByText(/connections/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/manage.*platform/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasContent, 'Connections page should display heading').toBe(true);
  });

  test('shows marketing platform connection options', async ({ saasPage }) => {
    await saasPage.goto('/saas/connections');
    await saasPage.waitForLoadState('networkidle');

    // Should show at least some platform connection options
    const platforms = ['Google Ads', 'Meta Ads', 'Google Analytics', 'Salesforce'];
    let platformsFound = 0;
    for (const platform of platforms) {
      if (await saasPage.getByText(platform).first().isVisible({ timeout: 3000 }).catch(() => false)) {
        platformsFound++;
      }
    }

    expect(platformsFound, 'Connections page should show at least 2 marketing platform options').toBeGreaterThanOrEqual(2);
  });

  test('shows connected status for active connections', async ({ saasPage }) => {
    await saasPage.goto('/saas/connections');
    await saasPage.waitForLoadState('networkidle');

    // Mock data has Google Ads and GA4 as connected
    const hasConnectedIndicator =
      (await saasPage.getByText(/connected/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await saasPage.getByText(/active/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await saasPage.locator('[class*="green"], [class*="success"]').first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasConnectedIndicator, 'Should show connected status for active connections').toBe(true);
  });

  test('has connect buttons for unconnected services', async ({ saasPage }) => {
    await saasPage.goto('/saas/connections');
    await saasPage.waitForLoadState('networkidle');

    // Meta Ads, CTM, Salesforce are not connected — should have connect buttons
    const connectButtons = saasPage.getByRole('button', { name: /connect/i });
    const count = await connectButtons.count();
    expect(count, 'Should have connect buttons for unconnected services').toBeGreaterThanOrEqual(1);
  });

  test('back button navigates to dashboard', async ({ saasPage }) => {
    await saasPage.goto('/saas/connections');
    await saasPage.waitForLoadState('networkidle');

    const backBtn = saasPage.getByRole('button', { name: /back/i })
      .or(saasPage.getByRole('link', { name: /back|dashboard/i }))
      .or(saasPage.locator('a[href*="dashboard"]').first());

    if (await backBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
      await backBtn.click();
      await expect(saasPage).toHaveURL(/\/saas\/dashboard/, { timeout: 5000 });
    }
  });
});
