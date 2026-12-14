import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, test } from '../fixtures/test-fixtures';

const THEMES = ['light', 'dark'] as const;

/** WCAG 2.x A/AA scan; fails only on serious/critical violations. */
async function seriousViolations(page: Page) {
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

    // TODO(pipeline page): enable once /pipeline exists.
    test.fixme(`pipeline page has no serious violations (${theme}) @a11y`, async ({
      page,
      pipeline,
    }) => {
      await setTheme(page, theme);
      await pipeline.goto();
      expect(await seriousViolations(page)).toEqual([]);
    });

    // TODO(sources page): enable once /sources exists.
    test.fixme(`sources page has no serious violations (${theme}) @a11y`, async ({
      page,
      sources,
    }) => {
      await setTheme(page, theme);
      await sources.goto();
      expect(await seriousViolations(page)).toEqual([]);
    });

    // TODO(dashboard page): enable once /dashboard exists.
    test.fixme(`dashboard page has no serious violations (${theme}) @a11y`, async ({
      page,
      dashboard,
    }) => {
      await setTheme(page, theme);
      await dashboard.goto();
      expect(await seriousViolations(page)).toEqual([]);
    });
  }
});
