import { Component, Pipe, PipeTransform, inject } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { FilterResult, STATUSES, Status, VacancyDetail } from '../api.service';
import { StatePanel } from '../shared/state-panel';
import {
  ACTIONS,
  FORMAT_ICON,
  ago,
  cap,
  salary,
  scoreBand,
  sourceName,
} from '../vacancies/vacancy-card';
import { VacancyDetailStore } from './vacancy-detail.store';

const VERDICT_CLASS: Record<string, string> = { MATCH: 'match', UNKNOWN: 'unv', MISMATCH: 'miss' };
/** Design: Save filled, Mark applied tonal, Hide outlined. */
const ACTION_CLASS: Partial<Record<Status, string>> = {
  saved: 'btn',
  applied: 'btn-tonal',
  hidden: 'btn-o',
};

/** "senior · full-time": the set parts, joined. */
@Pipe({ name: 'join' })
export class JoinPipe implements PipeTransform {
  transform(parts: (string | null | undefined)[]): string {
    return parts.filter(Boolean).join(' · ');
  }
}

/** Screen 3 of docs/UI_DESIGN.md: one vacancy and why it is shown or hidden. */
@Component({
  selector: 'app-vacancy-detail-page',
  imports: [JoinPipe, MatIconModule, RouterLink, StatePanel],
  providers: [VacancyDetailStore],
  templateUrl: './vacancy-detail.page.html',
  styleUrl: './vacancy-detail.page.scss',
})
export class VacancyDetailPage {
  protected readonly store = inject(VacancyDetailStore);
  protected readonly statuses = STATUSES;
  protected readonly actions = ACTIONS;
  protected readonly actionCls = ACTION_CLASS;
  protected readonly verdictClass = VERDICT_CLASS;
  protected readonly salary = salary;
  protected readonly scoreBand = scoreBand;
  protected readonly sourceName = sourceName;
  protected readonly ago = ago;
  protected readonly cap = cap;

  protected formatIcon(f: string | null): string {
    return (f && FORMAT_ICON[f]) || 'help';
  }

  /** The hard filters that returned MISMATCH: "salary, english". */
  protected hiddenBy(results: FilterResult[]): string {
    return results
      .filter((r) => r.hard && r.verdict === 'MISMATCH')
      .map((r) => r.filter)
      .join(', ');
  }

  /** The original posting first, then the same job on other sites. */
  protected sources(v: VacancyDetail): { id: number; source: string; url: string }[] {
    return [v, ...v.duplicates];
  }
}
