import { Injectable, computed, inject } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import {
  Observable,
  catchError,
  concatMap,
  firstValueFrom,
  forkJoin,
  from,
  map,
  of,
  scan,
  startWith,
} from 'rxjs';
import { ApiService, FilterProfile, Profile, VacancyQuery, conflictOr } from '../api.service';
import { prompt } from '../shared/prompt-dialog';
import { ProfileParams, fromProfile, toProfile } from '../vacancies/profile-params';

export interface Counts {
  matches: number;
  filtered: number;
  fresh: number;
}

/** Starting points the user can add; from then on they are ordinary profiles. */
export const READY_MADE: { name: string; text: string; rules: ProfileParams }[] = [
  {
    name: 'Ukraine',
    text: 'Remote jobs open to people in Ukraine, plus hybrid and office jobs there.',
    rules: { country: ['Ukraine'] },
  },
  {
    name: 'Europe',
    text: 'Remote jobs open to people in Romania or Ukraine, plus hybrid and office jobs there.',
    rules: { country: ['Romania', 'Ukraine'] },
  },
  {
    name: 'Worldwide',
    text: 'Only remote jobs, from any country, open to people in Romania or Ukraine.',
    rules: { country: ['Romania', 'Ukraine'], hybrid_ok: false, office_ok: false },
  },
];

/** Screen 4: list, activate, duplicate and delete profiles; per-profile Telegram toggle. */
@Injectable()
export class ProfilesStore {
  private api = inject(ApiService);
  private dialog = inject(MatDialog);
  private snack = inject(MatSnackBar);

  readonly profiles = rxResource({ stream: () => this.api.listProfiles() });
  readonly telegram = rxResource({ stream: () => this.api.telegramStatus() });

  private readonly queries = computed<VacancyQuery[] | undefined>(
    () =>
      this.profiles.hasValue()
        ? this.profiles.value().map((p) => ({ profile: p.id, ...fromProfile(p.profile) }))
        : undefined,
    // By value: a reload that changed no rules counts nothing again.
    { equal: (a, b) => JSON.stringify(a) === JSON.stringify(b) },
  );
  /**
   * Per profile id, from the list endpoint, so they agree with its Matches tab (as on the
   * dashboard). One profile at a time: evaluating is slow on a cold cache. Null = it failed.
   */
  readonly counts = rxResource({
    params: () => this.queries(),
    stream: ({ params }) =>
      from(params).pipe(
        concatMap((q) =>
          forkJoin([
            this.api.listVacancies({ ...q, page_size: 1 }),
            this.api.listVacancies({ ...q, days: 1, page_size: 1 }),
          ]).pipe(
            map(([all, day]): Counts | null => ({ ...all.counts, fresh: day.counts.matches })),
            catchError(() => of(null)),
            map((c) => ({ [q.profile!]: c })),
          ),
        ),
        scan((all, one) => ({ ...all, ...one }), {} as Record<number, Counts | null>),
        startWith<Record<number, Counts | null>>({}),
      ),
    defaultValue: {},
  });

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

  duplicate(p: Profile): Promise<void> {
    return this.createAs(`${p.name} copy`.slice(0, 96), p.profile);
  }

  addReadyMade(r: (typeof READY_MADE)[number]): Promise<void> {
    return this.createAs(r.name, toProfile(r.rules));
  }

  /** "<base>", or "<base> 2", 3…: the first name no profile has yet (names are unique). */
  private createAs(base: string, profile: FilterProfile): Promise<void> {
    const taken = new Set((this.profiles.value() ?? []).map((x) => x.name));
    let name = base;
    for (let n = 2; taken.has(name); n++) name = `${base} ${n}`;
    return this.run(this.api.createProfile({ name, profile }), `Created "${name}"`);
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
