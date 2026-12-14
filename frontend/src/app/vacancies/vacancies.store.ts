import {
  Injectable,
  computed,
  effect,
  inject,
  linkedSignal,
  signal,
  untracked,
} from '@angular/core';
import { rxResource, toSignal } from '@angular/core/rxjs-interop';
import { MatDialog } from '@angular/material/dialog';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute, Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService, Sort, Status, Tab, Vacancy, VacancyPage, VacancyQuery } from '../api.service';
import { prompt } from '../shared/prompt-dialog';
import {
  activeCount,
  fromProfile,
  hasProfileParams,
  hasRetired,
  parseQuery,
  profileParams,
  toParams,
  toProfile,
} from './profile-params';

@Injectable()
export class VacanciesStore {
  private api = inject(ApiService);
  private router = inject(Router);
  private snack = inject(MatSnackBar);
  private dialog = inject(MatDialog);

  private readonly params = toSignal(inject(ActivatedRoute).queryParamMap, { requireSync: true });
  /** The URL is the single source of truth for the working copy and the view. */
  readonly query = computed(() => parseQuery(this.params()));
  readonly profiles = rxResource({ stream: () => this.api.listProfiles() });
  /** Loaded once (a failed load counts: the list then works without profiles). */
  private readonly profilesReady = computed(
    () => this.profiles.hasValue() || !!this.profiles.error(),
  );
  private readonly profileList = computed(() =>
    this.profiles.hasValue() ? this.profiles.value() : [],
  );
  readonly activeProfile = computed(() => this.profileList().find((p) => p.is_active) ?? null);
  /** The Save target: the URL's `profile`. */
  readonly baseProfile = computed(
    () => this.profileList().find((p) => p.id === this.query().profile) ?? null,
  );

  /** Set by a retired-link rewrite: that URL is a complete (maybe empty) working copy. */
  private readonly keepBare = signal(false);

  /**
   * Where the URL must go before the list loads (docs/UI_DESIGN.md, *URL query params*);
   * null = it is already a complete working copy.
   */
  private readonly redirect = computed((): { q: VacancyQuery; note?: string } | null => {
    if (!this.profilesReady()) return null;
    const p = this.params();
    const q = this.query();
    const active = this.activeProfile();
    const withActive = (view: VacancyQuery) =>
      active ? { ...view, profile: active.id, ...fromProfile(active.profile) } : view;
    if (hasRetired(p)) return { q };
    if (!hasProfileParams(p)) return active && !this.keepBare() ? { q: withActive(q) } : null;
    // Only a loaded list can say an id is unknown; a failed load keeps the URL as it is.
    if (q.profile !== undefined && this.profiles.hasValue() && !this.baseProfile()) {
      const rest = { ...q, profile: undefined };
      const onlyId = Object.keys(profileParams(rest)).length === 0;
      return {
        q: onlyId ? withActive(rest) : { ...rest, profile: active?.id },
        note: active ? `Profile not found; using "${active.name}"` : 'Profile not found',
      };
    }
    if (q.tab === 'filtered' && q.sort === '-score') return { q: { ...q, sort: '-date' } };
    return null;
  });

  readonly page = rxResource({
    params: () => (!this.profilesReady() || this.redirect() ? undefined : this.query()),
    stream: ({ params }) => this.api.listVacancies(params),
  });

  /**
   * The last loaded page stays on screen while the next one loads: no blank flash on every
   * filter change, and nothing (people or e2e checks) reads the empty gap as a result.
   */
  private readonly shown = linkedSignal<
    { page?: VacancyPage; loading: boolean },
    VacancyPage | undefined
  >({
    source: () => ({
      page: this.page.hasValue() ? this.page.value() : undefined,
      loading: this.page.isLoading(),
    }),
    computation: ({ page, loading }, prev) => page ?? (loading ? prev?.value : undefined),
  });
  readonly items = computed(() => this.shown()?.items ?? []);
  readonly total = computed(() => this.shown()?.total ?? 0);
  readonly counts = computed(() => this.shown()?.counts ?? { matches: 0, filtered: 0 });
  readonly tab = computed<Tab>(() => this.query().tab ?? 'matches');
  readonly profileQuery = computed(() => profileParams(this.query()));
  readonly activeFilters = computed(() => activeCount(this.profileQuery()));

  constructor() {
    effect(() => {
      const r = this.redirect();
      if (!r) return;
      untracked(() => {
        if (r.note) this.snack.open(r.note, 'OK', { duration: 4000 });
        this.keepBare.set(hasRetired(this.params()));
      });
      this.navigate(r.q, true);
    });
  }

  /** Merge into the URL; any filter change jumps back to page 1. */
  setFilters(patch: VacancyQuery): void {
    this.navigate({ ...this.query(), ...patch, page: undefined });
  }

  /** Query params of a tab link: a tab has its own default sort, and starts at page 1. */
  tabParams(tab: Tab) {
    const q = { ...this.query(), page: undefined, sort: undefined };
    return toParams({ ...q, tab: tab === 'filtered' ? tab : undefined });
  }

  setPage(page: number, page_size: number): void {
    this.navigate({ ...this.query(), page, page_size });
  }

  setSort(sort: Sort): void {
    this.navigate({ ...this.query(), sort, page: undefined });
  }

  /** The base profile's fields; drops the view filters too. No base = Clear all. */
  resetFilters(): void {
    const base = this.baseProfile();
    if (!base) return this.clearFilters();
    this.navigate({ ...this.keptView(), profile: base.id, ...fromProfile(base.profile) });
  }

  /** No profile fields, no view filters; keeps `profile` (the Save target). */
  clearFilters(): void {
    this.navigate({ ...this.keptView(), profile: this.query().profile });
  }

  async saveToProfile(): Promise<void> {
    const base = this.baseProfile();
    const profile = toProfile(this.profileQuery());
    if (this.query().profile !== undefined && !this.profiles.hasValue()) {
      // The Save target is unknown only because the list failed: never create a duplicate.
      this.snack
        .open('Could not load profiles', 'Retry', { duration: 6000 })
        .onAction()
        .subscribe(() => this.profiles.reload());
      return;
    }
    try {
      if (base) {
        await firstValueFrom(this.api.updateProfile(base.id, { profile }));
        this.snack.open(`Saved to "${base.name}"`, 'OK', { duration: 3000 });
      } else {
        const name = await firstValueFrom(
          prompt<string>(this.dialog, {
            title: 'Save as a new profile',
            label: 'Profile name',
            confirm: 'Save',
          }),
        );
        if (!name) return;
        const created = await firstValueFrom(this.api.createProfile({ name, profile }));
        this.snack.open(`Saved as "${created.name}"`, 'OK', { duration: 3000 });
        // Known before the URL names it, or the URL check would drop it as unknown.
        this.profiles.update((l) => [...(l ?? []), created]);
        this.navigate({ ...this.query(), profile: created.id }, true);
      }
      this.profiles.reload();
    } catch {
      this.snack.open('Could not save the profile', 'OK', { duration: 4000 });
    }
  }

  async update(v: Vacancy, patch: { status?: Status; notes?: string }): Promise<void> {
    try {
      const updated = await firstValueFrom(this.api.updateVacancy(v.id, patch));
      // A newly hidden vacancy drops out of a list that doesn't ask for hidden ones.
      const gone = updated.status === 'hidden' && !this.query().status?.includes('hidden');
      // The PATCH reply is the bare row: keep the evaluated fields (score, reasons) we have.
      const merged = { ...v, status: updated.status, notes: updated.notes };
      this.page.update(
        (p) =>
          p && {
            ...p,
            total: gone ? p.total - 1 : p.total,
            counts: gone ? { ...p.counts, matches: p.counts.matches - 1 } : p.counts,
            items: gone
              ? p.items.filter((i) => i.id !== v.id)
              : p.items.map((i) => (i.id === v.id ? merged : i)),
          },
      );
    } catch {
      this.snack.open('Could not update the vacancy', 'OK', { duration: 4000 });
    }
  }

  private keptView(): VacancyQuery {
    const { sort, page_size, tab } = this.query();
    return { sort, page_size, tab };
  }

  /** replaceUrl = the store's own rewrite; any other navigation is the user's. */
  private navigate(q: VacancyQuery, replaceUrl = false): void {
    // A user edit that leaves no profile params is still the empty working copy, not "bare".
    if (!replaceUrl && Object.keys(profileParams(q)).length) this.keepBare.set(false);
    void this.router.navigate([], { queryParams: toParams(q), replaceUrl });
  }
}
