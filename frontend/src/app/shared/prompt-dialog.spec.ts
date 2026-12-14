import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { firstValueFrom } from 'rxjs';
import { prompt } from './prompt-dialog';

describe('prompt', () => {
  const buttons = () => [
    ...document.querySelectorAll<HTMLButtonElement>('mat-dialog-actions button'),
  ];
  const open = <T extends string | true>(data: Parameters<typeof prompt>[1]) => {
    const closed = firstValueFrom(prompt<T>(TestBed.inject(MatDialog), data));
    TestBed.tick();
    return closed;
  };

  it('returns the trimmed text; confirm stays disabled while it is empty', async () => {
    const closed = open<string>({ title: 'New', label: 'Profile name', confirm: 'Save' });
    const input = document.querySelector<HTMLInputElement>('mat-dialog-content input')!;
    expect(buttons()[1].disabled).toBe(true);
    input.value = '  Python jobs ';
    input.dispatchEvent(new Event('input'));
    TestBed.tick();
    expect(buttons()[1].disabled).toBe(false);
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
    expect(await closed).toBe('Python jobs');
  });

  it('a plain confirm returns true; Cancel returns nothing', async () => {
    const yes = open<true>({ title: 'Delete?', text: 'Gone for good.', confirm: 'Delete' });
    expect(document.querySelector('mat-dialog-content')!.textContent).toContain('Gone for good.');
    buttons()[1].click();
    expect(await yes).toBe(true);

    const no = open<true>({ title: 'Delete?', confirm: 'Delete' });
    buttons()[0].click();
    expect(await no).toBeUndefined();
  });
});
