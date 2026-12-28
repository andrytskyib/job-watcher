import { Component, DestroyRef, computed, inject, input, output } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { SOURCES, STATUSES, VacancyQuery } from '../api.service';
import { VacanciesStore } from './vacancies.store';

let uid = 0;

/** A keyword list: Enter, comma or leaving the field adds what was typed; chips below remove. */
@Component({
  selector: 'app-keywords',
  imports: [MatIconModule],
  host: {
    '(document:pointerdown)': 'pressed = true',
    '(document:pointerup)': 'released()',
    '(document:pointercancel)': 'released()', // a touch scroll ends with no pointerup
  },
  template: `
    <div class="field">
      <label [for]="id"
        >{{ label() }} <span class="muted">{{ note() }}</span></label
      >
      <input
        [id]="id"
        maxlength="100"
        [placeholder]="placeholder()"
        (keydown)="key($event)"
        (blur)="blurred($event)"
        (focus)="pending = null"
        [attr.list]="options().length ? id + '-list' : null"
        [attr.aria-describedby]="hint() ? id + '-hint' : null"
      />
      @if (options().length) {
        <datalist [id]="id + '-list'">
          @for (o of options(); track o) {
            @if (!values()?.includes(o)) {
              <option [value]="o"></option>
            }
          }
        </datalist>
      }
      @if (hint()) {
        <span class="small muted" [id]="id + '-hint'">{{ hint() }}</span>
      }
    </div>
    @if (values()?.length) {
      <div class="chips">
        @for (k of values(); track k) {
          <button
            type="button"
            class="chip input"
            [attr.aria-label]="'Remove ' + k"
            (click)="changed.emit(without(k))"
          >
            <span class="kw">{{ k }}</span><mat-icon aria-hidden="true">close</mat-icon>
          </button>
        }
      </div>
    }
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .muted {
      font-weight: 400;
    }
  `,
})
export class Keywords {
  readonly label = input.required<string>();
  readonly note = input('');
  readonly placeholder = input('Type, then Enter to add');
  /** Suggestions only: any other text is accepted too. */
  readonly options = input<readonly string[]>([]);
  readonly hint = input('');
  readonly values = input<string[] | undefined>([]);
  readonly changed = output<string[]>();
  protected readonly id = `kw-${++uid}`;
  protected pressed = false;
  protected pending: HTMLInputElement | null = null;
  private timer?: ReturnType<typeof setTimeout>;

  constructor() {
    inject(DestroyRef).onDestroy(() => clearTimeout(this.timer));
  }

  protected key(e: KeyboardEvent): void {
    if (e.key !== 'Enter' && e.key !== ',') return;
    e.preventDefault();
    this.add(e);
  }

  /** A press elsewhere blurs the field before its click lands. Adding the chip right away would
   * shift the layout under the pointer and the release would miss (a section header stays shut),
   * so wait until the press is over. Keyboard blur (Tab) adds at once. */
  protected blurred(e: FocusEvent): void {
    if (this.pressed) this.pending = e.target as HTMLInputElement;
    else this.add(e);
  }

  protected released(): void {
    this.pressed = false;
    const el = this.pending;
    this.pending = null;
    if (el) this.timer = setTimeout(() => this.commit(el)); // after this release's click
  }

  protected add(e: Event): void {
    this.commit(e.target as HTMLInputElement);
  }

  private commit(el: HTMLInputElement): void {
    const v = el.value.trim();
    el.value = '';
    const list = this.values() ?? [];
    // The API takes at most 50 keywords of 100 characters (backend/app/schemas.py, Kws).
    if (v && !list.includes(v) && list.length < 50) this.changed.emit([...list, v]);
  }

  protected without(k: string): string[] {
    return (this.values() ?? []).filter((x) => x !== k);
  }
}

/** Multi-select as checkbox chips (design: Categories, seniority). */
@Component({
  selector: 'app-check-chips',
  template: `
    <div class="lbl" [id]="id">{{ label() }}</div>
    <div class="chips" role="group" [attr.aria-labelledby]="id">
      @for (o of options(); track o) {
        <label class="chk chip"
          ><input type="checkbox" [checked]="has(o)" (change)="toggle(o)" />{{ o }}</label
        >
      }
    </div>
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .chk.chip {
      min-height: 32px;
      height: auto;
      gap: 6px;
    }
    .chk.chip input {
      width: 16px;
      height: 16px;
    }
  `,
})
export class CheckChips {
  readonly label = input.required<string>();
  readonly options = input.required<readonly string[]>();
  readonly values = input<string[] | undefined>([]);
  readonly changed = output<string[] | undefined>();
  protected readonly id = `cc-${++uid}`;

  protected has(o: string): boolean {
    return (this.values() ?? []).includes(o);
  }

  protected toggle(o: string): void {
    const list = this.values() ?? [];
    const next = this.has(o) ? list.filter((x) => x !== o) : [...list, o];
    this.changed.emit(next.length ? next : undefined);
  }
}

/** Suggested for "My countries", named as the engine names them (backend/app/filters/enrich.py). */
const EUROPE =
  'Albania,Andorra,Armenia,Austria,Azerbaijan,Belarus,Belgium,Bosnia and Herzegovina,Bulgaria,Croatia,Cyprus,Czechia,Denmark,Estonia,Finland,France,Georgia,Germany,Greece,Hungary,Iceland,Ireland,Italy,Kosovo,Latvia,Liechtenstein,Lithuania,Luxembourg,Malta,Moldova,Monaco,Montenegro,Netherlands,North Macedonia,Norway,Poland,Portugal,Romania,Russia,Serbia,Slovakia,Slovenia,Spain,Sweden,Switzerland,Turkey,UK,Ukraine'.split(
    ',',
  );

type Flag = 'remote_ok' | 'hybrid_ok' | 'office_ok';

@Component({
  selector: 'app-filter-panel',
  imports: [CheckChips, Keywords, MatIconModule],
  templateUrl: './filter-panel.html',
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      gap: 2px;
    }
    .head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 4px;
      padding: 4px;
    }
    .head .btns {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
    }
    .head .btn-tonal {
      padding: 0 14px;
    }
    .legend {
      margin: 0 4px 8px;
    }
    .link {
      border: 0;
      padding: 0;
      background: none;
      color: var(--primary);
      font: inherit;
      text-decoration: underline;
      cursor: pointer;
    }
    details {
      border-bottom: 1px solid var(--outline-v);
      padding: 4px 4px 12px;
    }
    summary {
      cursor: pointer;
      list-style: none;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      min-height: 44px;
      font-weight: 500;
    }
    summary::-webkit-details-marker {
      display: none;
    }
    .body {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .hard {
      font-size: 11px;
      font-weight: 500;
      color: var(--on-sv);
      border: 1px solid var(--outline-v);
      border-radius: 6px;
      padding: 0 6px;
      line-height: 18px;
      white-space: nowrap;
    }
    .inline {
      display: flex;
      flex-wrap: wrap;
      gap: 4px 16px;
    }
    .grid2,
    .grid3 {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .grid3 {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  `,
})
export class FilterPanel {
  protected readonly store = inject(VacanciesStore);
  protected readonly q = this.store.query;
  protected readonly hardTip = 'Hides a vacancy that clearly contradicts it';
  protected readonly sources = SOURCES;
  protected readonly statuses = STATUSES;
  protected readonly categories = ['frontend', 'typescript', 'javascript', 'fullstack', 'backend'];
  protected readonly seniorities = ['intern', 'junior', 'middle', 'senior', 'lead', 'principal'];
  protected readonly employmentTypes = ['full-time', 'part-time', 'contract', 'b2b', 'freelance'];
  protected readonly english = ['A1', 'A2', 'B1', 'B2', 'C1', 'C2'];
  protected readonly countries = EUROPE;
  protected readonly currencies = ['USD', 'EUR', 'GBP', 'PLN', 'UAH'];
  protected readonly flags: { key: Flag; label: string }[] = [
    { key: 'remote_ok', label: 'Remote OK' },
    { key: 'hybrid_ok', label: 'Hybrid OK' },
    { key: 'office_ok', label: 'Office OK' },
  ];

  /** Sections open as in the design, plus any later one that holds a configured value. */
  protected readonly open = computed(() => {
    const f = this.q();
    return {
      english: f.english !== undefined || !!f.tz,
      companies:
        !!(f.blacklist?.length || f.whitelist?.length || f.domains?.length) ||
        f.agency !== undefined ||
        f.miltech === 'show' ||
        f.relocation !== undefined,
      freshness:
        f.days !== undefined || !!f.sources?.length || !!f.status?.length || !!f.show_duplicates,
    };
  });

  /** Work format is configured by any flag, a location or a country; unset flags default to on. */
  private readonly formatOn = computed(() => {
    const q = this.q();
    return (
      [q.remote_ok, q.hybrid_ok, q.office_ok].some((f) => f !== undefined) ||
      !!q.locations?.length ||
      !!q.country?.length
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
    const none = !Object.values(next).some(Boolean) && !q.locations?.length && !q.country?.length;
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
