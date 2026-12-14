import { DatePipe } from '@angular/common';
import { Component, computed, inject, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RouterLink } from '@angular/router';
import { Status, Vacancy } from '../api.service';
import { toParams } from './profile-params';
import { VacanciesStore } from './vacancies.store';

type Money = Pick<
  Vacancy,
  'salary_min' | 'salary_max' | 'salary_currency' | 'salary_usd_min' | 'salary_usd_max'
>;

const range = (lo?: number | null, hi?: number | null) =>
  lo != null && hi != null && lo !== hi ? `${fmt(lo)}–${fmt(hi)}` : fmt((lo ?? hi)!);
const fmt = (n: number) => n.toLocaleString('en-US');

/** "3,000–4,000 EUR (≈ $3,240–4,320 USD)"; null when the source states no salary. */
export function salary(v: Money): string | null {
  const { salary_min: lo, salary_max: hi, salary_currency: cur } = v;
  if (lo == null && hi == null) return null;
  const usd =
    v.salary_usd_min != null || v.salary_usd_max != null
      ? ` (≈ $${range(v.salary_usd_min, v.salary_usd_max)} USD)`
      : '';
  return `${range(lo, hi)} ${cur ?? ''}`.trim() + usd;
}

/** `work_format` -> "work format", as in the `unverified: <field>` badges. */
export const label = (s: string) => s.replace(/_/g, ' ');

export const scoreBand = (s: number) => (s >= 80 ? 'high' : s >= 60 ? 'mid' : 'low');

/** Status actions on the card and the detail page: icon when off / on. */
export const ACTIONS: { status: Status; label: string; icon: string; on: string }[] = [
  { status: 'saved', label: 'Save', icon: 'bookmark_border', on: 'bookmark' },
  { status: 'applied', label: 'Mark applied', icon: 'send', on: 'send' },
  { status: 'hidden', label: 'Hide', icon: 'visibility_off', on: 'visibility_off' },
];

/** Screens 1 and 2 of docs/UI_DESIGN.md: one card for both tabs. */
@Component({
  selector: 'app-vacancy-card',
  imports: [DatePipe, MatButtonModule, MatCardModule, MatIconModule, MatTooltipModule, RouterLink],
  template: `
    @let v = vacancy();
    <mat-card appearance="outlined" class="card" data-testid="vacancy-card">
      <div class="head">
        @if (v.score !== null && v.score !== undefined) {
          <div
            class="score"
            role="img"
            [class]="scoreBand(v.score)"
            [attr.aria-label]="'Score ' + v.score"
          >
            <strong>{{ v.score }}</strong><small>SCORE</small>
          </div>
        } @else {
          <div class="score hidden" role="img" aria-label="Hidden by the filters">
            <strong>—</strong><small>HIDDEN</small>
          </div>
        }
        <div class="main">
          <h3>
            <a
              data-testid="vacancy-title"
              [routerLink]="['/vacancies', v.id]"
              [queryParams]="link()"
              >{{ v.title }}</a
            >
            @if (v.status === 'new') {
              <span class="pill ok">new</span>
            }
          </h3>
          <p class="meta">
            <span>{{ v.company }}</span>
            @if (v.location) {
              <span>{{ v.location }}</span>
            }
            @if (v.work_format) {
              <span>{{ v.work_format }}</span>
            }
            @if (salary(v); as s) {
              <strong>{{ s }}</strong>
            }
            <span>{{ v.published_at ?? v.first_seen_at | date: 'mediumDate' }}</span>
          </p>
        </div>
      </div>

      <div class="chips">
        @if (filtered()) {
          @for (r of v.mismatch_reasons; track r) {
            <span class="pill mismatch"><mat-icon>block</mat-icon>{{ r }}</span>
          }
        } @else {
          @for (r of v.match_reasons; track r) {
            <span class="pill match"><mat-icon>check</mat-icon>{{ r }}</span>
          }
        }
        @for (f of v.unverified; track f) {
          <span class="pill unverified"><mat-icon>help</mat-icon>unverified: {{ label(f) }}</span>
        }
      </div>

      <div class="foot">
        @if (!filtered()) {
          @for (a of actions; track a.status) {
            <button
              mat-icon-button
              [matTooltip]="a.label"
              [attr.aria-label]="a.label"
              [attr.aria-pressed]="v.status === a.status"
              (click)="store.update(v, { status: a.status })"
            >
              <mat-icon>{{ v.status === a.status ? a.on : a.icon }}</mat-icon>
            </button>
          }
        }
        <a mat-button [routerLink]="['/vacancies', v.id]" [queryParams]="link()">Why?</a>
        <span class="spacer"></span>
        @if (v.status !== 'new') {
          <span class="pill" data-testid="status-badge">{{ v.status }}</span>
        }
        @for (s of sources(); track s.id) {
          <a
            mat-stroked-button
            data-testid="source-link"
            [href]="s.url"
            target="_blank"
            rel="noopener noreferrer"
            [attr.aria-label]="'Open on ' + s.source + ' (new tab)'"
            >Open on {{ s.source }}<mat-icon iconPositionEnd>open_in_new</mat-icon></a
          >
        }
      </div>
    </mat-card>
  `,
  styles: `
    .card {
      padding: 16px;
      border-radius: 12px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .head {
      display: flex;
      gap: 16px;
    }
    .score {
      flex: none;
      width: 48px;
      height: 48px;
      border-radius: 50%;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      line-height: 1;
      background: var(--mat-sys-surface-container-high);
      small {
        font-size: 8px;
        letter-spacing: 0.5px;
      }
    }
    .high {
      background: var(--mat-sys-primary-container);
      color: var(--mat-sys-on-primary-container);
    }
    .mid {
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
    .hidden {
      background: var(--app-mismatch-container);
      color: var(--app-on-mismatch-container);
    }
    .main {
      min-width: 0;
    }
    h3 {
      margin: 0;
      font: var(--mat-sys-title-medium);
      display: flex;
      gap: 8px;
      align-items: center;
      a {
        color: inherit;
      }
    }
    .meta {
      margin: 4px 0 0;
      display: flex;
      flex-wrap: wrap;
      gap: 4px 12px;
      color: var(--mat-sys-on-surface-variant);
    }
    .chips,
    .foot {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .spacer {
      flex: 1;
    }
  `,
})
export class VacancyCard {
  readonly vacancy = input.required<Vacancy>();
  /** On the Filtered out tab: mismatch reasons, no status actions. */
  readonly filtered = input(false);
  protected readonly store = inject(VacanciesStore);
  /** The detail page explains the same working copy (decision 5); Back restores the list. */
  protected readonly link = computed(() => toParams(this.store.query()));
  protected readonly actions = ACTIONS;
  /** The original posting first, then the same job on other sites. */
  protected readonly sources = computed(() => [this.vacancy(), ...this.vacancy().duplicates]);
  protected readonly salary = salary;
  protected readonly label = label;
  protected readonly scoreBand = scoreBand;
}
