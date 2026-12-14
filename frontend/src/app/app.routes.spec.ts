import { Route } from '@angular/router';
import { routes } from './app.routes';

describe('routes', () => {
  it('lazy-loads each page', async () => {
    const pages = routes.filter((r): r is Route & { loadComponent: () => Promise<unknown> } =>
      Boolean(r.loadComponent),
    );
    expect(pages.map((r) => r.path)).toEqual([
      'dashboard',
      'vacancies',
      'vacancies/:id',
      'pipeline',
      'profiles',
      'sources',
    ]);
    for (const r of pages) expect(await r.loadComponent()).toBeTruthy();
  });
});
