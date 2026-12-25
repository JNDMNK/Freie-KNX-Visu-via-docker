import { type Browser, expect, type Page, test } from '@playwright/test';
import { expectNoSidewaysScrolling, signIn } from './session';

// The view "Familie" comes from views.spec.ts, the floor plan from plans.spec.ts.
const SIZES = [
  { width: 800, height: 1280 },
  { width: 480, height: 800 },
];

async function openPanel(browser: Browser, address: string, viewport: (typeof SIZES)[number]) {
  const context = await browser.newContext({ viewport, hasTouch: true });
  const page = await context.newPage();
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  await page.goto(address);
  return { page, errors };
}

const light = (page: Page) => page.locator('.tile').filter({ hasText: 'Deckenlicht' });

async function addPanel(page: Page, name: string) {
  await signIn(page, 'verwaltung/panels');
  await page.getByRole('button', { name: 'Panel anlegen' }).click();
  await page.getByLabel('Name des Panels').fill(name);
  await page.getByLabel(/^Ansicht/).selectOption({ label: 'Familie' });
  await page.getByRole('button', { name: 'Speichern' }).click();
  return page.getByLabel(`Adresse für „${name}“`).inputValue();
}

for (const size of SIZES) {
  test(`a panel of ${size.width} x ${size.height} operates its view`, async ({ page, browser }) => {
    const address = await addPanel(page, `Flur ${size.width}`);
    const { page: panel, errors } = await openPanel(browser, address, size);

    await expect(panel.getByText('Räume').first()).toBeVisible();
    await expectNoSidewaysScrolling(panel);
    await panel.locator('.tile').filter({ hasText: 'Küche' }).locator('.label').tap();
    await expect(panel.getByRole('heading', { name: 'Küche' })).toBeVisible();
    await expect(panel.getByText('Wohnzimmer')).toHaveCount(0);
    await expectNoSidewaysScrolling(panel);

    // A tap on the symbol switches, after the question that home.spec.ts turned on.
    const value = light(panel).locator('.value');
    await expect(value).toHaveText(/^(Ein|Aus)/);
    const next = (await value.innerText()).startsWith('Ein') ? /^Aus/ : /^Ein/;
    await light(panel).locator('.icon').tap();
    await panel.getByText('Ja, ausführen').tap();
    await expect(value).toHaveText(next);

    // The name leads to the big buttons.
    await light(panel).locator('.label').tap();
    await expect(panel.getByRole('heading', { name: 'Deckenlicht' })).toBeVisible();
    await panel.getByText('Ein', { exact: true }).last().tap();
    await panel.getByText('Ja, ausführen').tap();
    await expect(panel.locator('.big .value')).toHaveText(/^Ein/);
    await expectNoSidewaysScrolling(panel);
    await panel.getByText('Zurück').tap();
    await expect(panel.getByRole('heading', { name: 'Küche' })).toBeVisible();
    expect(errors).toEqual([]);
    await panel.context().close();
  });
}

test('without a WebSocket the panel asks for the status', async ({ page, browser }) => {
  const address = await addPanel(page, 'Alt');
  const context = await browser.newContext({ viewport: SIZES[1] });
  await context.addInitScript(() => {
    Object.defineProperty(window, 'WebSocket', { value: undefined });
  });
  const panel = await context.newPage();
  await panel.goto(address);
  await panel.locator('.tile').filter({ hasText: 'Küche' }).locator('.label').click();
  const value = light(panel).locator('.value');
  const next = (await value.innerText()).startsWith('Ein') ? /^Aus/ : /^Ein/;
  await light(panel).locator('.icon').click();
  await panel.getByText('Ja, ausführen').click();
  await expect(value).toHaveText(next);

  // Without the server nothing looks valid and nothing leads to an error page.
  await context.setOffline(true);
  await expect(panel.getByText('Keine Verbindung zum Server')).toBeVisible({ timeout: 10_000 });
  await expect(value).toHaveText(/^Veraltet, zuletzt/);
  await panel.getByText('Zurück').click();
  await expect(panel.getByRole('heading', { name: 'Küche' })).toBeVisible();
  await context.setOffline(false);
  await expect(value).toHaveText(next, { timeout: 10_000 });

  // A withdrawn address closes the open page by itself.
  await page.getByRole('button', { name: /^Alt/ }).click();
  await page.getByRole('button', { name: 'Neue Adresse erzeugen' }).click();
  await page.getByRole('button', { name: 'Neue Adresse erzeugen' }).click();
  await expect(panel.getByText('Diese Adresse gilt nicht mehr')).toBeVisible({ timeout: 10_000 });
  await context.close();
});

test('the preview of a view shows the real panel', async ({ page }) => {
  await signIn(page, 'verwaltung/ansichten');
  await page.getByRole('button', { name: 'Vorschau Familie' }).click();
  await page.getByRole('dialog').getByRole('combobox').selectOption('g1');
  const preview = page.frameLocator('iframe');
  await expect(preview.locator('.tile').filter({ hasText: 'Küche' })).toBeVisible();
});
