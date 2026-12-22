import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, test } from '../fixtures/test-fixtures';

const THEMES = ['light', 'dark'] as const;

/** WCAG 2.x A/AA scan; fails only on serious/critical violations. */
async function seriousViolations(page: Page) {
  // The page itself, not the sign-in check before it; and until the icon font is there, axe
  // takes ligature names for visible text.
  await expect(page.locator('h1').first()).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  // A dialog that is still fading in has too little contrast. Progress bars never finish.
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every((a) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity),
  );
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze();
  return violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.map((n) => n.target.join(' ')) }));
}

async function setTheme(page: Page, theme: (typeof THEMES)[number]) {
  await page.addInitScript((t) => localStorage.setItem('theme', t), theme);
}

test.describe('a11y @a11y', () => {
  for (const theme of THEMES) {
    test(`vacancies page has no serious violations (${theme}) @a11y`, async ({
      page,
      vacancies,
    }) => {
      await setTheme(page, theme);
      await vacancies.goto();
      await expect(vacancies.cards.first()).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
    });

    test(`vacancy detail page has no serious violations (${theme}) @a11y`, async ({
      page,
      vacancies,
    }) => {
      await setTheme(page, theme);
      await vacancies.goto();
      await vacancies.openDetail('Kashtan Labs');
      expect(await seriousViolations(page)).toEqual([]);
    });

    test(`profiles page has no serious violations (${theme}) @a11y`, async ({ api, page }) => {
      await setTheme(page, theme);
      expect((await api.request.post('/api/profiles', { data: { name: 'Main' } })).ok()).toBe(true);
      await page.goto('/profiles');
      await expect(page.getByRole('radio', { name: 'Make Main active' })).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
    });

    test(`pipeline page has no serious violations (${theme}) @a11y`, async ({ page, pipeline }) => {
      await setTheme(page, theme);
      await pipeline.goto();
      expect(await seriousViolations(page)).toEqual([]);
    });

    test(`sources page has no serious violations (${theme}) @a11y`, async ({ page, sources }) => {
      await setTheme(page, theme);
      await sources.goto();
      expect(await seriousViolations(page)).toEqual([]);
    });

    test(`dashboard page has no serious violations (${theme}) @a11y`, async ({
      page,
      dashboard,
    }) => {
      await setTheme(page, theme);
      await dashboard.goto();
      expect(await seriousViolations(page)).toEqual([]);
    });

    test(`account page and menu have no serious violations (${theme}) @a11y`, async ({ page }) => {
      await setTheme(page, theme);
      await page.goto('/account');
      await expect(page.getByRole('heading', { name: 'Account' })).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
      await page.getByRole('button', { name: /^Account:/ }).click();
      await expect(page.getByRole('menuitem', { name: 'Sign out' })).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
    });

    test(`users page and its dialogs have no serious violations (${theme}) @a11y`, async ({
      api,
      page,
    }) => {
      await setTheme(page, theme);
      await api.createUser({ email: 'ann@example.com' });
      await page.goto('/admin/users');
      await expect(page.getByLabel('Role for ann@example.com')).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
      await page.getByRole('button', { name: 'Invite user' }).click();
      await page.getByRole('dialog').getByLabel('Email').fill('ann@example.com');
      await page.getByRole('button', { name: 'Create invite link' }).click();
      await expect(page.getByRole('alert')).toContainText('already has an active account');
      expect(await seriousViolations(page)).toEqual([]);
      await page.getByRole('dialog').getByLabel('Email').fill('bob@example.com');
      await page.getByRole('button', { name: 'Create invite link' }).click();
      await expect(page.getByLabel('Invite link', { exact: true })).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
      const link = await page.getByLabel('Invite link', { exact: true }).inputValue();
      await page.goto(link);
      await expect(page.getByRole('heading', { name: 'Set up your account' })).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
      await page.goto('/invite/unknown');
      await expect(page.getByRole('heading', { name: "This link doesn't work" })).toBeVisible();
      expect(await seriousViolations(page)).toEqual([]);
    });

    test.describe('signed out', () => {
      test.use({ signedIn: false });

      test(`sign-in page has no serious violations (${theme}) @a11y`, async ({ page }) => {
        await setTheme(page, theme);
        await page.goto('/login?reason=expired&next=/pipeline');
        await page.getByLabel('Email').fill('nobody@example.com');
        await page.getByLabel('Password', { exact: true }).fill('not the password');
        await page.getByRole('button', { name: 'Sign in' }).click();
        await expect(page.getByRole('alert')).toBeVisible();
        expect(await seriousViolations(page)).toEqual([]);
      });
    });
  }
});
