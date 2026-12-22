import { Clipboard } from '@angular/cdk/clipboard';
import { DatePipe } from '@angular/common';
import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { Observable, firstValueFrom } from 'rxjs';
import { ApiService, InviteLink, Role } from '../api.service';
import { utc } from '../vacancies/vacancy-card';

/** Creates the invite and closes with its link; errors stay under Email. */
@Component({
  selector: 'app-invite-dialog',
  imports: [MatDialogModule],
  template: `
    <h2 mat-dialog-title>Invite user</h2>
    <form novalidate (submit)="$event.preventDefault(); submit(email.value)">
      <mat-dialog-content class="dlg">
        <div class="field">
          <label for="invite-email">Email</label>
          <input
            #email
            id="invite-email"
            type="email"
            autocomplete="off"
            cdkFocusInitial
            [attr.aria-invalid]="error() ? true : null"
            [attr.aria-describedby]="error() ? 'invite-err' : null"
          />
          @if (error()) {
            <span class="ferr" id="invite-err" role="alert">{{ error() }}</span>
          }
        </div>
        <fieldset>
          <legend class="lbl">Role</legend>
          @for (r of roles; track r.role) {
            <label class="chk">
              <input
                type="radio"
                name="role"
                [value]="r.role"
                [checked]="role() === r.role"
                (change)="role.set(r.role)"
              />
              <span
                >{{ r.label }}<span class="small muted what">{{ r.text }}</span></span
              >
            </label>
          }
        </fieldset>
      </mat-dialog-content>
      <mat-dialog-actions align="end">
        <button class="btn-t" type="button" mat-dialog-close [disabled]="busy()">Cancel</button>
        <button class="btn" type="submit" [disabled]="busy()">Create invite link</button>
      </mat-dialog-actions>
    </form>
  `,
  styles: `
    fieldset {
      margin: 0;
      padding: 0;
      border: 0;
    }
    .chk {
      align-items: flex-start;
      padding: 6px 0;
    }
    .what {
      display: block;
    }
  `,
})
export class InviteDialog {
  private readonly api = inject(ApiService);
  private readonly ref = inject<MatDialogRef<InviteDialog, InviteLink>>(MatDialogRef);
  protected readonly roles: { role: Role; label: string; text: string }[] = [
    {
      role: 'user',
      label: 'User',
      text: 'Own statuses, pipeline, profiles and Telegram. Sees sources read-only.',
    },
    { role: 'admin', label: 'Admin', text: 'Also manages users, sources and runs.' },
  ];
  protected readonly role = signal<Role>('user');
  protected readonly error = signal('');
  protected readonly busy = signal(false);

  protected async submit(raw: string): Promise<void> {
    const email = raw.trim();
    if (this.busy()) return;
    this.busy.set(true);
    this.ref.disableClose = true; // closing now would lose the link
    this.error.set('');
    try {
      this.ref.close(await firstValueFrom(this.api.createInvite(email, this.role())));
    } catch (e) {
      this.error.set(inviteError(email, e));
      this.ref.disableClose = false;
    } finally {
      this.busy.set(false);
    }
  }
}

function inviteError(email: string, e: unknown): string {
  if (e instanceof HttpErrorResponse) {
    if (e.status === 422) return 'Enter a valid email address.';
    if (e.error?.detail === 'account_exists') return `${email} already has an active account.`;
    if (e.error?.detail === 'account_deactivated')
      return `${email} has a deactivated account. Reactivate it instead.`;
  }
  return 'Could not create the invite. Try again.';
}

/** The only place the link is ever shown, so nothing but Done closes it. */
@Component({
  selector: 'app-link-dialog',
  imports: [DatePipe, MatDialogModule, MatIconModule],
  template: `
    <h2 mat-dialog-title>{{ label }} for {{ data.email }}</h2>
    <mat-dialog-content class="dlg">
      <p>
        Send this link to {{ data.email.split('@')[0] }}.
        {{
          reset
            ? 'It lets them set a new password and signs them in.'
            : 'It shows their email and lets them set a password.'
        }}
      </p>
      <div class="linkrow">
        <div class="field">
          <label for="link">{{ label }}</label>
          <input #field id="link" readonly [value]="link" (focus)="field.select()" />
        </div>
        <button class="btn-tonal" type="button" cdkFocusInitial (click)="copy()">
          <mat-icon aria-hidden="true">{{ copied() ? 'check' : 'content_copy' }}</mat-icon>{{
            copied() ? 'Copied' : 'Copy link'
          }}
        </button>
      </div>
      <span class="small muted" role="status">{{ status() }}</span>
      <p class="note warn" data-icon="visibility_off">
        Expires <strong>{{ expires | date: 'd MMM y, HH:mm' }}</strong> (in 7 days) and works once.
        This is the only time the link is shown; to get another, use
        <em>{{ reset ? 'Reset password' : 'New link' }}</em>.
      </p>
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button class="btn" type="button" mat-dialog-close>Done</button>
    </mat-dialog-actions>
  `,
  styles: `
    p {
      margin: 0;
    }
    .linkrow {
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      gap: 8px;
    }
    .linkrow .field {
      flex: 1 1 240px;
    }
    #link {
      font-family: monospace;
    }
  `,
})
export class LinkDialog {
  private readonly clipboard = inject(Clipboard);
  protected readonly data = inject<InviteLink>(MAT_DIALOG_DATA);
  protected readonly reset = this.data.kind === 'reset';
  protected readonly label = this.reset ? 'Reset link' : 'Invite link';
  protected readonly link = `${location.origin}/invite/${this.data.token}`;
  protected readonly expires = utc(this.data.expires_at);
  protected readonly copied = signal(false);
  protected readonly status = signal('');

  protected copy(): void {
    this.copied.set(this.clipboard.copy(this.link));
    this.status.set(
      this.copied()
        ? 'Link copied to the clipboard.'
        : 'Could not copy: select the link and copy it.',
    );
  }
}

export function askInvite(dialog: MatDialog): Observable<InviteLink | undefined> {
  return dialog.open(InviteDialog, { width: '520px' }).afterClosed();
}

export function showLink(dialog: MatDialog, data: InviteLink): void {
  dialog.open(LinkDialog, { data, width: '520px', disableClose: true });
}
