import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { firstValueFrom } from 'rxjs';
import { AccountUser, PendingInvite, Role } from '../api.service';
import { prompt } from '../shared/prompt-dialog';
import { StatePanel } from '../shared/state-panel';
import { utc } from '../vacancies/vacancy-card';
import { askInvite, showLink } from './dialogs';
import { UsersStore } from './users.store';

/** MU-4 of docs/UI_DESIGN.md. */
@Component({
  selector: 'app-users-page',
  imports: [DatePipe, MatIconModule, StatePanel],
  providers: [UsersStore],
  template: `
    <main class="main">
      <div class="page-h">
        <h1>Users</h1>
        <button class="btn" type="button" (click)="invite()">
          <mat-icon aria-hidden="true">person_add</mat-icon>Invite user
        </button>
      </div>
      <p class="muted intro">
        Invite only: you create a link and send it yourself, no email is sent. Vacancies and sources
        are shared; statuses, notes and filter profiles are each person's own.
      </p>

      @if (store.data.isLoading() || store.busy()) {
        <div
          class="bar"
          role="progressbar"
          [attr.aria-label]="store.busy() ? 'Saving' : 'Loading users'"
        >
          <i></i>
        </div>
      }
      @if (store.data.error()) {
        <app-state-panel [error]="true" text="Could not load users.">
          <button class="btn" type="button" (click)="store.data.reload()">Retry</button>
        </app-state-panel>
      } @else if (store.data.hasValue()) {
        <div class="scroll">
          <table class="t">
            <thead>
              <tr>
                <th scope="col" style="width: 26%">User</th>
                <th scope="col" style="width: 12%">Role</th>
                <th scope="col" style="width: 22%">Status</th>
                <th scope="col" style="width: 12%">Last sign-in</th>
                <th scope="col" style="width: 28%">Actions</th>
              </tr>
            </thead>
            <tbody>
              @for (u of store.users(); track u.id) {
                @let last = u.id === store.lastAdmin();
                @let mine = u.id === store.me();
                <tr [class.off]="!u.is_active">
                  <th scope="row">
                    <span class="mail">{{ u.email }}</span>
                    @if (mine) {
                      <span class="chip">you</span>
                    }
                  </th>
                  <td class="field">
                    <select
                      #role
                      [value]="u.role"
                      [disabled]="last"
                      [attr.aria-label]="'Role for ' + u.email"
                      [attr.aria-describedby]="last ? 'last-admin' : null"
                      (change)="setRole(u, role)"
                    >
                      <option value="admin">admin</option>
                      <option value="user">user</option>
                    </select>
                  </td>
                  <td>
                    <span class="chip" [class.ok]="u.is_active">{{
                      u.is_active ? 'active' : 'deactivated'
                    }}</span>
                    @if (last) {
                      <span class="small muted why" id="last-admin"
                        >Only active admin: can't demote or deactivate</span
                      >
                    }
                  </td>
                  <td>
                    {{ u.last_login_at ? (utc(u.last_login_at) | date: 'd MMM y') : '—' }}
                  </td>
                  <td>
                    @if (!u.is_active) {
                      <button
                        class="btn-t"
                        type="button"
                        [attr.aria-label]="'Reactivate for ' + u.email"
                        (click)="store.setActive(u, true)"
                      >
                        Reactivate
                      </button>
                    } @else {
                      @if (!mine) {
                        <button
                          class="btn-t"
                          type="button"
                          [attr.aria-label]="'Reset password for ' + u.email"
                          (click)="reset(u)"
                        >
                          Reset password
                        </button>
                      }
                      <button
                        class="btn-t"
                        type="button"
                        [disabled]="last"
                        [attr.aria-label]="'Deactivate for ' + u.email"
                        [attr.aria-describedby]="last ? 'last-admin' : null"
                        (click)="deactivate(u)"
                      >
                        Deactivate
                      </button>
                    }
                  </td>
                </tr>
              }
              @for (i of store.invites(); track i.id) {
                <tr>
                  <th scope="row">
                    <span class="mail">{{ i.email }}</span>
                  </th>
                  <td>{{ i.role }}</td>
                  <td>
                    <span class="chip" [class.unv]="!i.expired">{{
                      i.expired ? 'invite expired' : 'invite pending'
                    }}</span>
                    <span class="small muted why"
                      >{{ i.expired ? 'expired' : 'link expires' }}
                      {{ utc(i.expires_at) | date: 'd MMM' }}</span
                    >
                  </td>
                  <td>—</td>
                  <td>
                    <button
                      class="btn-t"
                      type="button"
                      [attr.aria-label]="'New link for ' + i.email"
                      (click)="renew(i)"
                    >
                      New link
                    </button>
                    <button
                      class="btn-t"
                      type="button"
                      [attr.aria-label]="'Revoke for ' + i.email"
                      (click)="store.revoke(i)"
                    >
                      Revoke
                    </button>
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
        @if (store.users().length === 1 && !store.invites().length) {
          <app-state-panel
            icon="group"
            text="Only you so far."
            detail="Invite someone to share the sources; statuses, notes and filters stay separate."
          >
            <button class="btn-o" type="button" (click)="invite()">Invite user</button>
          </app-state-panel>
        }
      } @else {
        <div class="skel load" aria-hidden="true"></div>
      }
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    .intro {
      margin: 0;
    }
    .load {
      height: 160px;
    }
    .t {
      min-width: 940px;
    }
    .t th[scope='row'] {
      font-size: inherit;
      font-weight: 500;
      color: inherit;
      background: none;
    }
    .t td.field {
      display: table-cell;
    }
    .t tr.off > * {
      background: var(--sc-low);
    }
    .mail {
      overflow-wrap: anywhere;
      margin-right: 8px;
    }
    .why {
      display: block;
      margin-top: 4px;
    }
  `,
})
export class UsersPage {
  protected readonly store = inject(UsersStore);
  private readonly dialog = inject(MatDialog);
  protected readonly utc = utc;

  protected async invite(): Promise<void> {
    const link = await firstValueFrom(askInvite(this.dialog));
    if (!link) return;
    this.store.data.reload();
    showLink(this.dialog, link);
  }

  protected async setRole(u: AccountUser, select: HTMLSelectElement): Promise<void> {
    if (!(await this.store.setRole(u, select.value as Role))) select.value = u.role;
  }

  protected async reset(u: AccountUser): Promise<void> {
    const ok = await firstValueFrom(
      prompt<true>(this.dialog, {
        title: `Reset the password of ${u.email}?`,
        text: 'They are signed out everywhere now, and you get a single-use link to send them. Their old password works until they set a new one.',
        confirm: 'Reset and create link',
        alert: true,
      }),
    );
    const link = ok && (await this.store.reset(u));
    if (link) showLink(this.dialog, link);
  }

  protected async renew(i: PendingInvite): Promise<void> {
    const link = await this.store.renew(i);
    if (link) showLink(this.dialog, link);
  }

  protected async deactivate(u: AccountUser): Promise<void> {
    const ok = await firstValueFrom(
      prompt<true>(this.dialog, {
        title: `Deactivate ${u.email}?`,
        text: 'They are signed out at once, their links stop working and they get no Telegram messages. Their data is kept, and you can reactivate them. Unused links an admin created are deleted.',
        confirm: 'Deactivate',
        alert: true,
        danger: true,
      }),
    );
    if (ok) await this.store.setActive(u, false);
  }
}
