import { expect, test } from '../fixtures/test-fixtures';

test('no page breaks the Content-Security-Policy', async ({ api, page, newContext }) => {
  const violations: string[] = [];
  const guest = await (await newContext()).newPage();
  for (const p of [page, guest]) {
    await p.exposeFunction('cspViolation', (what: string) => violations.push(what));
    await p.addInitScript(() => {
      document.addEventListener('securitypolicyviolation', (e) => {
        const report = (window as unknown as { cspViolation: (s: string) => void }).cspViolation;
        report(`${location.pathname}: ${e.violatedDirective} ${e.blockedURI}`);
      });
    });
  }
  await page.goto('/vacancies');
  await page.evaluate(() => {
    document.body.insertAdjacentHTML('beforeend', '<img src="x" onerror="window.pwned = 1">');
  });
  await expect.poll(() => violations.length).toBeGreaterThan(0); // inline script is refused
  expect(await page.evaluate(() => 'pwned' in window)).toBe(false);
  violations.length = 0;

  const { items } = await (await api.request.get('/api/vacancies')).json();
  const signedIn = ['dashboard', 'vacancies', `vacancies/${items[0].id}`, 'pipeline', 'profiles'];
  for (const [p, paths] of [
    [page, [...signedIn, 'sources', 'account', 'admin/users']],
    [guest, ['login', 'invite/unknown']],
  ] as const)
    for (const path of paths) {
      await p.goto(`/${path}`);
      await expect(p.getByRole('heading').first()).toBeVisible();
      expect(new URL(p.url()).pathname).toBe(`/${path}`); // not redirected
    }
  expect(violations).toEqual([]);
});
