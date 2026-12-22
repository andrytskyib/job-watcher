import type { Page } from '@playwright/test';
import { ADMIN, expect, test } from '../fixtures/test-fixtures';
import { LoginPage } from '../pages/login-page';

const ANN = 'ann@example.com';
const PASSWORD = 'a long enough phrase';

const link = (page: Page) => page.getByLabel(/^(Invite|Reset) link$/);

async function setPassword(page: Page, password: string, button: string) {
  await page.getByLabel('New password').fill(password);
  await page.getByLabel('Confirm password').fill(password);
  await page.getByRole('button', { name: button }).click();
  await expect(page).toHaveURL(/\/vacancies$/);
}

test('invite, set up, deactivate @users', async ({ page, newContext }) => {
  await page.goto('/admin/users');
  await expect(page.getByText('Only you so far.')).toBeVisible();
  await page.getByRole('button', { name: 'Invite user' }).first().click();
  await page.getByRole('dialog').getByLabel('Email').fill(ANN);
  await page.getByRole('button', { name: 'Create invite link' }).click();
  const url = await link(page).inputValue();
  await page.getByRole('button', { name: 'Done' }).click();
  await expect(page.getByRole('row', { name: ANN })).toContainText('invite pending');
  await expect(page.getByLabel(`Role for ${ADMIN}`)).toBeDisabled();

  const ann = await (await newContext()).newPage();
  await ann.goto(url);
  await expect(ann.getByLabel('Email')).toHaveValue(ANN);
  await setPassword(ann, PASSWORD, 'Create account and sign in');
  await expect(ann.getByRole('button', { name: `Account: ${ANN}, user` })).toBeVisible();
  await expect(ann.getByRole('link', { name: 'Users' })).toHaveCount(0);
  await ann.goto('/admin/users');
  await expect(ann).toHaveURL(/\/vacancies$/);

  const other = await (await newContext()).newPage();
  await other.goto(url);
  await expect(other.getByRole('heading', { name: "This link doesn't work" })).toBeVisible();

  await page.reload();
  await page.getByRole('button', { name: `Deactivate for ${ANN}` }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Deactivate' }).click();
  await expect(page.getByRole('row', { name: ANN })).toContainText('deactivated');
  await ann.getByRole('link', { name: 'Pipeline' }).click();
  await expect(ann).toHaveURL(/\/login\?next=%2Fpipeline&reason=expired$/);
  await new LoginPage(ann).signIn(ANN, PASSWORD);
  await expect(ann.getByRole('alert')).toContainText('This account is deactivated');
});

test('the nav shows the current page, also in the scrolling bar of a phone @users', async ({
  page,
}) => {
  await page.goto('/admin/users');
  const item = page.getByRole('link', { name: 'Users', exact: true });
  await expect(item).toHaveAttribute('aria-current', 'page');
  // What is on top at the item's centre: neither off screen nor under the sticky footer.
  const onTop = () =>
    item.evaluate((el) => {
      const r = el.getBoundingClientRect();
      return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    });
  await expect.poll(onTop).toBe(true);
});

test('a reset link sets a new password @users', async ({ api, page, newContext }) => {
  await api.createUser({ email: ANN, password: PASSWORD });
  await page.goto('/admin/users');
  await page.getByRole('button', { name: `Reset password for ${ANN}` }).click();
  await page.getByRole('button', { name: 'Reset and create link' }).click();
  const url = await link(page).inputValue();
  const ann = await (await newContext()).newPage();
  await ann.goto(url);
  await setPassword(ann, 'another long phrase', 'Set password and sign in');
});

test('a promoted user becomes an admin at once @users', async ({ api, page, newContext }) => {
  const context = await newContext();
  await context.addCookies([await api.createUser({ email: ANN })]);
  await page.goto('/admin/users');
  await page.getByLabel(`Role for ${ANN}`).selectOption('admin');
  await expect(page.getByText('Saved')).toBeVisible();
  await expect(page.getByLabel(`Role for ${ADMIN}`)).toBeEnabled();
  const ann = await context.newPage();
  await ann.goto('/admin/users');
  await expect(ann.getByRole('heading', { name: 'Users' })).toBeVisible();
});
