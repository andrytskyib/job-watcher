import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthStore } from './auth.store';
import { safeNext } from './next';

/** Every page but /login and /invite needs a session. The API enforces it; this is the UI side. */
export const authGuard: CanActivateFn = async (_route, state) => {
  const auth = inject(AuthStore);
  const router = inject(Router);
  await auth.ready();
  if (auth.failed(state.url)) return false;
  return !!auth.me() || router.createUrlTree(['/login'], { queryParams: { next: state.url } });
};

/** /login while signed in goes straight on. */
export const signedOutGuard: CanActivateFn = async (route, state) => {
  const auth = inject(AuthStore);
  const router = inject(Router);
  await auth.ready();
  if (auth.failed(state.url)) return false;
  return !auth.me() || router.parseUrl(safeNext(route.queryParamMap.get('next')));
};
