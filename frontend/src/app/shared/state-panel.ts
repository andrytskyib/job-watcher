import { Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** Empty / error block (docs/UI_DESIGN.md, Screens and states): icon, one sentence, one action. */
@Component({
  selector: 'app-state-panel',
  imports: [MatIconModule],
  host: { '[attr.role]': "error() ? 'alert' : null" },
  template: `
    <mat-icon>{{ error() ? 'error' : icon() }}</mat-icon>
    <p>{{ text() }}</p>
    <ng-content />
  `,
  styles: `
    :host {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 12px;
      padding: 48px 16px;
      text-align: center;
      color: var(--mat-sys-on-surface-variant);
    }
    :host([role='alert']) mat-icon {
      color: var(--mat-sys-error);
    }
    mat-icon {
      font-size: 40px;
      width: 40px;
      height: 40px;
    }
    p {
      margin: 0;
      font: var(--mat-sys-body-large);
    }
  `,
})
export class StatePanel {
  readonly icon = input('search_off');
  readonly text = input.required<string>();
  readonly error = input(false);
}
