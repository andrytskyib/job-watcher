import { HttpErrorResponse } from '@angular/common/http';
import { Component, computed, inject, input, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../api.service';
import { ThemeButton } from '../shared/theme';
import { AuthStore } from './auth.store';
import { pageName, safeNext } from './next';
import { tooMany } from './retry-after';

interface Message {
  kind: 'err' | 'warn';
  text: string;
  icon: string;
  /** The credentials were wrong: mark the fields too. */
  invalid?: boolean;
}

export function loginError(e: unknown): Message {
  if (e instanceof HttpErrorResponse) {
    // 422: the server's email rules are stricter than the browser's; nobody has such an email.
    if (e.status === 401 || e.status === 422)
      return {
        kind: 'err',
        text: 'Email or password is incorrect.',
        icon: 'error',
        invalid: true,
      };
    if (e.status === 429)
      return { kind: 'warn', text: tooMany('sign-in attempts', e), icon: 'lock_clock' };
    if (e.status === 403 && e.error?.detail === 'account_deactivated')
      return {
        kind: 'err',
        text: 'This account is deactivated. Ask your admin to reactivate it.',
        icon: 'person_off',
      };
  }
  return {
    kind: 'err',
    text: 'Could not reach the server. Check your connection and try again.',
    icon: 'cloud_off',
  };
}

/** MU-1 of docs/UI_DESIGN.md. */
@Component({
  selector: 'app-login-page',
  imports: [MatIconModule, ThemeButton],
  template: `
    <main class="auth">
      <p class="authbrand"><mat-icon aria-hidden="true">work_history</mat-icon>Job Watcher</p>
      <div class="card authcard">
        <h1>Sign in</h1>
        @if (reason() === 'expired') {
          <p class="note info" data-icon="schedule" role="status">
            Your session expired. Sign in to go back to <strong>{{ page() }}</strong>.
          </p>
        }
        @if (message(); as m) {
          <p id="login-msg" [class]="'note ' + m.kind" [attr.data-icon]="m.icon" role="alert">
            {{ m.text }}
          </p>
        }
        <form (submit)="$event.preventDefault(); submit(email.value, password.value)">
          <div class="field">
            <label for="email">Email</label>
            <input
              #email
              id="email"
              type="email"
              required
              autocomplete="username"
              [attr.aria-invalid]="message()?.invalid || null"
              [attr.aria-describedby]="message() ? 'login-msg' : null"
            />
          </div>
          <div class="field">
            <label for="password">Password</label>
            <div class="pw">
              <input
                #password
                id="password"
                required
                [type]="show() ? 'text' : 'password'"
                autocomplete="current-password"
                [attr.aria-invalid]="message()?.invalid || null"
                [attr.aria-describedby]="message() ? 'login-msg' : null"
              />
              <button
                class="icon-btn"
                type="button"
                aria-label="Show password"
                [attr.aria-pressed]="show()"
                (click)="show.set(!show())"
              >
                <mat-icon aria-hidden="true">{{
                  show() ? 'visibility_off' : 'visibility'
                }}</mat-icon>
              </button>
            </div>
          </div>
          <button class="btn" type="submit" [disabled]="busy()">
            @if (busy()) {
              <mat-icon class="spin" aria-hidden="true">progress_activity</mat-icon>Signing in…
            } @else {
              Sign in
            }
          </button>
        </form>
        <p class="small muted">
          Job Watcher is invite only. No account, or forgot your password? Ask your admin for a
          link.
        </p>
      </div>
      <app-theme-button />
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    .pw {
      position: relative;
    }
    .pw input {
      padding-right: 48px;
    }
    .pw button {
      position: absolute;
      right: 2px;
      top: 2px;
    }
  `,
})
export class LoginPage {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);

  /** Query params (withComponentInputBinding). */
  readonly next = input<string>();
  readonly reason = input<string>();

  protected readonly page = computed(() => pageName(safeNext(this.next()), this.router.config));
  protected readonly show = signal(false);
  protected readonly busy = signal(false);
  protected readonly message = signal<Message | null>(null);

  protected async submit(email: string, password: string): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    this.message.set(null);
    try {
      await firstValueFrom(this.api.login(email, password), { defaultValue: undefined });
      await this.auth.load();
      if (this.auth.failed(safeNext(this.next()))) return; // the shell shows Retry
      if (!this.auth.me()) throw new Error('signed in, but no session');
      await this.router.navigateByUrl(safeNext(this.next()));
    } catch (e) {
      this.message.set(loginError(e));
    } finally {
      this.busy.set(false);
    }
  }
}
