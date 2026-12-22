import { Clipboard } from '@angular/cdk/clipboard';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MATERIAL_ANIMATIONS } from '@angular/material/core';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router, provideRouter } from '@angular/router';
import { AccountUser, PendingInvite } from '../api.service';
import { authInterceptor } from '../auth/auth.interceptor';
import { AuthStore } from '../auth/auth.store';
import { UsersPage, lastSignIn } from './users.page';

const user = (id: number, email: string, over: Partial<AccountUser> = {}): AccountUser => ({
  id,
  email,
  role: 'user',
  is_active: true,
  last_login_at: null,
  ...over,
});
const ME = user(1, 'me@x.io', { role: 'admin', last_login_at: '2026-12-01T10:00:00' });
const ANN = user(2, 'ann@x.io');
const BOB: PendingInvite = {
  id: 7,
  email: 'bob@x.io',
  role: 'user',
  expires_at: '2026-12-08T12:00:00',
  expired: false,
};
const LINK = { email: 'bob@x.io', kind: 'invite', token: 't0k', expires_at: '2026-12-08T12:00:00' };
const no = (status: number, detail = '') => [{ detail }, { status, statusText: 'x' }] as const;

describe('lastSignIn', () => {
  const now = new Date(2026, 0, 1, 12);
  it.each([
    [new Date(2026, 0, 1, 9, 12), 'Today 09:12'],
    [new Date(2025, 11, 31, 18, 40), 'Yesterday 18:40'],
    [new Date(2025, 11, 14), '14 Dec 2025'],
    [null, '—'],
  ])('%s', (at, text) => expect(lastSignIn(at && at.toISOString().slice(0, 19), now)).toBe(text));
  it('leaves out the current year', () =>
    expect(lastSignIn('2026-03-03T12:00:00', new Date(2026, 5, 1))).toBe('3 Mar'));
});

describe('UsersPage', () => {
  afterEach(() => TestBed.inject(MatDialog).closeAll());

  async function render(users: AccountUser[] = [ME, ANN], invites: PendingInvite[] = [BOB]) {
    TestBed.configureTestingModule({
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: MATERIAL_ANIMATIONS, useValue: { animationsDisabled: true } },
      ],
    });
    const auth = TestBed.inject(AuthStore);
    auth.me.set({ id: 1, email: 'me@x.io', role: 'admin' });
    const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(UsersPage);
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      TestBed.tick();
      await new Promise((r) => setTimeout(r));
      TestBed.tick();
      fixture.detectChanges();
    };
    const load = async (u = users, i = invites) => {
      await settle();
      http.expectOne('/api/admin/users').flush({ users: u, invites: i });
      await settle();
    };
    const button = (label: string, root: ParentNode = el) =>
      [...root.querySelectorAll<HTMLButtonElement>('button')].find((b) =>
        (b.getAttribute('aria-label') ?? b.textContent!.trim()).endsWith(label),
      )!;
    const click = async (label: string) => {
      button(label).click();
      await settle();
    };
    const dialog = () => document.querySelector<HTMLElement>('mat-dialog-container');
    const confirm = async (label: string) => {
      button(label, dialog()!).click();
      await settle();
    };
    const role = (email: string) =>
      el.querySelector<HTMLSelectElement>(`select[aria-label="Role for ${email}"]`)!;
    const row = (email: string) =>
      [...el.querySelectorAll('tbody tr')].find((r) => r.textContent!.includes(email))!;
    return { el, auth, snack, go, http, settle, load, button, click, dialog, confirm, role, row };
  }

  it('lists accounts and invites with their actions; the last admin is locked', async () => {
    const t = await render(
      [ME, ANN, user(3, 'off@x.io', { is_active: false })],
      [BOB, { ...BOB, id: 8, email: 'late@x.io', expired: true }],
    );
    await t.load();
    expect(t.row('me@x.io').textContent).toContain('you');
    expect(t.row('me@x.io').textContent).toContain("Only active admin: can't demote or deactivate");
    expect(t.role('me@x.io').disabled).toBe(true);
    expect(t.role('me@x.io').getAttribute('aria-describedby')).toBe('last-admin');
    expect(t.button('Deactivate for me@x.io').disabled).toBe(true);
    expect(t.button('Reset password for me@x.io')).toBeUndefined();
    expect(t.role('ann@x.io').value).toBe('user');
    expect(t.role('ann@x.io').disabled).toBe(false);
    expect(t.button('Reactivate for off@x.io')).toBeDefined();
    expect(t.button('Deactivate for off@x.io')).toBeUndefined();
    expect(t.row('bob@x.io').textContent).toContain('invite pending');
    expect(t.row('late@x.io').textContent).toContain('invite expired');
  });

  it('empty and error states', async () => {
    const t = await render([ME], []);
    await t.settle();
    t.http.expectOne('/api/admin/users').flush(...no(500));
    await t.settle();
    expect(t.el.textContent).toContain('Could not load users.');
    await t.click('Retry');
    await t.load();
    expect(t.el.textContent).toContain('Only you so far.');
    expect(t.el.querySelector('table')).toBeNull();
  });

  it('a role change applies at once and goes back when it fails', async () => {
    const t = await render();
    await t.load();
    const pick = async (value: string) => {
      t.role('ann@x.io').value = value;
      t.role('ann@x.io').dispatchEvent(new Event('change'));
      await t.settle();
      return t.http.expectOne({ url: '/api/admin/users/2', method: 'PATCH' });
    };
    let req = await pick('admin');
    expect(req.request.body).toEqual({ role: 'admin' });
    req.flush(...no(409, 'last_admin'));
    await t.load();
    expect(t.role('ann@x.io').value).toBe('user');
    expect(t.snack.mock.lastCall![0]).toContain('only active admin');
    req = await pick('admin');
    req.flush({ ...ANN, role: 'admin' });
    await t.load([ME, { ...ANN, role: 'admin' }]);
    expect(t.snack.mock.lastCall![0]).toBe('Saved');
    expect(t.role('me@x.io').disabled).toBe(false); // no longer the only one
  });

  it('demoting yourself leaves the page; deactivating yourself signs you out', async () => {
    const t = await render([ME, { ...ANN, role: 'admin' }]);
    await t.load();
    await t.click('Deactivate for me@x.io');
    await t.confirm('Deactivate');
    t.http.expectOne({ url: '/api/admin/users/1', method: 'PATCH' }).flush(...no(500));
    await t.load();
    expect(t.go).not.toHaveBeenCalled();
    t.role('me@x.io').value = 'user';
    t.role('me@x.io').dispatchEvent(new Event('change'));
    await t.settle();
    t.http.expectOne('/api/admin/users/1').flush({ ...ME, role: 'user' });
    await t.settle();
    t.http.expectNone('/api/admin/users'); // it would answer 403 "Admins only"
    t.http.expectOne('/api/auth/me').flush({ id: 1, email: 'me@x.io', role: 'user' });
    await t.settle();
    expect(t.go).toHaveBeenLastCalledWith('/vacancies');
    await t.click('Deactivate for me@x.io');
    await t.confirm('Deactivate');
    t.http.expectOne('/api/admin/users/1').flush({ ...ME, is_active: false });
    await t.settle();
    expect(t.auth.me()).toBeNull();
    expect(t.go).toHaveBeenLastCalledWith('/login');
  });

  it('invites: errors stay under Email, then the link is shown once and copied', async () => {
    const t = await render();
    await t.load();
    await t.click('Invite user');
    const email = t.dialog()!.querySelector<HTMLInputElement>('#invite-email')!;
    const submit = async (answer: readonly [object, object?]) => {
      email.value = ' bob@x.io ';
      await t.confirm('Create invite link');
      const req = t.http.expectOne({ url: '/api/admin/invites', method: 'POST' });
      expect(req.request.body).toEqual({ email: 'bob@x.io', role: 'admin' });
      req.flush(answer[0], answer[1]);
      await t.settle();
    };
    t.dialog()!.querySelector<HTMLInputElement>('input[value="admin"]')!.click();
    const error = () => t.dialog()!.querySelector('[role="alert"]')!.textContent;
    await submit(no(409, 'account_exists'));
    expect(error()).toBe('bob@x.io already has an active account.');
    await submit(no(409, 'account_deactivated'));
    expect(error()).toContain('Reactivate it instead.');
    await submit(no(422));
    expect(error()).toBe('Enter a valid email address.');
    await submit(no(500));
    expect(error()).toContain('Try again');
    await submit([LINK]);
    await t.load();
    const copy = vi.spyOn(TestBed.inject(Clipboard), 'copy').mockReturnValue(true);
    expect(t.dialog()!.textContent).toContain('Invite link for bob@x.io');
    expect(t.dialog()!.querySelector<HTMLInputElement>('#link')!.value).toBe(
      `${location.origin}/invite/t0k`,
    );
    await t.confirm('Copy link');
    expect(copy).toHaveBeenCalledWith(`${location.origin}/invite/t0k`);
    expect(t.dialog()!.querySelector('[role="status"]')!.textContent).toContain('Link copied');
  });

  it('reset asks first, in an alertdialog, then shows the link', async () => {
    const t = await render();
    await t.load();
    await t.click('Reset password for ann@x.io');
    expect(t.dialog()!.getAttribute('role')).toBe('alertdialog');
    await t.confirm('Reset and create link');
    t.http
      .expectOne({ url: '/api/admin/users/2/reset', method: 'POST' })
      .flush({ ...LINK, kind: 'reset', email: 'ann@x.io' });
    await t.load();
    expect(document.body.textContent).toContain('Reset link for ann@x.io');
    expect(document.body.textContent).toContain('to get another, use Reset password.');
  });

  it('deactivate and reactivate; new link and revoke', async () => {
    const t = await render();
    await t.load();
    await t.click('Deactivate for ann@x.io');
    await t.confirm('Deactivate');
    const off = t.http.expectOne('/api/admin/users/2');
    expect(off.request.body).toEqual({ is_active: false });
    off.flush({ ...ANN, is_active: false });
    await t.load([ME, { ...ANN, is_active: false }]);
    await t.click('Reactivate for ann@x.io');
    const on = t.http.expectOne('/api/admin/users/2');
    expect(on.request.body).toEqual({ is_active: true });
    on.flush(ANN);
    await t.load();
    await t.click('New link for bob@x.io');
    t.http.expectOne('/api/admin/invites/7/renew').flush(LINK);
    await t.load();
    expect(document.body.textContent).toContain('Invite link for bob@x.io');
    await t.click('Revoke for bob@x.io');
    t.http.expectOne({ url: '/api/admin/invites/7', method: 'DELETE' }).flush(null);
    await t.load([ME, ANN], []);
    expect(t.snack.mock.lastCall![0]).toBe('Invite revoked');
    expect(t.row('bob@x.io')).toBeUndefined();
  });
});
