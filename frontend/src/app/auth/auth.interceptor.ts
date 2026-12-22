import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, throwError } from 'rxjs';
import { AuthStore } from './auth.store';

/** The role changed under us. The interceptor says so: the caller shows no error of its own. */
export const isAdminRequired = (e: unknown): boolean =>
  e instanceof HttpErrorResponse && e.status === 403 && e.error?.detail === 'admin_required';

/** MU-8: an expired session goes to /login, a lost admin role refreshes the UI. The caller still
 *  gets its error. Same-origin requests carry the cookie by themselves. */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthStore);
  return next(req).pipe(
    catchError((e: unknown) => {
      if (e instanceof HttpErrorResponse && req.url !== '/api/auth/login') {
        if (e.status === 401) auth.expired();
        if (isAdminRequired(e)) void auth.adminRequired();
      }
      return throwError(() => e);
    }),
  );
};
