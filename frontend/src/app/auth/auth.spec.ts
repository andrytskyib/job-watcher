import { HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { firstValueFrom } from 'rxjs';
import { ApiService, Me } from '../api.service';
import { adminGuard, authGuard, readyGuard, signedOutGuard } from './auth.guards';
import { authInterceptor } from './auth.interceptor';
import { AuthStore } from './auth.store';
import { LoginPage } from './login.page';
import { pageName, safeNext } from './next';

@Component({ template: 'page' })
class Blank {}

const ANN: Me = { id: 1, email: 'ann@x.io', role: 'user' };
const no = (status: number) => ({ status, statusText: 'x' });
const tick = () => new Promise((r) => setTimeout(r));

const page = (path: string, title: string) => ({ path, title, component: Blank });
const ROUTES = [
  { path: 'login', title: 'Sign in', canActivate: [signedOutGuard], component: LoginPage },
  { ...page('invite/:token', 'Invite'), canActivate: [readyGuard] },
  {
    path: '',
    canActivate: [authGuard],
    children: [
      page('vacancies', 'Vacancies'),
      page('vacancies/:id', 'Vacancy'),
      page('pipeline', 'Pipeline'),
      { ...page('admin/users', 'Users'), canActivate: [adminGuard] },
    ],
  },
];

async function setup(url: string, me: Me | number) {
  TestBed.configureTestingModule({
    providers: [
      provideRouter(ROUTES, withComponentInputBinding()),
      provideHttpClient(withInterceptors([authInterceptor])),
      provideHttpClientTesting(),
    ],
  });
  const http = TestBed.inject(HttpTestingController);
  const router = TestBed.inject(Router);
  const auth = TestBed.inject(AuthStore);
  const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
  const harness = await RouterTestingHarness.create();
  const nav = harness.navigateByUrl(url).catch(() => null);
  await tick();
  const answer = (m: Me | number) => {
    const req = http.expectOne('/api/auth/me');
    if (typeof m === 'number') req.flush('x', no(m));
    else req.flush(m);
  };
  for (const req of http.match('/api/auth/me'))
    if (typeof me === 'number') req.flush('x', no(me));
    else req.flush(me);
  await nav;
  const el = () => harness.routeNativeElement!;
  const settle = async () => {
    await tick();
    harness.detectChanges();
  };
  return { http, router, auth, snack, el, settle, answer };
}

describe('safeNext', () => {
  it.each(['/pipeline', '/vacancies?must=C%2B%2B&q=a', '/vacancies/7#x', '/'])('keeps %s', (n) =>
    expect(safeNext(n)).toBe(n),
  );
  it.each([
    null,
    undefined,
    '',
    'pipeline',
    'https://evil.com',
    '//evil.com',
    '/\\evil.com',
    '/\t/evil.com',
    '/a\\b',
    '/a b',
    '/a\nb',
    '/a\u0000b',
    '/login',
    '/login?next=/login',
    '/invite/token',
  ])('replaces %j', (n) => expect(safeNext(n)).toBe('/vacancies'));
});

describe('pageName', () => {
  it('names the route, never the raw param', () => {
    expect(pageName('/pipeline?x=1', ROUTES)).toBe('Pipeline');
    expect(pageName('/vacancies/7', ROUTES)).toBe('Vacancy');
    expect(pageName('/nope/<b>', ROUTES)).toBe('your page');
  });
});

describe('guards', () => {
  it('signed out: to /login with the original URL; /me is read once', async () => {
    const { router, http } = await setup('/vacancies?q=a', 401);
    expect(router.url).toBe('/login?next=%2Fvacancies%3Fq%3Da');
    await router.navigateByUrl('/pipeline');
    expect(router.url).toBe('/login?next=%2Fpipeline');
    http.expectNone('/api/auth/me');
  });

  it('signed in: opens the page; /login goes straight on to a valid next', async () => {
    const { router } = await setup('/pipeline', ANN);
    expect(router.url).toBe('/pipeline');
    await router.navigateByUrl('/login?next=%2Fvacancies%2F7');
    expect(router.url).toBe('/vacancies/7');
    await router.navigateByUrl('/login?next=%2F%2Fevil.com');
    expect(router.url).toBe('/vacancies');
  });

  it('a failing /me is not a sign-out', async () => {
    const { router, auth } = await setup('/pipeline', 500);
    expect(auth.state()).toBe('error');
    expect(router.url).toBe('/');
  });

  it('an invite link opens signed in or not, once /me has answered', async () => {
    const { router, auth } = await setup('/invite/t0k', 401);
    expect([router.url, auth.state()]).toEqual(['/invite/t0k', 'ready']);
  });

  it('admin pages send a normal user to /vacancies', async () => {
    const { router, auth } = await setup('/admin/users', ANN);
    expect(router.url).toBe('/vacancies');
    auth.me.set({ ...ANN, role: 'admin' });
    await router.navigateByUrl('/admin/users');
    expect(router.url).toBe('/admin/users');
  });

  it.each(['/vacancies?q=a', '/invite/t0k', '/login?next=%2Fpipeline'])(
    'Retry after a failing /me opens %s',
    async (url) => {
      const { router, auth, answer } = await setup(url, 500);
      let done = auth.retry();
      answer(503);
      await done;
      expect(auth.state()).toBe('error');
      done = auth.retry();
      answer(ANN);
      await done;
      expect(router.url).toBe(url.startsWith('/login') ? '/pipeline' : url);
    },
  );
});

describe('interceptor', () => {
  it('several 401s: one redirect to /login with the notice', async () => {
    const { http, router, auth } = await setup('/pipeline', ANN);
    const go = vi.spyOn(router, 'navigate');
    const api = TestBed.inject(ApiService);
    const status = (e: HttpErrorResponse) => e.status;
    const calls = [
      firstValueFrom(api.listSources()).catch(status),
      firstValueFrom(api.summary()).catch(status),
    ];
    http.expectOne('/api/sources').flush('x', no(401));
    http.expectOne('/api/vacancies/summary').flush('x', no(401));
    expect(await Promise.all(calls)).toEqual([401, 401]); // the callers still see it
    await tick();
    expect(go).toHaveBeenCalledTimes(1);
    expect(router.url).toBe('/login?next=%2Fpipeline&reason=expired');
    expect(auth.me()).toBeNull();
  });

  it('never redirects from an invite link', async () => {
    const { http, router, auth } = await setup('/invite/secret', ANN);
    auth.me.set(ANN);
    firstValueFrom(TestBed.inject(ApiService).summary()).catch(() => null);
    http.expectOne('/api/vacancies/summary').flush('x', no(401));
    await tick();
    expect(router.url).toBe('/invite/secret');
  });

  it('admin_required: follows the new role and leaves admin pages; other 403s do nothing', async () => {
    const { http, router, auth, snack, answer } = await setup('/admin/users', {
      ...ANN,
      role: 'admin',
    });
    const forbid = (detail: string) => {
      firstValueFrom(TestBed.inject(ApiService).summary()).catch(() => null);
      http.expectOne('/api/vacancies/summary').flush({ detail }, no(403));
    };
    forbid('Cross-origin');
    http.expectNone('/api/auth/me');
    forbid('admin_required');
    answer(ANN);
    await tick();
    expect(snack).toHaveBeenCalledWith('Admins only', 'OK', { duration: 5000 });
    expect(auth.isAdmin()).toBe(false);
    expect(router.url).toBe('/vacancies');
  });
});

describe('sign out', () => {
  it('ends the session, then /login; a failure keeps you signed in and says so', async () => {
    const { http, router, auth, snack } = await setup('/pipeline', ANN);
    let done = auth.signOut();
    http.expectOne('/api/auth/logout').flush('x', no(500));
    await done;
    expect(auth.me()).toEqual(ANN);
    expect(snack).toHaveBeenCalledWith('Could not sign out. Try again.', 'OK', { duration: 5000 });
    done = auth.signOut();
    http.expectOne({ url: '/api/auth/logout', method: 'POST' }).flush(null);
    await done;
    expect(router.url).toBe('/login');
  });
});

describe('LoginPage', () => {
  async function open(url: string) {
    const s = await setup(url, 401);
    const input = (id: string) => s.el().querySelector<HTMLInputElement>('#' + id)!;
    const submit = async () => {
      input('email').value = 'ann@x.io';
      input('password').value = 'secret phrase';
      s.el()
        .querySelector('form')!
        .dispatchEvent(new Event('submit', { cancelable: true }));
      await s.settle();
      return s.http.expectOne({ url: '/api/auth/login', method: 'POST' });
    };
    const alert = () => s.el().querySelector('[role="alert"]')?.textContent?.trim();
    await s.settle();
    return { ...s, input, submit, alert };
  }

  it('signs in and returns to the original page', async () => {
    const { el, submit, settle, answer, router } = await open(
      '/login?next=%2Fpipeline&reason=expired',
    );
    expect(el().querySelector('[role="status"]')!.textContent).toContain('go back to Pipeline.');
    const req = await submit();
    expect(req.request.body).toEqual({ email: 'ann@x.io', password: 'secret phrase' });
    const button = el().querySelector<HTMLButtonElement>('[type="submit"]')!;
    expect(button.disabled).toBe(true);
    expect(button.textContent).toContain('Signing in…');
    req.flush(null);
    await tick();
    answer(ANN);
    await settle();
    expect(router.url).toBe('/pipeline');
  });

  it('signed in, but /me fails: Retry still opens the original page', async () => {
    const { submit, answer, auth, router } = await open('/login?next=%2Fpipeline');
    (await submit()).flush(null);
    await tick();
    answer(500);
    await tick();
    expect(auth.state()).toBe('error');
    const done = auth.retry();
    answer(ANN);
    await done;
    expect(router.url).toBe('/pipeline');
  });

  it('an unknown reason shows no notice', async () => {
    const { el } = await open('/login?reason=other');
    expect(el().querySelector('[role="status"]')).toBeNull();
  });

  it('wrong credentials mark the fields; the form can be sent again', async () => {
    const { submit, settle, alert, input } = await open('/login');
    (await submit()).flush('x', no(401));
    await settle();
    expect(alert()).toBe('Email or password is incorrect.');
    expect(input('email').getAttribute('aria-invalid')).toBe('true');
    expect(input('email').getAttribute('aria-describedby')).toBe('login-msg');
    (await submit()).flush({ detail: 'account_deactivated' }, no(403));
    await settle();
    expect(alert()).toContain('This account is deactivated');
    expect(input('email').getAttribute('aria-invalid')).toBeNull();
  });

  it.each([
    ['30', 'Try again in 1 minute.'],
    ['61', 'Try again in 2 minutes.'],
    ['', 'Try again later.'],
  ])('429 with Retry-After %j', async (retry, text) => {
    const { submit, settle, alert } = await open('/login');
    const headers: Record<string, string> = retry ? { 'Retry-After': retry } : {};
    (await submit()).flush('x', { ...no(429), headers });
    await settle();
    expect(alert()).toBe(`Too many sign-in attempts. ${text}`);
  });

  it('server and network failures', async () => {
    const { submit, settle, alert } = await open('/login');
    (await submit()).flush('x', no(503));
    await settle();
    expect(alert()).toContain('Could not reach the server');
    (await submit()).error(new ProgressEvent('error'));
    await settle();
    expect(alert()).toContain('Could not reach the server');
  });

  it('shows and hides the password', async () => {
    const { el, input, settle } = await open('/login');
    const eye = el().querySelector<HTMLButtonElement>('[aria-label="Show password"]')!;
    eye.click();
    await settle();
    expect(input('password').type).toBe('text');
    expect(eye.getAttribute('aria-pressed')).toBe('true');
  });
});
