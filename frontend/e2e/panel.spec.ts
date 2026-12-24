import { expect, test } from '@playwright/test';

test('panel test page passes and reports to the admin', async ({ page, viewport }) => {
  const size = `${viewport?.width} x ${viewport?.height} px`;
  await page.goto('/panel/test');
  await page.getByText('Bitte hier tippen').tap();
  await expect(page.locator('#summary')).toHaveText('OK: alle Prüfungen bestanden');
  await expect(page.locator('#results')).toContainText(size);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);

  await page.waitForResponse('**/panel/test/report');
  await page.goto('/');
  await page.getByLabel('Benutzername').fill('Jan');
  await page.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Anmelden' }).click();
  const newest = page.locator('details').first();
  await expect(newest).toContainText('OK: alle Prüfungen bestanden');
  await newest.locator('summary').click();
  await expect(newest).toContainText(size);
});
