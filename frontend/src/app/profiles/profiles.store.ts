import { Injectable, inject } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Observable, firstValueFrom } from 'rxjs';
import { ApiService, Profile, conflictOr } from '../api.service';
import { prompt } from '../shared/prompt-dialog';

/** Screen 4: list, activate, duplicate and delete profiles; per-profile Telegram toggle. */
@Injectable()
export class ProfilesStore {
  private api = inject(ApiService);
  private dialog = inject(MatDialog);
  private snack = inject(MatSnackBar);

  readonly profiles = rxResource({ stream: () => this.api.listProfiles() });
  readonly telegram = rxResource({ stream: () => this.api.telegramStatus() });

  async create(): Promise<void> {
    const name = await firstValueFrom(
      prompt<string>(this.dialog, {
        title: 'New profile',
        label: 'Profile name',
        confirm: 'Create',
      }),
    );
    if (name) await this.run(this.api.createProfile({ name }), `Created "${name}"`);
  }

  activate(p: Profile): Promise<void> {
    return this.run(this.api.updateProfile(p.id, { is_active: true }), `"${p.name}" is active`);
  }

  setNotify(p: Profile, notify: boolean): Promise<void> {
    return this.run(
      this.api.updateProfile(p.id, { notify }),
      notify ? 'Telegram on: one message per run' : 'Telegram off',
    );
  }

  /** "<name> copy", or "<name> copy 2", 3…: the first name no profile has yet (names are unique). */
  duplicate(p: Profile): Promise<void> {
    const taken = new Set((this.profiles.value() ?? []).map((x) => x.name));
    const base = `${p.name} copy`.slice(0, 96);
    let name = base;
    for (let n = 2; taken.has(name); n++) name = `${base} ${n}`;
    return this.run(this.api.createProfile({ name, profile: p.profile }), `Created "${name}"`);
  }

  async remove(p: Profile): Promise<void> {
    const ok = await firstValueFrom(
      prompt<true>(this.dialog, {
        title: `Delete "${p.name}"?`,
        text: 'Its saved filters are gone for good.',
        confirm: 'Delete',
      }),
    );
    if (ok) await this.run(this.api.deleteProfile(p.id), `Deleted "${p.name}"`);
  }

  private async run(call: Observable<unknown>, done: string): Promise<void> {
    try {
      await firstValueFrom(call, { defaultValue: undefined });
      this.snack.open(done, 'OK', { duration: 3000 });
    } catch (e) {
      this.snack.open(conflictOr(e, 'Could not update the profiles'), 'OK', { duration: 4000 });
    }
    this.profiles.reload();
  }
}
