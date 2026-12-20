import { CdkDrag, CdkDragDrop, CdkDropList, CdkDropListGroup } from '@angular/cdk/drag-drop';
import { Component, Injector, afterNextRender, inject, signal } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { RouterLink } from '@angular/router';
import { Vacancy } from '../api.service';
import { StatePanel } from '../shared/state-panel';
import { ago, cap, salary, scoreBand, sourceName } from '../vacancies/vacancy-card';
import { COLUMNS, Column, PipelineStore } from './pipeline.store';

/**
 * Screen 5 of docs/UI_DESIGN.md. CDK drags with the mouse only, so the keyboard move
 * (Space, ←/→, Space, Esc) is our own handler on the card.
 */
@Component({
  selector: 'app-pipeline-page',
  imports: [CdkDrag, CdkDropList, CdkDropListGroup, MatIconModule, RouterLink, StatePanel],
  providers: [PipelineStore],
  template: `
    <main class="main">
      <div class="page-h">
        <h1>Pipeline</h1>
        <span class="small muted" id="kbd-help"
          >Drag cards between columns. Keyboard: focus a card, Space to pick up, ← → to move, Space
          to drop, Esc to cancel. Or use the arrow buttons.</span
        >
      </div>

      @if (store.board.isLoading()) {
        <div class="bar" role="progressbar" aria-label="Loading pipeline"><i></i></div>
        @if (!store.board.hasValue()) {
          <div class="board" aria-hidden="true">
            @for (c of cols; track c) {
              <div class="skel" style="height: 420px"></div>
            }
          </div>
        }
      }
      @if (store.board.error()) {
        <app-state-panel
          [error]="true"
          text="Could not load the pipeline."
          detail="Moves you already made are saved; retry to see the current board."
        >
          <button class="btn" type="button" (click)="store.board.reload()">Retry</button>
        </app-state-panel>
      } @else if (store.board.hasValue()) {
        @if (store.empty()) {
          <app-state-panel
            icon="view_kanban"
            text="Your pipeline is empty."
            detail="Save a vacancy from the list and it lands in “saved”."
          >
            <a class="btn" routerLink="/vacancies">Browse vacancies</a>
          </app-state-panel>
        } @else {
          <div class="board" cdkDropListGroup>
            @for (c of store.columns(); track c.status; let i = $index) {
              <section
                class="col"
                role="region"
                [class.target]="grab()?.col === i"
                [attr.aria-labelledby]="'col-' + c.status"
              >
                <h2
                  [id]="'col-' + c.status"
                  [attr.aria-label]="
                    c.status + ', ' + c.cards.length + (c.cards.length === 1 ? ' card' : ' cards')
                  "
                >
                  <span>{{ c.status }}</span><span class="muted">{{ c.cards.length }}</span>
                </h2>
                <ul cdkDropList [cdkDropListData]="c.status" (cdkDropListDropped)="dropped($event)">
                  @for (v of c.cards; track v.id) {
                    <li
                      class="card kc"
                      cdkDrag
                      [cdkDragData]="v"
                      tabindex="0"
                      [id]="'card-' + v.id"
                      [class.grabbed]="grab()?.id === v.id"
                      aria-describedby="kbd-help"
                      (keydown)="key($event, v, i)"
                      (blur)="blurred(v, i)"
                    >
                      <div class="top">
                        <strong>{{ v.title }}</strong>
                        @if (v.score !== null && v.score !== undefined) {
                          <span
                            [class]="'score ' + scoreBand(v.score)"
                            role="img"
                            [attr.aria-label]="'Score ' + v.score + ' of 100'"
                            >{{ v.score }}</span
                          >
                        }
                      </div>
                      <span class="small muted">{{ meta(v) }}</span>
                      @if (v.status_changed_at) {
                        <span class="small muted" data-testid="moved"
                          >{{ v.status }} {{ ago(v.status_changed_at) }}</span
                        >
                      }
                      <div class="acts">
                        <button
                          class="icon-btn"
                          type="button"
                          [disabled]="i === 0"
                          [attr.aria-label]="i ? 'Move to ' + cols[i - 1] : 'Already first'"
                          (click)="moveTo(v, i - 1)"
                        >
                          <mat-icon aria-hidden="true">arrow_back</mat-icon>
                        </button>
                        <a class="btn-t" [routerLink]="['/vacancies', v.id]">Open</a>
                        <button
                          class="icon-btn"
                          type="button"
                          [disabled]="i === cols.length - 1"
                          [attr.aria-label]="
                            i < cols.length - 1 ? 'Move to ' + cols[i + 1] : 'Already last'
                          "
                          (click)="moveTo(v, i + 1)"
                        >
                          <mat-icon aria-hidden="true">arrow_forward</mat-icon>
                        </button>
                      </div>
                    </li>
                  } @empty {
                    <li class="drop small muted">Drop a card here</li>
                  }
                </ul>
              </section>
            }
          </div>
          @if (store.board.value().total > store.board.value().items.length) {
            <p class="small muted">
              Showing {{ store.board.value().items.length }} of {{ store.board.value().total }}; the
              rest are in the Vacancies list.
            </p>
          }
        }
      }
      <div role="status" class="small muted">{{ store.live() }}</div>
    </main>
  `,
  styles: `
    :host {
      display: contents;
    }
    .board {
      display: grid;
      grid-template-columns: repeat(4, minmax(240px, 1fr));
      gap: 16px;
      overflow-x: auto;
      scroll-snap-type: x mandatory;
      padding-bottom: 8px;
    }
    .col {
      background: var(--sc-low);
      border-radius: 16px;
      padding: 12px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      scroll-snap-align: start;
      min-height: 420px;
      outline: 2px solid transparent;
      outline-offset: -2px;
    }
    .col.target {
      outline-color: var(--primary);
    }
    h2 {
      margin: 0 4px;
      font-size: 14px;
      font-weight: 500;
      display: flex;
      justify-content: space-between;
      text-transform: capitalize;
    }
    ul {
      list-style: none;
      margin: 0;
      padding: 0;
      display: flex;
      flex-direction: column;
      gap: 10px;
      flex: 1;
    }
    .kc {
      cursor: grab;
      padding: 12px;
      gap: 6px;
    }
    .kc.grabbed {
      box-shadow: 0 0 0 2px var(--primary);
    }
    .top {
      display: flex;
      justify-content: space-between;
      gap: 8px;
    }
    .top strong {
      font-weight: 500;
    }
    .top .score {
      width: 32px;
      height: 32px;
      font-size: 12px;
      flex: none;
    }
    .acts {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin: 0 -8px -8px;
    }
    .acts .btn-t {
      min-height: 32px;
    }
    .drop {
      border: 1px dashed var(--outline-v);
      border-radius: 12px;
      padding: 20px;
      text-align: center;
    }
    .cdk-drag-preview {
      box-shadow: var(--shadow);
    }
    .cdk-drag-placeholder {
      opacity: 0.4;
    }
    @media (max-width: 720px) {
      .board {
        grid-template-columns: repeat(4, 85%);
      }
    }
  `,
})
export class PipelinePage {
  protected readonly store = inject(PipelineStore);
  private injector = inject(Injector);
  protected readonly cols = COLUMNS;
  protected readonly scoreBand = scoreBand;
  protected readonly ago = ago;

  /**
   * "Saved Co · DOU · Remote · Kyiv · 3,000–4,000 USD": only what the source states; the
   * location is skipped when it repeats the work format ("Remote" twice).
   */
  protected meta(v: Vacancy): string {
    const format = v.work_format && cap(v.work_format);
    const where = v.location?.toLowerCase() === format?.toLowerCase() ? null : v.location;
    return [v.company, sourceName(v.source), format, where, salary(v)].filter(Boolean).join(' · ');
  }
  /** The card picked up with the keyboard and the column it is over. */
  protected readonly grab = signal<{ id: number; col: number } | null>(null);

  protected dropped(e: CdkDragDrop<Column, Column, Vacancy>): void {
    if (e.container !== e.previousContainer) void this.store.move(e.item.data, e.container.data);
  }

  protected key(e: KeyboardEvent, v: Vacancy, col: number): void {
    if (e.target !== e.currentTarget) return; // keys on the card's own buttons and link
    const g = this.grab();
    if (g && g.id !== v.id) return; // only the picked-up card answers
    if (e.key === ' ') {
      e.preventDefault();
      if (!g) {
        this.grab.set({ id: v.id, col });
        this.store.announce(`Picked up ${v.title}. ← → to move, Space to drop, Esc to cancel.`);
      } else {
        this.grab.set(null);
        if (g.col === col) this.store.announce(`${v.title} dropped back in ${COLUMNS[col]}`);
        else this.moveTo(v, g.col);
      }
    } else if (g && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
      e.preventDefault();
      const to = Math.min(
        COLUMNS.length - 1,
        Math.max(0, g.col + (e.key === 'ArrowLeft' ? -1 : 1)),
      );
      this.grab.set({ ...g, col: to });
      this.store.announce(
        to === g.col
          ? `Already over ${COLUMNS[to]}, the ${to ? 'last' : 'first'} column`
          : `Over ${COLUMNS[to]}`,
      );
    } else if (g && e.key === 'Escape') {
      this.cancel(v, col);
    }
  }

  /** Esc, or focus leaving the picked-up card. */
  protected blurred(v: Vacancy, col: number): void {
    if (this.grab()?.id === v.id) this.cancel(v, col);
  }

  protected cancel(v: Vacancy, col: number): void {
    this.grab.set(null);
    this.store.announce(`Move cancelled; ${v.title} stays in ${COLUMNS[col]}`);
  }

  /** The card is rebuilt in its new column: focus follows it there. */
  protected moveTo(v: Vacancy, col: number): void {
    void this.store.move(v, COLUMNS[col]);
    afterNextRender(() => document.getElementById(`card-${v.id}`)?.focus(), {
      injector: this.injector,
    });
  }
}
