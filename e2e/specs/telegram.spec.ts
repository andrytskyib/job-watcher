import { expect, test } from '../fixtures/test-fixtures';

test('a chat id is saved per user and shown on Filter profiles', async ({ api, page }) => {
  await api.request.post('/api/profiles', { data: { name: 'Main', notify: true } });
  await page.goto('/profiles');
  await expect(page.getByText('on, but no chat set')).toBeVisible();
  await page.getByRole('link', { name: 'Set chat on Account' }).click();
  const card = page.getByRole('region', { name: 'Telegram notifications' });
  await expect(card.getByRole('status')).toContainText('Not set');
  await card.getByLabel('Chat id').fill('@me');
  await card.getByRole('button', { name: 'Save' }).click();
  await expect(card.getByRole('alert')).toContainText('A chat id is a number');
  await card.getByLabel('Chat id').fill('-1001234567890');
  await card.getByRole('button', { name: 'Save' }).click();
  await expect(card.getByRole('status')).toContainText('Messages go to chat -1001234567890.');
  await page.reload();
  await expect(card.getByRole('status')).toContainText('Connected');
  await card.getByRole('link', { name: 'Filter profiles' }).click();
  await expect(page.getByTestId('telegram-note')).toContainText('your chat -1001234567890');
  await expect(page.getByText('one message per run')).toBeVisible();
});
