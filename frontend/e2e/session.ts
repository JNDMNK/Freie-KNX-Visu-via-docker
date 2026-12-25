import { expect, type Page } from '@playwright/test';

/** Signs in as the admin from `setup.spec.ts` and opens a page, for example `verwaltung/knx`. */
export async function signIn(page: Page, path: string) {
  await page.goto(`/#/${path}`);
  await page.getByLabel('Benutzername').fill('Jan');
  await page.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Anmelden' }).click();
}

export const row = (page: Page, name: string) =>
  page.getByRole('listitem').filter({ hasText: name });

export async function expectNoSidewaysScrolling(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}
