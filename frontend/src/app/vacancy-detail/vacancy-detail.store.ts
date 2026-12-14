import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject } from '@angular/core';
import { rxResource, toSignal } from '@angular/core/rxjs-interop';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute } from '@angular/router';
import { firstValueFrom, map } from 'rxjs';
import { ApiService, Status } from '../api.service';
import {
  hasProfileParams,
  parseQuery,
  profileParams,
  sameProfile,
  toParams,
} from '../vacancies/profile-params';

/** Screen 3: one vacancy, explained against the list's working copy (decision 5). */
@Injectable()
export class VacancyDetailStore {
  private api = inject(ApiService);
  private snack = inject(MatSnackBar);
  private route = inject(ActivatedRoute);

  private readonly id = toSignal(this.route.paramMap.pipe(map((p) => +p.get('id')!)), {
    requireSync: true,
  });
  private readonly params = toSignal(this.route.queryParamMap, { requireSync: true });
  /** The working copy; empty = the backend explains the active profile. */
  readonly working = computed(() => profileParams(parseQuery(this.params())));
  /** For the Back link: the list's params as they came. */
  readonly listParams = computed(() => toParams(parseQuery(this.params())));

  private readonly validId = computed(() => Number.isInteger(this.id()) && this.id() > 0);
  readonly vacancy = rxResource({
    params: () => (this.validId() ? { id: this.id(), q: this.working() } : undefined),
    stream: ({ params }) => this.api.getVacancy(params.id, params.q),
  });
  readonly profiles = rxResource({ stream: () => this.api.listProfiles() });

  /** A bad id never loads (the API answers 422 for it), so it is "not found" too. */
  readonly notFound = computed(
    () =>
      !this.validId() || (this.vacancy.error() as HttpErrorResponse | undefined)?.status === 404,
  );
  /** The working copy in the URL differs from the saved base profile. */
  readonly unsaved = computed(() => {
    if (!hasProfileParams(this.params()) || !this.profiles.hasValue()) return false;
    const base = this.profiles.value().find((p) => p.id === this.working().profile);
    return !base || !sameProfile(this.working(), base.profile);
  });

  async update(patch: { status?: Status; notes?: string }): Promise<void> {
    const v = this.vacancy.value();
    if (!v) return;
    try {
      const u = await firstValueFrom(this.api.updateVacancy(v.id, patch));
      // The PATCH reply is the bare row: keep the decision and evaluated fields.
      this.vacancy.update((d) => d && { ...d, status: u.status, notes: u.notes });
      this.snack.open(patch.notes !== undefined ? 'Notes saved' : `Moved to ${u.status}`, 'OK', {
        duration: 3000,
      });
    } catch {
      this.snack.open('Could not update the vacancy', 'OK', { duration: 4000 });
    }
  }
}
