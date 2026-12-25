import { expect, type Page, test } from '@playwright/test';
import { expectNoSidewaysScrolling, password, signIn } from './session';

const tile = (page: Page, name: string) =>
  page.getByRole('main').getByRole('listitem').filter({ hasText: name }).first();

async function open(page: Page, room: RegExp, device: string) {
  await page.goto('/#/raeume');
  await page.getByRole('main').getByRole('link', { name: room }).click();
  await tile(page, device).locator('.tile-text').click();
  return page.getByRole('dialog', { name: device });
}

test('changes colors, and the heating with several taps at once', async ({ page }) => {
  await signIn(page, '');
  const strip = await open(page, /Küche/, 'LED Band');
  await strip.getByRole('button', { name: 'Blau' }).click();
  await expect(strip.getByRole('button', { name: 'Blau' })).toHaveAttribute('aria-pressed', 'true');
  const hue = strip.getByLabel('Farbton');
  await expect(hue).toHaveValue('240');
  await hue.focus();
  await hue.press('Home');
  await expect(strip.getByRole('button', { name: 'Rot' })).toHaveAttribute('aria-pressed', 'true');
  await expect(strip.getByRole('status')).toHaveText('Ein, 100 %');

  const heating = await open(page, /Wohnzimmer/, 'Heizung');
  await heating.getByRole('button', { name: 'Nacht' }).click();
  await expect(heating.getByRole('status')).toContainText('Soll 17,5 °C');
  const warmer = heating.getByRole('button', { name: 'Wärmer' });
  for (let tap = 0; tap < 3; tap++) await warmer.click();
  await expect(heating.getByRole('status')).toContainText('Soll 19 °C');
});

test('scenes get their own page, and the log knows who started one', async ({ page }) => {
  await signIn(page, 'verwaltung/raeume');
  const devices = page.getByRole('region', { name: 'Geräte', exact: true });
  await devices.getByRole('button', { name: 'Gerät anlegen' }).click();
  await devices.getByLabel('Name', { exact: true }).fill('Kochen');
  await devices.getByLabel(/^Art/).selectOption('Szene');
  await devices.getByLabel(/^Szene(?!nn)/).fill('Haus: Szenen (house/scene)');
  await devices.getByLabel(/^Szenennummer/).fill('2');
  await devices.getByRole('button', { name: 'Speichern' }).click();
  await expect(devices.getByRole('button', { name: 'Kochen Szene' })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto('/#/');
  await page
    .getByRole('navigation', { name: 'Menü' })
    .getByRole('link', { name: 'Szenen' })
    .click();
  await expectNoSidewaysScrolling(page);
  await page.getByRole('button', { name: 'Kochen starten' }).click();
  await expect(tile(page, 'Kochen')).toContainText('Befehl gesendet');
  const strip = await open(page, /Küche/, 'LED Band');
  await expect(strip.getByRole('button', { name: 'Weiß', exact: true })).toBeVisible();
  await expect(strip.getByLabel('Weißanteil')).toHaveValue('100');

  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/#/verwaltung/protokoll');
  const row = page.getByRole('row').filter({ hasText: 'Kochen' });
  await expect(row).toContainText('Jan');
  await expect(row).toContainText('Szene 2');
  await expect(row).toContainText('Gesendet');
});

test('a schedule follows the sun and can be tried out', async ({ page }) => {
  await signIn(page, 'verwaltung/zeit');
  const schedules = page.getByRole('region', { name: 'Zeitschaltuhren' });
  const place = page.getByRole('region', { name: 'Zeitzone und Standort' });
  await expect(place.getByLabel(/^Zeitzone/)).toHaveValue('Europe/Berlin');
  await place.getByLabel(/^Standort/).fill('52.5200, 13.4050');
  await place.getByRole('button', { name: 'Speichern' }).click();
  await expect(place).toContainText('Sonne heute');

  await schedules.getByRole('button', { name: 'Zeitschaltuhr anlegen' }).click();
  await schedules.getByLabel('Name').fill('Jalousie abends');
  await schedules.getByLabel('Auslöser').selectOption('Sonnenuntergang');
  await schedules.getByLabel(/^Verschiebung/).fill('15');
  await schedules.getByLabel(/^Spätestens/).fill('21:30');
  await schedules.getByRole('button', { name: 'Sonntag' }).click();
  await schedules.getByLabel('Gerät hinzufügen').selectOption('Jalousie');
  await schedules.getByRole('combobox', { name: /^Jalousie/ }).selectOption('Position');
  await schedules.getByRole('spinbutton', { name: /^Jalousie/ }).fill('80');
  await page.setViewportSize({ width: 390, height: 800 });
  await expectNoSidewaysScrolling(page);
  await schedules.getByRole('button', { name: 'Speichern' }).click();

  const entry = schedules.getByRole('listitem');
  await expect(entry).toContainText('15 Minuten nach Sonnenuntergang, spätestens 21:30 Uhr');
  await expect(entry).toContainText('Jalousie: Position 80 %');
  await expect(entry).toContainText('Nächstes Mal');
  await expectNoSidewaysScrolling(page);
  await entry.getByRole('button', { name: 'Jalousie abends jetzt ausführen' }).click();
  await expect(schedules.getByRole('status')).toContainText('Alle Befehle gesendet');
  await entry.getByLabel('Jalousie abends eingeschaltet').click();
  await expect(entry).toContainText('Ausgeschaltet');

  await page.goto('/#/verwaltung/protokoll');
  await expect(
    page.getByRole('row').filter({ hasText: 'Zeitschaltuhr Jalousie abends' }),
  ).toContainText('80 %');
});

test('shows what a device measured', async ({ page }) => {
  await signIn(page, '');
  const heating = await open(page, /Wohnzimmer/, 'Heizung');
  await expect(heating.getByText(/^Noch keine Werte/)).toBeVisible();

  // Recording takes too long for a test, so only the answer is made up.
  await page.route('**/history?*', (route) => {
    const start = Date.parse('2026-12-24T23:00:00Z');
    const at = (minute: number) => new Date(start + minute * 60_000).toISOString();
    return route.fulfill({
      json: {
        day: '2026-12-25',
        counted: false,
        unit: '°C',
        start: at(0),
        end: at(24 * 60),
        step: 10,
        moments: [0, 10, 20].map((minute) => ({
          at: at(minute),
          value: 20 + minute / 10,
          low: 20,
          high: 22,
        })),
        since: at(-60),
      },
    });
  });
  await heating.getByRole('button', { name: 'Woche' }).click();
  await heating.getByRole('button', { name: 'Tag', exact: true }).click();
  await expect(heating.getByText('Freitag, 25. Dezember 2026')).toBeVisible();
  await expect(heating.getByText(/Durchschnitt 21 °C/)).toBeVisible();
  const choose = heating.getByLabel('Zeitpunkt im Diagramm');
  await choose.focus();
  await choose.press('ArrowLeft');
  await expect(choose).toHaveAttribute('aria-valuetext', '00:10: 21 °C (20 °C bis 22 °C)');
  await heating.getByText('Als Tabelle').click();
  await expect(heating.getByRole('row')).toHaveCount(4);
  await page.setViewportSize({ width: 390, height: 800 });
  await expectNoSidewaysScrolling(page);
});

test('brings an earlier state back from a file', async ({ page }) => {
  await signIn(page, 'verwaltung/sicherung');
  const create = page.getByRole('region', { name: 'Sicherung herunterladen' });
  await create.getByLabel(/^Passwort der Sicherungsdatei/).fill('sicher genug');
  await create.getByLabel('Passwort der Datei wiederholen').fill('sicher genug');
  await create.getByLabel('Dein Anmeldepasswort').fill(password);
  const waiting = page.waitForEvent('download');
  await create.getByRole('button', { name: 'Sicherung erstellen' }).click();
  const download = await waiting;
  expect(download.suggestedFilename()).toMatch(/^knx-visu-.*\.knxvisu$/);

  await page.goto('/#/verwaltung/raeume');
  const rooms = page.getByRole('region', { name: 'Räume', exact: true });
  await rooms.getByRole('button', { name: 'Raum anlegen' }).click();
  await rooms.getByLabel('Name').fill('Versehen');
  await rooms.getByRole('button', { name: 'Speichern' }).click();
  await expect(rooms.getByRole('button', { name: 'Versehen', exact: true })).toBeVisible();

  await page.goto('/#/verwaltung/sicherung');
  const restore = page.getByRole('region', { name: 'Wiederherstellen' });
  await restore.getByLabel('Datei (.knxvisu)').setInputFiles(await download.path());
  await restore.getByLabel(/^Passwort der Sicherungsdatei/).fill('falsch');
  await restore.getByLabel('Dein Anmeldepasswort').fill(password);
  await restore.getByRole('button', { name: 'Wiederherstellen' }).click();
  await expect(restore.getByRole('alert')).toContainText('Passwort der Datei');
  await restore.getByLabel(/^Passwort der Sicherungsdatei/).fill('sicher genug');
  await restore.getByRole('button', { name: 'Wiederherstellen' }).click();

  await expect(page.getByRole('heading', { name: 'Anmelden' })).toBeVisible();
  await signIn(page, 'verwaltung/raeume');
  await expect(rooms.getByRole('button', { name: 'Küche', exact: true })).toBeVisible();
  await expect(rooms.getByRole('button', { name: 'Versehen', exact: true })).toHaveCount(0);
});

test('a wall panel offers scenes, colors and the heating', async ({ page, browser }) => {
  await signIn(page, '');
  await expect(page.getByRole('heading', { name: 'Hallo Jan' })).toBeVisible();
  const headers = { 'X-KNX-Visu': '1' };
  const { devices } = await (await page.request.get('/api/home')).json();
  const post = async (path: string, data: object) =>
    (await page.request.post(`/api/admin/${path}`, { headers, data })).json();
  const view = await post('views', {
    name: 'Alles',
    devices_shown: devices.map((device: { id: number }) => device.id),
  });
  const { key } = await post('panels', { name: 'Diele', view_id: view.id, operate: true });

  const context = await browser.newContext({
    viewport: { width: 480, height: 800 },
    hasTouch: true,
  });
  const panel = await context.newPage();
  const errors: string[] = [];
  panel.on('pageerror', (error) => errors.push(error.message));
  await panel.goto(`/panel/p/${key}/szenen`);
  const scene = panel.locator('.tile').filter({ hasText: 'Kochen' });
  await scene.locator('.icon').tap();
  await expect(scene.locator('.note')).toHaveText('Gesendet');
  await expectNoSidewaysScrolling(panel);

  const find = (name: string) => devices.find((device: { name: string }) => device.name === name);
  await panel.goto(`/panel/p/${key}/geraet/${find('LED Band').id}`);
  await panel.getByText('Blau').tap();
  await expect(panel.locator('.here')).toHaveText('Blau');
  await expectNoSidewaysScrolling(panel);

  await panel.goto(`/panel/p/${key}/geraet/${find('Heizung').id}`);
  await panel.getByText('Komfort').tap();
  await expect(panel.locator('.setpoint-value')).toHaveText('21,5 °C');
  for (let tap = 0; tap < 3; tap++) await panel.locator('[data-step="0.5"]').tap();
  await expect(panel.locator('.setpoint-value')).toHaveText('23 °C');
  await expect(panel.locator('.big .value')).toContainText('Soll 23 °C');
  await expect(panel.locator('.here')).toHaveText('Komfort');
  expect(errors).toEqual([]);
  await context.close();
});
