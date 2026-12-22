import { expect, test } from '../fixtures/test-fixtures';
import { LoginPage } from '../pages/login-page';

const ANN = { email: 'ann@example.com', password: 'a long enough phrase' };

test.describe('sign-in @auth', () => {
  test.use({ signedIn: false });
  test.beforeEach(async ({ api }) => {
    await api.createUser(ANN);
  });

  test('wrong password: a generic error; then back to the original page', async ({ page }) => {
    const login = new LoginPage(page);
    await page.goto('/vacancies?q=monorepo');
    await expect(page).toHaveURL(/\/login\?next=/);
    await expect(page.getByRole('navigation')).toHaveCount(0);
    await login.signIn(ANN.email, 'not the password');
    await expect(login.alert).toHaveText('Email or password is incorrect.');
    await login.signIn('nobody@example.com', ANN.password);
    await expect(login.alert).toHaveText('Email or password is incorrect.');
    await login.signIn(ANN.email, ANN.password);
    await expect(page).toHaveURL(/\/vacancies\?q=monorepo$/);
    await expect(page.getByTestId('vacancy-card')).toHaveCount(1);
  });

  test('sign out: protected pages ask to sign in again', async ({ page }) => {
    await page.goto('/pipeline');
    await new LoginPage(page).signIn(ANN.email, ANN.password);
    await page.getByRole('button', { name: `Account: ${ANN.email}, user` }).click();
    await page.getByRole('menuitem', { name: 'Sign out' }).click();
    await expect(page).toHaveURL(/\/login$/);
    await page.goto('/pipeline');
    await expect(page).toHaveURL(/\/login\?next=%2Fpipeline$/);
  });

  test('changing the password keeps this session', async ({ page }) => {
    await page.goto('/account');
    await new LoginPage(page).signIn(ANN.email, ANN.password);
    await page.getByLabel('Current password').fill(ANN.password);
    await page.getByLabel('New password', { exact: true }).fill('another long phrase');
    await page.getByLabel('Confirm new password').fill('another long phrase');
    await page.getByRole('button', { name: 'Change password' }).click();
    await expect(page.getByText('Password changed.')).toBeVisible();
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Account' })).toBeVisible();
  });
});

test('an expired session goes to sign-in with a notice @auth', async ({ context, page }) => {
  await page.goto('/pipeline');
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible();
  await page.waitForLoadState('networkidle'); // else the board's own request may get the 401
  await context.clearCookies();
  await page.getByRole('link', { name: 'Filter profiles' }).click();
  await expect(page).toHaveURL(/\/login\?next=%2Fprofiles&reason=expired$/);
  await expect(page.getByRole('status')).toContainText('go back to Filter profiles');
});
