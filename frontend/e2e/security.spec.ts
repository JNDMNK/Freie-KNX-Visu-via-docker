import { createHmac } from 'node:crypto';
import { expect, test } from '@playwright/test';
import { signIn } from './session';

/** What an authenticator app does with the key from the QR code. */
function codeFor(key: string, step: number): string {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const bits = [...key.replaceAll(' ', '')]
    .map((letter) => alphabet.indexOf(letter).toString(2).padStart(5, '0'))
    .join('');
  const secret = Buffer.from((bits.match(/.{8}/g) ?? []).map((byte) => Number.parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const hash = createHmac('sha1', secret).update(counter).digest();
  const start = (hash.at(-1) ?? 0) & 15;
  return String((hash.readUInt32BE(start) & 0x7fffffff) % 1_000_000).padStart(6, '0');
}

test('signing in with a second step and with a recovery code', async ({ page }) => {
  await signIn(page, 'verwaltung/benutzer');
  await page.getByRole('button', { name: 'Benutzer anlegen' }).click();
  await page.getByLabel('Benutzername').fill('Tom');
  await page.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Speichern' }).click();
  await expect(page.getByRole('button', { name: /^Tom/ })).toBeVisible();
  await page.context().clearCookies();
  await page.reload();

  await signIn(page, 'mehr', 'Tom');
  await page.getByRole('button', { name: 'Einschalten' }).click();
  await expect(page.getByRole('img', { name: 'QR-Code' })).toBeVisible();
  const key = await page.locator('code').innerText();
  const step = Math.floor(Date.now() / 30_000);
  const card = page.locator('section').filter({ hasText: 'Zwei-Faktor-Anmeldung' });
  await card.getByLabel('Code aus der').fill(codeFor(key, step - 1));
  await card.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Code prüfen und einschalten' }).click();
  const [recovery] = (await card.locator('pre').innerText()).split('\n');
  await page.getByRole('button', { name: 'Ich habe sie notiert' }).click();
  await expect(card).toContainText('Noch 10 Ersatzcodes');

  for (const code of [codeFor(key, step), recovery ?? '']) {
    await page.context().clearCookies();
    await page.reload();
    await signIn(page, 'mehr', 'Tom');
    await page.getByLabel('Code aus der').fill('000000');
    await page.getByRole('button', { name: 'Anmelden' }).click();
    await expect(page.getByRole('alert')).toContainText('Der Code stimmt nicht');
    await page.getByLabel('Code aus der').fill(code);
    await page.getByRole('button', { name: 'Anmelden' }).click();
    await expect(card).toBeVisible();
  }
  await expect(card).toContainText('Noch 9 Ersatzcodes');
});

test('guides through the proxy and shows it by itself', async ({ page, request }) => {
  await signIn(page, 'verwaltung/zugriff');
  await page.getByLabel(/^Domain/).fill('knx.invalid.example');
  await page.getByLabel('Adresse des Servers').fill('192.168.1.10:3004');
  await expect(page.getByText('Forward Port')).toBeVisible();
  await page.getByLabel('Welchen Proxy').selectOption('nginx');
  await expect(page.locator('pre')).toContainText('proxy_pass http://192.168.1.10:3004;');

  // Somebody opens the domain, so the proxy asks for the first time.
  await request.get('/api/session', { headers: { 'X-Forwarded-For': '203.0.113.9' } });
  await page.getByRole('button', { name: 'Das ist mein Proxy' }).click({ timeout: 10_000 });
  await expect(page.getByText('Vertraute Proxys: 127.0.0.1')).toBeVisible();
  await page.getByRole('button', { name: 'Speichern' }).click();
  await expect(page.getByText('Gespeichert.')).toBeVisible();
  await page.getByRole('button', { name: 'Verbindung testen' }).click();
  await expect(page.getByText('Die Domain ist nicht bekannt')).toBeVisible({ timeout: 15_000 });

  await page.getByRole('button', { name: 'Entfernen 127.0.0.1' }).click();
  await page.getByRole('button', { name: 'Speichern' }).click();
  await expect(page.getByText('Gespeichert.')).toBeVisible();
});
