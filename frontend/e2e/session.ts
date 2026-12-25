import { expect, type Page } from '@playwright/test';

/** Signs in, usually as the admin from `setup.spec.ts`, and opens a page such as `verwaltung/knx`. */
export async function signIn(page: Page, path: string, name = 'Jan') {
  await page.goto(`/#/${path}`);
  await page.getByLabel('Benutzername').fill(name);
  await page.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Anmelden' }).click();
}

export const row = (page: Page, name: string) =>
  page.getByRole('listitem').filter({ hasText: name });

export async function expectNoSidewaysScrolling(page: Page) {
  // The layout follows a moment after the window changed.
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth))
    .toBeLessThanOrEqual(0);
}
