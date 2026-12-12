import { BreakpointObserver } from '@angular/cdk/layout';
import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatTooltipModule } from '@angular/material/tooltip';
import { map } from 'rxjs';
import { STATUSES, Vacancy } from '../api.service';
import { FilterPanel } from './filter-panel';
import { VacanciesStore } from './vacancies.store';

export function salary(v: Vacancy): string | null {
  const { salary_min: lo, salary_max: hi, salary_currency: cur } = v;
  if (lo == null && hi == null) return null;
  const range = lo != null && hi != null && lo !== hi ? `${lo}–${hi}` : `${lo ?? hi}`;
  return `${range} ${cur ?? ''}`.trim();
}

@Component({
  selector: 'app-vacancies-page',
  imports: [
    DatePipe,
    DecimalPipe,
    FilterPanel,
    MatButtonModule,
    MatCardModule,
    MatChipsModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatPaginatorModule,
    MatProgressBarModule,
    MatSelectModule,
    MatSidenavModule,
    MatTooltipModule,
  ],
  providers: [VacanciesStore],
  templateUrl: './vacancies.page.html',
  styleUrl: './vacancies.page.scss',
})
export class VacanciesPage {
  protected store = inject(VacanciesStore);
  protected readonly wide = toSignal(
    inject(BreakpointObserver)
      .observe('(min-width: 960px)')
      .pipe(map((s) => s.matches)),
    { initialValue: true },
  );
  protected readonly statuses = STATUSES;
  protected readonly salary = salary;
}
