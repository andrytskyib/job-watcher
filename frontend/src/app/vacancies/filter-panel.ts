import { COMMA, ENTER } from '@angular/cdk/keycodes';
import { Component, computed, inject, input, output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatChipInputEvent, MatChipsModule } from '@angular/material/chips';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatRadioModule } from '@angular/material/radio';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { MatTooltipModule } from '@angular/material/tooltip';
import { SOURCES, STATUSES, VacancyQuery } from '../api.service';
import { VacanciesStore } from './vacancies.store';

const HARD = 'Can hide: a clear mismatch hides the vacancy. Missing data never does.';
const SOFT = 'Score only: changes the score, never hides.';

/** "can hide" / "score only" badge (docs/UI_DESIGN.md, decision 2). */
@Component({
  selector: 'app-kind',
  imports: [MatTooltipModule],
  template: `<span
    class="kind"
    [class.soft]="soft()"
    [matTooltip]="soft() ? soft_ : hard_"
    tabindex="0"
    >{{ soft() ? 'score only' : 'can hide' }}</span
  >`,
  styles: `
    .kind {
      font: var(--mat-sys-label-small);
      padding: 1px 6px;
      border-radius: 8px;
      white-space: nowrap;
      background: var(--app-mismatch-container);
      color: var(--app-on-mismatch-container);
    }
    .soft {
      background: var(--mat-sys-secondary-container);
      color: var(--mat-sys-on-secondary-container);
    }
  `,
})
export class Kind {
  readonly soft = input(false);
  protected readonly hard_ = HARD;
  protected readonly soft_ = SOFT;
}

/** A keyword list as chips: Enter, comma or leaving the field adds what was typed. */
@Component({
  selector: 'app-keywords',
  imports: [MatChipsModule, MatFormFieldModule, MatIconModule, Kind],
  template: `
    <mat-form-field appearance="outline" subscriptSizing="dynamic">
      <mat-label>{{ label() }}</mat-label>
      <mat-chip-grid #grid>
        @for (k of values(); track k) {
          <mat-chip-row (removed)="changed.emit(without(k))">
            {{ k }}
            <button matChipRemove [attr.aria-label]="'Remove ' + k">
              <mat-icon>cancel</mat-icon>
            </button>
          </mat-chip-row>
        }
        <input
          [matChipInputFor]="grid"
          [matChipInputSeparatorKeyCodes]="separators"
          matChipInputAddOnBlur
          maxlength="100"
          (matChipInputTokenEnd)="add($event)"
        />
      </mat-chip-grid>
      <app-kind matTextSuffix [soft]="soft()" />
    </mat-form-field>
  `,
  styles: `
    mat-form-field {
      width: 100%;
    }
  `,
})
export class Keywords {
  readonly label = input.required<string>();
  readonly values = input<string[] | undefined>([]);
  readonly soft = input(false);
  readonly changed = output<string[]>();
  protected readonly separators = [ENTER, COMMA];

  protected add(e: MatChipInputEvent): void {
    const v = e.value.trim();
    e.chipInput.clear();
    const list = this.values() ?? [];
    // The API takes at most 50 keywords of 100 characters (backend/app/schemas.py, Kws).
    if (v && !list.includes(v) && list.length < 50) this.changed.emit([...list, v]);
  }

  protected without(k: string): string[] {
    return (this.values() ?? []).filter((x) => x !== k);
  }
}

type Flag = 'remote_ok' | 'hybrid_ok' | 'office_ok';

@Component({
  selector: 'app-filter-panel',
  imports: [
    Keywords,
    Kind,
    MatButtonModule,
    MatCheckboxModule,
    MatChipsModule,
    MatExpansionModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatRadioModule,
    MatSelectModule,
    MatSlideToggleModule,
  ],
  templateUrl: './filter-panel.html',
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .actions {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
    }
    .legend {
      margin: 0;
      color: var(--mat-sys-on-surface-variant);
      font: var(--mat-sys-body-small);
    }
    .fields {
      display: flex;
      flex-direction: column;
      gap: 12px;
      mat-form-field {
        width: 100%;
      }
    }
    .row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 4px 12px;
    }
    .pair {
      display: flex;
      gap: 8px;
    }
  `,
})
export class FilterPanel {
  protected readonly store = inject(VacanciesStore);
  protected readonly q = this.store.query;
  protected readonly sources = SOURCES;
  protected readonly statuses = STATUSES;
  protected readonly categories = ['javascript', 'typescript', 'frontend', 'backend', 'fullstack'];
  protected readonly seniorities = ['intern', 'junior', 'middle', 'senior', 'lead', 'principal'];
  protected readonly employmentTypes = ['full-time', 'part-time', 'contract', 'b2b', 'freelance'];
  protected readonly english = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'];
  protected readonly currencies = ['USD', 'EUR', 'GBP', 'PLN', 'UAH'];
  protected readonly periods = [
    { label: 'Last 24 hours', days: 1 },
    { label: 'Last 3 days', days: 3 },
    { label: 'Last 7 days', days: 7 },
    { label: 'Last 30 days', days: 30 },
  ];
  protected readonly flags: { key: Flag; label: string }[] = [
    { key: 'remote_ok', label: 'Remote OK' },
    { key: 'hybrid_ok', label: 'Hybrid OK' },
    { key: 'office_ok', label: 'Office OK' },
  ];

  /** Work format is configured by any flag, a location or a country; unset flags default to on. */
  private readonly formatOn = computed(() => {
    const q = this.q();
    return (
      [q.remote_ok, q.hybrid_ok, q.office_ok].some((f) => f !== undefined) ||
      !!q.locations?.length ||
      !!q.country
    );
  });

  protected flag(key: Flag): boolean {
    return this.formatOn() && this.q()[key] !== false;
  }

  /** The panel always writes all three flags; all off with no place = no work format filter. */
  protected setFlag(key: Flag, on: boolean): void {
    const next = Object.fromEntries(this.flags.map((f) => [f.key, this.flag(f.key)]));
    next[key] = on;
    const q = this.q();
    const none = !Object.values(next).some(Boolean) && !q.locations?.length && !q.country;
    this.set(none ? { remote_ok: undefined, hybrid_ok: undefined, office_ok: undefined } : next);
  }

  protected set(patch: VacancyQuery): void {
    this.store.setFilters(patch);
  }

  protected num(s: string, max = 1e9): number | undefined {
    return s === '' || isNaN(+s) ? undefined : Math.min(max, Math.max(0, Math.round(+s)));
  }

  protected text(s: string): string | undefined {
    return s.trim() || undefined;
  }
}
