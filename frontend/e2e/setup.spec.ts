import { expect, test } from '@playwright/test';
import { password } from './session';

test('first start: create admin, sign out, sign in again', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Willkommen' })).toBeVisible();
  await page.getByLabel('Benutzername').fill('Jan');
  await page.getByLabel('Passwort', { exact: true }).fill(password);
  await page.getByLabel('Passwort wiederholen').fill(password);
  await page.getByRole('button', { name: 'Konto anlegen' }).click();

  // The assistant shows what to do next, and stays in sight on the way.
  const steps = page.getByRole('region', { name: 'Einrichtung' });
  await expect(steps.getByRole('listitem').filter({ hasText: 'erledigt' })).toHaveCount(1);
  await steps.getByRole('listitem').filter({ hasText: 'KNX verbinden' }).getByRole('link').click();
  await expect(page.getByRole('region', { name: 'KNX-Verbindung' })).toBeVisible();
  await expect(page.getByText('nächster Schritt: KNX verbinden')).toBeVisible();
  await page.getByRole('link', { name: 'Zur Ansicht' }).click();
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
