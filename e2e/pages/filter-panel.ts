import { expect, type Locator, type Page } from '@playwright/test';

/** The filter form on /vacancies. Collapsed into a <details> on narrow screens. */
export class FilterPanel {
  readonly root: Locator;
  readonly search: Locator;
  readonly include: Locator;
  readonly exclude: Locator;
  readonly excludeCompanies: Locator;
  readonly sources: Locator;
  readonly location: Locator;
  readonly minSalary: Locator;
  readonly status: Locator;
  readonly remoteOnly: Locator;
  readonly reset: Locator;
  readonly savedName: Locator;
  readonly saveCurrent: Locator;
  readonly applySaved: Locator;
  readonly deleteSaved: Locator;

  constructor(readonly page: Page) {
    this.root = page.getByTestId('filters');
    this.search = this.root.getByLabel('Search title & description');
    this.include = this.root.getByLabel('Include keywords');
    this.exclude = this.root.getByLabel('Exclude keywords in title');
    this.excludeCompanies = this.root.getByLabel('Exclude companies');
    this.sources = this.root.getByRole('combobox', { name: 'Sources' });
    this.location = this.root.getByLabel('Location');
    this.minSalary = this.root.getByLabel('Min salary');
    this.status = this.root.getByRole('combobox', { name: 'Status' });
    this.remoteOnly = this.root.getByRole('switch', { name: 'Remote only' });
    this.reset = this.root.getByRole('button', { name: 'Reset filters' });
    this.savedName = this.root.getByLabel('Name for current filters');
    this.saveCurrent = this.root.getByRole('button', { name: 'Save current filters' });
    this.applySaved = this.root.getByRole('combobox', { name: 'Apply saved filter' });
    this.deleteSaved = this.root.getByRole('button', { name: 'Delete selected saved filter' });
  }

  /** Expand the panel if it is collapsed (mobile). */
  async open(): Promise<void> {
    if (!(await this.search.isVisible()))
      await this.root.getByText('Filters', { exact: true }).click();
    await expect(this.search).toBeVisible();
  }

  /** Text inputs apply on `change`: fill, then Enter. */
  async fillText(field: Locator, value: string): Promise<void> {
    await this.open();
    await field.fill(value);
    await field.press('Enter');
  }

  async searchFor(text: string): Promise<void> {
    await this.fillText(this.search, text);
  }

  /**
   * Open a mat-select from the keyboard: on an empty select with a long label, the outline
   * label sits over the trigger and swallows pointer hit-testing.
   */
  async openSelect(select: Locator): Promise<void> {
    await this.open();
    await select.focus();
    await select.press('Enter');
    await expect(this.page.getByRole('listbox')).toBeVisible();
  }

  async pick(select: Locator, ...options: string[]): Promise<void> {
    await this.openSelect(select);
    for (const name of options) await this.page.getByRole('option', { name, exact: true }).click();
    await this.page.keyboard.press('Escape');
    await expect(this.page.getByRole('listbox')).toBeHidden();
  }

  async saveAs(name: string): Promise<void> {
    await this.fillText(this.savedName, name);
    await expect(this.page.getByText(`Saved filter "${name}"`)).toBeVisible();
  }

  async applySavedFilter(name: string): Promise<void> {
    await this.openSelect(this.applySaved);
    await this.page.getByRole('option', { name, exact: true }).click();
  }
}
