import { expect, test } from '../fixtures/test-fixtures';

// TODO(dashboard page): /dashboard with counts by source and status, "New in 24h".
test.describe('dashboard', () => {
  test.fixme('counts by source and status match the seed', async ({ dashboard }) => {
    await dashboard.goto();
    // e2e/fixtures/seed/base.json: 18 dou, 6 djinni, 1 linkedin; statuses below.
    await expect(dashboard.stat('dou')).toContainText('18');
    await expect(dashboard.stat('djinni')).toContainText('6');
    await expect(dashboard.stat('linkedin')).toContainText('1');
    await expect(dashboard.stat('saved')).toContainText('1');
    await expect(dashboard.stat('applied')).toContainText('1');
    await expect(dashboard.stat('interview')).toContainText('1');
  });

  test.fixme('"New in 24h" follows the fake clock', async ({ api, dashboard }) => {
    await dashboard.goto();
    // FAKE_NOW = 2026-12-01T10:00Z: 22 rows published within 24 h.
    await expect(dashboard.stat('New in 24h')).toContainText('22');
    await api.setClock('2026-12-01T20:00:00Z'); // +10 h: 14 rows still within 24 h
    await dashboard.page.reload();
    await expect(dashboard.stat('New in 24h')).toContainText('14');
  });
});
