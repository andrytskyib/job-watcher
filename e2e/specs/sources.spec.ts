import { expect, test } from '../fixtures/test-fixtures';

/**
 * Sources are fetched from the backend's fake source server (config/sources.e2e.yaml →
 * /__fake_sources__/ → e2e/fixtures/sources/).
 */
// TODO(sources page + pipeline/scrapers): /sources with Run now / Run all, status, enable toggle.
test.describe('sources', () => {
  // Fake-source failures are global in the backend: keep these serial until per-worker
  // fake sources exist (TODO(pipeline)).
  test.describe.configure({ mode: 'serial' });

  test.fixme('Run now on a fake-server source adds vacancies and shows success', async ({
    sources,
    vacancies,
  }) => {
    await sources.goto();
    await sources.runNow('dou-frontend').click();
    await expect(sources.row('dou-frontend')).toContainText('success');
    await vacancies.goto('?sources=dou');
    await expect(vacancies.total).not.toHaveText('0 vacancies');
  });

  test.fixme('a failing source (500) shows an error, others still run', async ({
    api,
    sources,
  }) => {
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

  test.fixme('a disabled source is skipped by Run all', async ({ sources }) => {
    await sources.goto();
    await sources.enabledToggle('djinni-javascript').uncheck();
    await sources.runAll.click();
    await expect(sources.row('dou-frontend')).toContainText('success');
    await expect(sources.row('djinni-javascript')).not.toContainText('success');
  });
});
