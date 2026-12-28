import { Component, computed, inject, input } from '@angular/core';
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

/** Score badge colour band: ≥ 80, 60–79, < 60 (design `.s-hi` / `.s-mid` / `.s-lo`). */
export const scoreBand = (s: number) => (s >= 80 ? 's-hi' : s >= 60 ? 's-mid' : 's-lo');

/** "DOU", "Djinni": how the design names a source. */
export const sourceName = (s: string) =>
  ({
    dou: 'DOU',
    djinni: 'Djinni',
    happymonday: 'Happy Monday',
    himalayas: 'Himalayas',
    jobicy: 'Jobicy',
    linkedin: 'LinkedIn',
  })[s] ?? s;

const FORMAT_ICON: Record<string, string> = {
  remote: 'home_work',
  hybrid: 'domain',
  office: 'apartment',
};

/** The Material icon for a work format; `help` when the source does not state it. */
export const formatIcon = (f: string | null) => (f && FORMAT_ICON[f]) || 'help';

interface Posting {
  id: number;
  source: string;
  url: string;
}

/**
 * The original posting first, then the same job on other sites; only http(s) links. Angular
 * already blocks `javascript:` in [href]; this is defence in depth for third-party URLs.
 */
export function sources(v: Posting & { duplicates: Posting[] }): Posting[] {
  return [v, ...v.duplicates].filter((p) => isWebUrl(p.url));
}

export function isWebUrl(url: string): boolean {
  try {
    return ['http:', 'https:'].includes(new URL(url).protocol);
  } catch {
    return false;
  }
}

/** The API sends naive UTC datetimes ("2026-12-14T10:03:43"): read those as UTC, not local. */
export const utc = (iso: string) => (/(z|[+-]\d\d:?\d\d)$/i.test(iso) ? iso : iso + 'Z');

/** "just now", "5 min ago", "2 h ago", "3 d ago". */
export function ago(iso: string, now = Date.now()): string {
  const min = Math.max(0, Math.round((now - Date.parse(utc(iso))) / 60000));
  if (min < 1) return 'just now';
  if (min < 60) return `${min} min ago`;
  if (min < 60 * 24) return `${Math.round(min / 60)} h ago`;
  return `${Math.round(min / 1440)} d ago`;
}

export const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Status actions on the card and the detail page. */
export const ACTIONS: { status: Status; label: string; icon: string }[] = [
  { status: 'saved', label: 'Save', icon: 'bookmark' },
  { status: 'applied', label: 'Mark applied', icon: 'send' },
  { status: 'hidden', label: 'Hide', icon: 'visibility_off' },
];

/** A pressed action is undone by a second click: back to `new`. */
export const toggled = (now: Status, action: Status): Status => (now === action ? 'new' : action);

/** Screens 1 and 2 of docs/UI_DESIGN.md: one card for both tabs (design `.card`). */
@Component({
  selector: 'app-vacancy-card',
  imports: [MatIconModule, MatTooltipModule, RouterLink],
  host: { '[class.dimmed]': "vacancy().status === 'hidden'" },
  template: `
    @let v = vacancy();
    <article class="card" data-testid="vacancy-card">
      <div class="head">
        @if (v.score !== null && v.score !== undefined) {
          <div
            class="score"
            role="img"
            [class]="'score ' + scoreBand(v.score)"
            [attr.aria-label]="'Score ' + v.score + ' of 100'"
          >
            <span>{{ v.score }}</span><small>SCORE</small>
          </div>
        } @else {
          <div class="score s-lo" role="img" aria-label="Hidden by a hard filter">
            <span>—</span><small>HIDDEN</small>
          </div>
        }
        <div class="body">
          <h3>
            <a
              data-testid="vacancy-title"
              [routerLink]="['/vacancies', v.id]"
              [queryParams]="link()"
              >{{ v.title }}</a
            >
            @if (!filtered() && v.status === 'new') {
              <span class="chip ok new">new</span>
            }
          </h3>
          <div class="meta">
            <span><mat-icon aria-hidden="true">apartment</mat-icon>{{ v.company }}</span>
            <span
              ><mat-icon aria-hidden="true">location_on</mat-icon
              >{{ v.location ?? 'Not stated' }}</span
            >
            <span
              ><mat-icon aria-hidden="true">{{ formatIcon(v.work_format) }}</mat-icon
              >{{ v.work_format ? cap(v.work_format) : 'Not stated' }}</span
            >
            <span
              ><mat-icon aria-hidden="true">payments</mat-icon>{{ salary(v) ?? 'Not stated' }}</span
            >
            <span
              ><mat-icon aria-hidden="true">schedule</mat-icon
              >{{ ago(v.published_at ?? v.first_seen_at) }}</span
            >
          </div>
        </div>
      </div>

      @if (v.mismatch_reasons.length || v.match_reasons.length || v.unverified.length) {
        <div class="chips" role="group" aria-label="Why it is shown or hidden">
          @for (r of v.mismatch_reasons; track r) {
            <span class="chip miss"><mat-icon aria-hidden="true">block</mat-icon>{{ r }}</span>
          }
          @for (r of v.match_reasons; track r) {
            <span class="chip match"><mat-icon aria-hidden="true">check</mat-icon>{{ r }}</span>
          }
          @for (f of v.unverified; track f) {
            <span class="chip unv"
              ><mat-icon aria-hidden="true">help</mat-icon>unverified: {{ label(f) }}</span
            >
          }
        </div>
      }

      <div class="actions">
        @if (!filtered()) {
          @for (a of actions; track a.status) {
            <button
              type="button"
              class="icon-btn"
              [class.on]="v.status === a.status"
              [matTooltip]="a.label"
              [attr.aria-label]="a.label"
              [attr.aria-pressed]="v.status === a.status"
              (click)="store.update(v, { status: toggled(v.status, a.status) })"
            >
              <mat-icon aria-hidden="true">{{ a.icon }}</mat-icon>
            </button>
          }
        }
        <a class="btn-t" [routerLink]="['/vacancies', v.id]" [queryParams]="link()"
          ><mat-icon aria-hidden="true">manage_search</mat-icon>Why?</a
        >
        <span class="spacer"></span>
        @if (!filtered() && v.status !== 'new') {
          <span class="chip" data-testid="status-badge">{{ v.status }}</span>
        }
        @for (s of sources(); track s.id) {
          <a
            class="chip"
            data-testid="source-link"
            [href]="s.url"
            target="_blank"
            rel="noopener noreferrer"
            [attr.aria-label]="'Open on ' + sourceName(s.source) + ' (new tab)'"
            >{{ sourceName(s.source) }}<mat-icon aria-hidden="true">open_in_new</mat-icon></a
          >
        }
      </div>
    </article>
  `,
  styles: `
    :host {
      display: block;
    }
    /* A hidden card recedes by surface and text tokens, not opacity: text keeps AA contrast. */
    :host(.dimmed) .card {
      background: var(--sc-low);
      box-shadow: none;
      color: var(--on-sv);
    }
    :host(.dimmed) h3 a {
      color: var(--on-sv);
    }
    .head {
      display: flex;
      gap: 14px;
      align-items: flex-start;
    }
    .body {
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .new {
      height: 20px;
      padding: 0 6px;
      vertical-align: 2px;
      margin-left: 4px;
    }
    .spacer {
      flex: 1;
    }
    a.chip:hover {
      background: var(--sc-high);
    }
  `,
})
export class VacancyCard {
  readonly vacancy = input.required<Vacancy>();
  /** On the Filtered out tab: HIDDEN badge, no status actions. */
  readonly filtered = input(false);
  protected readonly store = inject(VacanciesStore);
  /** The detail page explains the same working copy (decision 5); Back restores the list. */
  protected readonly link = computed(() => toParams(this.store.query()));
  protected readonly actions = ACTIONS;
  protected readonly toggled = toggled;
  protected readonly sources = computed(() => sources(this.vacancy()));
  protected readonly salary = salary;
  protected readonly label = label;
  protected readonly scoreBand = scoreBand;
  protected readonly sourceName = sourceName;
  protected readonly ago = ago;
  protected readonly cap = cap;
  protected readonly formatIcon = formatIcon;
}
