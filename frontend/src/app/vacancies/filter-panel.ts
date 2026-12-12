import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { MatSlideToggleModule } from '@angular/material/slide-toggle';
import { SOURCES, STATUSES, SavedFilter } from '../api.service';
import { VacanciesStore } from './vacancies.store';

const csv = (s: string) =>
  s
    .split(',')
    .map((x) => x.trim())
    .filter(Boolean);

@Component({
  selector: 'app-filter-panel',
  imports: [
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatSelectModule,
    MatSlideToggleModule,
  ],
  templateUrl: './filter-panel.html',
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .row {
      display: flex;
      gap: 8px;
      align-items: center;
    }
    .row mat-form-field {
      flex: 1;
    }
    mat-slide-toggle {
      margin: 4px 0 12px;
    }
    h3 {
      margin: 16px 0 8px;
      font: var(--mat-sys-title-small);
    }
  `,
})
export class FilterPanel {
  protected store = inject(VacanciesStore);
  protected q = this.store.query;
  protected readonly sources = SOURCES;
  protected readonly statuses = STATUSES;
  protected readonly seniorities = ['intern', 'junior', 'middle', 'senior', 'lead'];
  protected readonly employmentTypes = ['full-time', 'part-time', 'contract'];
  protected readonly periods = [
    { label: 'Last 24 hours', days: 1 },
    { label: 'Last 3 days', days: 3 },
    { label: 'Last 7 days', days: 7 },
  ];
  protected readonly csv = csv;

  protected num(s: string): number | undefined {
    return s === '' ? undefined : Math.max(0, +s);
  }

  protected apply(f: SavedFilter | undefined): void {
    if (f) this.store.replaceFilters(f.criteria);
  }

  protected save(input: HTMLInputElement): void {
    const name = input.value.trim();
    if (!name) return;
    void this.store.saveCurrentFilter(name);
    input.value = '';
  }
}
