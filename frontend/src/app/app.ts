import { Component, computed, effect, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { catchError, of, switchMap, timer } from 'rxjs';
import { ApiService } from './api.service';
import { utc } from './vacancies/vacancy-card';

type Theme = 'system' | 'light' | 'dark';
const NEXT: Record<Theme, Theme> = { system: 'light', light: 'dark', dark: 'system' };

/** Screen 8 of docs/UI_DESIGN.md. Each page's ticket adds its item with its route. */
const NAV = [
  { path: '/dashboard', label: 'Dashboard', icon: 'space_dashboard' },
  { path: '/vacancies', label: 'Vacancies', icon: 'work' },
  { path: '/pipeline', label: 'Pipeline', icon: 'view_kanban' },
  { path: '/profiles', label: 'Filter profiles', icon: 'tune' },
  { path: '/sources', label: 'Sources', icon: 'dns' },
];

/**
 * The design's shell: a 240 px side nav that becomes a top bar of icon-over-label items at
 * ≤ 720 px (CSS only, so one router outlet in both layouts).
 */
@Component({
  selector: 'app-root',
  imports: [MatIconModule, RouterLink, RouterLinkActive, RouterOutlet],
  template: `
    <div class="shell">
      <nav class="nav" aria-label="Main">
        <a class="brand" routerLink="/vacancies" aria-label="Job Watcher"
          ><mat-icon aria-hidden="true">work_history</mat-icon><span>Job Watcher</span></a
        >
        @for (n of nav; track n.path) {
          <a
            class="navitem"
            [routerLink]="n.path"
            routerLinkActive="on"
            #rla="routerLinkActive"
            [attr.aria-current]="rla.isActive ? 'page' : null"
            ><mat-icon aria-hidden="true">{{ n.icon }}</mat-icon
            >{{ n.label }}</a
          >
        }
        <div class="foot small muted">
          @if (nextRun() !== null) {
            <span class="lbl" data-testid="next-run">Next run in {{ nextRun() }} min</span>
          }
          <button
            class="btn-t theme"
            type="button"
            [attr.aria-label]="'Theme: ' + theme()"
            [title]="'Theme: ' + theme()"
            (click)="cycleTheme()"
          >
            <mat-icon aria-hidden="true">{{ icon() }}</mat-icon><span class="lbl"
              >Theme: {{ theme() }}</span
            >
          </button>
        </div>
      </nav>
      <router-outlet />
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
    .theme {
      justify-content: flex-start;
      padding: 0 4px;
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
      /* The design hides the footer on mobile; keep the theme button as an icon. */
      .foot {
        margin: 0 0 0 auto;
        padding: 0;
        border: 0;
        justify-content: center;
      }
      .foot .lbl {
        display: none;
      }
      .theme {
        width: 40px;
        padding: 0;
        justify-content: center;
      }
    }
  `,
})
export class App {
  protected readonly nav = NAV;
  private readonly api = inject(ApiService);
  /** Polled each minute; an error just hides the line until the next poll. */
  private readonly sources = toSignal(
    timer(0, 60_000).pipe(switchMap(() => this.api.listSources().pipe(catchError(() => of([]))))),
    { initialValue: [] },
  );
  /** Minutes to the earliest scheduled run; null when the scheduler has nothing scheduled. */
  protected readonly nextRun = computed(() => {
    const due = this.sources().flatMap((s) =>
      s.next_run_at ? [Date.parse(utc(s.next_run_at))] : [],
    );
    return due.length ? Math.max(1, Math.ceil((Math.min(...due) - Date.now()) / 60000)) : null;
  });
  /** "system" = follow the OS (no localStorage key). */
  protected readonly theme = signal<Theme>(savedTheme());
  protected readonly icon = computed(
    () => ({ system: 'brightness_auto', light: 'light_mode', dark: 'dark_mode' })[this.theme()],
  );

  constructor() {
    effect(() => {
      const t = this.theme();
      document.body.style.colorScheme = t === 'system' ? 'light dark' : t;
      if (t === 'system') localStorage.removeItem('theme');
      else localStorage.setItem('theme', t);
    });
  }

  protected cycleTheme(): void {
    this.theme.update((t) => NEXT[t]);
  }
}

function savedTheme(): Theme {
  const t = localStorage.getItem('theme');
  return t === 'light' || t === 'dark' ? t : 'system';
}
