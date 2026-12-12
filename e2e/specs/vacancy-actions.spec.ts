import { expect, test } from '../fixtures/test-fixtures';

test.describe('vacancy actions', () => {
  test('save persists after reload', async ({ vacancies }) => {
    await vacancies.goto();
    const card = vacancies.card('Kashtan Labs');
    await card.saveButton.click();
    await expect(card.statusBadge).toHaveText('saved');
    await vacancies.reload();
    await expect(vacancies.card('Kashtan Labs').statusBadge).toHaveText('saved');
  });

  test('mark applied persists after reload', async ({ vacancies }) => {
    await vacancies.goto();
    await vacancies.card('Kashtan Labs').appliedButton.click();
    await expect(vacancies.card('Kashtan Labs').statusBadge).toHaveText('applied');
    await vacancies.reload();
    await expect(vacancies.card('Kashtan Labs').statusBadge).toHaveText('applied');
  });

  test('hide removes the card and persists after reload', async ({ vacancies }) => {
    await vacancies.goto('?q=NgRx%20and%20RxJS');
    await vacancies.expectTotal(1);
    await vacancies.card('Kashtan Labs').hideButton.click();
    await expect(vacancies.empty).toBeVisible();
    await vacancies.reload();
    await expect(vacancies.empty).toBeVisible();
    // Still reachable through the status filter.
    await vacancies.goto('?q=NgRx%20and%20RxJS&status=hidden');
    await expect(vacancies.card('Kashtan Labs').statusBadge).toHaveText('hidden');
  });

  test('note persists after reload', async ({ vacancies }) => {
    await vacancies.goto();
    await vacancies.openDrawer('Kashtan Labs');
    await vacancies.saveNotes('Call recruiter on Monday');
    await expect(vacancies.notes).toHaveValue('Call recruiter on Monday');
    await vacancies.reload();
    await vacancies.openDrawer('Kashtan Labs');
    await expect(vacancies.notes).toHaveValue('Call recruiter on Monday');
  });

  test('DOU + Djinni duplicate is one card with two source links', async ({ vacancies }) => {
    await vacancies.goto('?q=monorepo');
    await expect(vacancies.cards).toHaveCount(1);
    const links = vacancies.card('Duplex Software').sourceLinks;
    await expect(links).toHaveText(['dou', 'djinni']);
    await expect(links.nth(0)).toHaveAttribute('href', /example\.com\/jobs\/dou\//);
    await expect(links.nth(1)).toHaveAttribute('href', /example\.com\/jobs\/djinni\//);
  });

  test('drawer shows the description as text; seeded <script> never runs', async ({
    page,
    vacancies,
  }) => {
    await vacancies.goto();
    await vacancies.openDrawer('Inject Inc');
    await expect(vacancies.drawerDescription).toContainText('End of description.');
    // Rendered inert: the markup shows as text, no <img onerror> element exists.
    await expect(vacancies.drawerDescription).toContainText('<script>window.__xss=1</script>');
    await expect(vacancies.drawer.getByRole('img')).toHaveCount(0);
    expect(await page.evaluate(() => (window as { __xss?: unknown }).__xss)).toBeUndefined();
  });
});
