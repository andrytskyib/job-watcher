import { BASE, expect, test } from '../fixtures/test-fixtures';

test.describe('@smoke', () => {
  test('app loads and renders the seeded vacancy list @smoke', async ({ page, vacancies }) => {
    await page.goto('/');
    await expect(page).toHaveURL(/\/vacancies/);
    await expect(page).toHaveTitle('Vacancies');
    await vacancies.expectTotal(BASE.visibleTotal);
    await expect(vacancies.cards).toHaveCount(BASE.pageSize);
    await expect(vacancies.card('Kashtan Labs').title).toHaveText('Angular Developer');
  });

  test('text search narrows the list and updates the URL @smoke', async ({ page, vacancies }) => {
    await vacancies.goto();
    await vacancies.filters.searchFor('monorepo');
    await expect(page).toHaveURL(/[?&]q=monorepo/);
    await vacancies.expectTotal(1);
    await expect(vacancies.cards).toHaveCount(1);
  });

  test('sources select narrows the list @smoke', async ({ page, vacancies }) => {
    await vacancies.goto();
    await vacancies.filters.pick(vacancies.filters.sources, 'linkedin');
    await expect(page).toHaveURL(/[?&]sources=linkedin/);
    await expect(vacancies.cards).toHaveCount(1);
    await expect(vacancies.card('Linked Co').root).toBeVisible();
  });

  test('card title opens the detail drawer @smoke', async ({ vacancies }) => {
    await vacancies.goto();
    await vacancies.openDrawer('Kashtan Labs');
    await expect(
      vacancies.drawer.getByRole('heading', { name: 'Angular Developer' }),
    ).toBeVisible();
    await expect(vacancies.drawerDescription).toContainText('NgRx');
  });
});
