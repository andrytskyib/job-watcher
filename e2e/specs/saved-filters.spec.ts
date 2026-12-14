import { expect, test, type TestApi } from '../fixtures/test-fixtures';

/**
 * Filter profiles replace saved filters (#16): the API is /api/profiles, the UI comes in #7
 * (docs/UI_DESIGN.md, decision 1 and screen 4). The filter panel on /vacancies edits a working
 * copy of the active profile; the Profiles page lists, activates and deletes them.
 */
test.describe('filter profiles @filters', () => {
  // Each test runs on a freshly seeded DB: create the profiles it needs through the API.
  async function addProfiles(api: TestApi, ...names: string[]): Promise<void> {
    for (const name of names)
      expect((await api.request.post('/api/profiles', { data: { name } })).ok()).toBe(true);
  }

  // "Save to profile" from the filter panel, then the Profiles page.
  test('save the working copy as a profile; it survives a reload', async ({ page, vacancies }) => {
    await vacancies.goto();
    await vacancies.filters.open();
    await vacancies.filters.must.fill('Python');
    await vacancies.filters.must.press('Enter');
    await expect(page).toHaveURL(/[?&]must=Python/);
    await page.getByRole('button', { name: 'Save to profile' }).click();
    await page.getByLabel('Profile name').fill('Python jobs');
    await page.getByRole('dialog').getByRole('button', { name: 'Save' }).click();
    await expect(page).toHaveURL(/[?&]profile=\d+/);

    await page.goto('/profiles');
    await page.reload();
    await expect(page.getByRole('radio', { name: 'Python jobs' })).toBeVisible();
  });

  // one active profile, chosen with the radio group.
  test('activating a profile deactivates the other and loads it on /vacancies', async ({
    api,
    page,
    vacancies,
  }) => {
    await addProfiles(api, 'Python jobs', 'LinkedIn only');
    await page.goto('/profiles');
    await page.getByRole('radio', { name: 'Python jobs' }).check();
    await expect(page.getByRole('radio', { name: 'LinkedIn only' })).not.toBeChecked();
    await vacancies.goto();
    await expect(page.getByText('Active profile: Python jobs')).toBeVisible();
    await expect(vacancies.card('Snake Works').root).toBeVisible();
  });

  // delete with a confirm dialog; empty state links to /vacancies.
  test('delete a profile; with none left the empty state shows', async ({ api, page }) => {
    await addProfiles(api, 'Python jobs', 'LinkedIn only');
    await page.goto('/profiles');
    for (const name of ['Python jobs', 'LinkedIn only']) {
      await page.getByRole('button', { name: `Delete ${name}` }).click();
      await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click();
      await expect(page.getByRole('radio', { name })).toHaveCount(0);
    }
    await expect(page.getByText('No saved profiles')).toBeVisible();
    await expect(page.getByRole('link', { name: 'Set filters' })).toHaveAttribute(
      'href',
      '/vacancies',
    );
  });
});
