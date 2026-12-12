import { Component, effect, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatToolbarModule } from '@angular/material/toolbar';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

type Theme = 'light' | 'dark';

@Component({
  selector: 'app-root',
  imports: [
    MatButtonModule,
    MatIconModule,
    MatToolbarModule,
    RouterLink,
    RouterLinkActive,
    RouterOutlet,
  ],
  template: `
    <mat-toolbar class="toolbar">
      <span class="brand">Job Watcher</span>
      <nav>
        <a mat-button routerLink="/vacancies" routerLinkActive="active">Vacancies</a>
      </nav>
      <span class="spacer"></span>
      <button
        mat-icon-button
        [attr.aria-label]="theme() === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'"
        (click)="theme.set(theme() === 'dark' ? 'light' : 'dark')"
      >
        <mat-icon>{{ theme() === 'dark' ? 'light_mode' : 'dark_mode' }}</mat-icon>
      </button>
    </mat-toolbar>
    <main><router-outlet /></main>
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      height: 100%;
    }
    .toolbar {
      position: sticky;
      top: 0;
      z-index: 2;
      gap: 8px;
    }
    .brand {
      margin-right: 16px;
    }
    .spacer {
      flex: 1;
    }
    .active {
      background: var(--mat-sys-secondary-container);
    }
    main {
      flex: 1;
      min-height: 0;
    }
  `,
})
export class App {
  protected readonly theme = signal<Theme>(
    (localStorage.getItem('theme') as Theme | null) ??
      (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'),
  );

  constructor() {
    effect(() => {
      document.body.style.colorScheme = this.theme();
      localStorage.setItem('theme', this.theme());
    });
  }
}
