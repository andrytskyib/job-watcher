import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import {
  MAT_DIALOG_DATA,
  MatDialog,
  MatDialogModule,
  MatDialogRef,
} from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Observable } from 'rxjs';

export interface PromptData {
  title: string;
  confirm: string;
  /** Asks for a text value with this label; without it the dialog is a plain confirm. */
  label?: string;
  text?: string;
  value?: string;
}

/** A confirm dialog, optionally with one text field. Closes with the value (or true), else undefined. */
@Component({
  selector: 'app-prompt-dialog',
  imports: [MatButtonModule, MatDialogModule, MatFormFieldModule, MatInputModule],
  template: `
    <h2 mat-dialog-title>{{ data.title }}</h2>
    <mat-dialog-content>
      @if (data.text) {
        <p>{{ data.text }}</p>
      }
      @if (data.label) {
        <mat-form-field appearance="outline" class="field">
          <mat-label>{{ data.label }}</mat-label>
          <input
            matInput
            cdkFocusInitial
            maxlength="100"
            [value]="value()"
            (input)="value.set($any($event.target).value)"
            (keydown.enter)="value().trim() && ref.close(value().trim())"
          />
        </mat-form-field>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button [mat-dialog-close]="undefined">Cancel</button>
      <button
        mat-flat-button
        [disabled]="!!data.label && !value().trim()"
        [mat-dialog-close]="data.label ? value().trim() : true"
      >
        {{ data.confirm }}
      </button>
    </mat-dialog-actions>
  `,
  styles: `
    .field {
      width: 100%;
    }
  `,
})
export class PromptDialog {
  protected readonly data = inject<PromptData>(MAT_DIALOG_DATA);
  protected readonly ref = inject(MatDialogRef);
  protected readonly value = signal(this.data.value ?? '');
}

export function prompt<T extends string | true>(
  dialog: MatDialog,
  data: PromptData,
): Observable<T | undefined> {
  return dialog.open(PromptDialog, { data, width: '400px' }).afterClosed();
}
