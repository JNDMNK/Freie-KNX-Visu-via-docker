import { execFileSync } from 'node:child_process';
import { resolve } from 'node:path';
import { expect, type Page, test } from '@playwright/test';
import { expectNoSidewaysScrolling, row, signIn } from './session';

const card = (page: Page, name: string) => page.getByRole('region', { name });

async function addDatapoint(page: Page, name: string, address: string, dpt: string, kind: string) {
  const datapoints = card(page, 'Datenpunkte');
  await datapoints.getByRole('button', { name: 'Datenpunkt anlegen' }).click();
  await datapoints.getByLabel('Name', { exact: true }).fill(name);
  await datapoints.getByLabel('Gruppenadresse').fill(address);
  await datapoints.getByLabel('Datenpunkttyp').fill(dpt);
  await datapoints.getByLabel('Verwendung').selectOption(kind);
  await datapoints.getByRole('button', { name: 'Speichern' }).click();
  await expect(row(page, name)).toBeVisible();
}

function sampleProject(target: string, password: string) {
  const importer = resolve('../importer');
  execFileSync(`${importer}/.venv/bin/python`, [`${importer}/tests/sample.py`, target, password]);
  return target;
}

test('sets up a KNX connection and switches a light', async ({ page }) => {
  await signIn(page, 'verwaltung/knx');
  const connection = card(page, 'KNX-Verbindung');
  await connection.getByLabel('IP-Adresse des KNX-Geräts').fill('127.0.0.1');
  await connection.getByLabel('Port').fill('36799');
  await connection.getByRole('button', { name: 'Verbindung testen' }).click();
  await expect(connection.getByRole('alert')).toContainText('antwortet nicht');

  await connection.getByLabel('Port').fill('36710');
  await connection.getByRole('button', { name: 'Verbindung testen' }).click();
  await expect(connection.getByRole('status')).toContainText('Verbindung erfolgreich');
  await connection.getByRole('button', { name: 'Speichern und verbinden' }).click();
  await expect(connection.locator('.connection.connected')).toBeVisible();

  await addDatapoint(page, 'Licht schalten', '1/0/1', '1.001', 'command');
  await addDatapoint(page, 'Licht Status', '1/4/1', '1.001', 'status');
  await addDatapoint(page, 'Außen', '3/1/1', '9.001', 'status');
  await expect(row(page, 'Außen')).toContainText('21,5 °C');
  await expect(row(page, 'Licht Status')).toContainText('Aus');

  const monitor = card(page, 'Busmonitor');
  await monitor.getByRole('button', { name: 'Starten' }).click();
  await row(page, 'Licht schalten').getByRole('button', { name: 'Ein' }).click();
  await expect(row(page, 'Licht Status')).toContainText('Ein');
  await expect(
    monitor.getByRole('row').filter({ hasText: '1/0/1' }).filter({ hasText: 'Schreiben' }),
  ).toContainText('KNX-Visu');

  await page.setViewportSize({ width: 390, height: 844 });
  await expectNoSidewaysScrolling(page);
  await connection.getByRole('button', { name: 'Trennen' }).click();
  await expect(connection.locator('.connection')).toHaveCount(0);
});

test('imports a protected ETS project after a preview', async ({ page }, testInfo) => {
  await signIn(page, 'verwaltung/knx');
  const upload = card(page, 'ETS-Projekt importieren');
  await upload
    .getByLabel('Datei')
    .setInputFiles(sampleProject(testInfo.outputPath('haus.knxproj'), 'geheim'));
  await upload.getByRole('button', { name: 'Datei prüfen' }).click();
  await expect(upload.getByRole('alert')).toContainText('Projektpasswort');
  await upload.getByLabel('Projektpasswort').fill('geheim');
  await upload.getByRole('button', { name: 'Datei prüfen' }).click();
  await expect(upload).toContainText('Musterhaus');
  await upload.getByText('Gebäudestruktur').click();
  await expect(upload).toContainText('Haus / EG / Küche');
  await upload.getByRole('button', { name: 'Übernehmen' }).click();
  await expect(upload).toContainText('Zuletzt importiert: haus.knxproj');

  // The type that is missing in the project can be added.
  const datapoints = card(page, 'Datenpunkte');
  await datapoints.getByText('Adressen ohne nutzbaren Datenpunkttyp').click();
  await datapoints.getByRole('button', { name: /Ohne Typ/ }).click();
  await datapoints.getByLabel('Datenpunkttyp').fill('5.001');
  await datapoints.getByRole('button', { name: 'Speichern' }).click();
  await expect(datapoints.getByRole('button', { name: '3/1/2 · 5.001' })).toBeVisible();
  await expect(datapoints.getByText('Adressen ohne nutzbaren Datenpunkttyp')).toContainText('1');
});
