import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { AuthStore } from '../auth/auth.store';
import { InvitePage } from './invite.page';

const INVITE = { email: 'bob@x.io', kind: 'invite', role: 'user' };
const no = (status: number, headers = {}) => [{}, { status, statusText: 'x', headers }] as const;

describe('InvitePage', () => {
  async function render() {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(InvitePage);
    fixture.componentRef.setInput('token', 't0k');
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      TestBed.tick();
      await new Promise((r) => setTimeout(r));
      TestBed.tick();
      fixture.detectChanges();
    };
    const lookup = async (body: object, opts?: object) => {
      await settle();
      const req = http.expectOne('/api/invites/lookup');
      expect(req.request.body).toEqual({ token: 't0k' });
      req.flush(body, opts);
      await settle();
    };
    const submit = async (password: string, confirm = password) => {
      for (const [id, v] of [
        ['new-password', password],
        ['confirm-password', confirm],
      ]) {
        const input = el.querySelector<HTMLInputElement>('#' + id)!;
        input.value = v;
        input.dispatchEvent(new Event('input'));
      }
      el.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      await settle();
    };
    const h1 = () => el.querySelector('h1')?.textContent;
    const alert = () => el.querySelector('[role="alert"]')?.textContent?.trim();
    return { el, http, go, settle, lookup, submit, h1, alert };
  }

  it('sets up an account and signs in', async () => {
    const t = await render();
    TestBed.inject(AuthStore).me.set({ id: 1, email: 'admin@x.io', role: 'admin' });
    await t.lookup(INVITE);
    expect(t.h1()).toBe('Set up your account');
    expect(t.el.textContent).toContain('as a user');
    expect(t.el.querySelector<HTMLInputElement>('#email')!.value).toBe('bob@x.io');
    await t.submit('a long enough phrase', 'a different phrase');
    expect(t.alert()).toBe("Passwords don't match.");
    t.http.expectNone('/api/invites/accept');
    await t.submit('a long enough phrase');
    const req = t.http.expectOne('/api/invites/accept');
    expect(req.request.body).toEqual({ token: 't0k', password: 'a long enough phrase' });
    expect(t.el.querySelector('form button')!.textContent).toContain('Saving…');
    req.flush(null);
    await t.settle();
    t.http.expectOne('/api/auth/me').flush({ id: 2, email: 'bob@x.io', role: 'user' });
    await t.settle();
    expect(TestBed.inject(AuthStore).me()?.email).toBe('bob@x.io');
    expect(t.go).toHaveBeenCalledWith('/vacancies');
  });

  it('a reset link sets a new password; errors keep the form', async () => {
    const t = await render();
    await t.lookup({ email: 'bob@x.io', kind: 'reset', role: null });
    expect(t.h1()).toBe('Set a new password');
    await t.submit('a long enough phrase');
    t.http.expectOne('/api/invites/accept').flush(...no(503));
    await t.settle();
    expect(t.alert()).toContain('Could not set your password');
    expect(t.el.querySelector<HTMLInputElement>('#new-password')!.value).toBe(
      'a long enough phrase',
    );
    await t.submit('a long enough phrase');
    t.http.expectOne('/api/invites/accept').flush(...no(429, { 'Retry-After': '61' }));
    await t.settle();
    expect(t.alert()).toBe('Too many attempts. Try again in 2 minutes.');
    await t.submit('a long enough phrase');
    t.http.expectOne('/api/invites/accept').flush(...no(404));
    await t.settle();
    expect(t.h1()).toBe("This link doesn't work");
  });

  it.each([404, 422])('a dead link (%i)', async (status) => {
    const t = await render();
    await t.lookup(...no(status));
    expect(t.h1()).toBe("This link doesn't work");
    expect(t.el.querySelector('a')!.getAttribute('href')).toBe('/login');
  });

  it('rate limited or offline on load is not a dead link', async () => {
    const t = await render();
    await t.lookup(...no(429, { 'Retry-After': '30' }));
    expect(t.alert()).toBe('Too many attempts. Try again in 1 minute.');
    t.el.querySelector<HTMLButtonElement>('button.btn-o')!.click();
    await t.lookup(...no(500));
    expect(t.alert()).toContain('Could not reach the server');
  });
});
