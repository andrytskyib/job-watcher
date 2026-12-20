import { Component, inject } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { FilterProfile } from '../api.service';
import { StatePanel } from '../shared/state-panel';
import { fromProfile, toParams } from '../vacancies/profile-params';
import { ProfilesStore } from './profiles.store';

const PERIOD: Record<string, string> = { month: 'mo', year: 'yr', hour: 'h' };

/** Rule chips for a profile card, as in the design: "must: Angular", "remote, hybrid in Kyiv". */
export function summary(p: FilterProfile): string[] {
  const f = fromProfile(p);
  const out: string[] = [];
  const list = (v?: unknown) => (Array.isArray(v) ? v.join(', ') : '');
  if (f.categories?.length) out.push(list(f.categories));
  if (f.must?.length) out.push(`must${f.must_mode === 'all' ? ' all' : ''}: ${list(f.must)}`);
  if (f.nice?.length) out.push(`nice: ${list(f.nice)}`);
  const formats = (['remote', 'hybrid', 'office'] as const).filter((k) => f[`${k}_ok`]);
  const where = [list(f.locations), f.country].filter(Boolean).join(', ');
  if (formats.length || where)
    out.push([formats.join(', '), where && `in ${where}`].join(' ').trim());
  if (f.seniority?.length) out.push(list(f.seniority));
  if (f.employment_type?.length) out.push(list(f.employment_type));
  if (f.salary_min !== undefined) {
    const cur = f.currency ?? 'USD';
    const amount = f.salary_min.toLocaleString('en-US');
    out.push(
      `≥ ${cur === 'USD' ? '$' + amount : amount + ' ' + cur} / ${PERIOD[f.period ?? 'month']}`,
    );
  }
  if (f.english) out.push(`English ${f.english}`);
  if (f.exclude_kw?.length) out.push(`excl. ${list(f.exclude_kw)}`);
  if (f.blacklist?.length) out.push(`block: ${list(f.blacklist)}`);
  if (f.whitelist?.length) out.push(`boost: ${list(f.whitelist)}`);
  if (f.domains?.length) out.push(`no ${list(f.domains)}`);
  if (f.days !== undefined) out.push(`max age ${f.days} days`);
  if (f.agency && f.agency !== 'show') out.push(`agencies: ${f.agency}`);
  if (f.relocation === 'hide') out.push('no relocation');
  return out;
}

@Component({
  selector: 'app-profiles-page',
  imports: [MatIconModule, RouterLink, StatePanel],
  providers: [ProfilesStore],
  template: `
    <main class="main">
      <div class="page-h">
        <h1>Filter profiles</h1>
        <div class="row">
          <button class="btn-o" type="button" disabled title="Coming with the CV parser">
            <mat-icon aria-hidden="true">upload_file</mat-icon>From CV (later)
          </button>
          <button class="btn" type="button" (click)="store.create()">
            <mat-icon aria-hidden="true">add</mat-icon>New profile
          </button>
        </div>
      </div>
      <p class="muted intro">
        One profile is active: it drives the Vacancies list and the Filtered out view. Edit a
        profile’s rules on the Vacancies page; changes re-evaluate stored vacancies without
        re-scraping.
      </p>

      @if (store.profiles.isLoading()) {
        <div class="bar" role="progressbar" aria-label="Loading profiles"><i></i></div>
        @if (!store.profiles.hasValue()) {
          <div class="pl" aria-hidden="true">
            <div class="skel" style="height: 120px"></div>
            <div class="skel" style="height: 120px"></div>
          </div>
        }
      }
      @if (store.profiles.error()) {
        <app-state-panel [error]="true" text="Could not load profiles.">
          <button class="btn" type="button" (click)="store.profiles.reload()">Retry</button>
        </app-state-panel>
      } @else if (store.profiles.hasValue()) {
        @let list = store.profiles.value();
        @if (!list.length) {
          <app-state-panel
            icon="tune"
            text="No saved profiles."
            detail="Without one, every collected vacancy is shown. Set filters on the Vacancies page and save them as a profile."
          >
            <a class="btn" routerLink="/vacancies">Set filters</a>
          </app-state-panel>
        } @else {
          <div class="pl" role="radiogroup" aria-label="Active profile">
            @for (p of list; track p.id) {
              <section class="card" [class.elev]="p.is_active">
                <div class="prow">
                  <label class="chk pick"
                    ><input
                      type="radio"
                      name="active"
                      [checked]="p.is_active"
                      (change)="store.activate(p)"
                      [attr.aria-label]="'Make ' + p.name + ' active'"
                  /></label>
                  <div class="grow">
                    <div class="row">
                      <h2>{{ p.name }}</h2>
                      @if (p.is_active) {
                        <span class="chip ok">active</span>
                      }
                    </div>
                    <div class="chips">
                      @for (c of summary(p.profile); track c) {
                        <span class="chip">{{ c }}</span>
                      } @empty {
                        <span class="small muted">No rules: shows everything</span>
                      }
                    </div>
                    <span class="small muted"
                      >{{ p.stats.matches }} matches · {{ p.stats.filtered_out }} filtered out ·
                      {{ p.stats.new_24h }} new in 24h</span
                    >
                  </div>
                  <label class="chk tg"
                    ><input
                      class="sw"
                      type="checkbox"
                      role="switch"
                      [checked]="p.notify"
                      (change)="store.setNotify(p, $any($event.target).checked)"
                      [attr.aria-label]="'Telegram for ' + p.name + ', one message per run'"
                    /><span
                      >Telegram<br /><span class="small muted">one message per run</span></span
                    ></label
                  >
                  <div class="icons">
                    <a
                      class="icon-btn"
                      routerLink="/vacancies"
                      [queryParams]="editParams(p)"
                      [attr.aria-label]="'Edit ' + p.name"
                      title="Edit rules"
                      ><mat-icon aria-hidden="true">edit</mat-icon></a
                    >
                    <button
                      class="icon-btn"
                      type="button"
                      [attr.aria-label]="'Duplicate ' + p.name"
                      title="Duplicate"
                      (click)="store.duplicate(p)"
                    >
                      <mat-icon aria-hidden="true">content_copy</mat-icon>
                    </button>
                    <button
                      class="icon-btn"
                      type="button"
                      [attr.aria-label]="'Delete ' + p.name"
                      title="Delete"
                      (click)="store.remove(p)"
                    >
                      <mat-icon aria-hidden="true">delete</mat-icon>
                    </button>
                  </div>
                </div>
              </section>
            }
          </div>
          @if (store.telegram.value()?.configured === false) {
            <p class="tg-off small" role="note" data-testid="telegram-off">
              <mat-icon aria-hidden="true">notifications_off</mat-icon>
              <span
                >Telegram bot is not connected: Telegram toggles send nothing. Set
                <code>TELEGRAM_BOT_TOKEN</code> and <code>TELEGRAM_CHAT_ID</code> in
                <code>backend/.env</code>, then restart the backend.</span
              >
            </p>
          }
        }
      }
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    .row {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
    }
    .intro {
      margin: 0;
      max-width: 760px;
    }
    .tg-off {
      display: flex;
      gap: 8px;
      align-items: flex-start;
      margin: 16px 0 0;
      padding: 12px 16px;
      border-radius: 12px;
      background: var(--warn-c);
      color: var(--on-warn-c);
    }
    .pl {
      display: flex;
      flex-direction: column;
      gap: 12px;
      max-width: 960px;
    }
    .prow {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px 20px;
    }
    .grow {
      flex: 1 1 280px;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    h2 {
      margin: 0;
      font-size: 18px;
      line-height: 24px;
      font-weight: 500;
    }
    .pick {
      min-height: 44px;
    }
    .tg {
      gap: 12px;
    }
    .icons {
      display: flex;
      gap: 2px;
    }
  `,
})
export class ProfilesPage {
  protected readonly store = inject(ProfilesStore);
  protected readonly summary = summary;

  /** The profile loaded as the working copy on /vacancies (docs/UI_DESIGN.md, Profiles *Edit*). */
  protected editParams(p: { id: number; profile: FilterProfile }) {
    return toParams({ profile: p.id, ...fromProfile(p.profile) });
  }
}
