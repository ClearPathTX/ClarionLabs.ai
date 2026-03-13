/**
 * Verifies touch-friendly interaction targets on mobile viewports.
 * Only meaningful on mobile projects (iPhone, Android).
 */
import { test, expect } from '../../fixtures/auth.fixture';

const pagesToTest = [
  { name: 'Home', path: '/home' },
  { name: 'Dashboard', path: '/dashboard' },
  { name: 'CRM', path: '/crm' },
  { name: 'Auto Dialer', path: '/auto-dialer' },
];

// Minimum touch target size per WCAG 2.5.8 (relaxed to 32px for icon buttons)
const MIN_TOUCH_SIZE = 32;

for (const { name, path } of pagesToTest) {
  test(`buttons meet minimum touch target size on ${name}`, async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto(path);
    await authedPage.waitForLoadState('networkidle');

    const buttons = await authedPage.locator('button:visible, a[role="button"]:visible').all();

    let checkedCount = 0;
    for (const button of buttons) {
      const box = await button.boundingBox();
      if (box && box.width > 0 && box.height > 0) {
        expect(
          box.width >= MIN_TOUCH_SIZE || box.height >= MIN_TOUCH_SIZE,
          `Button at (${Math.round(box.x)}, ${Math.round(box.y)}) is ${Math.round(box.width)}x${Math.round(box.height)}px — below ${MIN_TOUCH_SIZE}px minimum`
        ).toBe(true);
        checkedCount++;
      }
    }

    // Ensure we actually checked some buttons
    expect(checkedCount).toBeGreaterThan(0);
  });
}

test('navigation links are tap-friendly on mobile', async ({ authedPage, isMobile }) => {
  test.skip(!isMobile, 'Mobile-only test');

  await authedPage.goto('/home');
  await authedPage.waitForLoadState('networkidle');

  // Check that clickable cards/links have adequate tap areas
  const clickableElements = await authedPage.locator('a:visible, [role="link"]:visible, [onclick]:visible').all();

  for (const element of clickableElements) {
    const box = await element.boundingBox();
    if (box && box.width > 0 && box.height > 0) {
      expect(
        box.width >= MIN_TOUCH_SIZE && box.height >= MIN_TOUCH_SIZE,
        `Link at (${Math.round(box.x)}, ${Math.round(box.y)}) is ${Math.round(box.width)}x${Math.round(box.height)}px`
      ).toBe(true);
    }
  }
});
