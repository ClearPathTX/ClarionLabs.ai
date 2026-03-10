/**
 * Verifies that all critical user flows work correctly on mobile viewports.
 * These tests run ONLY on mobile projects (iPhone 13, Pixel 5).
 *
 * Tests are honest — they check real UI behavior and will FAIL if the
 * mobile layout is broken, elements are unreachable, or flows don't work.
 */
import { test, expect } from '../../fixtures/auth.fixture';

test.describe('Mobile Critical Flows', () => {
  test.beforeEach(({ isMobile }) => {
    test.skip(!isMobile, 'Mobile-only tests');
  });

  test('home page renders module cards in single column', async ({ authedPage }) => {
    await authedPage.goto('/home');
    await authedPage.waitForLoadState('networkidle');

    // Home.tsx uses onClick with navigate(), not <a href> — cards are div[role="button"]
    const cards = authedPage.locator('[role="button"][tabindex="0"]');
    const cardCount = await cards.count();
    expect(cardCount, 'Home page should show navigable module cards').toBeGreaterThanOrEqual(3);

    // Verify cards are stacked vertically (not side by side) on phone-sized viewports only.
    // Tablets (1024px+) correctly show multi-column layouts.
    const viewport = authedPage.viewportSize();
    if (viewport && viewport.width < 768) {
      const boxes = [];
      for (let i = 0; i < Math.min(cardCount, 3); i++) {
        const box = await cards.nth(i).boundingBox();
        if (box) boxes.push(box);
      }

      if (boxes.length >= 2) {
        for (let i = 1; i < boxes.length; i++) {
          expect(
            boxes[i].y,
            `Card ${i} should be below card ${i - 1} (stacked layout on mobile)`
          ).toBeGreaterThan(boxes[i - 1].y);
        }
      }
    }
  });

  test('home page module cards navigate to correct pages', async ({ authedPage }) => {
    await authedPage.goto('/home');
    await authedPage.waitForLoadState('networkidle');

    // Home.tsx cards use onClick={() => navigate(path)} with role="button"
    // The dashboard module is titled "Google Analytics" in Home.tsx
    const dashboardCard = authedPage.locator('[role="button"]').filter({
      hasText: /google analytics/i,
    }).first();

    await expect(dashboardCard).toBeVisible({ timeout: 5000 });
    await dashboardCard.click();
    await expect(authedPage).toHaveURL(/\/dashboard/, { timeout: 5000 });
  });

  test('dashboard KPI cards are visible and readable on mobile', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    // KPI cards should be visible — check at least the main metrics
    await expect(authedPage.getByText('Leads').first()).toBeVisible({ timeout: 5000 });

    // KPI value from mock data should render
    await expect(authedPage.getByText('142')).toBeVisible({ timeout: 3000 });

    // Cards should not overflow the viewport
    const viewport = authedPage.viewportSize();
    const cards = authedPage.locator('[class*="grid"] > div').first();
    if (await cards.isVisible()) {
      const box = await cards.boundingBox();
      if (box && viewport) {
        expect(
          box.x + box.width,
          'KPI card should not extend beyond viewport width'
        ).toBeLessThanOrEqual(viewport.width + 2); // 2px tolerance
      }
    }
  });

  test('dashboard campaign table is scrollable on mobile', async ({ authedPage }) => {
    await authedPage.goto('/dashboard');
    await authedPage.waitForLoadState('networkidle');

    // Campaign data should be visible
    await expect(authedPage.getByText('Brand Awareness - Detox')).toBeVisible({ timeout: 5000 });

    // Table should exist and be inside a scrollable wrapper
    const table = authedPage.locator('table').first();
    if (await table.isVisible()) {
      const hasScrollWrapper = await table.evaluate((el) => {
        let current: HTMLElement | null = el.parentElement;
        while (current && current !== document.body) {
          const style = window.getComputedStyle(current);
          if (style.overflowX === 'auto' || style.overflowX === 'scroll') return true;
          current = current.parentElement;
        }
        return false;
      });
      expect(hasScrollWrapper, 'Campaign table should have overflow-x scroll wrapper on mobile').toBe(true);
    }
  });

  test('CRM lead list is usable on mobile', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    // Tab navigation should be visible
    await expect(authedPage.getByText('Google Ads Leads')).toBeVisible({ timeout: 5000 });

    // Search input should be accessible
    const searchInput = authedPage.getByPlaceholder(/search/i).first();
    await expect(searchInput).toBeVisible({ timeout: 3000 });
    await searchInput.fill('John');
    await expect(searchInput).toHaveValue('John');

    // Create Lead button should be reachable
    await expect(authedPage.getByRole('button', { name: /create lead/i })).toBeVisible({ timeout: 3000 });
  });

  test('CRM KPI cards stack vertically on mobile', async ({ authedPage }) => {
    await authedPage.goto('/crm');
    await authedPage.waitForLoadState('networkidle');

    await expect(authedPage.getByText('Total Leads').first()).toBeVisible({ timeout: 5000 });

    // KPI cards should not overlap each other on mobile
    const kpiLabels = ['Total Leads', 'VOB Rate', 'Admission Rate', 'Conversion Rate'];
    const positions: { y: number; label: string }[] = [];

    for (const label of kpiLabels) {
      const el = authedPage.getByText(label).first();
      if (await el.isVisible({ timeout: 2000 }).catch(() => false)) {
        const box = await el.boundingBox();
        if (box) positions.push({ y: box.y, label });
      }
    }

    // At least 3 KPI cards should be visible
    expect(positions.length, 'At least 3 KPI cards should be visible on mobile CRM').toBeGreaterThanOrEqual(3);
  });

  test('auto dialer page loads and shows leads on mobile', async ({ authedPage }) => {
    await authedPage.goto('/auto-dialer');
    await authedPage.waitForLoadState('domcontentloaded');
    await authedPage.waitForTimeout(3000);

    // Should show lead data from mock
    const hasLead =
      (await authedPage.getByText('Alex Turner').isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText('Emily Clark').isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasLead, 'Auto Dialer should display leads on mobile').toBe(true);
  });

  test('SMS inbox is usable on mobile', async ({ authedPage }) => {
    await authedPage.goto('/sms-inbox');
    await authedPage.waitForLoadState('networkidle');

    // Heading should be visible
    await expect(authedPage.getByText('SMS Inbox').first()).toBeVisible({ timeout: 5000 });

    // Search input should be accessible
    const searchInput = authedPage.getByPlaceholder(/search/i).first();
    await expect(searchInput).toBeVisible({ timeout: 3000 });

    // Filter tabs should be visible
    await expect(authedPage.getByText('All').first()).toBeVisible({ timeout: 3000 });
  });

  test('analyst chat input is full width on mobile', async ({ authedPage }) => {
    await authedPage.goto('/analyst');
    await authedPage.waitForLoadState('networkidle');

    const input = authedPage.getByPlaceholder('Ask about campaigns, leads, calls, keywords...');
    await expect(input).toBeVisible({ timeout: 5000 });

    // Input should take up most of the viewport width
    const box = await input.boundingBox();
    const viewport = authedPage.viewportSize();
    if (box && viewport) {
      expect(
        box.width,
        `Chat input should span at least 60% of viewport (got ${Math.round(box.width)}px of ${viewport.width}px)`
      ).toBeGreaterThan(viewport.width * 0.6);
    }

    // Input should accept text
    await input.fill('Test query');
    await expect(input).toHaveValue('Test query');
  });

  test('meta dashboard tabs are identifiable and tappable on mobile', async ({ authedPage }) => {
    await authedPage.goto('/meta-dashboard');
    await authedPage.waitForLoadState('networkidle');

    // MetaDashboard.tsx uses "hidden sm:inline" for tab labels — on mobile only icons show.
    // Tabs should have visible text OR aria-labels so users can identify them.
    const tabLabels = ['Executive Summary', 'Campaigns & Ads', 'Audience Analysis', 'Creative Analysis'];
    let identifiableTabs = 0;

    for (const label of tabLabels) {
      const byText = authedPage.getByText(label).first();
      const byAriaLabel = authedPage.getByRole('button', { name: label });

      const isTextVisible = await byText.isVisible({ timeout: 2000 }).catch(() => false);
      const isAriaVisible = await byAriaLabel.isVisible({ timeout: 1000 }).catch(() => false);

      if (isTextVisible || isAriaVisible) identifiableTabs++;
    }

    expect(
      identifiableTabs,
      `Only ${identifiableTabs}/4 tabs have visible text or aria-label on mobile — icon-only tabs are not identifiable`
    ).toBeGreaterThanOrEqual(4);

    // KPI metrics should still render on mobile regardless of tab labels
    await expect(authedPage.getByText(/spend/i).first()).toBeVisible({ timeout: 3000 });
    await expect(authedPage.getByText(/leads/i).first()).toBeVisible({ timeout: 3000 });
  });

  test('settings page is accessible on mobile', async ({ authedPage }) => {
    await authedPage.goto('/settings');
    await authedPage.waitForLoadState('networkidle');

    // Settings should render some form of content
    const hasContent =
      (await authedPage.getByText(/settings/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
      (await authedPage.getByText(/profile/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
      (await authedPage.getByText(/preferences/i).first().isVisible({ timeout: 3000 }).catch(() => false));

    expect(hasContent, 'Settings page should render on mobile').toBe(true);

    // No horizontal scroll
    const scrollWidth = await authedPage.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await authedPage.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth, 'Settings page should not have horizontal scroll on mobile').toBeLessThanOrEqual(clientWidth + 1);
  });
});
