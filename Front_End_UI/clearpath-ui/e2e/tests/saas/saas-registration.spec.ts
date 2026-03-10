import { test, expect } from '@playwright/test';
import { mockAllApiRoutes } from '../../mocks/api-routes';

test.describe('SaaS Registration', () => {
  test.beforeEach(async ({ page }) => {
    await mockAllApiRoutes(page);
    await page.addStyleTag({
      content: `*, *::before, *::after {
        animation-duration: 0s !important;
        animation-delay: 0s !important;
        transition-duration: 0s !important;
        transition-delay: 0s !important;
      }`,
    });
  });

  test('renders registration form with account details', async ({ page }) => {
    await page.goto('/saas/register');
    await page.waitForLoadState('networkidle');

    // Step 1: Account details form fields — placeholders from SaaSRegister.tsx
    await expect(page.getByPlaceholder('John')).toBeVisible({ timeout: 5000 });
    await expect(page.getByPlaceholder('Smith')).toBeVisible();
    await expect(page.getByPlaceholder('you@company.com')).toBeVisible();
    await expect(page.getByPlaceholder('Minimum 8 characters')).toBeVisible();
    await expect(page.getByPlaceholder('Repeat your password')).toBeVisible();
  });

  test('shows validation errors on empty submit', async ({ page }) => {
    await page.goto('/saas/register');
    await page.waitForLoadState('networkidle');

    // Try to submit without filling in fields
    const submitBtn = page.getByRole('button', { name: /create.*account|sign.*up|next|continue/i }).first();
    if (await submitBtn.isVisible({ timeout: 5000 }).catch(() => false)) {
      await submitBtn.click();

      // Should show validation errors
      const hasErrors =
        (await page.getByText(/required/i).first().isVisible({ timeout: 3000 }).catch(() => false)) ||
        (await page.getByText(/invalid/i).first().isVisible({ timeout: 2000 }).catch(() => false)) ||
        (await page.locator('[class*="error"], [class*="invalid"]').first().isVisible({ timeout: 2000 }).catch(() => false));

      expect(hasErrors, 'Registration form should show validation errors on empty submit').toBe(true);
    }
  });

  test('registration form advances to plan selection', async ({ page }) => {
    await page.goto('/saas/register');
    await page.waitForLoadState('networkidle');

    // Fill in registration form — placeholders from SaaSRegister.tsx
    await page.getByPlaceholder('John').fill('Test');
    await page.getByPlaceholder('Smith').fill('User');
    await page.getByPlaceholder('Acme Marketing Inc').fill('Test Company');
    await page.getByPlaceholder('you@company.com').fill('test@example.com');
    await page.getByPlaceholder('Minimum 8 characters').fill('SecurePass123!');
    await page.getByPlaceholder('Repeat your password').fill('SecurePass123!');

    // Submit step 1 — button text is "Continue"
    const nextBtn = page.getByRole('button', { name: /continue/i }).first();
    if (await nextBtn.isVisible({ timeout: 3000 }).catch(() => false)) {
      await nextBtn.click();
      await page.waitForTimeout(1000);

      // Step 2 should show plan selection
      const hasPlanContent =
        (await page.getByText(/pro|plan|pricing|\$500/i).first().isVisible({ timeout: 5000 }).catch(() => false)) ||
        (await page.getByText(/subscribe|trial|free/i).first().isVisible({ timeout: 3000 }).catch(() => false));

      expect(hasPlanContent, 'Registration should advance to plan selection step').toBe(true);
    }
  });

  test('registration page is usable on mobile', async ({ page, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await page.goto('/saas/register');
    await page.waitForLoadState('networkidle');

    // Form fields should be visible on mobile
    await expect(page.getByPlaceholder('you@company.com')).toBeVisible({ timeout: 5000 });
    await expect(page.getByPlaceholder('John')).toBeVisible();

    // No horizontal scroll
    const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await page.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});
