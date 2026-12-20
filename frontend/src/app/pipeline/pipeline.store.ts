import { Injectable, computed, inject, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { firstValueFrom } from 'rxjs';
import { ApiService, Status, Vacancy } from '../api.service';

/** Board columns, in order (docs/UI_DESIGN.md decision 3). `new` and `hidden` are not columns. */
export const COLUMNS = ['saved', 'applied', 'interview', 'rejected'] as const satisfies Status[];
export type Column = (typeof COLUMNS)[number];

/** Screen 5: vacancies grouped by status; a move PATCHes the status and is announced. */
@Injectable()
export class PipelineStore {
  private api = inject(ApiService);

  // No profile params = an empty working copy, so nothing on the board is filtered away;
  // duplicates too, as each copy keeps its own status.
  // ponytail: one page of 100 (the API max); page per column if the board ever outgrows it.
  readonly board = rxResource({
    stream: () =>
      this.api.listVacancies({ status: [...COLUMNS], page_size: 100, show_duplicates: true }),
  });
  readonly columns = computed(() => {
    const items = this.board.hasValue() ? this.board.value().items : [];
    return COLUMNS.map((status) => ({ status, cards: items.filter((v) => v.status === status) }));
  });
  readonly empty = computed(() => this.columns().every((c) => !c.cards.length));
  /** Text of the `role="status"` live region. */
  readonly live = signal('');

  /** Screen readers skip an unchanged status text: alternate a trailing no-break space. */
  announce(msg: string): void {
    this.live.update((prev) => (prev.endsWith('\u00a0') ? msg : msg + '\u00a0'));
  }

  async move(v: Vacancy, to: Status): Promise<void> {
    if (v.status === to) return;
    this.setStatus(v.id, to);
    this.announce(`${v.title} moved to ${to}`);
    try {
      await firstValueFrom(this.api.updateVacancy(v.id, { status: to }));
    } catch {
      // The server is the truth: a local rollback can't know what a later move of the card did.
      this.announce(`Could not save the move of ${v.title}; reloading the board`);
      this.board.reload();
    }
  }

  /** Optimistic: the server stamps the same move time; a reload shows its value. */
  private setStatus(id: number, status: Status): void {
    const at = new Date().toISOString();
    const moved = (i: Vacancy) => (i.id === id ? { ...i, status, status_changed_at: at } : i);
    this.board.update((p) => p && { ...p, items: p.items.map(moved) });
  }
}
