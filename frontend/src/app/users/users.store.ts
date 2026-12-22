import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { Observable, firstValueFrom } from 'rxjs';
import { AccountUser, ApiService, InviteLink, PendingInvite, Role } from '../api.service';
import { isAdminRequired } from '../auth/auth.interceptor';
import { AuthStore } from '../auth/auth.store';

const REASONS: Record<string, string> = {
  last_admin: 'The only active admin can’t be demoted or deactivated',
  account_exists: 'This email already has an account',
  account_deactivated: 'This account is deactivated: reactivate it instead',
};

/** MU-4: accounts and pending invites. */
@Injectable()
export class UsersStore {
  private api = inject(ApiService);
  private auth = inject(AuthStore);
  private router = inject(Router);
  private snack = inject(MatSnackBar);

  readonly data = rxResource({ stream: () => this.api.listUsers() });
  readonly users = computed(() => (this.data.hasValue() ? this.data.value().users : []));
  readonly invites = computed(() => (this.data.hasValue() ? this.data.value().invites : []));
  readonly me = computed(() => this.auth.me()?.id);
  /** The id of the only active admin, if there is just one. */
  readonly lastAdmin = computed(() => {
    const admins = this.users().filter((u) => u.is_active && u.role === 'admin');
    return admins.length === 1 ? admins[0].id : null;
  });
  readonly busy = signal(false);

  /** False when it was not saved: the select then goes back to the old role. */
  async setRole(u: AccountUser, role: Role): Promise<boolean> {
    const mine = u.id === this.me();
    const ok = !!(await this.run(this.api.updateUser(u.id, { role }), 'Saved', mine));
    if (ok && mine) {
      await this.auth.load(); // no longer an admin
      await this.router.navigateByUrl('/vacancies');
    }
    return ok;
  }

  async setActive(u: AccountUser, is_active: boolean): Promise<void> {
    const done = is_active ? `${u.email} reactivated` : `${u.email} deactivated`;
    const mine = u.id === this.me();
    const ok = await this.run(this.api.updateUser(u.id, { is_active }), done, mine);
    if (ok && mine) {
      this.auth.me.set(null); // the session is gone
      await this.router.navigateByUrl('/login');
    }
  }

  reset(u: AccountUser): Promise<InviteLink | undefined> {
    return this.run(this.api.resetUser(u.id));
  }

  renew(i: PendingInvite): Promise<InviteLink | undefined> {
    return this.run(this.api.renewInvite(i.id));
  }

  async revoke(i: PendingInvite): Promise<void> {
    await this.run(this.api.revokeInvite(i.id), 'Invite revoked');
  }

  /** The answer (`true` when it has none), or undefined after an error or while busy. The list is
   * read again, unless you `leave`: after a change to your own account it is no longer yours. */
  private async run<T>(call: Observable<T>, done?: string, leave = false): Promise<T | undefined> {
    if (this.busy()) return undefined;
    this.busy.set(true);
    try {
      const value = await firstValueFrom(call);
      if (!leave) this.data.reload();
      if (done) this.snack.open(done, 'OK', { duration: 3000 });
      return value ?? (true as T);
    } catch (e) {
      if (this.auth.isAdmin()) this.data.reload();
      const detail = e instanceof HttpErrorResponse ? e.error?.detail : null;
      if (!isAdminRequired(e))
        this.snack.open(REASONS[detail] ?? 'Could not save. Try again.', 'OK', { duration: 5000 });
      return undefined;
    } finally {
      this.busy.set(false);
    }
  }
}
