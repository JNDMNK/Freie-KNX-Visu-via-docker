import { expect, test } from '@playwright/test';

const password = 'ein langer Testsatz';

test('first start: create admin, sign out, sign in again', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Willkommen' })).toBeVisible();
  await page.getByLabel('Benutzername').fill('Jan');
  await page.getByLabel('Passwort', { exact: true }).fill(password);
  await page.getByLabel('Passwort wiederholen').fill(password);
  await page.getByRole('button', { name: 'Konto anlegen' }).click();
  await expect(page.getByRole('heading', { name: 'Hallo Jan' })).toBeVisible();

  await page.getByRole('button', { name: 'Abmelden' }).click();
  await page.getByLabel('Benutzername').fill('jan');
  await page.getByLabel('Passwort').fill('falsch');
  await page.getByRole('button', { name: 'Anmelden' }).click();
  await expect(page.getByRole('alert')).toContainText('falsch');
  await page.getByLabel('Passwort').fill(password);
  await page.getByRole('button', { name: 'Anmelden' }).click();
  await expect(page.getByRole('heading', { name: 'Hallo Jan' })).toBeVisible();

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Hallo Jan' })).toBeVisible();
});
