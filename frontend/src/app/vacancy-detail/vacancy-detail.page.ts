import { DatePipe } from '@angular/common';
import { Component, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatTableModule } from '@angular/material/table';
import { RouterLink } from '@angular/router';
import { STATUSES, VacancyDetail } from '../api.service';
import { StatePanel } from '../shared/state-panel';
import { ACTIONS, label, salary, scoreBand } from '../vacancies/vacancy-card';
import { VacancyDetailStore } from './vacancy-detail.store';

const VERDICT_ICON: Record<string, string> = { MATCH: 'check', UNKNOWN: 'help', MISMATCH: 'block' };
const VERDICT_CLASS: Record<string, string> = {
  MATCH: 'match',
  UNKNOWN: 'unverified',
  MISMATCH: 'mismatch',
};

@Component({
  selector: 'app-vacancy-detail-page',
  imports: [
    DatePipe,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
    MatSelectModule,
    MatTableModule,
    RouterLink,
    StatePanel,
  ],
  providers: [VacancyDetailStore],
  templateUrl: './vacancy-detail.page.html',
  styleUrl: './vacancy-detail.page.scss',
})
export class VacancyDetailPage {
  protected readonly store = inject(VacancyDetailStore);
  protected readonly statuses = STATUSES;
  protected readonly actions = ACTIONS;
  protected readonly columns = ['filter', 'verdict', 'effect', 'reason'];
  protected readonly verdictIcon = VERDICT_ICON;
  protected readonly verdictClass = VERDICT_CLASS;
  protected readonly label = label;
  protected readonly salary = salary;
  protected readonly scoreBand = scoreBand;

  /** The original posting first, then the same job on other sites. */
  protected sources(v: VacancyDetail): { id: number; source: string; url: string }[] {
    return [v, ...v.duplicates];
  }
}
