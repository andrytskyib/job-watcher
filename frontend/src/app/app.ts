import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, computed, effect, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { map } from 'rxjs';

type Theme = 'light' | 'dark';

/** Screen 8 of docs/UI_DESIGN.md. Each page's ticket adds its item with its route. */
const NAV = [
  { path: '/vacancies', label: 'Vacancies', icon: 'work' },
  { path: '/profiles', label: 'Filter profiles', icon: 'tune' },
];

@Component({
  selector: 'app-root',
  imports: [
    MatButtonModule,
    MatIconModule,
    MatListModule,
    MatSidenavModule,
    MatToolbarModule,
    RouterLink,
    RouterLinkActive,
    RouterOutlet,
  ],
  template: `
    @if (!wide()) {
      <mat-toolbar class="top">
        <!-- mat-tab-nav-bar needs a tab panel around the outlet; plain links keep one outlet. -->
        <nav class="tabs" aria-label="Main">
          @for (n of nav; track n.path) {
            <a
              mat-button
              [routerLink]="n.path"
              routerLinkActive="active"
              #rla="routerLinkActive"
              [attr.aria-current]="rla.isActive ? 'page' : null"
            >
              <mat-icon>{{ n.icon }}</mat-icon>{{ n.label }}
            </a>
          }
        </nav>
        <button mat-icon-button [attr.aria-label]="themeLabel()" (click)="toggleTheme()">
          <mat-icon>{{ dark() ? 'light_mode' : 'dark_mode' }}</mat-icon>
        </button>
      </mat-toolbar>
    }
    <!-- One container and outlet in both layouts: crossing 721 px keeps the routed page. -->
    <mat-sidenav-container class="shell">
      <mat-sidenav mode="side" class="nav" [opened]="wide()">
        <div class="brand">Job Watcher</div>
        <mat-nav-list aria-label="Main">
          @for (n of nav; track n.path) {
            <a
              mat-list-item
              [routerLink]="n.path"
              routerLinkActive
              #rla="routerLinkActive"
              [activated]="rla.isActive"
              [attr.aria-current]="rla.isActive ? 'page' : null"
            >
              <mat-icon matListItemIcon>{{ n.icon }}</mat-icon>
              <span matListItemTitle>{{ n.label }}</span>
            </a>
          }
        </mat-nav-list>
        @if (wide()) {
          <div class="foot">
            <button mat-button (click)="toggleTheme()" [attr.aria-label]="themeLabel()">
              <mat-icon>{{ dark() ? 'light_mode' : 'dark_mode' }}</mat-icon>
              {{ dark() ? 'Light theme' : 'Dark theme' }}
            </button>
          </div>
        }
      </mat-sidenav>
      <mat-sidenav-content
        ><main><router-outlet /></main
      ></mat-sidenav-content>
    </mat-sidenav-container>
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      height: 100%;
    }
    .shell {
      flex: 1;
      min-height: 0;
    }
    .nav {
      width: 240px;
      background: var(--mat-sys-surface-container-low);
      border-right: 0;
    }
    .nav ::ng-deep .mat-drawer-inner-container {
      display: flex;
      flex-direction: column;
    }
    .brand {
      font: var(--mat-sys-title-medium);
      padding: 20px 24px 12px;
    }
    .foot {
      margin-top: auto;
      padding: 12px;
    }
    .top {
      padding: 0 4px;
    }
    .tabs {
      flex: 1;
      min-width: 0;
      display: flex;
      gap: 4px;
      overflow-x: auto;
    }
    .tabs .active {
      background: var(--mat-sys-secondary-container);
    }
  `,
})
export class App {
  protected readonly nav = NAV;
  private readonly bp = inject(BreakpointObserver);
  protected readonly wide = toSignal(
    this.bp.observe('(min-width: 721px)').pipe(map((s) => s.matches)),
    { initialValue: true },
  );
  private readonly systemDark = toSignal(
    this.bp.observe('(prefers-color-scheme: dark)').pipe(map((s) => s.matches)),
    { initialValue: false },
  );
  /** null = follow the system (no localStorage key). */
  protected readonly theme = signal<Theme | null>(savedTheme());
  protected readonly dark = computed(
    () => (this.theme() ?? (this.systemDark() ? 'dark' : 'light')) === 'dark',
  );
  protected readonly themeLabel = computed(() =>
    this.dark() ? 'Switch to light theme' : 'Switch to dark theme',
  );

  constructor() {
    effect(() => {
      const t = this.theme();
      document.body.style.colorScheme = t ?? 'light dark';
      if (t) localStorage.setItem('theme', t);
    });
  }

  protected toggleTheme(): void {
    this.theme.set(this.dark() ? 'light' : 'dark');
  }
}

function savedTheme(): Theme | null {
  const t = localStorage.getItem('theme');
  return t === 'light' || t === 'dark' ? t : null;
}
