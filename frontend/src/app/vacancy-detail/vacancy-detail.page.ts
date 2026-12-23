import { Component, ElementRef, Pipe, PipeTransform, inject, viewChild } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { FilterResult, STATUSES, Status } from '../api.service';
import { firstValueFrom } from 'rxjs';
import { AuthStore } from '../auth/auth.store';
import { prompt } from '../shared/prompt-dialog';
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
  toggled,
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
  host: { '(window:beforeunload)': 'onUnload($event)' },
})
export class VacancyDetailPage {
  protected readonly store = inject(VacancyDetailStore);
  protected readonly statuses = STATUSES;
  protected readonly actions = ACTIONS;
  protected readonly toggled = toggled;
  private readonly notes = viewChild<ElementRef<HTMLTextAreaElement>>('notes');
  private readonly dialog = inject(MatDialog);
  private readonly auth = inject(AuthStore);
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

  /** Returns nothing: Angular cancels the event when a listener returns false. */
  protected onUnload(e: Event): void {
    if (this.unsavedNote()) e.preventDefault();
  }

  private unsavedNote(): boolean {
    const typed = this.notes()?.nativeElement.value;
    return typed !== undefined && typed !== this.store.vacancy.value()?.notes;
  }

  /** Asked by the route's guard and by Sign out. Signed out: too late to save, so no question. */
  async canLeave(): Promise<boolean> {
    if (!this.unsavedNote() || !this.auth.me()) return true;
    const leave = prompt<true>(this.dialog, {
      title: 'Leave without saving your note?',
      text: 'What you typed since the last save is lost.',
      confirm: 'Discard changes',
      alert: true,
    });
    return !!(await firstValueFrom(leave));
  }

  /** The hard filters that returned MISMATCH: "salary, english", named as on the card. */
  protected hiddenBy(results: FilterResult[]): string {
    return results
      .filter((r) => r.hard && r.verdict === 'MISMATCH')
      .map((r) => label(r.filter))
      .join(', ');
  }
}
