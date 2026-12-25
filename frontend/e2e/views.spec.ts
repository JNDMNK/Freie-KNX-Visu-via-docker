import { type Browser, expect, type Page, test } from '@playwright/test';
import { expectNoSidewaysScrolling, signIn } from './session';

const PHONE = { width: 390, height: 844 };

async function open(browser: Browser, viewport: typeof PHONE, path = '') {
  const context = await browser.newContext({ viewport, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  await signIn(page, path, 'Mia');
  await expect(page.getByRole('heading', { name: 'Hallo Mia' })).toBeVisible();
  return page;
}

async function setRight(page: Page, right: string) {
  await page.getByRole('button', { name: /^Mia/ }).click();
  await page.getByLabel('Familie').selectOption({ label: right });
  await page.getByRole('button', { name: 'Speichern' }).click();
  await expect(page.getByRole('button', { name: 'Speichern' })).toHaveCount(0);
}

const bar = (page: Page) => page.getByRole('navigation', { name: 'Menü' });

async function expectBarAtTheBottom(page: Page) {
  const box = await bar(page).boundingBox();
  const height = await page.evaluate(() => window.innerHeight);
  expect(Math.round((box?.y ?? 0) + (box?.height ?? 0))).toBe(height);
}

test('gives a user a view, for looking and for operating', async ({ page, browser }) => {
  await signIn(page, 'verwaltung/ansichten');
  await page.getByRole('button', { name: 'Ansicht anlegen' }).click();
  await page.getByLabel('Name der Ansicht').fill('Familie');
  await page.getByRole('checkbox', { name: 'Küche' }).check();
  await page.getByRole('checkbox', { name: 'Erdgeschoss' }).check();
  await page.getByRole('button', { name: 'Handy' }).click();
  await page.getByLabel('Kachelgröße').selectOption({ label: 'Klein' });
  await page.getByRole('button', { name: 'Speichern und Vorschau zeigen' }).click();
  const preview = page.frameLocator('iframe');
  await expect(preview.getByRole('navigation', { name: 'Menü' })).toBeVisible();
  await page.getByRole('dialog').getByRole('combobox').selectOption('pc');
  await expect(preview.getByRole('link', { name: 'Küche' }).first()).toBeVisible();
  await expect(preview.getByRole('navigation', { name: 'Menü' })).toHaveCount(0);
  await page.keyboard.press('Escape');

  await page.getByRole('link', { name: 'Benutzer', exact: true }).click();
  await page.getByRole('button', { name: 'Benutzer anlegen' }).click();
  await page.getByLabel('Benutzername').fill('Mia');
  await page.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Speichern' }).click();
  await expect(page.getByRole('button', { name: /^Mia/ })).toContainText('Keine Ansicht');

  const mia = await open(browser, PHONE);
  await expect(mia.getByText('noch keine Ansicht freigegeben')).toBeVisible();

  // The right counts at once, without reloading. The living room is not part of the view.
  await setRight(page, 'Nur ansehen');
  await bar(mia).getByRole('link', { name: 'Räume' }).click();
  await mia.getByRole('link', { name: /Küche/ }).click();
  await expect(mia.getByText('Wohnzimmer')).toHaveCount(0);
  const light = mia.getByRole('listitem').filter({ hasText: 'Deckenlicht' });
  await expect(light).toContainText(/Ein|Aus/);
  const toggle = light.getByRole('button', { name: 'Deckenlicht schalten' });
  await expect(toggle).toHaveCount(0);

  await setRight(page, 'Bedienen');
  const before = (await light.innerText()).includes('Ein') ? 'Aus' : 'Ein';
  await toggle.click();
  await mia.getByRole('button', { name: 'Ja, ausführen' }).click(); // since home.spec.ts
  await expect(light).toContainText(before);
});

test('the menu of the phone stays at the bottom', async ({ browser }) => {
  for (const size of [PHONE, { width: 844, height: 390 }, { width: 320, height: 568 }]) {
    const page = await open(browser, size, 'mehr');
    for (const name of ['Start', 'Räume', 'Karte', 'Mehr']) {
      const link = bar(page).getByRole('link', { name });
      await link.click();
      await expect(link).toHaveAttribute('aria-current', 'page');
      await expectBarAtTheBottom(page);
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await expectBarAtTheBottom(page);
      await expectNoSidewaysScrolling(page);
    }
    // Scrolled down, nothing hides behind the menu.
    const source = await page.getByRole('link', { name: /Quellcode/ }).boundingBox();
    const top = (await bar(page).boundingBox())?.y ?? 0;
    expect((source?.y ?? 0) + (source?.height ?? 0)).toBeLessThanOrEqual(top);
    await page.context().close();
  }
});

test('tablets have a sidebar to fold and a kiosk mode', async ({ browser }) => {
  for (const size of [
    { width: 1180, height: 820 },
    { width: 820, height: 1180 },
  ]) {
    const page = await open(browser, size);
    const sidebar = page.getByRole('navigation', { name: 'Räume und Pläne' });
    await expect(sidebar).toHaveCount(size.width > size.height ? 1 : 0);
    const fold = page.getByRole('button', { name: 'Räume und Pläne' });
    if (size.width < size.height) await fold.click();
    await sidebar.getByRole('link', { name: 'Küche' }).click();
    await expect(page.getByRole('main').getByRole('heading', { name: 'Küche' })).toBeVisible();
    await expectNoSidewaysScrolling(page);
    await fold.click();
    await expect(sidebar).toHaveCount(0);

    await page.getByRole('link', { name: 'Mehr' }).click();
    await page.getByRole('button', { name: 'Kiosk-Modus starten' }).click();
    await expect(page.getByRole('link', { name: 'Mehr' })).toHaveCount(0);
    await page.clock.install();
    await page
      .getByRole('navigation', { name: 'Darstellung' })
      .getByRole('link', { name: 'Karte' })
      .click();
    await expect(page).toHaveURL(/karte/);
    await page.clock.fastForward('02:10');
    await expect(page).toHaveURL(/#\/$/);
    await page.getByRole('button', { name: 'Kiosk beenden' }).click();
    await expect(page.getByRole('link', { name: 'Mehr' })).toBeVisible();
    await page.context().close();
  }
});

test('can be installed and says when the server is out of reach', async ({ page, request }) => {
  const manifest = await request.get('/manifest.webmanifest');
  expect(manifest.headers()['content-type']).toContain('manifest+json');
  for (const icon of (await manifest.json()).icons) {
    expect((await request.get(icon.src)).headers()['content-type']).toBe('image/png');
  }
  await page.goto('/');
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
    if (!navigator.serviceWorker.controller) {
      await new Promise((done) =>
        navigator.serviceWorker.addEventListener('controllerchange', done, { once: true }),
      );
    }
  });
  await page.context().setOffline(true);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'nicht erreichbar' })).toBeVisible();
  await page.context().setOffline(false);
  await page.getByRole('link', { name: 'Jetzt neu versuchen' }).click();
  await expect(page.getByRole('button', { name: 'Anmelden' })).toBeVisible();
});
