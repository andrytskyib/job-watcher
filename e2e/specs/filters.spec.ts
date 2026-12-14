import { BASE, expect, test } from '../fixtures/test-fixtures';

/**
 * Profile filters (docs/FILTERS.md) need the filter engine + a profile UI, which don't exist
 * yet. The assumed UI: a "Profile" form on /vacancies, badges on cards, a "Filtered out" tab
 * listing hidden vacancies with their reasons.
 */
test.describe('filters @filters', () => {
  // TODO(filter engine + profile UI): work_format profile, unverified badges.
  test.fixme('remote-only profile: Kyiv-only stays with "unverified: work format", office-only Lviv hidden', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await page.getByRole('checkbox', { name: 'Remote OK' }).check();
    await page.getByRole('checkbox', { name: 'Office OK' }).uncheck();
    await page.getByRole('checkbox', { name: 'Hybrid OK' }).uncheck();
    await expect(vacancies.card('Kashtan Labs').badge('unverified: work format')).toBeVisible();
    await expect(vacancies.card('Lion Tech').root).toHaveCount(0);
  });

  // TODO(filter engine + profile UI): hybrid + my_locations, restricted remote.
  test.fixme('hybrid in my city visible; "Remote (US only)" hidden', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await page.getByRole('checkbox', { name: 'Hybrid OK' }).check();
    await page.getByLabel('My locations').fill('Kyiv');
    await page.getByLabel('My country').fill('Ukraine');
    await page.getByLabel('My country').press('Enter');
    await expect(vacancies.card('Pechersk Systems').root).toBeVisible();
    await expect(vacancies.card('Stateside Apps').root).toHaveCount(0);
  });

  // TODO(filter engine + profile UI): salary is UNKNOWN when missing; currency conversion.
  test.fixme('salary: no salary visible, below min hidden, converted currency displayed', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await page.getByLabel('Profile min salary (USD)').fill('3000');
    await page.getByLabel('Profile min salary (USD)').press('Enter');
    await expect(vacancies.card('Quiet Pay').badge('unverified: salary')).toBeVisible();
    await expect(vacancies.card('Budget Soft').root).toHaveCount(0);
    await expect(vacancies.card('Euro Digital').root).toContainText(/≈\s?\$?[\d,]+.*USD/);
    await expect(vacancies.card('Hryvnia Group').root).toContainText(/≈\s?\$?[\d,]+.*USD/);
  });

  // TODO(filter engine + profile UI): must_have with the synonyms map.
  test.fixme('must-have Angular hides AngularJS-only; "Java Developer" does not match JavaScript', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await page.getByLabel('Must have').fill('Angular');
    await page.getByLabel('Must have').press('Enter');
    await expect(vacancies.card('Legacy Corp').root).toHaveCount(0);
    await page.getByLabel('Must have').fill('JavaScript');
    await page.getByLabel('Must have').press('Enter');
    await expect(vacancies.card('Script House').root).toBeVisible();
    await expect(vacancies.card('Enterprise Beans').root).toHaveCount(0);
  });

  // TODO(filter engine + profile UI): exclusion filters + "Filtered out" view with reasons.
  test.fixme('exclude keyword and blacklisted company are hidden and listed in "Filtered out"', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await page.getByLabel('Exclude keywords (profile)').fill('gambling');
    await page.getByLabel('Company blacklist').fill('Shady Outsourcing');
    await page.getByLabel('Company blacklist').press('Enter');
    await expect(vacancies.card('Lucky Spin').root).toHaveCount(0);
    await expect(vacancies.card('Shady Outsourcing').root).toHaveCount(0);
    await page.getByRole('tab', { name: 'Filtered out' }).click();
    await expect(vacancies.card('Lucky Spin').root).toContainText('exclude keyword: gambling');
    await expect(vacancies.card('Shady Outsourcing').root).toContainText('blacklisted company');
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
    await vacancies.filters.pick(vacancies.filters.sources, 'djinni');
    await expect(page).toHaveURL(/[?&]q=Remote/);
    await expect(page).toHaveURL(/[?&]sources=djinni/);
    const total = await vacancies.total.textContent();
    expect(total).not.toBe(`${BASE.visibleTotal} vacancies`);

    await vacancies.reload();
    await vacancies.filters.open();
    await expect(vacancies.filters.search).toHaveValue('Remote');
    await expect(vacancies.filters.sources).toContainText('djinni');
    await expect(vacancies.total).toHaveText(total!);
  });

  test('opening a filtered URL restores the view', async ({ vacancies }) => {
    await vacancies.goto(
      '?exclude_companies=Shady%20Outsourcing%20LLC&exclude=gambling&remote=true',
    );
    await vacancies.filters.open();
    await expect(vacancies.filters.exclude).toHaveValue('gambling');
    await expect(vacancies.filters.excludeCompanies).toHaveValue('Shady Outsourcing LLC');
    await expect(vacancies.filters.remoteOnly).toBeChecked();
    await vacancies.filters.searchFor('Angular');
    // remote=true maps to remote_ok only: an unstated work format is UNKNOWN and stays (ADR 0001)
    await expect(vacancies.card('Kashtan Labs').root).toBeVisible();
    await expect(vacancies.card('Lucky Spin').root).toHaveCount(0);
    await expect(vacancies.card('Shady Outsourcing').root).toHaveCount(0);
    await expect(vacancies.card('Budget Soft').root).toBeVisible();
  });
});
