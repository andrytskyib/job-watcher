import { BASE, expect, test } from '../fixtures/test-fixtures';

/**
 * Profile filters (docs/FILTERS.md) edited in the panel on /vacancies (docs/UI_DESIGN.md,
 * screen 1): badges on cards, a "Filtered out" tab listing hidden vacancies with their reasons.
 */
test.describe('filters @filters', () => {
  // work_format profile, unverified badges.
  test('remote-only profile: Kyiv-only stays with "unverified: work format", office-only Lviv hidden', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await vacancies.filters.open();
    await page.getByRole('checkbox', { name: 'Remote OK' }).check();
    await page.getByRole('checkbox', { name: 'Office OK' }).uncheck();
    await page.getByRole('checkbox', { name: 'Hybrid OK' }).uncheck();
    await expect(vacancies.card('Kashtan Labs').badge('unverified: work format')).toBeVisible();
    await expect(vacancies.card('Lion Tech').root).toHaveCount(0);
  });

  // hybrid + my_locations, restricted remote.
  test('hybrid in my city visible; "Remote (US only)" hidden', async ({ page, vacancies }) => {
    await vacancies.goto();
    await vacancies.filters.open();
    await page.getByRole('checkbox', { name: 'Hybrid OK' }).check();
    await page.getByLabel('My locations').fill('Kyiv');
    await vacancies.filters.fillText(page.getByLabel('My countries'), 'Ukraine');
    await expect(vacancies.card('Pechersk Systems').root).toBeVisible();
    await expect(vacancies.card('Stateside Apps').root).toHaveCount(0);
  });

  test('two countries survive a reload', async ({ page, vacancies }) => {
    await vacancies.goto();
    await vacancies.filters.fillText(page.getByLabel('My countries'), 'Romania');
    await expect(page).toHaveURL(/[?&]country=Romania/);
    await vacancies.filters.fillText(page.getByLabel('My countries'), 'Ukraine');
    await expect(page).toHaveURL(/[?&]country=Romania&country=Ukraine/);
    await vacancies.reload();
    await vacancies.filters.open();
    await expect(vacancies.filters.chips('My countries')).toHaveText(['Romania', 'Ukraine']);
    await expect(vacancies.card('Stateside Apps').root).toHaveCount(0);
  });

  // salary is UNKNOWN when missing; currency conversion.
  test('salary: no salary visible, below min hidden, converted currency displayed', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await vacancies.filters.open();
    await page.getByLabel('Profile min salary (USD)').fill('3000');
    await page.getByLabel('Profile min salary (USD)').press('Enter');
    await expect(vacancies.card('Quiet Pay').badge('unverified: salary')).toBeVisible();
    await expect(vacancies.card('Budget Soft').root).toHaveCount(0);
    await expect(vacancies.card('Euro Digital').root).toContainText(/≈\s?\$?[\d,]+.*USD/);
    await expect(vacancies.card('Hryvnia Group').root).toContainText(/≈\s?\$?[\d,]+.*USD/);
  });

  // must_have with the synonyms map.
  test('must-have Angular hides AngularJS-only; "Java Developer" does not match JavaScript', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await vacancies.filters.open();
    await page.getByLabel('Must have', { exact: true }).fill('Angular');
    await page.getByLabel('Must have', { exact: true }).press('Enter');
    await expect(vacancies.card('Legacy Corp').root).toHaveCount(0);
    await page.getByLabel('Must have', { exact: true }).fill('JavaScript');
    await page.getByLabel('Must have', { exact: true }).press('Enter');
    await expect(vacancies.card('Script House').root).toBeVisible();
    await expect(vacancies.card('Enterprise Beans').root).toHaveCount(0);
  });

  // exclusion filters + "Filtered out" view with reasons.
  test('exclude keyword and blacklisted company are hidden and listed in "Filtered out"', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await vacancies.filters.open();
    await page.getByLabel('Exclude keywords (profile)').fill('gambling');
    await vacancies.filters.openSection('Companies');
    await page.getByLabel('Company blacklist').fill('Shady Outsourcing');
    await page.getByLabel('Company blacklist').press('Enter');
    await expect(vacancies.card('Lucky Spin').root).toHaveCount(0);
    await expect(vacancies.card('Shady Outsourcing').root).toHaveCount(0);
    await page.getByRole('tab', { name: 'Filtered out' }).click();
    await expect(vacancies.card('Lucky Spin').root).toContainText("excluded keyword 'gambling'");
    await expect(vacancies.card('Shady Outsourcing').root).toContainText(
      /company '.*' is blacklisted/,
    );
  });

  test('miltech is hidden by default, shown on request and after a reload', async ({
    api,
    page,
    vacancies,
  }) => {
    await api.seed({
      vacancies: [
        {
          title: 'Frontend Developer',
          company: 'Азов, 1 корпус НГУ',
          source: 'dou',
          external_id: 'miltech-1',
          published_at: '2026-12-01T09:00:00Z',
        },
      ],
    });
    const card = vacancies.card('Азов, 1 корпус НГУ').root;
    await vacancies.goto('?tab=filtered');
    await expect(card).toContainText("miltech/military: 'НГУ' in company");
    await page.getByRole('tab', { name: 'Matches' }).click();
    await expect(vacancies.cards.first()).toBeVisible();
    await expect(card).toHaveCount(0);
    await vacancies.filters.openSection('Companies');
    const show = page.getByRole('checkbox', { name: 'Show miltech and military vacancies' });
    await show.check();
    await expect(page).toHaveURL(/[?&]miltech=show/);
    await expect(card).toBeVisible();
    await vacancies.reload();
    await expect(card).toBeVisible();
    await vacancies.filters.open();
    await expect(show).toBeChecked();
  });

  test('changing a filter re-evaluates without a page reload', async ({ page, vacancies }) => {
    await vacancies.goto();
    await page.evaluate(() => ((window as { __noReload?: boolean }).__noReload = true));
    await vacancies.filters.fillText(vacancies.filters.exclude, 'Angular');
    await expect(vacancies.card('Kashtan Labs').root).toHaveCount(0);
    await expect(vacancies.card('Snake Works').root).toBeVisible();
    expect(await page.evaluate(() => (window as { __noReload?: boolean }).__noReload)).toBe(true);
  });

  test('filters persist in the URL and survive a reload', async ({ page, vacancies }) => {
    await vacancies.goto();
    await vacancies.filters.searchFor('Remote');
    const narrowed = page.waitForResponse(
      (r) => r.url().includes('/api/vacancies?') && r.url().includes('sources=djinni'),
    );
    await vacancies.filters.pick(vacancies.filters.sources, 'djinni');
    await narrowed;
    await expect(page).toHaveURL(/[?&]q=Remote/);
    await expect(page).toHaveURL(/[?&]sources=djinni/);
    await expect(vacancies.total).not.toHaveText(`${BASE.visibleTotal} vacancies`);
    const total = await vacancies.total.textContent();

    await vacancies.reload();
    await vacancies.filters.open();
    await expect(vacancies.filters.search).toHaveValue('Remote');
    await expect(vacancies.filters.sources.getByRole('checkbox', { name: 'djinni' })).toBeChecked();
    await expect(vacancies.total).toHaveText(total!);
  });

  test('an old link is rewritten to the new params and restores the view', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto(
      '?exclude_companies=Shady%20Outsourcing%20LLC&exclude=gambling&remote=true',
    );
    await expect(page).toHaveURL(/[?&]exclude_kw=gambling/);
    await expect(page).toHaveURL(/[?&]blacklist=Shady/);
    await expect(page).toHaveURL(/[?&]remote_ok=1&hybrid_ok=0&office_ok=0/);
    await expect(page).not.toHaveURL(/[?&](exclude|exclude_companies|remote)=/);
    await vacancies.filters.open();
    await expect(vacancies.filters.chips('Exclude keywords (profile)')).toHaveText(['gambling']);
    await expect(vacancies.filters.chips('Company blacklist')).toHaveText([
      'Shady Outsourcing LLC',
    ]);
    await expect(page.getByRole('checkbox', { name: 'Remote OK' })).toBeChecked();
    await expect(page.getByRole('checkbox', { name: 'Hybrid OK' })).not.toBeChecked();
    await expect(page.getByRole('checkbox', { name: 'Office OK' })).not.toBeChecked();
    await vacancies.filters.searchFor('Angular');
    // remote_ok only: an unstated work format is UNKNOWN and stays (ADR 0001)
    await expect(vacancies.card('Kashtan Labs').badge('unverified: work format')).toBeVisible();
    await expect(vacancies.card('Lucky Spin').root).toHaveCount(0);
    await expect(vacancies.card('Shady Outsourcing').root).toHaveCount(0);
    await expect(vacancies.card('Budget Soft').root).toBeVisible();
  });
});
