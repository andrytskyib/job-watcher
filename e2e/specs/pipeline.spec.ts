import { expect, test } from '../fixtures/test-fixtures';

test.describe('pipeline', () => {
  test('drag saved → applied → interview persists', async ({ pipeline }) => {
    await pipeline.goto();
    const card = () => pipeline.page.getByRole('listitem').filter({ hasText: 'Saved Co' });
    await expect(pipeline.card('saved', 'Saved Co')).toBeVisible();
    await pipeline.drag(card(), 'applied');
    await expect(pipeline.card('applied', 'Saved Co')).toBeVisible();
    await pipeline.drag(card(), 'interview');
    await expect(pipeline.card('interview', 'Saved Co')).toBeVisible();
    await pipeline.page.reload();
    await expect(pipeline.card('interview', 'Saved Co')).toBeVisible();
  });

  test('keyboard alternative moves a card between columns', async ({ page, pipeline }) => {
    await pipeline.goto();
    const card = pipeline.card('saved', 'Saved Co');
    await card.focus();
    await page.keyboard.press('Space'); // pick up (CDK drag-drop keyboard support)
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('Space'); // drop
    await expect(pipeline.card('applied', 'Saved Co')).toBeVisible();
    await page.reload();
    await expect(pipeline.card('applied', 'Saved Co')).toBeVisible();
  });

  test('arrow buttons move a card and announce it', async ({ page, pipeline }) => {
    await pipeline.goto();
    await pipeline
      .card('applied', 'Applied Labs')
      .getByRole('button', { name: 'Move to interview' })
      .click();
    await expect(pipeline.card('interview', 'Applied Labs')).toBeVisible();
    await expect(page.getByRole('status')).toContainText('moved to interview');
    await page.reload();
    await expect(pipeline.card('interview', 'Applied Labs')).toBeVisible();
  });

  test('a move shows when the card entered its column, also after reload', async ({
    page,
    pipeline,
  }) => {
    await page.clock.setFixedTime(new Date('2026-12-01T10:00:00Z')); // the backend's FAKE_NOW
    await pipeline.goto();
    const card = () => pipeline.card('interview', 'Applied Labs');
    await pipeline
      .card('applied', 'Applied Labs')
      .getByRole('button', { name: 'Move to interview' })
      .click();
    await expect(card()).toContainText('interview just now');
    await page.reload();
    await expect(card()).toContainText('interview just now');
  });

  test('only the board scrolls sideways, never the page', async ({ page, pipeline }) => {
    await pipeline.goto();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
