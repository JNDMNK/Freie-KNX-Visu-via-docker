import { expect, test } from '@playwright/test';
import { expectNoSidewaysScrolling, signIn } from './session';

test('takes a lamp over from Home Assistant and switches it', async ({ page }) => {
  await signIn(page, 'verwaltung/homeAssistant');
  const connection = page.getByRole('region', { name: 'Home Assistant' });
  await connection.getByLabel(/^Adresse/).fill('http://127.0.0.1:18123');
  await connection.getByLabel(/^Zugangsschlüssel/).fill('falsch');
  await connection.getByRole('button', { name: 'Verbindung testen' }).click();
  await expect(connection.getByRole('alert')).toContainText('lehnt den Zugangsschlüssel ab');
  await connection.getByLabel(/^Zugangsschlüssel/).fill('geheimer-schluessel');
  await connection.getByRole('button', { name: 'Speichern und verbinden' }).click();
  await expect(connection.locator('.connection.connected')).toBeVisible();

  const devices = page.getByRole('region', { name: 'Geräte auswählen' });
  await devices.getByRole('button', { name: 'Geräte laden' }).click();
  await devices.getByLabel('Stehlampe übernehmen').check();
  // The room comes from Home Assistant.
  await expect(devices.getByRole('listitem').filter({ hasText: 'Licht' })).toContainText('Küche');
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoSidewaysScrolling(page);
  await devices.getByRole('button', { name: '1 Gerät anlegen' }).click();
  await expect(devices.getByRole('status')).toContainText('1 Gerät angelegt');

  await page.goto('/#/raeume');
  await page.getByRole('main').getByRole('link', { name: /Küche/ }).first().click();
  const lamp = page.getByRole('main').getByRole('listitem').filter({ hasText: 'Stehlampe' });
  await expect(lamp).toContainText('Aus');
  await lamp.getByRole('button', { name: 'Stehlampe schalten' }).click();
  await expect(lamp).toContainText('Ein, 100 %');

  await page.goto('/#/verwaltung/homeAssistant');
  await connection.getByRole('button', { name: 'Trennen' }).click();
  await expect(connection.locator('.connection')).toHaveCount(0);
});
