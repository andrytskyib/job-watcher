import { expect, test } from '../fixtures/test-fixtures';
import { VacanciesPage } from '../pages/vacancies-page';

test('two users share vacancies but not statuses, pipeline or profiles @auth', async ({
  api,
  newContext,
  vacancies,
  pipeline,
}) => {
  // `vacancies` and `pipeline` are the admin's page; bob has a browser of his own.
  const context = await newContext();
  await context.addCookies([await api.createUser({ email: 'bob@example.com' })]);
  const bobPage = await context.newPage();
  const bobs = new VacanciesPage(bobPage);

  await pipeline.goto();
  await expect(pipeline.card('saved', 'Saved Co')).toBeVisible(); // the seed is the admin's
  await bobPage.goto('/pipeline');
  await expect(bobPage.getByText('Your pipeline is empty.')).toBeVisible();

  await vacancies.goto();
  await vacancies.card('Kashtan Labs').saveButton.click();
  await expect(vacancies.card('Kashtan Labs').statusBadge).toHaveText('saved');
  await bobs.goto();
  await expect(bobs.card('Kashtan Labs').saveButton).toBeVisible();
  await expect(bobs.card('Kashtan Labs').statusBadge).toHaveCount(0); // new: no badge

  expect((await api.request.post('/api/profiles', { data: { name: 'Mine' } })).ok()).toBe(true);
  await vacancies.page.goto('/profiles');
  await expect(vacancies.page.getByRole('radio', { name: 'Mine' })).toBeVisible();
  const listed = bobPage.waitForResponse((r) => new URL(r.url()).pathname === '/api/profiles');
  await bobPage.goto('/profiles');
  expect(await (await listed).json()).toEqual([]);
  await expect(bobPage.getByRole('radio', { name: 'Mine' })).toHaveCount(0);
});
