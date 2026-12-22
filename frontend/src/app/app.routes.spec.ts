import { Route } from '@angular/router';
import { routes } from './app.routes';
import { authGuard } from './auth/auth.guards';

describe('routes', () => {
  it('lazy-loads each page', async () => {
    const pages = routes
      .flatMap((r) => [r, ...(r.children ?? [])])
      .filter((r): r is Route & { loadComponent: () => Promise<unknown> } =>
        Boolean(r.loadComponent),
      );
    expect(pages.map((r) => r.path)).toEqual([
      'login',
      'dashboard',
      'vacancies',
      'vacancies/:id',
      'pipeline',
      'profiles',
      'sources',
      'account',
    ]);
    for (const r of pages) expect(await r.loadComponent()).toBeTruthy();
  });

  it('only /login is outside the session guard', () => {
    const open = routes.filter((r) => !r.canActivate?.includes(authGuard));
    expect(open.map((r) => r.path)).toEqual(['login']);
  });
});
