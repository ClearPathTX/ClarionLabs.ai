/**
 * Verifies that data tables are properly wrapped for horizontal scrolling
 * on smaller viewports, rather than breaking the page layout.
 */
import { test, expect } from '../../fixtures/auth.fixture';

const pagesWithTables = [
  { name: 'Dashboard', path: '/dashboard' },
  { name: 'CRM', path: '/crm' },
  { name: 'Meta Dashboard', path: '/meta-dashboard' },
  { name: 'Activity', path: '/activity' },
];

for (const { name, path } of pagesWithTables) {
  test(`tables on ${name} are scrollable when wider than viewport`, async ({ authedPage, isMobile }) => {
    test.skip(!isMobile, 'Mobile-only test — tables are already full width on desktop');

    await authedPage.goto(path);
    await authedPage.waitForLoadState('networkidle');

    const tables = authedPage.locator('table');
    const tableCount = await tables.count();

    for (let i = 0; i < tableCount; i++) {
      const table = tables.nth(i);
      if (!(await table.isVisible())) continue;

      // Check that the table or a scrollable ancestor handles overflow
      const isScrollable = await table.evaluate((el) => {
        let current: HTMLElement | null = el.parentElement;
        while (current && current !== document.body) {
          const style = window.getComputedStyle(current);
          if (
            style.overflowX === 'auto' ||
            style.overflowX === 'scroll' ||
            style.overflow === 'auto' ||
            style.overflow === 'scroll'
          ) {
            return true;
          }
          current = current.parentElement;
        }
        return false;
      });

      // Either the table fits within the viewport, or it has a scrollable wrapper
      const tableBox = await table.boundingBox();
      const viewportWidth = authedPage.viewportSize()?.width ?? 0;

      if (tableBox && tableBox.width > viewportWidth) {
        expect(
          isScrollable,
          `Table ${i} on ${name} is wider than viewport (${Math.round(tableBox.width)}px > ${viewportWidth}px) but has no scrollable wrapper`
        ).toBe(true);
      }
    }
  });
}
