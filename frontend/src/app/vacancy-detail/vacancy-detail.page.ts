import { Component, Pipe, PipeTransform, inject } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { FilterResult, STATUSES, Status } from '../api.service';
import { StatePanel } from '../shared/state-panel';
import {
  ACTIONS,
  ago,
  cap,
  formatIcon,
  isWebUrl,
  label,
  salary,
  scoreBand,
  sourceName,
  sources,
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
  protected readonly label = label;
  protected readonly formatIcon = formatIcon;
  protected readonly sources = sources;
  protected readonly isWebUrl = isWebUrl;

  /** The hard filters that returned MISMATCH: "salary, english", named as on the card. */
  protected hiddenBy(results: FilterResult[]): string {
    return results
      .filter((r) => r.hard && r.verdict === 'MISMATCH')
      .map((r) => label(r.filter))
      .join(', ');
  }
}
