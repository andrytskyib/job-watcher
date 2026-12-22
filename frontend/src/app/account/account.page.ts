import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, signal, viewChild } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../api.service';
import { AuthStore } from '../auth/auth.store';
import { tooMany } from '../auth/retry-after';
import { PasswordFields } from '../shared/password-fields';
import { TelegramCard } from './telegram-card';

/** MU-7 of docs/UI_DESIGN.md. */
@Component({
  selector: 'app-account-page',
  imports: [MatIconModule, PasswordFields, TelegramCard],
  template: `
    <main class="main">
      <div class="page-h"><h1>Account</h1></div>
      @if (auth.me(); as me) {
        <section class="card" aria-labelledby="profile-h">
          <h2 id="profile-h"><mat-icon aria-hidden="true">badge</mat-icon>Profile</h2>
          <div class="two">
            <div class="field">
              <label for="account-email">Email</label>
              <input id="account-email" readonly [value]="me.email" />
            </div>
            <div class="field">
              <span class="lbl">Role</span>
              <p class="role">
                <span class="chip">{{ me.role }}</span>
                <span class="small muted">Set by your admin.</span>
              </p>
            </div>
          </div>
        </section>

        <section class="card" aria-labelledby="password-h">
          <h2 id="password-h"><mat-icon aria-hidden="true">password</mat-icon>Change password</h2>
          @if (limited(); as text) {
            <p class="note warn" data-icon="lock_clock" role="alert">{{ text }}</p>
          }
          <form (submit)="$event.preventDefault(); changePassword(current)">
            <input class="hide" autocomplete="username" readonly tabindex="-1" [value]="me.email" />
            <div class="field current">
              <label for="current-password">Current password</label>
              <input
                #current
                id="current-password"
                type="password"
                required
                autocomplete="current-password"
                [attr.aria-invalid]="wrong() || null"
                [attr.aria-describedby]="wrong() ? 'wrong-password' : null"
              />
              @if (wrong()) {
                <span class="ferr" id="wrong-password" role="alert"
                  >Current password is incorrect.</span
                >
              }
            </div>
            <app-password-fields confirmLabel="Confirm new password">
              <li>
                <mat-icon aria-hidden="true">devices</mat-icon>Your other sessions are signed out;
                this one stays.
              </li>
              <li [hidden]="!auth.isAdmin()">
                <mat-icon aria-hidden="true">link_off</mat-icon>Unused links you created for others
                stop working.
              </li>
            </app-password-fields>
            <button class="btn" type="submit" [disabled]="busy()">Change password</button>
          </form>
        </section>

        <app-telegram-card class="card" role="region" aria-labelledby="telegram-h" />
      }
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    .card {
      max-width: 720px;
      padding: 20px;
      gap: 16px;
    }
    .two {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
      gap: 16px;
    }
    .current {
      max-width: 340px;
    }
    li[hidden] {
      display: none;
    }
    h2 {
      display: flex;
      align-items: center;
      gap: 8px;
      margin: 0;
      font-size: 18px;
      line-height: 24px;
      font-weight: 500;
    }
    p {
      margin: 0;
    }
    .role {
      display: flex;
      align-items: center;
      gap: 8px;
      min-height: 44px;
    }
    form {
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .btn {
      align-self: flex-start;
    }
    /* For password managers only. */
    .hide {
      display: none;
    }
  `,
})
export class AccountPage {
  protected readonly auth = inject(AuthStore);
  private readonly api = inject(ApiService);
  private readonly snack = inject(MatSnackBar);
  private readonly fields = viewChild.required(PasswordFields);

  protected readonly busy = signal(false);
  protected readonly wrong = signal(false);
  protected readonly limited = signal('');

  protected async changePassword(current: HTMLInputElement): Promise<void> {
    const password = this.fields().check();
    if (password === null || this.busy()) return;
    this.busy.set(true);
    this.wrong.set(false);
    this.limited.set('');
    try {
      await firstValueFrom(this.api.changePassword(current.value, password), {
        defaultValue: undefined,
      });
      current.value = '';
      this.fields().clear();
      this.snack.open('Password changed. Your other sessions were signed out.', 'OK', {
        duration: 5000,
      });
    } catch (e) {
      const status = e instanceof HttpErrorResponse ? e.status : 0;
      if (status === 400) this.wrong.set(true);
      else if (status === 429) this.limited.set(tooMany('attempts', e as HttpErrorResponse));
      else this.snack.open('Could not change the password', 'OK', { duration: 5000 });
    } finally {
      this.busy.set(false);
    }
  }
}
