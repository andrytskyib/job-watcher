import { BreakpointObserver } from '@angular/cdk/layout';
import { DecimalPipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { map } from 'rxjs';
import { WIDE } from '../shared/breakpoints';
import { StatePanel } from '../shared/state-panel';
import { FilterPanel } from './filter-panel';
import { VacanciesStore } from './vacancies.store';
import { VacancyCard } from './vacancy-card';

/** Screens 1 and 2 of docs/UI_DESIGN.md. */
@Component({
  selector: 'app-vacancies-page',
  imports: [DecimalPipe, FilterPanel, MatIconModule, RouterLink, StatePanel, VacancyCard],
  providers: [VacanciesStore],
  templateUrl: './vacancies.page.html',
  styleUrl: './vacancies.page.scss',
})
export class VacanciesPage {
  protected store = inject(VacanciesStore);
  protected readonly wide = toSignal(
    inject(BreakpointObserver)
      .observe(WIDE)
      .pipe(map((s) => s.matches)),
    { initialValue: true },
  );
}
