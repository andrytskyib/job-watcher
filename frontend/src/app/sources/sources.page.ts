import { formatDate } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { ScrapeRun } from '../api.service';
import { AuthStore } from '../auth/auth.store';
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

export function chip(s: SourceRow): { label: string; cls: string; icon: string } {
  if (s.running) return { label: 'running', cls: 'match', icon: 'progress_activity' };
  if (s.last_status === 'ok') return { label: 'success', cls: 'ok', icon: 'check_circle' };
  if (s.last_status === 'error') return { label: 'error', cls: 'miss', icon: 'error' };
  return { label: 'never run', cls: '', icon: 'remove' };
}

/** The design's "Today 20:41 · 14 s · failed 3 runs in a row" line. */
export function when(s: SourceRow, now = new Date()): string {
  if (s.running) return 'started just now';
  if (!s.last_run_at) return s.enabled_in_config ? '' : 'disabled in sources.yaml';
  const at = new Date(utc(s.last_run_at));
  const today = at.toDateString() === now.toDateString();
  const parts = [formatDate(at, today ? "'Today' HH:mm" : 'MMM d, HH:mm', 'en-US')];
  if (s.last && duration(s.last)) parts.push(duration(s.last));
  if (s.failedInARow > 1) parts.push(`failed ${s.failedInARow} runs in a row`);
  else if (s.last && !s.last.error && !s.last.found_count) parts.push('0 items found');
  return parts.join(' · ');
}

/** Screen 6 of docs/UI_DESIGN.md. A plain table (role="row"), like vacancy-detail's `.t`. */
@Component({
  selector: 'app-sources-page',
  imports: [MatIconModule, StatePanel],
  providers: [SourcesStore],
  template: `
    <main class="main">
      <div class="page-h">
        <h1>Sources</h1>
        @if (admin()) {
          <button
            class="btn"
            type="button"
            [disabled]="store.busy() || !store.sources.hasValue()"
            (click)="store.runAll()"
          >
            <mat-icon aria-hidden="true">play_arrow</mat-icon>Run all enabled
          </button>
        }
      </div>

      <p class="muted intro">
        @if (admin()) {
          Declared in <code>config/sources.yaml</code> and run on a schedule with random jitter.
          Toggling here does not edit the YAML.
        } @else {
          Shared by every user and managed by your admin. Vacancies from all enabled sources reach
          your list; they run on a schedule with random jitter.
        }
      </p>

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
        @if (!store.sources.hasValue()) {
          <div class="srcs" aria-hidden="true">
            <div class="skel"></div>
            <div class="skel"></div>
            <div class="skel"></div>
          </div>
        }
      }
      @if (store.sources.error()) {
        <app-state-panel [error]="true" text="Could not load sources.">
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
            icon="dns"
            [text]="admin() ? 'No sources configured.' : 'No sources yet.'"
            [detail]="
              admin()
                ? 'Add one to config/sources.yaml (or run /add-source) and restart the backend.'
                : 'Your admin adds them.'
            "
          />
        } @else {
          <span class="sr" id="yaml-off">Disabled in sources.yaml</span>
          <div class="scroll">
            <table class="t" [class.user]="!admin()">
              <thead>
                <tr>
                  <th scope="col" style="width: 24%">Source</th>
                  <th scope="col" style="width: 38%">Last run</th>
                  <th scope="col" style="width: 14%">Found / new</th>
                  <th scope="col" style="width: 12%">Enabled</th>
                  @if (admin()) {
                    <th scope="col" style="width: 12%">Action</th>
                  }
                </tr>
              </thead>
              <tbody>
                @for (s of store.rows(); track s.name) {
                  @let c = chip(s);
                  <tr [class.off]="!s.enabled">
                    <th scope="row">
                      <span class="name">{{ s.name }}</span>
                      <span class="small muted">{{ s.scraper }}</span>
                    </th>
                    <td>
                      <div class="last">
                        <span class="line">
                          <span [class]="'chip ' + c.cls"
                            ><mat-icon aria-hidden="true" [class.spin]="s.running">{{
                              c.icon
                            }}</mat-icon
                            >{{ c.label }}</span
                          >
                          <span class="small muted">{{ when(s) }}</span>
                        </span>
                        @if (s.last_status === 'error' && s.last_error && !s.running) {
                          <code class="small err">{{ s.last_error }}</code>
                        }
                      </div>
                    </td>
                    <td>
                      @if (s.last) {
                        {{ s.last.found_count }} / {{ s.last.new_count }}
                      } @else {
                        <span class="muted">—</span>
                      }
                    </td>
                    <td>
                      @if (admin()) {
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
                      } @else {
                        {{ s.enabled ? 'Yes' : 'No' }}
                      }
                    </td>
                    @if (admin()) {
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
                    }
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
    .intro {
      margin: 0;
    }
    .srcs {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .srcs .skel {
      height: 96px;
    }
    .t {
      min-width: 760px;
    }
    .t.user {
      min-width: 640px;
    }
    .t th[scope='row'] {
      font-size: inherit;
      font-weight: 400;
      color: inherit;
      background: none;
    }
    th[scope='row'] > span {
      display: block;
    }
    .name {
      font-weight: 500;
    }
    /* The design dims a disabled row (opacity .7), which fails 4.5:1 text contrast: tint it. */
    .t tr.off > * {
      background: var(--sc-low);
    }
    .last {
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .line {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }
    .err {
      color: var(--error);
      overflow-wrap: anywhere;
    }
  `,
})
export class SourcesPage {
  protected readonly store = inject(SourcesStore);
  protected readonly admin = inject(AuthStore).isAdmin;
  protected readonly chip = chip;
  protected readonly when = when;
}
