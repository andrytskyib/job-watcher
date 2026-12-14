import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { ScrapeRun } from '../api.service';
import { StatePanel } from '../shared/state-panel';
import { utc } from '../vacancies/vacancy-card';
import { SourceRow, SourcesStore } from './sources.store';

export function duration(r: ScrapeRun): string {
  if (!r.finished_at) return '';
  const s = Math.max(
    0,
    Math.round((Date.parse(utc(r.finished_at)) - Date.parse(utc(r.started_at))) / 1000),
  );
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

export function chip(s: SourceRow): { label: string; cls: string } {
  if (s.running) return { label: 'running', cls: 'unv' };
  if (s.last_status === 'ok') return { label: 'success', cls: 'ok' };
  if (s.last_status === 'error') return { label: 'error', cls: 'miss' };
  return { label: 'never run', cls: '' };
}

/** Screen 6 of docs/UI_DESIGN.md. A plain table (role="row"), like vacancy-detail's `.t`. */
@Component({
  selector: 'app-sources-page',
  imports: [DatePipe, MatIconModule, StatePanel],
  providers: [SourcesStore],
  template: `
    <main class="main">
      <div class="page-h">
        <h1>Sources</h1>
        <button
          class="btn"
          type="button"
          [disabled]="store.busy() || !store.sources.hasValue()"
          (click)="store.runAll()"
        >
          <mat-icon aria-hidden="true">play_arrow</mat-icon>Run all enabled
        </button>
      </div>

      @if (store.sources.isLoading() || store.busy()) {
        <div
          class="bar"
          role="progressbar"
          [attr.aria-label]="
            store.running().size ? 'Running' : store.saving().size ? 'Saving' : 'Loading sources'
          "
        >
          <i></i>
        </div>
      }
      @if (store.sources.error()) {
        <app-state-panel [error]="true" text="Could not load the sources.">
          <button class="btn" type="button" (click)="store.sources.reload()">Retry</button>
        </app-state-panel>
      } @else if (store.sources.hasValue()) {
        @if (store.runs.error()) {
          <p class="small err" role="alert">
            Could not load the run history: counts and health warnings are missing.
            <button class="btn-t" type="button" (click)="store.runs.reload()">Retry</button>
          </p>
        }
        @if (!store.rows().length) {
          <app-state-panel
            icon="rss_feed"
            text="No sources configured."
            detail="Add one to config/sources.yaml."
          />
        } @else {
          <span class="sr" id="yaml-off">Disabled in sources.yaml</span>
          <div class="scroll">
            <table class="t">
              <thead>
                <tr>
                  <th scope="col">Source</th>
                  <th scope="col">Last run</th>
                  <th scope="col">Found / new</th>
                  <th scope="col">Enabled</th>
                  <th scope="col"><span class="sr">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                @for (s of store.rows(); track s.name) {
                  @let c = chip(s);
                  <tr>
                    <th scope="row">
                      <strong>{{ s.name }}</strong><br /><span class="small muted">{{
                        s.scraper
                      }}</span>
                    </th>
                    <td>
                      <span [class]="'chip ' + c.cls">{{ c.label }}</span>
                      @if (s.last_run_at) {
                        <span class="small muted">
                          {{ utc(s.last_run_at) | date: 'MMM d, HH:mm' }}
                          @if (s.last && duration(s.last)) {
                            · {{ duration(s.last) }}
                          }
                        </span>
                      }
                      @if (s.last_status === 'error' && s.last_error) {
                        <div class="small err">{{ s.last_error }}</div>
                      }
                      @if (s.failedInARow > 1) {
                        <div class="small warn">
                          <mat-icon aria-hidden="true">warning</mat-icon>Failed
                          {{ s.failedInARow }} runs in a row
                        </div>
                      } @else if (s.last && !s.last.error && !s.last.found_count) {
                        <div class="small warn">
                          <mat-icon aria-hidden="true">warning</mat-icon>0 items found
                        </div>
                      }
                    </td>
                    <td>
                      @if (s.last && !s.last.error) {
                        {{ s.last.found_count }} / {{ s.last.new_count }}
                      } @else {
                        <span class="muted">—</span>
                      }
                    </td>
                    <td>
                      <input
                        class="sw"
                        type="checkbox"
                        role="switch"
                        [checked]="s.enabled"
                        [disabled]="!s.enabled_in_config"
                        [attr.aria-disabled]="s.saving || null"
                        (click)="s.saving ? $event.preventDefault() : null"
                        [attr.aria-label]="'Enable ' + s.name"
                        [attr.aria-describedby]="s.enabled_in_config ? null : 'yaml-off'"
                        (change)="store.setEnabled(s, $any($event.target).checked)"
                      />
                    </td>
                    <td>
                      <button
                        class="btn-o"
                        type="button"
                        [disabled]="!s.enabled || store.busy()"
                        [attr.aria-label]="'Run now ' + s.name"
                        (click)="store.runNow(s)"
                      >
                        Run now
                      </button>
                    </td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      }
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    .page-h {
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
    }
    .t {
      min-width: 720px;
    }
    td {
      white-space: nowrap;
    }
    .err {
      color: var(--error);
      white-space: normal;
      max-width: 320px;
      margin-top: 4px;
    }
    .warn {
      display: flex;
      align-items: center;
      gap: 4px;
      margin-top: 4px;
      color: var(--on-sv);
    }
    .warn .mat-icon {
      font-size: 16px;
      width: 16px;
      height: 16px;
    }
  `,
})
export class SourcesPage {
  protected readonly store = inject(SourcesStore);
  protected readonly chip = chip;
  protected readonly duration = duration;
  protected readonly utc = utc;
}
