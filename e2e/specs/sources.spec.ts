import { expect, test } from '../fixtures/test-fixtures';

/**
 * Sources are fetched from the backend's fake source server (config/sources.e2e.yaml →
 * /__fake_sources__/ → e2e/fixtures/sources/).
 */
test.describe('sources', () => {
  // Fake-source failures, fetchers and the run lock are per worker (backend/app/e2e.py); serial
  // keeps one page's runs in order.
  test.describe.configure({ mode: 'serial' });

  test('Run now on a fake-server source adds vacancies and shows success', async ({
    sources,
    vacancies,
  }) => {
    await sources.goto();
    await sources.runNow('dou-frontend').click();
    await expect(sources.row('dou-frontend')).toContainText('success');
    await vacancies.goto('?sources=dou');
    await expect(vacancies.total).not.toHaveText('0 vacancies');
  });

  test('a failing source (500) shows an error, others still run', async ({ api, sources }) => {
    await api.failSource('dou/feed.xml', 500);
    try {
      await sources.goto();
      await sources.runAll.click();
      await expect(sources.row('dou-frontend')).toContainText(/error|500/i);
      await expect(sources.row('djinni-javascript')).toContainText('success');
    } finally {
      await api.failSource('dou/feed.xml', 200);
    }
  });

  test('a disabled source is skipped by Run all', async ({ sources }) => {
    await sources.goto();
    await sources.enabledToggle('djinni-javascript').uncheck();
    await sources.runAll.click();
    await expect(sources.row('dou-frontend')).toContainText('success');
    await expect(sources.row('djinni-javascript')).not.toContainText('success');
  });
});

test('a normal user sees the sources but no controls', async ({ api, newContext }) => {
  const context = await newContext();
  await context.addCookies([await api.createUser({ email: 'ann@example.com' })]);
  const page = await context.newPage();
  await page.goto('/sources');
  await expect(page.getByRole('row').filter({ hasText: 'dou-frontend' })).toContainText('Yes');
  await expect(page.getByRole('main').getByRole('button')).toHaveCount(0);
  await expect(page.getByRole('switch')).toHaveCount(0);
});
