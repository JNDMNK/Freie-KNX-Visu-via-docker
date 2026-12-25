import { expect, type Locator, type Page, test } from '@playwright/test';
import { expectNoSidewaysScrolling, signIn } from './session';

const SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 500">
  <script>window.top.hacked = true</script>
  <rect x="10" y="10" width="780" height="480" fill="none" stroke="black" stroke-width="8"/>
  <path d="M400 10v300M400 380v110" stroke="black" stroke-width="8"/></svg>`;

/** Two pages, the smallest PDF that has something on them. */
function pdf(): Buffer {
  const page = (id: number) =>
    `${id} 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 300]/Contents 5 0 R>>endobj\n`;
  const drawing = '20 20 560 260 re 5 w S';
  return Buffer.from(
    '%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n' +
      '2 0 obj<</Type/Pages/Kids[3 0 R 4 0 R]/Count 2>>endobj\n' +
      page(3) +
      page(4) +
      `5 0 obj<</Length ${drawing.length}>>stream\n${drawing}\nendstream endobj\n` +
      'trailer<</Root 1 0 R>>',
  );
}

const middle = async (locator: Locator) => {
  const box = await locator.boundingBox();
  if (!box) throw new Error('not visible');
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
};

async function drag(page: Page, from: Locator, to: Locator, x: number, y: number) {
  const start = await middle(from);
  const box = await to.boundingBox();
  if (!box) throw new Error('not visible');
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(start.x + 20, start.y + 20);
  await page.mouse.move(box.x + box.width * x, box.y + box.height * y, { steps: 5 });
  await page.mouse.up();
}

test('uploads plans, places devices and publishes', async ({ page }) => {
  await signIn(page, 'verwaltung/grundrisse');
  const upload = page.getByLabel('Grundriss anlegen');
  await upload.setInputFiles({
    name: 'Erdgeschoss.svg',
    mimeType: 'image/svg+xml',
    buffer: Buffer.from(SVG),
  });
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Erdgeschoss');
  await page.getByLabel('Gehört zu').selectOption({ label: 'Küche' });
  await page.getByRole('button', { name: 'Speichern' }).click();
  expect(await page.evaluate(() => 'hacked' in window)).toBe(false);

  await upload.setInputFiles({ name: 'Plan.pdf', mimeType: 'application/pdf', buffer: pdf() });
  await page.getByRole('button', { name: 'Seite 2' }).click();
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Plan');
  await page.getByLabel('Name', { exact: true }).fill('Obergeschoss');
  await page.getByRole('button', { name: 'Speichern' }).click();

  await upload.setInputFiles({ name: 'x.png', mimeType: 'image/png', buffer: Buffer.from('x') });
  await expect(page.getByRole('alert')).toContainText('nicht als Bild lesen');

  await page.getByRole('link', { name: 'Bearbeiten Erdgeschoss' }).click();
  const plan = page.locator('.plan');
  const editor = page.getByRole('region', { name: 'Erdgeschoss' });
  await drag(page, editor.getByRole('button', { name: /^Deckenlicht/ }), plan, 0.25, 0.4);
  await editor.getByRole('searchbox').fill('Jalousie');
  await drag(page, editor.getByRole('button', { name: /^Jalousie/ }), plan, 0.75, 0.4);
  await editor.getByRole('searchbox').fill('');
  const light = plan.getByRole('button', { name: 'Deckenlicht' });
  await expect(light).toBeVisible();
  await expect(plan.getByRole('button')).toHaveCount(2);

  // Move, undo, repeat.
  const before = await middle(light);
  await drag(page, light, plan, 0.25, 0.7);
  expect((await middle(light)).y).toBeGreaterThan(before.y + 50);
  await page.getByRole('button', { name: 'Rückgängig' }).click();
  await expect.poll(async () => Math.abs((await middle(light)).y - before.y)).toBeLessThan(2);

  // Choose both with a frame and make them larger.
  const box = await plan.boundingBox();
  if (!box) throw new Error('no plan');
  await page.keyboard.down('Shift');
  await page.mouse.move(box.x + 5, box.y + 5);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width - 5, box.y + box.height - 5, { steps: 5 });
  await page.mouse.up();
  await page.keyboard.up('Shift');
  await expect(editor).toContainText('2 Symbole gewählt');
  await page.getByRole('slider', { name: /^Größe/ }).fill('10');
  await page.getByLabel('Beschriftung').selectOption('both');

  await editor.getByRole('button', { name: 'Geräte', exact: true }).click();
  await page.getByLabel('Verweis auf').selectOption({ label: 'Obergeschoss' });
  await expect(plan.getByRole('button', { name: 'Obergeschoss' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('status')).toHaveText('Entwurf gespeichert');

  await page.getByRole('button', { name: 'Vorschau' }).click();
  await page.getByRole('dialog').getByRole('combobox').selectOption('g1');
  const preview = page.frameLocator('iframe');
  await expect(preview.getByRole('button', { name: /^Deckenlicht/ })).toBeVisible();
  await page.keyboard.press('Escape');

  await page.getByRole('button', { name: 'Veröffentlichen' }).click();
  await expect(page.getByRole('status')).toHaveText('Veröffentlicht');
  await page.reload();
  await expect(plan.getByRole('button', { name: 'Deckenlicht' })).toBeVisible();
});

test('operates devices on the map and changes between map and rooms', async ({ page }) => {
  await signIn(page, '');
  await page
    .getByRole('main')
    .getByRole('link', { name: /^Küche/ })
    .click();
  await page.getByRole('link', { name: 'Auf Karte zeigen' }).click();
  const light = page.getByRole('button', { name: /^Deckenlicht: / });
  await expect(light).toHaveAccessibleName('Deckenlicht: Aus');

  // The device asks first since the test of the rooms.
  await light.click();
  await page.getByRole('button', { name: 'Ja, ausführen' }).click();
  await expect(light).toHaveAccessibleName('Deckenlicht: Ein');
  await page.keyboard.press('Escape');

  // A long press opens the details and does not switch.
  const blind = page.getByRole('button', { name: /^Jalousie: / });
  const text = await blind.getAttribute('aria-label');
  const place = await middle(blind);
  await page.mouse.move(place.x, place.y);
  await page.mouse.down();
  await expect(page.getByRole('dialog', { name: 'Jalousie' })).toBeVisible();
  await page.mouse.up();
  await page.keyboard.press('Escape');
  await expect(blind).toHaveAttribute('aria-label', text ?? '');

  // Zooming with the wheel and moving does not switch either.
  const plan = page.locator('.plan');
  const small = (await plan.boundingBox())?.width ?? 0;
  const at = await middle(light);
  await page.mouse.move(at.x, at.y);
  await page.mouse.wheel(0, -400);
  await expect.poll(async () => (await plan.boundingBox())?.width).toBeGreaterThan(small * 1.5);
  await page.mouse.down();
  await page.mouse.move(at.x + 60, at.y + 30, { steps: 4 });
  await page.mouse.up();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await page.getByRole('button', { name: 'Ganzen Plan zeigen' }).click();

  const views = page.getByRole('navigation', { name: 'Darstellung' });
  await views.getByRole('link', { name: 'Räume' }).click();
  await expect(page.getByRole('heading', { name: 'Küche' })).toBeVisible();
  await expect(page.getByRole('listitem').filter({ hasText: 'Deckenlicht' })).toContainText('Ein');
  await views.getByRole('link', { name: 'Karte' }).click();
  await expect(light).toBeVisible();

  // The app opens with the view used last.
  await page.goto('/');
  await expect(light).toBeVisible();
  for (const size of [
    { width: 390, height: 844 },
    { width: 820, height: 1180 },
    { width: 1180, height: 820 },
  ]) {
    await page.setViewportSize(size);
    await expect(light).toBeInViewport({ ratio: 1 });
    await expectNoSidewaysScrolling(page);
  }
});
