import { expect, type Locator, type Page } from '@playwright/test';

/**
 * The filter panel on /vacancies (docs/UI_DESIGN.md, screen 1). Collapsed into a <details> on
 * narrow screens; the search field sits in the page header, outside the panel.
 */
export class FilterPanel {
  readonly root: Locator;
  readonly search: Locator;
  readonly must: Locator;
  readonly exclude: Locator;
  readonly blacklist: Locator;
  readonly sources: Locator;
  readonly locations: Locator;
  readonly minSalary: Locator;
  readonly status: Locator;
  readonly reset: Locator;

  constructor(readonly page: Page) {
    this.root = page.getByTestId('filters');
    this.search = page.getByLabel('Search title & description');
    this.must = this.root.getByLabel('Must have', { exact: true });
    this.exclude = this.root.getByLabel('Exclude keywords (profile)');
    this.blacklist = this.root.getByLabel('Company blacklist');
    this.sources = this.root.getByRole('combobox', { name: 'Sources' });
    this.locations = this.root.getByLabel('My locations');
    this.minSalary = this.root.getByLabel(/Profile min salary/);
    this.status = this.root.getByRole('combobox', { name: 'Status' });
    this.reset = this.root.getByRole('button', { name: 'Reset filters' });
  }

  /** The open mat-select dropdown (the panel's chip listboxes are listboxes too). */
  get options(): Locator {
    return this.page.locator('.mat-mdc-select-panel');
  }

  /** Expand the panel if it is collapsed (mobile). */
  async open(): Promise<void> {
    if (!(await this.reset.isVisible()))
      await this.root.getByText('Filters', { exact: true }).click();
    await expect(this.reset).toBeVisible();
  }

  /** The chips (confirmed values) of the keyword field labelled `label`. */
  chips(label: string): Locator {
    return this.root
      .locator('mat-form-field')
      .filter({ hasText: label })
      .locator('mat-chip-row .mat-mdc-chip-action-label');
  }

  /** Text inputs apply on `change`: fill, then Enter. */
  async fillText(field: Locator, value: string): Promise<void> {
    await this.open();
    await field.fill(value);
    await field.press('Enter');
  }

  async searchFor(text: string): Promise<void> {
    await this.search.fill(text);
    await this.search.press('Enter');
  }

  /**
   * Open a mat-select from the keyboard: on an empty select with a long label, the outline
   * label sits over the trigger and swallows pointer hit-testing.
   */
  async openSelect(select: Locator): Promise<void> {
    await this.open();
    await select.focus();
    await select.press('Enter');
    await expect(this.options).toBeVisible();
  }

  async pick(select: Locator, ...options: string[]): Promise<void> {
    await this.openSelect(select);
    for (const name of options)
      await this.options.getByRole('option', { name, exact: true }).click();
    await this.page.keyboard.press('Escape');
    await expect(this.options).toBeHidden();
  }
}
