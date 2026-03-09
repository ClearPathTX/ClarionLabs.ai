import { test, expect } from '@playwright/test';
import { mockAllApiRoutes } from '../../mocks/api-routes';

test.describe('Login Page', () => {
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

  test('renders login form with all required elements', async ({ page }) => {
    await page.goto('/login');

    // Form inputs
    await expect(page.getByPlaceholder('you@example.com')).toBeVisible();
    await expect(page.getByPlaceholder('Enter your password')).toBeVisible();

    // Submit button
    await expect(page.getByRole('button', { name: 'Access Platform' })).toBeVisible();

    // Branding
    await expect(page.getByText('ClarionLabs.AI')).toBeVisible();
    await expect(page.getByText('Next-Gen Marketing Intelligence')).toBeVisible();

    // Remember me checkbox
    await expect(page.getByText('Remember me')).toBeVisible();

    // Forgot password link
    await expect(page.getByText('Forgot password?')).toBeVisible();

    // Sign up button
    await expect(page.getByRole('button', { name: 'Sign Up for ClarionLabs' })).toBeVisible();
  });

  test('shows validation errors when submitting empty form', async ({ page }) => {
    await page.goto('/login');

    await page.getByRole('button', { name: 'Access Platform' }).click();

    await expect(page.getByText('Email is required')).toBeVisible();
    await expect(page.getByText('Password is required')).toBeVisible();
  });

  test('successful login shows splash then navigates to home', async ({ page }) => {
    await page.goto('/login');

    await page.getByPlaceholder('you@example.com').fill('admin@clearpathtx.com');
    await page.getByPlaceholder('Enter your password').fill('password123');
    await page.getByRole('button', { name: 'Access Platform' }).click();

    // Login.tsx uses setTimeout(navigate, 2500) for splash animation — JS timer, not CSS
    await expect(page).toHaveURL(/\/home/, { timeout: 15000 });
  });

  test('shows API error message on failed login', async ({ page }) => {
    // Override login to return 401
    await page.route('**/auth/login', (route) =>
      route.fulfill({
        status: 401,
        json: { detail: 'Invalid credentials' },
      })
    );

    await page.goto('/login');
    await page.getByPlaceholder('you@example.com').fill('bad@example.com');
    await page.getByPlaceholder('Enter your password').fill('wrong');
    await page.getByRole('button', { name: 'Access Platform' }).click();

    await expect(page.getByText('Invalid credentials')).toBeVisible({ timeout: 5000 });
  });

  test('forgot password modal opens and contains form', async ({ page }) => {
    await page.goto('/login');

    await page.getByText('Forgot password?').click();

    // Modal should appear with its heading and form elements
    await expect(page.getByRole('heading', { name: 'Reset Password' })).toBeVisible({ timeout: 3000 });
    await expect(page.getByText("Enter your email address and we'll send you a link to reset your password.")).toBeVisible();

    // NOTE: getByLabel('Email Address') fails because the Input component's label
    // has htmlFor={props.id || props.name} but ForgotPasswordModal doesn't pass
    // id or name to the Input, so the <label for="undefined"> doesn't link to the
    // <input>. This is a real accessibility bug — using placeholder as workaround.
    await expect(page.getByPlaceholder('you@example.com').nth(1)).toBeVisible();

    await expect(page.getByRole('button', { name: 'Send Reset Link' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Cancel' })).toBeVisible();
  });

  test('sign up button navigates to SaaS registration', async ({ page }) => {
    await page.goto('/login');

    await page.getByRole('button', { name: 'Sign Up for ClarionLabs' }).click();

    await expect(page).toHaveURL(/\/saas\/register/, { timeout: 3000 });
  });

  test('login page is fully usable on mobile', async ({ page, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await page.goto('/login');

    // All form elements must be visible and interactable on small screens
    await expect(page.getByPlaceholder('you@example.com')).toBeVisible();
    await expect(page.getByPlaceholder('Enter your password')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Access Platform' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sign Up for ClarionLabs' })).toBeVisible();

    // No horizontal scroll
    const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await page.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});
