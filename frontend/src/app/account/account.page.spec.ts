import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { provideRouter } from '@angular/router';
import { AuthStore } from '../auth/auth.store';
import { AccountPage } from './account.page';

describe('AccountPage', () => {
  async function render() {
    TestBed.configureTestingModule({
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    TestBed.inject(AuthStore).me.set({ id: 1, email: 'ann@x.io', role: 'user' });
    const snack = vi.spyOn(TestBed.inject(MatSnackBar), 'open');
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(AccountPage);
    const el = fixture.nativeElement as HTMLElement;
    const settle = async () => {
      await new Promise((r) => setTimeout(r));
      fixture.detectChanges();
    };
    await settle();
    http.expectOne('/api/profiles/telegram'); // the Telegram card has its own spec
    const input = (id: string) => el.querySelector<HTMLInputElement>('#' + id)!;
    const submit = async (next: string, confirm = next) => {
      input('current-password').value = 'the old phrase';
      for (const [id, v] of [
        ['new-password', next],
        ['confirm-password', confirm],
      ]) {
        input(id).value = v;
        input(id).dispatchEvent(new Event('input'));
      }
      el.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
      await settle();
    };
    const post = { url: '/api/auth/password', method: 'POST' };
    return { el, http, snack, settle, input, submit, post };
  }
  const no = (status: number, headers = {}) => ({ status, statusText: 'x', headers });

  it('shows who you are and changes the password', async () => {
    const { el, http, snack, settle, input, submit, post } = await render();
    expect(input('account-email').value).toBe('ann@x.io');
    expect(input('account-email').readOnly).toBe(true);
    expect(el.querySelector('.role')!.textContent).toContain('user');
    await submit('a new long phrase');
    const req = http.expectOne(post);
    expect(req.request.body).toEqual({
      current_password: 'the old phrase',
      new_password: 'a new long phrase',
    });
    req.flush(null);
    await settle();
    expect(snack).toHaveBeenCalledWith(
      'Password changed. Your other sessions were signed out.',
      'OK',
      { duration: 5000 },
    );
    expect([input('current-password').value, input('new-password').value]).toEqual(['', '']);
  });

  it('checks length and match before sending', async () => {
    const { el, http, submit, post } = await render();
    expect(el.querySelector('.bad')).toBeNull(); // nothing typed yet
    await submit('short');
    expect(el.querySelector('.bad')!.textContent).toContain('12 to 128 characters (5 now)');
    await submit('a new long phrase', 'another phrase');
    expect(el.querySelector('[role="alert"]')!.textContent).toBe("Passwords don't match.");
    http.expectNone(post);
    await submit('🙂'.repeat(12)); // counted as the server does
    http.expectOne(post);
  });

  it('wrong current password, rate limit, other errors', async () => {
    const { el, http, snack, settle, submit, post } = await render();
    await submit('a new long phrase');
    http.expectOne(post).flush('x', no(400));
    await settle();
    expect(el.querySelector('#wrong-password')!.textContent).toBe('Current password is incorrect.');
    await submit('a new long phrase');
    http.expectOne(post).flush('x', no(429, { 'Retry-After': '120' }));
    await settle();
    expect(el.querySelector('.note')!.textContent).toBe(
      'Too many attempts. Try again in 2 minutes.',
    );
    await submit('a new long phrase');
    http.expectOne(post).flush('x', no(503));
    await settle();
    expect(snack).toHaveBeenCalledWith('Could not change the password', 'OK', { duration: 5000 });
  });
});
