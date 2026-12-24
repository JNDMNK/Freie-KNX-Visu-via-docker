import { expect, type Page } from '@playwright/test';

/** Signs in as the admin from `setup.spec.ts` and opens one of the admin pages. */
export async function signIn(page: Page, tab: 'KNX' | 'Simulator' | 'System') {
  await page.goto('/');
  await page.getByLabel('Benutzername').fill('Jan');
  await page.getByLabel('Passwort').fill('ein langer Testsatz');
  await page.getByRole('button', { name: 'Anmelden' }).click();
  await page.getByRole('navigation').getByRole('button', { name: tab }).click();
}

export const row = (page: Page, name: string) =>
  page.getByRole('listitem').filter({ hasText: name });

export async function expectNoSidewaysScrolling(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}
