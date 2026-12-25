import { expect, test } from '@playwright/test';
import { expectNoSidewaysScrolling, signIn } from './session';

test('shows values of an inverter and a register of a meter', async ({ page }) => {
  await signIn(page, 'verwaltung/modbus');
  const devices = page.getByRole('region', { name: 'Modbus-Geräte' });
  await devices.getByRole('button', { name: 'Gerät hinzufügen' }).click();
  await devices.getByLabel('Name').fill('Wechselrichter');
  await devices.getByLabel('IP-Adresse').fill('127.0.0.1');
  await devices.getByRole('button', { name: 'Verbindung testen' }).click();
  await expect(devices.getByRole('alert')).toContainText('ist kein Modbus erreichbar');
  await devices.getByLabel('Port').fill('15020');
  await devices.getByRole('button', { name: 'Verbindung testen' }).click();
  await expect(devices.getByRole('status')).toContainText('12 Werte gefunden');
  await devices.getByRole('button', { name: 'Speichern' }).click();
  await expect(devices.locator('.connection.connected')).toBeVisible();

  const values = page.getByRole('region', { name: 'Werte auswählen' });
  await values.getByRole('button', { name: 'Werte suchen' }).click();
  await values.getByLabel('Hausverbrauch übernehmen').check();
  const row = values.getByRole('listitem').filter({ has: page.getByLabel('Hausverbrauch über') });
  await row.getByLabel('Raum').selectOption({ label: 'Küche' });
  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoSidewaysScrolling(page);
  await values.getByRole('button', { name: '1 Gerät anlegen' }).click();
  await expect(values.getByRole('status')).toContainText('1 Gerät angelegt');

  const registers = page.getByRole('region', { name: 'Einzelne Register' });
  await registers.getByRole('button', { name: 'Register anlegen' }).click();
  await registers.getByText('Aus einer Adressenliste wählen').click();
  await registers.getByLabel(/^Adressenliste/).setInputFiles({
    name: 'DefaultList.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(
      'version,1,fileVersion,1\naddress,browsePath,length,type,scale,readOnly,comment\n19000,Messwerte/Spannung/L1,1,Float,,1,\n19050,Messwerte/Frequenz,1,Float,,1,\n',
    ),
  });
  await registers.getByRole('button', { name: /19050/ }).click();
  await registers.getByLabel('Einheit').fill('Hz');
  await registers.getByText('Weitere Einstellungen').click();
  await registers.getByLabel('Geräteadresse (Unit-ID)').fill('2');
  await expectNoSidewaysScrolling(page);
  await registers.getByRole('button', { name: 'Speichern' }).click();
  await expect(registers.getByRole('listitem').filter({ hasText: '50 Hz' })).toBeVisible({
    timeout: 10_000, // asked every five seconds
  });
  await expect(registers.getByRole('button', { name: 'Speichern' })).toHaveCount(0);

  await page.setViewportSize({ width: 1280, height: 1400 });

  await page.goto('/#/raeume');
  await page.getByRole('main').getByRole('link', { name: /Küche/ }).first().click();
  const house = page.getByRole('main').getByRole('listitem').filter({ hasText: 'Hausverbrauch' });
  await expect(house).toContainText('4.000 W');
});
