import { test, expect } from '../../fixtures/auth.fixture';

test.describe('SMS Inbox', () => {
  test('renders inbox with correct heading', async ({ authedPage }) => {
    await authedPage.goto('/sms-inbox');
    await authedPage.waitForLoadState('networkidle');

    // Actual heading is "SMS Inbox" with subtitle "Lead Messaging"
    await expect(authedPage.getByText('SMS Inbox').first()).toBeVisible({ timeout: 5000 });
  });

  test('conversation status filters are present', async ({ authedPage }) => {
    await authedPage.goto('/sms-inbox');
    await authedPage.waitForLoadState('networkidle');

    // Filter tabs: All, Replied, New, Pending
    await expect(authedPage.getByText('All').first()).toBeVisible({ timeout: 5000 });
    await expect(authedPage.getByText('Replied').first()).toBeVisible();
    await expect(authedPage.getByText('New').first()).toBeVisible();
    await expect(authedPage.getByText('Pending').first()).toBeVisible();
  });

  test('search conversations input is available', async ({ authedPage }) => {
    await authedPage.goto('/sms-inbox');
    await authedPage.waitForLoadState('networkidle');

    // Actual placeholder: "Search by name, phone, campaign, ad..."
    const searchInput = authedPage.getByPlaceholder(/search/i).first();
    await expect(searchInput).toBeVisible({ timeout: 5000 });

    await searchInput.fill('test search');
    await expect(searchInput).toHaveValue('test search');
  });

  test('refresh button is available', async ({ authedPage }) => {
    await authedPage.goto('/sms-inbox');
    await authedPage.waitForLoadState('networkidle');

    // Should have a refresh mechanism (button with svg icon)
    const refreshButton = authedPage.getByRole('button').filter({
      has: authedPage.locator('svg'),
    });
    expect(await refreshButton.count()).toBeGreaterThan(0);
  });

  test('no horizontal overflow on mobile', async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto('/sms-inbox');
    await authedPage.waitForLoadState('networkidle');

    const scrollWidth = await authedPage.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await authedPage.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});
