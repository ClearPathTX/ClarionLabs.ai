import { test, expect } from '../../fixtures/auth.fixture';

test.describe('AI Analyst', () => {
  test('renders chat interface with input field', async ({ authedPage }) => {
    await authedPage.goto('/analyst');
    await authedPage.waitForLoadState('networkidle');

    // The exact placeholder from Analyst.tsx
    const input = authedPage.getByPlaceholder('Ask about campaigns, leads, calls, keywords...');
    await expect(input).toBeVisible({ timeout: 5000 });
  });

  test('displays suggestion chips for common queries', async ({ authedPage }) => {
    await authedPage.goto('/analyst');
    await authedPage.waitForLoadState('networkidle');

    // Analyst page should show at least one clickable suggestion chip
    // These help users discover what they can ask the AI
    const suggestions = [
      'How are all facilities doing this month?',
      'Which keywords are wasting money with no calls?',
      'What campaigns should I pause?',
      'Show me lead trends',
    ];

    let foundCount = 0;
    for (const suggestion of suggestions) {
      const chip = authedPage.getByText(suggestion);
      if (await chip.isVisible({ timeout: 1000 }).catch(() => false)) {
        foundCount++;
      }
    }

    expect(foundCount, 'Analyst page should display at least one suggestion chip for user guidance').toBeGreaterThan(0);
  });

  test('chat input accepts and retains text', async ({ authedPage }) => {
    await authedPage.goto('/analyst');
    await authedPage.waitForLoadState('networkidle');

    const input = authedPage.getByPlaceholder('Ask about campaigns, leads, calls, keywords...');
    await input.fill('What are my top performing campaigns?');
    await expect(input).toHaveValue('What are my top performing campaigns?');
  });

  test('chat area uses full width on mobile', async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test');

    await authedPage.goto('/analyst');
    await authedPage.waitForLoadState('networkidle');

    // Input should be visible and usable on mobile
    const input = authedPage.getByPlaceholder('Ask about campaigns, leads, calls, keywords...');
    await expect(input).toBeVisible({ timeout: 5000 });

    // Input field should span most of the viewport width
    const box = await input.boundingBox();
    const viewport = authedPage.viewportSize();
    if (box && viewport) {
      expect(box.width).toBeGreaterThan(viewport.width * 0.6);
    }

    // No horizontal scroll
    const scrollWidth = await authedPage.evaluate(() => document.documentElement.scrollWidth);
    const clientWidth = await authedPage.evaluate(() => document.documentElement.clientWidth);
    expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  });
});
