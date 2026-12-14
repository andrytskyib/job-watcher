import { BreakpointObserver } from '@angular/cdk/layout';
import { DecimalPipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorModule } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatTabsModule } from '@angular/material/tabs';
import { RouterLink } from '@angular/router';
import { map } from 'rxjs';
import { StatePanel } from '../shared/state-panel';
import { FilterPanel } from './filter-panel';
import { VacanciesStore } from './vacancies.store';
import { VacancyCard } from './vacancy-card';

/** Screens 1 and 2 of docs/UI_DESIGN.md. */
@Component({
  selector: 'app-vacancies-page',
  imports: [
    DecimalPipe,
    FilterPanel,
    MatButtonModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatPaginatorModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTabsModule,
    RouterLink,
    StatePanel,
    VacancyCard,
  ],
  providers: [VacanciesStore],
  templateUrl: './vacancies.page.html',
  styleUrl: './vacancies.page.scss',
})
export class VacanciesPage {
  protected store = inject(VacanciesStore);
  protected readonly wide = toSignal(
    inject(BreakpointObserver)
      .observe('(min-width: 721px)')
      .pipe(map((s) => s.matches)),
    { initialValue: true },
  );
}
