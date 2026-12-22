import { Route } from '@angular/router';
import { routes } from './app.routes';
import { adminGuard, authGuard } from './auth/auth.guards';

describe('routes', () => {
  it('lazy-loads each page', async () => {
    const pages = routes
      .flatMap((r) => [r, ...(r.children ?? [])])
      .filter((r): r is Route & { loadComponent: () => Promise<unknown> } =>
        Boolean(r.loadComponent),
      );
    expect(pages.map((r) => r.path)).toEqual([
      'login',
      'invite/:token',
      'dashboard',
      'vacancies',
      'vacancies/:id',
      'pipeline',
      'profiles',
      'sources',
      'account',
      'admin/users',
    ]);
    for (const r of pages) expect(await r.loadComponent()).toBeTruthy();
  });

  it('only /login and /invite are outside the session guard', () => {
    const open = routes.filter((r) => !r.canActivate?.includes(authGuard));
    expect(open.map((r) => r.path)).toEqual(['login', 'invite/:token']);
  });

  it('every admin page has the admin guard', () => {
    const pages = routes
      .flatMap((r) => r.children ?? [])
      .filter((r) => r.path?.startsWith('admin'));
    expect(pages.map((r) => r.path)).toEqual(['admin/users']);
    expect(pages.every((r) => r.canActivate?.includes(adminGuard))).toBe(true);
  });
});
