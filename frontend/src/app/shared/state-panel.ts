import { Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** Empty / error block (design `.state`): icon, a bold sentence, an optional detail, actions. */
@Component({
  selector: 'app-state-panel',
  imports: [MatIconModule],
  host: { class: 'state', '[class.err]': 'error()', '[attr.role]': "error() ? 'alert' : null" },
  template: `
    <mat-icon aria-hidden="true">{{ error() ? 'error' : icon() }}</mat-icon>
    <p>
      <strong>{{ text() }}</strong>
      @if (detail()) {
        {{ detail() }}
      }
    </p>
    <div class="acts"><ng-content /></div>
  `,
  styles: `
    .acts {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      justify-content: center;
    }
    .acts:empty {
      display: none;
    }
  `,
})
export class StatePanel {
  readonly icon = input('search_off');
  readonly text = input.required<string>();
  readonly detail = input('');
  readonly error = input(false);
}
