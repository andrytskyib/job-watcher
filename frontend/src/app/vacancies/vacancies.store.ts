import { Injectable, computed, inject, signal } from '@angular/core';
import { rxResource, toSignal } from '@angular/core/rxjs-interop';
import { MatSnackBar } from '@angular/material/snack-bar';
import { ActivatedRoute, ParamMap, Router } from '@angular/router';
import { firstValueFrom, map } from 'rxjs';
import {
  ApiService,
  Sort,
  Status,
  Vacancy,
  VacancyFilters,
  VacancyQuery,
  compact,
} from '../api.service';

const LIST_KEYS = [
  'include',
  'exclude',
  'sources',
  'seniority',
  'employment_type',
  'status',
  'exclude_companies',
] as const;
const NUM_KEYS = ['salary_min', 'days', 'page', 'page_size'] as const;
const BOOL_KEYS = ['remote', 'show_duplicates'] as const;
const STR_KEYS = ['q', 'location', 'sort'] as const;

/** URL query params -> typed query. The URL is the single source of truth for filters. */
export function parseQuery(p: ParamMap): VacancyQuery {
  const q: Record<string, unknown> = {};
  for (const k of LIST_KEYS) if (p.has(k)) q[k] = p.getAll(k);
  for (const k of NUM_KEYS) if (p.has(k) && !isNaN(+p.get(k)!)) q[k] = +p.get(k)!;
  for (const k of BOOL_KEYS) if (p.has(k)) q[k] = p.get(k) === 'true';
  for (const k of STR_KEYS) if (p.get(k)) q[k] = p.get(k);
  return q as VacancyQuery;
}

@Injectable()
export class VacanciesStore {
  private api = inject(ApiService);
  private router = inject(Router);
  private snack = inject(MatSnackBar);

  readonly query = toSignal(inject(ActivatedRoute).queryParamMap.pipe(map(parseQuery)), {
    requireSync: true,
  });
  readonly page = rxResource({
    params: () => this.query(),
    stream: ({ params }) => this.api.listVacancies(params),
  });
  readonly savedFilters = rxResource({ stream: () => this.api.listFilters() });

  readonly items = computed(() => (this.page.hasValue() ? this.page.value().items : []));
  readonly total = computed(() => (this.page.hasValue() ? this.page.value().total : 0));
  readonly selectedId = signal<number | null>(null);
  readonly selected = computed(() => this.items().find((v) => v.id === this.selectedId()) ?? null);

  /** Merge into the URL; any filter change jumps back to page 1. */
  setFilters(patch: VacancyFilters): void {
    this.navigate({ ...this.query(), ...patch, page: undefined });
  }

  replaceFilters(filters: VacancyFilters): void {
    const { sort, page_size } = this.query();
    this.navigate({ ...filters, sort, page_size });
  }

  setPage(page: number, page_size: number): void {
    this.navigate({ ...this.query(), page, page_size });
  }

  setSort(sort: Sort): void {
    this.navigate({ ...this.query(), sort, page: undefined });
  }

  async update(v: Vacancy, patch: { status?: Status; notes?: string }): Promise<void> {
    try {
      const updated = await firstValueFrom(this.api.updateVacancy(v.id, patch));
      // A newly hidden vacancy drops out of a list that doesn't ask for hidden ones.
      const gone = updated.status === 'hidden' && !this.query().status?.includes('hidden');
      this.page.update(
        (p) =>
          p && {
            ...p,
            total: gone ? p.total - 1 : p.total,
            items: gone
              ? p.items.filter((i) => i.id !== v.id)
              : p.items.map((i) => (i.id === v.id ? { ...updated, duplicates: i.duplicates } : i)),
          },
      );
      if (gone && this.selectedId() === v.id) this.selectedId.set(null);
    } catch {
      this.snack.open('Could not update the vacancy', 'OK', { duration: 4000 });
    }
  }

  async saveCurrentFilter(name: string): Promise<void> {
    const { page, page_size, sort, ...criteria } = this.query();
    try {
      await firstValueFrom(this.api.createFilter({ name, criteria, notify: false }));
      this.savedFilters.reload();
      this.snack.open(`Saved filter "${name}"`, undefined, { duration: 2500 });
    } catch {
      this.snack.open('Could not save the filter', 'OK', { duration: 4000 });
    }
  }

  async deleteFilter(id: number): Promise<void> {
    try {
      await firstValueFrom(this.api.deleteFilter(id));
      this.savedFilters.reload();
    } catch {
      this.snack.open('Could not delete the filter', 'OK', { duration: 4000 });
    }
  }

  private navigate(q: VacancyQuery): void {
    void this.router.navigate([], { queryParams: compact(q) });
  }
}
