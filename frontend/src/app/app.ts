import { Component, computed, inject, viewChild } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { catchError, filter, map, of, switchMap, timer } from 'rxjs';
import { ApiService } from './api.service';
import type { VacancyDetailPage } from './vacancy-detail/vacancy-detail.page';
import { AuthStore } from './auth/auth.store';
import { isSignedOutUrl } from './auth/next';
import { StatePanel } from './shared/state-panel';
import { ThemeButton, ThemeStore } from './shared/theme';
import { utc } from './vacancies/vacancy-card';

/** Screen 8 of docs/UI_DESIGN.md. Each page's ticket adds its item with its route. */
const NAV = [
  { path: '/dashboard', label: 'Dashboard', icon: 'space_dashboard' },
  { path: '/vacancies', label: 'Vacancies', icon: 'work' },
  { path: '/pipeline', label: 'Pipeline', icon: 'view_kanban' },
  { path: '/profiles', label: 'Filter profiles', icon: 'tune' },
  { path: '/sources', label: 'Sources', icon: 'dns' },
];
const ADMIN_NAV = [{ path: '/admin/users', label: 'Users', icon: 'group' }];

/**
 * The design's shell: a 240 px side nav that becomes a top bar of icon-over-label items at
 * ≤ 720 px (CSS only, so one router outlet in both layouts).
 */
@Component({
  selector: 'app-root',
  imports: [
    MatIconModule,
    MatMenuModule,
    RouterLink,
    RouterLinkActive,
    RouterOutlet,
    StatePanel,
    ThemeButton,
  ],
  template: `
    <div class="shell">
      @if (user(); as me) {
        <nav #bar class="nav" aria-label="Main">
          <a class="brand" routerLink="/vacancies" aria-label="Job Watcher"
            ><mat-icon aria-hidden="true">work_history</mat-icon><span>Job Watcher</span></a
          >
          @for (n of nav(); track n.path) {
            @if (n.path.startsWith('/admin')) {
              <span class="lbl admin">Admin</span>
            }
            <a
              class="navitem"
              [routerLink]="n.path"
              routerLinkActive="on"
              #rla="routerLinkActive"
              #link
              (isActiveChange)="$event && center(bar, link)"
              [attr.aria-current]="rla.isActive ? 'page' : null"
              ><mat-icon aria-hidden="true">{{ n.icon }}</mat-icon
              >{{ n.label }}</a
            >
          }
          <div class="foot small muted">
            @if (nextRun() !== null) {
              <span class="lbl next" data-icon="schedule" data-testid="next-run"
                >Next run in {{ nextRun() }} min</span
              >
            }
            <app-theme-button />
            <button
              class="acct"
              type="button"
              [class.on]="url().startsWith('/account')"
              [matMenuTriggerFor]="menu"
              [attr.aria-label]="'Account: ' + me.email + ', ' + me.role"
            >
              <span class="av" [attr.data-initial]="me.email[0]"></span>
              <span class="who"
                ><span class="mail">{{ me.email }}</span
                >&ngsp;<span class="small muted">{{ me.role }}</span></span
              >
              <mat-icon class="more" aria-hidden="true">unfold_more</mat-icon>
            </button>
            <mat-menu #menu="matMenu" yPosition="above">
              <div class="menu-h">
                <strong>{{ me.email }}</strong>
                <span class="small muted">Signed in as {{ me.role }}</span>
              </div>
              <a mat-menu-item routerLink="/account"
                ><mat-icon aria-hidden="true">manage_accounts</mat-icon>Account</a
              >
              <button mat-menu-item type="button" (click)="signOut()">
                <mat-icon aria-hidden="true">logout</mat-icon>Sign out
              </button>
            </mat-menu>
          </div>
        </nav>
      }
      @if (auth.state() === 'loading') {
        <div class="auth">
          <div class="card authcard">
            <div class="bar" role="progressbar" aria-label="Loading"><i></i></div>
            <div class="skel boot h"></div>
            <div class="skel boot"></div>
            <div class="skel boot"></div>
            <div class="skel boot"></div>
          </div>
        </div>
      } @else if (auth.state() === 'error') {
        <main class="auth">
          <app-state-panel [error]="true" text="Could not reach the server.">
            <button class="btn" type="button" (click)="auth.retry()">Retry</button>
          </app-state-panel>
        </main>
      } @else {
        <router-outlet />
      }
    </div>
  `,
  styles: `
    .shell {
      display: flex;
      flex-wrap: wrap;
      align-items: stretch;
      min-height: 100vh;
    }
    .nav {
      flex: 1 1 220px;
      max-width: 240px;
      background: var(--sc-low);
      padding: 16px 12px;
      display: flex;
      flex-direction: column;
      gap: 4px;
      border-right: 1px solid var(--outline-v);
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 18px;
      font-weight: 500;
      padding: 8px 12px 16px;
      color: var(--on-surface);
      text-decoration: none;
    }
    .navitem {
      display: flex;
      align-items: center;
      gap: 12px;
      height: 48px;
      padding: 0 16px;
      border-radius: 24px;
      color: var(--on-sv);
      text-decoration: none;
      font-weight: 500;
    }
    .admin {
      padding: 12px 16px 4px;
    }
    .navitem:hover {
      background: var(--sc-high);
    }
    .navitem.on {
      background: var(--sec-c);
      color: var(--on-sec-c);
    }
    .foot {
      margin-top: auto;
      padding: 12px 16px 0;
      border-top: 1px solid var(--outline-v);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .next {
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .next::before {
      font-size: 16px;
    }
    .acct {
      width: 100%;
    }
    .who {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-width: 0;
    }
    .mail {
      overflow: hidden;
      text-overflow: ellipsis;
      font-size: 14px;
    }
    .acct.on .muted {
      color: inherit;
    }
    .menu-h {
      display: flex;
      flex-direction: column;
      padding: 4px 16px 8px;
      margin-bottom: 4px;
      border-bottom: 1px solid var(--outline-v);
      overflow-wrap: anywhere;
    }
    .boot {
      height: 44px;
    }
    .boot.h {
      width: 40%;
      height: 36px;
    }
    @media (max-width: 720px) {
      /* Wrapped rows: without this a short page shares its spare height with the top bar. */
      .shell {
        align-content: flex-start;
      }
      .nav {
        flex: 1 1 100%;
        max-width: none;
        flex-direction: row;
        align-items: center;
        padding: 4px 8px;
        gap: 0;
        overflow-x: auto;
        border-right: 0;
        border-bottom: 1px solid var(--outline-v);
      }
      .brand {
        padding: 8px;
        gap: 0;
      }
      .brand span {
        display: none;
      }
      .brand .mat-icon {
        font-size: 24px;
        width: 24px;
        height: 24px;
      }
      .navitem {
        flex-direction: column;
        justify-content: center;
        gap: 2px;
        height: 56px;
        padding: 0 6px;
        border-radius: 16px;
        font-size: 11px;
        line-height: 14px;
      }
      .foot {
        margin: 0 0 0 auto;
        padding: 0;
        border: 0;
        /* Always in view while the items scroll under it. */
        position: sticky;
        right: -8px;
        background: var(--sc-low);
        flex-direction: row;
        align-items: center;
        gap: 0;
      }
      .admin,
      .foot .lbl,
      .more,
      .who {
        display: none;
      }
      .acct {
        width: auto;
        padding: 4px;
      }
    }
  `,
})
export class App {
  private readonly api = inject(ApiService);
  protected readonly auth = inject(AuthStore);
  protected readonly nav = computed(() => (this.auth.isAdmin() ? [...NAV, ...ADMIN_NAV] : NAV));
  private readonly router = inject(Router);
  protected readonly url = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      map((e) => e.urlAfterRedirects),
    ),
    { initialValue: '/login' }, // no nav until the first page is known
  );
  private readonly outlet = viewChild(RouterOutlet);
  /** A page with something unsaved asks first. */
  protected async signOut(): Promise<void> {
    const page = this.outlet();
    const open = page?.isActivated ? (page.component as Partial<VacancyDetailPage>) : null;
    if ((await open?.canLeave?.()) ?? true) await this.auth.signOut();
  }

  /** Null on the signed-out pages too: they have no nav. */
  protected readonly user = computed(() => (isSignedOutUrl(this.url()) ? null : this.auth.me()));
  /** Polled each minute while signed in, and after a run; an error hides the line until the next. */
  private readonly sources = toSignal(
    toObservable(computed(() => (this.user() ? this.api.schedule() : null))).pipe(
      switchMap((n) => (n === null ? of(null) : timer(0, 60_000))),
      switchMap((tick) =>
        tick === null ? of([]) : this.api.listSources().pipe(catchError(() => of([]))),
      ),
    ),
    { initialValue: [] },
  );
  /** Minutes to the earliest scheduled run; null when the scheduler has nothing scheduled. */
  protected readonly nextRun = computed(() => {
    const due = this.sources().flatMap((s) =>
      s.next_run_at ? [Date.parse(utc(s.next_run_at))] : [],
    );
    return due.length ? Math.max(1, Math.ceil((Math.min(...due) - Date.now()) / 60000)) : null;
  });

  constructor() {
    inject(ThemeStore);
  }

  /** On a phone the top bar scrolls: bring the current page's item into view. Only the bar moves;
   * the side nav has nothing to scroll sideways. */
  protected center(bar: HTMLElement, link: HTMLElement): void {
    bar.scrollLeft = link.offsetLeft - (bar.clientWidth - link.offsetWidth) / 2;
  }
}
