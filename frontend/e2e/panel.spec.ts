import { expect, test } from '@playwright/test';
import { expectNoSidewaysScrolling, signIn } from './session';

test('panel test page passes and reports to the admin', async ({ page, viewport }) => {
  const size = `${viewport?.width} x ${viewport?.height} px`;
  await page.goto('/panel/test');
  await page.getByText('Bitte hier tippen').tap();
  await expect(page.locator('#summary')).toHaveText('OK: alle Prüfungen bestanden');
  await expect(page.locator('#results')).toContainText(size);
  await expectNoSidewaysScrolling(page);

  await page.waitForResponse('**/panel/test/report');
  await signIn(page, 'verwaltung/system');
  const newest = page.locator('details').first();
  await expect(newest).toContainText('OK: alle Prüfungen bestanden');
  await newest.locator('summary').click();
  await expect(newest).toContainText(size);
});
