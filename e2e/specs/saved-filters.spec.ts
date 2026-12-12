import { expect, test } from '../fixtures/test-fixtures';

test.describe('saved filters @filters', () => {
  test('save current filters, switch between them, delete', async ({ page, vacancies }) => {
    const f = vacancies.filters;
    await vacancies.goto();

    await f.searchFor('Python');
    await f.saveAs('Python jobs');
    await f.reset.click();
    await expect(page).not.toHaveURL(/q=/);
    await f.pick(f.sources, 'linkedin');
    await f.saveAs('LinkedIn only');

    await f.applySavedFilter('Python jobs');
    await expect(page).toHaveURL(/[?&]q=Python/);
    await expect(page).not.toHaveURL(/sources=/);
    await expect(vacancies.card('Snake Works').root).toBeVisible();

    await f.applySavedFilter('LinkedIn only');
    await expect(page).toHaveURL(/[?&]sources=linkedin/);
    await expect(page).not.toHaveURL(/q=Python/);
    await expect(vacancies.cards).toHaveCount(1);

    await f.deleteSaved.click();
    await f.openSelect(f.applySaved);
    await expect(page.getByRole('option', { name: 'LinkedIn only' })).toHaveCount(0);
    await expect(page.getByRole('option', { name: 'Python jobs' })).toBeVisible();
    await page.getByRole('option', { name: 'Python jobs' }).click();

    // Survives a reload (stored server-side).
    await vacancies.reload();
    await f.openSelect(f.applySaved);
    await expect(page.getByRole('option')).toHaveText(['Python jobs']);
  });
});
