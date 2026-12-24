import { expect, type Page, test } from '@playwright/test';
import { expectNoSidewaysScrolling, signIn } from './session';

const tile = (page: Page, name: string) =>
  page.getByRole('main').getByRole('listitem').filter({ hasText: name });

test('sets up rooms from suggestions and operates them', async ({ page, browser }) => {
  await signIn(page, 'verwaltung/simulator');
  const simulator = page.getByLabel('Simulator einschalten');
  await expect(simulator).toBeVisible();
  if (!(await simulator.isChecked())) await simulator.click();
  await expect(page.getByRole('status')).toContainText('Verbunden');

  await page.getByRole('link', { name: 'Räume und Geräte' }).click();
  const rooms = page.getByRole('region', { name: 'Räume', exact: true });
  for (const name of ['Küche', 'Wohnzimmer']) {
    await rooms.getByRole('button', { name: 'Raum anlegen' }).click();
    await rooms.getByLabel('Name').fill(name);
    await rooms.getByRole('button', { name: 'Speichern' }).click();
    await expect(rooms.getByRole('button', { name, exact: true })).toBeVisible();
  }
  const suggestions = page.getByRole('region', { name: 'Gerätevorschläge' });
  await suggestions.getByRole('button', { name: 'Vorschläge suchen' }).click();
  await expect(suggestions.getByLabel('Name').first()).toHaveValue('Deckenlicht');
  await suggestions.getByRole('button', { name: /Geräte anlegen/ }).click();
  await expect(suggestions).toContainText('Keine weiteren Vorschläge');

  // The start page and a room, on a second screen without reloading.
  const second = await (await browser.newContext()).newPage();
  await signIn(second, '');
  await page.getByRole('link', { name: 'Räume', exact: true }).click();
  await page.getByRole('link', { name: /Küche/ }).click();
  await expect(page.getByRole('heading', { name: 'Küche' })).toBeVisible();
  const light = tile(page, 'Deckenlicht');
  await expect(light).toContainText('Aus');
  await light.getByRole('button', { name: 'Deckenlicht schalten' }).click();
  await expect(light).toContainText('Wird ausgeführt');
  await expect(light).toContainText('Ein');
  await expect(second.getByRole('button', { name: /Lichter an/ })).toContainText('2 Lichter an');

  // The dimmer sends when it is released and then shows what the bus reports.
  await page.goto('/#/');
  await page.getByRole('link', { name: /Wohnzimmer/ }).click();
  await tile(page, 'Stehlampe')
    .getByRole('button', { name: /^Stehlampe(?! schalten)/ })
    .click();
  const dialog = page.getByRole('dialog', { name: 'Stehlampe' });
  const slider = dialog.getByLabel('Helligkeit');
  await slider.focus();
  await slider.press('Home');
  await expect(dialog.getByRole('status')).toHaveText('Aus');
  await slider.press('End');
  await expect(dialog.getByRole('status')).toHaveText('Ein, 100 %');
  await dialog.getByRole('button', { name: 'Schließen' }).click();
  await expect(dialog).toHaveCount(0);

  // Blinds stop on the way.
  await tile(page, 'Jalousie')
    .getByRole('button', { name: /^Jalousie(?! schalten)/ })
    .click();
  const blind = page.getByRole('dialog', { name: 'Jalousie' });
  await blind.getByRole('button', { name: 'Ab', exact: true }).click();
  await expect(blind.getByRole('status')).toContainText('% geschlossen');
  await blind.getByRole('button', { name: 'Stopp' }).click();
  await expect(blind.getByRole('status')).toContainText('% geschlossen');
  await page.keyboard.press('Escape');

  for (const size of [
    { width: 390, height: 844 },
    { width: 820, height: 1180 },
    { width: 1180, height: 820 },
  ]) {
    await page.setViewportSize(size);
    await expectNoSidewaysScrolling(page);
  }
});

test('asks first when a device wants a confirmation', async ({ page }) => {
  await signIn(page, 'verwaltung/raeume');
  const devices = page.getByRole('region', { name: 'Geräte', exact: true });
  await devices
    .getByRole('button', { name: /^Deckenlicht/ })
    .first()
    .click();
  await devices.getByLabel('Vor jedem Befehl nachfragen').check();
  await devices.getByLabel('Als Favorit').check();
  await devices.getByRole('button', { name: 'Speichern' }).click();
  await expect(devices.getByRole('button', { name: 'Speichern' })).toHaveCount(0);

  await page.goto('/#/');
  const favorites = page.getByRole('region', { name: 'Favoriten' });
  const light = favorites.getByRole('listitem').filter({ hasText: 'Deckenlicht' });
  await expect(light).toContainText('Ein');
  await light.getByRole('button', { name: 'Deckenlicht schalten' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('wirklich');
  await dialog.getByRole('button', { name: 'Abbrechen' }).click();
  await expect(light).toContainText('Ein');
  await light.getByRole('button', { name: 'Deckenlicht schalten' }).click();
  await dialog.getByRole('button', { name: 'Ja, ausführen' }).click();
  await expect(light).toContainText('Aus');
});
