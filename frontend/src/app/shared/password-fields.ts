import { Component, computed, input, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** New password + Confirm with the live rules list (MU-2, MU-7). The parent calls `check()`. */
@Component({
  selector: 'app-password-fields',
  imports: [MatIconModule],
  template: `
    <div class="two">
      <div class="field">
        <label for="new-password">New password</label>
        <input
          id="new-password"
          type="password"
          autocomplete="new-password"
          aria-describedby="pw-rules"
          [attr.aria-invalid]="(checked() && !lengthOk()) || null"
          [value]="password()"
          (input)="password.set($any($event.target).value)"
        />
      </div>
      <div class="field">
        <label for="confirm-password">{{ confirmLabel() }}</label>
        <input
          id="confirm-password"
          type="password"
          autocomplete="new-password"
          [attr.aria-invalid]="mismatch() || null"
          [attr.aria-describedby]="mismatch() ? 'pw-mismatch' : null"
          [value]="confirm()"
          (input)="confirm.set($any($event.target).value)"
        />
        @if (mismatch()) {
          <span class="ferr" id="pw-mismatch" role="alert">Passwords don't match.</span>
        }
      </div>
    </div>
    <ul class="rules small" id="pw-rules" aria-label="Password rules">
      <li [class.ok]="lengthOk()" [class.bad]="lengthBad()">
        <mat-icon aria-hidden="true">{{ icon(lengthOk()) }}</mat-icon>12 to 128 characters ({{
          length()
        }}
        now)
      </li>
      <li [class.ok]="same()" [class.bad]="!same() && (checked() || confirm())">
        <mat-icon aria-hidden="true">{{ icon(same()) }}</mat-icon>Both fields match
      </li>
      <li>
        <mat-icon aria-hidden="true">info</mat-icon>A long phrase is fine; no symbol or digit rules.
      </li>
      <ng-content select="li" />
    </ul>
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .two {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
      gap: 16px;
    }
  `,
})
export class PasswordFields {
  readonly confirmLabel = input('Confirm password');
  protected readonly password = signal('');
  protected readonly confirm = signal('');
  protected readonly checked = signal(false);
  /** Code points, as the server counts them. */
  protected readonly length = computed(() => [...this.password()].length);
  protected readonly lengthOk = computed(() => this.length() >= 12 && this.length() <= 128);
  protected readonly lengthBad = computed(
    () => !this.lengthOk() && (this.checked() || !!this.password()),
  );
  protected readonly same = computed(() => !!this.password() && this.password() === this.confirm());
  protected readonly mismatch = computed(
    () => this.checked() && this.password() !== this.confirm(),
  );

  protected icon(ok: boolean): string {
    return ok ? 'check_circle' : 'radio_button_unchecked';
  }

  /** On submit: the new password, or null with the errors shown. */
  check(): string | null {
    this.checked.set(true);
    return this.lengthOk() && this.same() ? this.password() : null;
  }

  clear(): void {
    this.password.set('');
    this.confirm.set('');
    this.checked.set(false);
  }
}
