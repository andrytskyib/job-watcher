import { HttpErrorResponse } from '@angular/common/http';
import { Component, computed, inject, input, signal, viewChild } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import { Router, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../api.service';
import { AuthStore } from '../auth/auth.store';
import { tooMany } from '../auth/retry-after';
import { PasswordFields } from '../shared/password-fields';
import { ThemeButton } from '../shared/theme';

const status = (e: unknown) => (e instanceof HttpErrorResponse ? e.status : 0);

/** MU-2 of docs/UI_DESIGN.md: an invite (new account) or a reset (new password). */
@Component({
  selector: 'app-invite-page',
  imports: [MatIconModule, PasswordFields, RouterLink, ThemeButton],
  template: `
    <main class="auth">
      <p class="authbrand"><mat-icon aria-hidden="true">work_history</mat-icon>Job Watcher</p>
      <div class="card authcard wide" [class.dead]="dead()">
        @if (dead()) {
          <mat-icon aria-hidden="true">link_off</mat-icon>
          <h1>This link doesn't work</h1>
          <p>
            It may have expired, been used already, or been replaced by a newer link. Ask your admin
            for a new one.
          </p>
          <a class="btn-o" routerLink="/login">Go to sign in</a>
        } @else if (info.hasValue()) {
          @let i = info.value();
          @let reset = i.kind === 'reset';
          <h1>{{ reset ? 'Set a new password' : 'Set up your account' }}</h1>
          <p class="muted">
            @if (reset) {
              Your admin issued this reset link. After you set a password you are signed in here;
              any other sessions were already signed out.
            } @else {
              You were invited to Job Watcher as {{ i.role === 'admin' ? 'an admin' : 'a user' }}.
              Choose a password to finish.
            }
          </p>
          @if (message(); as m) {
            <p [class]="'note ' + m.kind" [attr.data-icon]="m.icon" role="alert">{{ m.text }}</p>
          }
          <form (submit)="$event.preventDefault(); submit()">
            <div class="field">
              <label for="email">Email</label>
              <input id="email" type="email" readonly autocomplete="username" [value]="i.email" />
            </div>
            <app-password-fields />
            <button class="btn" type="submit" [disabled]="busy()">
              @if (busy()) {
                <mat-icon class="spin" aria-hidden="true">progress_activity</mat-icon>Saving…
              } @else {
                {{ reset ? 'Set password and sign in' : 'Create account and sign in' }}
              }
            </button>
          </form>
        } @else if (info.error()) {
          <h1>Your link</h1>
          <p [class]="'note ' + loadError().kind" [attr.data-icon]="loadError().icon" role="alert">
            {{ loadError().text }}
          </p>
          <button class="btn-o" type="button" (click)="info.reload()">Retry</button>
        } @else {
          <div class="bar" role="progressbar" aria-label="Checking the link"><i></i></div>
          <div class="skel load" aria-hidden="true"></div>
        }
      </div>
      <app-theme-button />
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    .load {
      height: 280px;
    }
    .dead {
      align-items: center;
      text-align: center;
    }
    .dead > .mat-icon {
      font-size: 40px;
      width: 40px;
      height: 40px;
      color: var(--on-sv);
    }
  `,
})
export class InvitePage {
  private readonly api = inject(ApiService);
  private readonly auth = inject(AuthStore);
  private readonly router = inject(Router);

  /** Route param (withComponentInputBinding). */
  readonly token = input.required<string>();
  protected readonly info = rxResource({
    params: () => this.token(),
    stream: ({ params }) => this.api.lookupInvite(params),
  });
  private readonly fields = viewChild(PasswordFields);
  protected readonly busy = signal(false);
  protected readonly message = signal<Failure | null>(null);
  private readonly used = signal(false);
  /** 422: not even the shape of a token. */
  protected readonly dead = computed(
    () => this.used() || [404, 422].includes(status(this.info.error())),
  );
  protected readonly loadError = computed(() =>
    failure(this.info.error(), 'Could not reach the server. Check your connection and try again.'),
  );

  protected async submit(): Promise<void> {
    const password = this.fields()?.check();
    if (!password || this.busy()) return;
    this.busy.set(true);
    this.message.set(null);
    try {
      await firstValueFrom(this.api.acceptInvite(this.token(), password), {
        defaultValue: undefined,
      });
    } catch (e) {
      if (status(e) === 404) this.used.set(true);
      else
        this.message.set(
          failure(e, 'Could not set your password. Check your connection and try again.'),
        );
      this.busy.set(false);
      return;
    }
    this.auth.me.set(null); // whoever was signed in here before
    await this.auth.load();
    if (this.auth.failed('/vacancies')) return; // the shell shows Retry
    await this.router.navigateByUrl('/vacancies');
  }
}

interface Failure {
  kind: 'err' | 'warn';
  text: string;
  icon: string;
}

function failure(e: unknown, text: string): Failure {
  return e instanceof HttpErrorResponse && e.status === 429
    ? { kind: 'warn', text: tooMany('attempts', e), icon: 'lock_clock' }
    : { kind: 'err', text, icon: 'cloud_off' };
}
