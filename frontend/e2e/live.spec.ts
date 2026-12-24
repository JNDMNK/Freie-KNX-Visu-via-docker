import { expect, type Page, test } from '@playwright/test';

async function signIn(page: Page) {
  await page.goto('/');
  await page.getByLabel('Benutzername').fill('Jan');
  await page.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Anmelden' }).click();
  await expect(page.getByRole('heading', { name: 'Simulator' })).toBeVisible();
}

const row = (page: Page, name: string) => page.getByRole('listitem').filter({ hasText: name });

test('two browsers show the same live status', async ({ page, browser }) => {
  const second = await (await browser.newContext()).newPage();
  await signIn(page);
  await signIn(second);
  const pages = [page, second];

  await page.getByLabel('Simulator einschalten').click();
  for (const each of pages) {
    await expect(each.getByLabel('Simulator einschalten')).toBeChecked();
  }
  const lightStatus = 'Küche Deckenlicht: Status';
  for (const each of pages) await expect(row(each, lightStatus)).toContainText('Aus');

  await row(page, 'Küche Deckenlicht: Schalten').getByRole('button', { name: 'Ein' }).click();
  for (const each of pages) await expect(row(each, lightStatus)).toContainText('Ein');

  await second.getByRole('button', { name: 'Küchenlicht am Wandtaster schalten' }).click();
  for (const each of pages) await expect(row(each, lightStatus)).toContainText('Aus');

  await page.getByRole('button', { name: 'Verbindung unterbrechen' }).click();
  for (const each of pages) {
    await expect(each.getByRole('status')).toContainText('Verbindung unterbrochen');
    await expect(row(each, lightStatus)).toContainText('Veraltet, zuletzt Aus');
  }
  await row(second, 'Küche Deckenlicht: Schalten').getByRole('button', { name: 'Ein' }).click();
  await expect(second.getByRole('alert')).toContainText('Nicht gesendet');

  await page.getByRole('button', { name: 'Verbindung wiederherstellen' }).click();
  for (const each of pages) await expect(row(each, lightStatus)).toHaveText(/Aus$/);
  await expect(row(second, lightStatus)).not.toContainText('Veraltet');
});
