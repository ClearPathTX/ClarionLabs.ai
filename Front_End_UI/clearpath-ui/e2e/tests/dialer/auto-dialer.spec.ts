import { test, expect } from '../../fixtures/auth.fixture';

test.describe('Auto Dialer', () => {
  test('renders dialer page with lead status filters', async ({ authedPage }) => {
    await authedPage.goto('/auto-dialer');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(2000);

    // Status filter options should be present
    await expect(authedPage.getByText('All Leads').first()).toBeVisible({ timeout: 5000 });
  });

  test('dialer controls are present', async ({ authedPage }) => {
    await authedPage.goto('/auto-dialer');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(2000);

    // The auto dialer page should render interactive controls for managing calls
    // Check for Start/Play button, or tab navigation (Calls, History, Leads, etc.)
    const hasControls =
      (await authedPage.getByRole('button', { name: /start|play|begin/i }).isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText('Calls').first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasControls, 'Auto Dialer should display call controls or tab navigation').toBe(true);

    // Tab navigation should be present (these are the core dialer tabs)
    const tabs = ['Calls', 'History', 'Leads'];
    let tabsFound = 0;
    for (const tab of tabs) {
      if (await authedPage.getByText(tab).first().isVisible({ timeout: 2000 }).catch(() => false)) {
        tabsFound++;
      }
    }
    expect(tabsFound, 'Auto Dialer should show at least 2 of its core tabs (Calls, History, Leads)').toBeGreaterThanOrEqual(2);
  });

  test('lead list renders with data from API', async ({ authedPage }) => {
    await authedPage.goto('/auto-dialer');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(2000);

    // Navigate to Lead Search tab where individual lead names are displayed
    const leadSearchTab = authedPage.getByText('Lead Search').first();
    if (await leadSearchTab.isVisible({ timeout: 3000 }).catch(() => false)) {
      await leadSearchTab.click();
      await authedPage.waitForTimeout(1000);
    }

    // Meta lead names from mock data should be visible
    const alexText = authedPage.getByText('Alex Turner');
    const emilyText = authedPage.getByText('Emily Clark');

    const hasAlex = await alexText.isVisible({ timeout: 5000 }).catch(() => false);
    const hasEmily = await emilyText.isVisible({ timeout: 2000 }).catch(() => false);
    expect(hasAlex || hasEmily, 'Auto Dialer should display lead names from API').toBe(true);
  });

  test('buttons meet minimum touch target size on mobile', async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto('/auto-dialer');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(2000);

    const buttons = await authedPage.locator('button:visible').all();
    const undersizedButtons: string[] = [];

    for (const button of buttons) {
      const box = await button.boundingBox();
      if (box && box.width > 0 && box.height > 0) {
        if (box.width < 32 || box.height < 32) {
          const text = await button.textContent();
          undersizedButtons.push(`"${text?.trim()}" (${Math.round(box.width)}x${Math.round(box.height)}px)`);
        }
      }
    }

    expect(
      undersizedButtons,
      `Undersized touch targets found: ${undersizedButtons.join(', ')}`
    ).toHaveLength(0);
  });
});
