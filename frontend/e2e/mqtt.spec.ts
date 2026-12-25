import { expect, test } from '@playwright/test';
import { expectNoSidewaysScrolling, row, signIn } from './session';

test('finds devices behind an MQTT broker and switches a lamp', async ({ page }) => {
  await signIn(page, 'verwaltung/mqtt');
  const connection = page.getByRole('region', { name: 'MQTT-Verbindung' });
  await connection.getByLabel(/^IP-Adresse/).fill('127.0.0.1');
  await connection.getByLabel('Port').fill('18830');
  await connection.getByLabel('Benutzername').fill('visu');
  await connection.getByLabel(/^Passwort/).fill('falsch');
  await connection.getByRole('button', { name: 'Verbindung testen' }).click();
  await expect(connection.getByRole('alert')).toContainText('lehnt die Anmeldung ab');
  await connection.getByLabel(/^Passwort/).fill('geheim');
  await connection.getByRole('button', { name: 'Speichern und verbinden' }).click();
  await expect(connection.locator('.connection.connected')).toBeVisible();

  const search = page.getByRole('region', { name: 'Geräte suchen' });
  await search.getByRole('button', { name: 'Suche starten' }).click();
  await search.getByLabel('Leselampe übernehmen').check({ timeout: 10_000 });
  await search.getByLabel('Raum').nth(2).selectOption('Küche');
  await search.getByRole('button', { name: '1 Gerät anlegen' }).click();
  await expect(search.getByRole('status')).toContainText('1 Gerät angelegt');

  const points = page.getByRole('region', { name: 'Datenpunkte' });
  await points.getByRole('button', { name: 'Datenpunkt anlegen' }).click();
  await points.getByLabel('Name', { exact: true }).fill('Balkon messen');
  await points.getByLabel(/^Thema/).fill('zigbee2mqtt/Balkon');
  await expect(points.getByText(/^Letzte Nachricht:/)).toContainText('"temperature": 7.5');
  await points.getByLabel(/^Feld/).fill('temperature');
  await points.getByLabel('Art des Wertes').selectOption('Zahl');
  await points.getByLabel('Einheit').fill('°C');
  await points.getByRole('button', { name: 'Speichern' }).click();
  await expect(row(page, 'Balkon messen')).toContainText('7,5 °C');
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoSidewaysScrolling(page);

  await page.goto('/#/raeume');
  await page.getByRole('main').getByRole('link', { name: /Küche/ }).first().click();
  const lamp = page.getByRole('main').getByRole('listitem').filter({ hasText: 'Leselampe' });
  await expect(lamp).toContainText('Aus');
  await lamp.getByRole('button', { name: 'Leselampe schalten' }).click();
  await expect(lamp).toContainText('Ein, 50 %');

  await page.goto('/#/verwaltung/mqtt');
  await connection.getByRole('button', { name: 'Trennen' }).click();
  await expect(connection.locator('.connection')).toHaveCount(0);
});
