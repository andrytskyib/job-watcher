import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Observable, firstValueFrom } from 'rxjs';
import { ApiService, RunSummary, ScrapeRun, SourceStatus } from '../api.service';
import { isAdminRequired } from '../auth/auth.interceptor';

export interface SourceRow extends SourceStatus {
  /** Newest run of this source, if the history has one. */
  last?: ScrapeRun;
  /** Newest runs that failed back to back. */
  failedInARow: number;
  running: boolean;
  /** Its toggle is being saved. */
  saving: boolean;
}

/** Screen 6: sources, their last run, Run now / Run all and the enabled toggle. */
@Injectable()
export class SourcesStore {
  private api = inject(ApiService);
  private snack = inject(MatSnackBar);

  readonly sources = rxResource({ stream: () => this.api.listSources() });
  // ponytail: the newest 200 runs (the API max); a source idle that long shows no history.
  readonly runs = rxResource({ stream: () => this.api.listRuns(200) });
  /** Names of the sources in the run that is going; the backend runs one at a time. */
  readonly running = signal<ReadonlySet<string>>(new Set());
  /** Names whose toggle save is in flight: a run waits for it, so it sees the saved state. */
  readonly saving = signal<ReadonlySet<string>>(new Set());
  readonly busy = computed(() => this.running().size > 0 || this.saving().size > 0);

  readonly rows = computed<SourceRow[]>(() => {
    const runs = this.runs.hasValue() ? this.runs.value() : [];
    return (this.sources.hasValue() ? this.sources.value() : []).map((s) => {
      const mine = runs.filter((r) => r.source === s.name); // newest first
      const ok = mine.findIndex((r) => !r.error);
      return {
        ...s,
        last: mine[0],
        failedInARow: ok === -1 ? mine.length : ok,
        running: this.running().has(s.name),
        saving: this.saving().has(s.name),
      };
    });
  });

  runNow(s: SourceStatus): Promise<void> {
    return this.run([s.name], this.api.runSource(s.name));
  }

  runAll(): Promise<void> {
    const names = this.rows()
      .filter((s) => s.enabled)
      .map((s) => s.name);
    return this.run(names, this.api.runAll());
  }

  async setEnabled(s: SourceStatus, enabled: boolean): Promise<void> {
    const set = (on: boolean) =>
      this.sources.update((all) =>
        all?.map((x) => (x.name === s.name ? { ...x, enabled: on } : x)),
      );
    set(enabled);
    this.saving.update((n) => new Set([...n, s.name]));
    try {
      await firstValueFrom(this.api.setSourceEnabled(s.name, enabled));
      this.snack.open(`${s.name} ${enabled ? 'enabled' : 'disabled'}`, 'OK', { duration: 3000 });
    } catch (e) {
      set(!enabled);
      if (isAdminRequired(e)) return;
      this.snack.open(`Could not save the toggle of ${s.name}`, 'OK', { duration: 5000 });
    } finally {
      this.saving.update((n) => new Set([...n].filter((x) => x !== s.name)));
      this.api.schedule.update((n) => n + 1);
    }
  }

  private async run(names: string[], call: Observable<RunSummary>): Promise<void> {
    this.running.set(new Set(names));
    try {
      const sum = await firstValueFrom(call);
      const failed = Object.keys(sum.errors).length;
      const added = Object.values(sum.per_source).reduce((n, c) => n + c.new, 0);
      this.snack.open(
        failed
          ? `${failed} of ${names.length} failed · ${added} new`
          : `Run finished · ${added} new`,
        'OK',
        { duration: 5000 },
      );
    } catch (e) {
      if (isAdminRequired(e)) return;
      // 409: busy, or the source was switched off meanwhile; the server's detail says which.
      const detail = e instanceof HttpErrorResponse && e.status === 409 && e.error?.detail;
      this.snack.open(typeof detail === 'string' ? detail : 'The run failed', 'OK', {
        duration: 5000,
      });
    } finally {
      this.running.set(new Set());
      this.sources.reload();
      this.runs.reload();
      this.api.schedule.update((n) => n + 1);
    }
  }
}
