import { expect, test } from '../fixtures/test-fixtures';

// Opt-in visual regression: VISUAL=1, chromium only. No baselines are committed; create them
// with `VISUAL=1 npx playwright test specs/visual.spec.ts --update-snapshots`.
test.describe('visual @slow', () => {
  test.skip(
    ({ browserName }) => !process.env.VISUAL || browserName !== 'chromium',
    'VISUAL=1 only',
  );

  test('vacancy card and filter panel @slow', async ({ vacancies }) => {
    await vacancies.goto();
    await vacancies.filters.open();
    await expect(vacancies.card('Kashtan Labs').root).toHaveScreenshot('vacancy-card.png');
    await expect(vacancies.filters.root).toHaveScreenshot('filter-panel.png');
  });
});
