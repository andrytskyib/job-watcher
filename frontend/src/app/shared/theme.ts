import { Component, Injectable, computed, effect, inject, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

type Theme = 'system' | 'light' | 'dark';
const NEXT: Record<Theme, Theme> = { system: 'light', light: 'dark', dark: 'system' };
const ICON = { system: 'brightness_auto', light: 'light_mode', dark: 'dark_mode' };

function saved(): Theme {
  const t = localStorage.getItem('theme');
  return t === 'light' || t === 'dark' ? t : 'system';
}

/** Applied as soon as something injects it (the app shell does). */
@Injectable({ providedIn: 'root' })
export class ThemeStore {
  /** "system" = follow the OS (no localStorage key). */
  readonly theme = signal<Theme>(saved());

  constructor() {
    effect(() => {
      const t = this.theme();
      document.body.style.colorScheme = t === 'system' ? 'light dark' : t;
      if (t === 'system') localStorage.removeItem('theme');
      else localStorage.setItem('theme', t);
    });
  }

  cycle(): void {
    this.theme.update((t) => NEXT[t]);
  }
}

@Component({
  selector: 'app-theme-button',
  imports: [MatIconModule],
  template: `
    <button
      class="btn-t theme"
      type="button"
      [attr.aria-label]="label()"
      [title]="label()"
      (click)="store.cycle()"
    >
      <mat-icon aria-hidden="true">{{ icon() }}</mat-icon><span class="lbl">{{ label() }}</span>
    </button>
  `,
  styles: `
    .theme {
      justify-content: flex-start;
      padding: 0 4px;
    }
    /* The design hides the nav footer on mobile; keep the theme button as an icon. */
    @media (max-width: 720px) {
      :host-context(.nav) .lbl {
        display: none;
      }
      :host-context(.nav) .theme {
        width: 40px;
        padding: 0;
        justify-content: center;
      }
    }
  `,
})
export class ThemeButton {
  protected readonly store = inject(ThemeStore);
  protected readonly icon = computed(() => ICON[this.store.theme()]);
  protected readonly label = computed(() => `Theme: ${this.store.theme()}`);
}
