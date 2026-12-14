import { Injectable, computed, inject } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { forkJoin, map } from 'rxjs';
import { ApiService, Status, VacancyQuery } from '../api.service';
import { fromProfile } from '../vacancies/profile-params';

/** Statuses on the board that are still in play (rejected is out of it). */
const IN_PIPELINE = ['saved', 'applied', 'interview'] as const satisfies Status[];

/** Screen 7: global counts, the active profile's matches, source health and recent runs. */
@Injectable()
export class DashboardStore {
  private api = inject(ApiService);

  readonly summary = rxResource({ stream: () => this.api.summary() });
  readonly profiles = rxResource({ stream: () => this.api.listProfiles() });
  readonly sources = rxResource({ stream: () => this.api.listSources() });
  readonly runs = rxResource({ stream: () => this.api.listRuns(8) });

  readonly active = computed(() =>
    this.profiles.hasValue() ? (this.profiles.value().find((p) => p.is_active) ?? null) : null,
  );
  /** The active profile's working copy, as a bare /vacancies would load it. */
  readonly workingCopy = computed<VacancyQuery | undefined>(
    () => {
      if (!this.profiles.hasValue()) return undefined;
      const a = this.active();
      return a ? { profile: a.id, ...fromProfile(a.profile) } : {};
    },
    {
      // By value: a reloaded but equal profile list must not refetch the counts a second time.
      equal: (x, y) => JSON.stringify(x) === JSON.stringify(y),
    },
  );
  /** The "New in 24h" tile's link: the working copy with the age limit overridden. */
  readonly newLink = computed<VacancyQuery>(() => ({
    ...this.workingCopy(),
    days: 1,
    sort: '-date',
  }));

  // The list endpoint evaluates on the fly (ADR 0007), so these agree with the Matches tab.
  readonly matches = rxResource({
    params: () => this.workingCopy(),
    stream: ({ params: q }) =>
      forkJoin([
        this.api.listVacancies({ ...q, page_size: 1 }),
        this.api.listVacancies({ ...this.newLink(), page_size: 1 }),
      ]).pipe(map(([all, fresh]) => ({ ...all.counts, fresh: fresh.counts.matches }))),
  });

  private readonly all = [this.summary, this.profiles, this.sources, this.runs, this.matches];
  readonly loading = computed(() => !this.summary.hasValue() && this.summary.isLoading());
  /** Only the totals take the whole page down; other parts show "—" and are named here. */
  readonly error = computed(() => !!this.summary.error());
  readonly failed = computed(() =>
    [
      (this.profiles.error() || this.matches.error()) && 'matches',
      this.sources.error() && 'source health',
      this.runs.error() && 'recent runs',
    ].filter((x): x is string => typeof x === 'string'),
  );
  readonly empty = computed(
    () => this.summary.hasValue() && !Object.values(this.summary.value().by_source).length,
  );

  readonly bySource = computed(() => {
    const by = this.summary.hasValue() ? this.summary.value().by_source : {};
    const total = Object.values(by).reduce((a, b) => a + b, 0) || 1;
    return Object.entries(by)
      .sort((a, b) => b[1] - a[1])
      .map(([name, n]) => ({ name, n, pct: Math.round((n / total) * 100) }));
  });
  readonly inPipeline = computed(() => {
    const by = this.summary.hasValue() ? this.summary.value().by_status : {};
    return IN_PIPELINE.map((status) => ({ status, n: by[status] ?? 0 }));
  });
  readonly health = computed(() => {
    const on = (this.sources.hasValue() ? this.sources.value() : []).filter((s) => s.enabled);
    const failed = on.filter((s) => s.last_status === 'error').map((s) => s.name);
    return { ok: on.length - failed.length, total: on.length, failed };
  });

  reload(): void {
    this.all.filter((r) => r.error()).forEach((r) => r.reload());
  }
}
