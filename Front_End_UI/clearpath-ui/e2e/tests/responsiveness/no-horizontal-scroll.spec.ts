/**
 * Verifies no horizontal overflow/scroll on every major page.
 * Runs across ALL browser/viewport projects automatically.
 */
import { test, expect } from '../../fixtures/auth.fixture';

const pages = [
  { name: 'Home', path: '/home' },
  { name: 'Dashboard', path: '/dashboard' },
  { name: 'CRM', path: '/crm' },
  { name: 'CRM Dashboard', path: '/crm/dashboard' },
  { name: 'Analyst', path: '/analyst' },
  { name: 'Auto Dialer', path: '/auto-dialer' },
  { name: 'Meta Dashboard', path: '/meta-dashboard' },
  { name: 'SMS Inbox', path: '/sms-inbox' },
  { name: 'Messages', path: '/messages' },
  { name: 'Activity', path: '/activity' },
  { name: 'Settings', path: '/settings' },
];

// Pages with aggressive polling that prevent networkidle from settling
const pollingPages = new Set(['/auto-dialer', '/activity']);

for (const { name, path } of pages) {
  test(`no horizontal scroll on ${name} (${path})`, async ({ authedPage }) => {
    await authedPage.goto(path);
    if (pollingPages.has(path)) {
      await authedPage.waitForLoadState('domcontentloaded');
      await authedPage.waitForTimeout(2000);
    } else {
      await authedPage.waitForLoadState('networkidle');
    }

    // Allow a 1px tolerance for sub-pixel rendering differences
    const hasHorizontalScroll = await authedPage.evaluate(() => {
      return document.documentElement.scrollWidth > document.documentElement.clientWidth + 1;
    });

    expect(hasHorizontalScroll).toBe(false);
  });
}
