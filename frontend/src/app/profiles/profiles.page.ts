import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatRadioModule } from '@angular/material/radio';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { RouterLink } from '@angular/router';
import { FilterProfile } from '../api.service';
import { StatePanel } from '../shared/state-panel';
import { fromProfile, toParams } from '../vacancies/profile-params';
import { ProfilesStore } from './profiles.store';

/** Rule chips for a profile card: "must: angular, rxjs", "remote ok", … */
export function summary(p: FilterProfile): string[] {
  return Object.entries(fromProfile(p)).map(([k, v]) =>
    typeof v === 'boolean'
      ? `${k.replace('_ok', '')} ${v ? 'ok' : 'no'}`
      : `${k.replace(/_/g, ' ')}: ${Array.isArray(v) ? v.join(', ') : v}`,
  );
}

@Component({
  selector: 'app-profiles-page',
  imports: [
    MatButtonModule,
    MatCardModule,
    MatIconModule,
    MatProgressBarModule,
    MatRadioModule,
    MatSlideToggleModule,
    RouterLink,
    StatePanel,
  ],
  providers: [ProfilesStore],
  template: `
    <div class="page">
      <header class="head">
        <h1>Filter profiles</h1>
        <span class="spacer"></span>
        <button mat-stroked-button disabled>From CV (later)</button>
        <button mat-flat-button (click)="store.create()">
          <mat-icon>add</mat-icon>New profile
        </button>
      </header>
      <p class="muted">
        The active profile is what /vacancies opens with. Edit its filters on the Vacancies page and
        use <em>Save to profile</em>.
      </p>

      @if (store.profiles.isLoading()) {
        <mat-progress-bar mode="indeterminate" aria-label="Loading profiles" />
      }
      @if (store.profiles.error()) {
        <app-state-panel [error]="true" text="Could not load the profiles. Is the API running?">
          <button mat-flat-button (click)="store.profiles.reload()">Retry</button>
        </app-state-panel>
      } @else if (store.profiles.hasValue()) {
        @let list = store.profiles.value();
        @if (!list.length) {
          <app-state-panel icon="tune" text="No saved profiles">
            <a mat-flat-button routerLink="/vacancies">Set filters</a>
          </app-state-panel>
        } @else {
          <mat-radio-group
            class="list"
            aria-label="Active profile"
            [value]="active(list)"
            (change)="store.activate($event.value)"
          >
            @for (p of list; track p.id) {
              <mat-card
                [appearance]="p.is_active ? 'raised' : 'outlined'"
                class="card"
                [class.on]="p.is_active"
              >
                <div class="row">
                  <mat-radio-button [value]="p" [aria-label]="'Make ' + p.name + ' active'">
                    <strong>{{ p.name }}</strong>
                  </mat-radio-button>
                  @if (p.is_active) {
                    <span class="pill ok">active</span>
                  }
                </div>
                <div class="chips">
                  @for (c of summary(p.profile); track c) {
                    <span class="pill">{{ c }}</span>
                  } @empty {
                    <span class="muted">No filters: shows everything</span>
                  }
                </div>
                <p class="muted stats">
                  {{ p.stats.matches }} matches · {{ p.stats.filtered_out }} filtered out ·
                  {{ p.stats.new_24h }} new in 24h
                </p>
                <div class="row">
                  <mat-slide-toggle
                    [aria-label]="'Telegram for ' + p.name + ': one message per run'"
                    [checked]="p.notify"
                    (change)="store.setNotify(p, $event.checked)"
                  >
                    Telegram: one message per run
                  </mat-slide-toggle>
                  <span class="spacer"></span>
                  <a
                    mat-button
                    routerLink="/vacancies"
                    [queryParams]="editParams(p)"
                    [attr.aria-label]="'Edit ' + p.name"
                    >Edit</a
                  >
                  <button
                    mat-button
                    [attr.aria-label]="'Duplicate ' + p.name"
                    (click)="store.duplicate(p)"
                  >
                    Duplicate
                  </button>
                  <button
                    mat-icon-button
                    [attr.aria-label]="'Delete ' + p.name"
                    (click)="store.remove(p)"
                  >
                    <mat-icon>delete</mat-icon>
                  </button>
                </div>
              </mat-card>
            }
          </mat-radio-group>
        }
      }
    </div>
  `,
  styles: `
    .head,
    .row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }
    h1 {
      margin: 0;
      font: var(--mat-sys-headline-medium);
    }
    .spacer {
      flex: 1;
    }
    .muted {
      color: var(--mat-sys-on-surface-variant);
    }
    .list {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .card {
      padding: 16px;
      border-radius: 12px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .chips {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }
    .stats {
      margin: 0;
    }
  `,
})
export class ProfilesPage {
  protected readonly store = inject(ProfilesStore);
  protected readonly summary = summary;

  protected active<T extends { is_active: boolean }>(list: T[]): T | undefined {
    return list.find((p) => p.is_active);
  }

  /** The profile loaded as the working copy on /vacancies (docs/UI_DESIGN.md, Profiles *Edit*). */
  protected editParams(p: { id: number; profile: FilterProfile }) {
    return toParams({ profile: p.id, ...fromProfile(p.profile) });
  }
}
