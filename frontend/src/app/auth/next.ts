import { Route } from '@angular/router';

/** Pages without a session: no nav, never a `next`, and the interceptor leaves them alone. */
export const isSignedOutUrl = (url: string): boolean => /^\/(login|invite\/)/.test(url);

/**
 * Where to go after sign-in (docs/UI_DESIGN.md, Multi-user routes): a path of this app, else
 * /vacancies. Browsers drop tab/CR/LF, so "/\t/evil.com" would become "//evil.com".
 */
export function safeNext(next: string | null | undefined): string {
  const ok = !!next && /^\/(?![/\\])[^\\\s\p{Cc}]*$/u.test(next) && !isSignedOutUrl(next);
  return ok ? next : '/vacancies';
}

/** The title of the route a validated `next` leads to; never the raw param. */
export function pageName(next: string, routes: Route[]): string {
  const parts = next.split(/[?#]/)[0].split('/').slice(1);
  for (const r of routes) {
    const path = r.path?.split('/') ?? [];
    const same =
      path.length === parts.length && path.every((p, i) => p.startsWith(':') || p === parts[i]);
    if (same && typeof r.title === 'string') return r.title;
    const child = r.children && pageName(next, r.children);
    if (child && child !== 'your page') return child;
  }
  return 'your page';
}
