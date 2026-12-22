import { formatDate } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { STATUSES, ScrapeRun } from '../api.service';
import { AuthStore } from '../auth/auth.store';
import { StatePanel } from '../shared/state-panel';
import { duration } from '../sources/sources.page';
import { toParams } from '../vacancies/profile-params';
import { ago, utc } from '../vacancies/vacancy-card';
import { DashboardStore } from './dashboard.store';

/** The Result cell of a run: success, its error, "0 items found" or running. */
export function result(r: ScrapeRun): { label: string; cls: string; icon: string } {
  if (!r.finished_at) return { label: 'running', cls: 'match', icon: 'progress_activity' };
  if (r.error) return { label: r.error, cls: 'miss', icon: 'error' };
  if (!r.found_count) return { label: '0 items found', cls: 'unv', icon: 'warning' };
  return { label: 'success', cls: 'ok', icon: 'check_circle' };
}

/** "Today 20:41" or "Dec 1, 20:41". */
export function started(iso: string, now = new Date()): string {
  const at = new Date(utc(iso));
  const today = at.toDateString() === now.toDateString();
  return formatDate(at, today ? "'Today' HH:mm" : 'MMM d, HH:mm', 'en-US');
}

/** Screen 7 of docs/UI_DESIGN.md. Each stat is a `role="group"` named by its label. */
@Component({
  selector: 'app-dashboard-page',
  imports: [MatIconModule, RouterLink, StatePanel],
  providers: [DashboardStore],
  template: `
    <main class="main">
      <div class="page-h">
        <h1>Dashboard</h1>
        @if (store.runs.hasValue() && store.runs.value()[0]; as last) {
          <span class="small muted">Last run {{ ago(last.started_at) }}</span>
        }
      </div>

      @if (store.loading()) {
        <div class="bar" role="progressbar" aria-label="Loading dashboard"><i></i></div>
        <div class="grid" aria-hidden="true">
          <div class="skel"></div>
          <div class="skel"></div>
          <div class="skel"></div>
          <div class="skel"></div>
        </div>
      } @else if (store.error()) {
        <app-state-panel
          [error]="true"
          text="Could not load the dashboard."
          detail="The vacancy totals did not load."
        >
          <button class="btn" type="button" (click)="store.reload()">Retry</button>
        </app-state-panel>
      } @else if (store.empty()) {
        <app-state-panel
          icon="rocket_launch"
          text="Nothing collected yet."
          [detail]="
            admin()
              ? 'Enable a source and run it once to fill the dashboard.'
              : 'The dashboard fills after the next scheduled run.'
          "
        >
          <a class="btn" routerLink="/sources">Go to sources</a>
        </app-state-panel>
      } @else if (store.summary.hasValue()) {
        @let s = store.summary.value();
        @let m = store.matches.hasValue() ? store.matches.value() : undefined;
        @let h = store.health();
        @if (store.failed().length) {
          <p class="small err" role="alert">
            Could not load {{ store.failed().join(', ') }}.
            <button class="btn-t" type="button" (click)="store.reload()">Retry</button>
          </p>
        }
        <div class="grid">
          <div class="card elev stat" role="group" aria-label="New in 24h">
            <a class="lbl" routerLink="/vacancies" [queryParams]="params(store.newLink())"
              >New in 24h</a
            >
            <b>{{ s.new_24h }}</b>
            @if (m && store.active()) {
              <span class="small muted">of them {{ m.fresh }} match your profile</span>
            }
          </div>
          @let mLabel = store.active() ? 'Matches · ' + store.active()!.name : 'Matches';
          <div class="card elev stat" role="group" [attr.aria-label]="mLabel">
            <a class="lbl" routerLink="/vacancies">{{ mLabel }}</a>
            <b>{{ m ? m.matches : '—' }}</b>
            @if (m) {
              <span class="small muted">{{ m.filtered }} filtered out</span>
            }
          </div>
          <div class="card elev stat" role="group" aria-label="In pipeline">
            <a class="lbl" routerLink="/pipeline">In pipeline</a>
            <b>{{ pipelineTotal() }}</b>
            <span class="small muted">{{ pipelineLine() }}</span>
          </div>
          <div class="card elev stat" role="group" aria-label="Source health">
            <a class="lbl" routerLink="/sources">Source health</a>
            <b>{{ store.sources.hasValue() ? h.ok + ' / ' + h.total : '—' }}</b>
            @if (store.sources.hasValue() && h.failed.length) {
              <span class="small err">{{ h.failed.join(', ') }} failed last run</span>
            } @else if (store.sources.hasValue()) {
              <span class="small muted">No failed runs</span>
            }
          </div>
        </div>

        <div class="two">
          <section class="card" aria-labelledby="by-src">
            <h2 id="by-src">By source</h2>
            <div class="bars">
              @for (x of store.bySource(); track x.name) {
                <div role="group" [attr.aria-label]="x.name">
                  <div class="row">
                    <span
                      >{{ x.name }}
                      @if (x.name === 'linkedin') {
                        <span class="small muted">(email alerts)</span>
                      }
                    </span>
                    <strong>{{ x.n }}</strong>
                  </div>
                  <div class="hbar"><i [style.width.%]="x.pct"></i></div>
                </div>
              }
            </div>
          </section>
          <section class="card" aria-labelledby="by-st">
            <h2 id="by-st">By status</h2>
            <div class="statuses">
              @for (st of statuses; track st) {
                <div class="stat" role="group" [attr.aria-label]="st">
                  <a class="lbl" routerLink="/vacancies" [queryParams]="{ status: st }">{{ st }}</a>
                  <b>{{ s.by_status[st] ?? 0 }}</b>
                </div>
              }
            </div>
          </section>
        </div>

        <section class="runs" aria-labelledby="runs-h">
          <div class="row">
            <h2 id="runs-h">Recent runs</h2>
            <a class="btn-t" routerLink="/sources">All sources</a>
          </div>
          @if (store.runs.hasValue() && store.runs.value().length) {
            <div class="scroll">
              <table class="t">
                <thead>
                  <tr>
                    <th scope="col" style="width: 26%">Source</th>
                    <th scope="col" style="width: 22%">Started</th>
                    <th scope="col" style="width: 14%">Duration</th>
                    <th scope="col" style="width: 16%">Found / new</th>
                    <th scope="col" style="width: 22%">Result</th>
                  </tr>
                </thead>
                <tbody>
                  @for (r of store.runs.value(); track r.id) {
                    @let c = result(r);
                    <tr>
                      <th scope="row">{{ r.source }}</th>
                      <td>{{ started(r.started_at) }}</td>
                      <td>{{ duration(r) || '—' }}</td>
                      <td>{{ r.found_count }} / {{ r.new_count }}</td>
                      <td>
                        <span [class]="'chip ' + c.cls"
                          ><mat-icon aria-hidden="true">{{ c.icon }}</mat-icon
                          >{{ c.label }}</span
                        >
                      </td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          } @else if (store.runs.hasValue()) {
            <p class="small muted">No runs yet.</p>
          } @else {
            <p class="small muted">—</p>
          }
        </section>
      }
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    h2 {
      margin: 0;
      font-size: 16px;
      font-weight: 500;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 16px;
    }
    .grid .skel {
      height: 112px;
    }
    .stat {
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .stat b {
      font-size: 32px;
      line-height: 40px;
      font-weight: 400;
    }
    .stat a.lbl {
      color: inherit;
    }
    .err {
      color: var(--error);
    }
    .two {
      display: flex;
      flex-wrap: wrap;
      gap: 16px;
    }
    .two > section {
      flex: 1 1 360px;
      min-width: 0;
    }
    .bars {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .row {
      display: flex;
      justify-content: space-between;
      align-items: center;
    }
    .hbar {
      height: 8px;
      border-radius: 4px;
      background: var(--sc-high);
      overflow: hidden;
    }
    .hbar i {
      display: block;
      height: 100%;
      background: var(--primary);
      border-radius: 4px;
    }
    .statuses {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 12px;
    }
    .runs {
      display: flex;
      flex-direction: column;
      gap: 10px;
    }
    .t {
      min-width: 620px;
    }
    /* A long, non-HTTP error wraps inside its chip instead of widening the table. */
    .t .chip {
      height: auto;
      min-height: 28px;
      padding-block: 4px;
      white-space: normal;
      overflow-wrap: anywhere;
    }
    .t th[scope='row'] {
      font-size: inherit;
      font-weight: 400;
      color: inherit;
      background: none;
    }
  `,
})
export class DashboardPage {
  protected readonly store = inject(DashboardStore);
  protected readonly admin = inject(AuthStore).isAdmin;
  protected readonly statuses = STATUSES;
  protected readonly ago = ago;
  protected readonly started = started;
  protected readonly duration = duration;
  protected readonly result = result;
  protected readonly params = toParams;

  protected pipelineTotal(): number {
    return this.store.inPipeline().reduce((a, x) => a + x.n, 0);
  }

  protected pipelineLine(): string {
    return this.store
      .inPipeline()
      .map((x) => `${x.n} ${x.status}`)
      .join(' · ');
  }
}
