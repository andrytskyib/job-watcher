import { HttpErrorResponse } from '@angular/common/http';

/** "Too many … Try again in N minutes." for a 429, N from Retry-After, at least 1. */
export function tooMany(what: string, e: HttpErrorResponse): string {
  const seconds = Number(e.headers.get('Retry-After') || NaN);
  if (!Number.isFinite(seconds)) return `Too many ${what}. Try again later.`;
  const n = Math.max(1, Math.ceil(seconds / 60));
  return `Too many ${what}. Try again in ${n} minute${n === 1 ? '' : 's'}.`;
}
