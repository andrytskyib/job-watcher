import { expect, test } from '../fixtures/test-fixtures';

// TODO(pipeline page): kanban board at /pipeline with one column per status.
test.describe('pipeline', () => {
  test.fixme('drag saved → applied → interview persists', async ({ pipeline }) => {
    await pipeline.goto();
    const card = () => pipeline.page.getByRole('listitem').filter({ hasText: 'Saved Co' });
    await expect(pipeline.card('saved', 'Saved Co')).toBeVisible();
    await card().dragTo(pipeline.column('applied'));
    await expect(pipeline.card('applied', 'Saved Co')).toBeVisible();
    await card().dragTo(pipeline.column('interview'));
    await expect(pipeline.card('interview', 'Saved Co')).toBeVisible();
    await pipeline.page.reload();
    await expect(pipeline.card('interview', 'Saved Co')).toBeVisible();
  });

  test.fixme('keyboard alternative moves a card between columns', async ({ page, pipeline }) => {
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
});
