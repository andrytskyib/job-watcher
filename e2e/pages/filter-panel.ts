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
    this.sources = this.root.getByRole('group', { name: 'Sources' });
    this.locations = this.root.getByLabel('My locations');
    this.minSalary = this.root.getByLabel(/Profile min salary/);
    this.status = this.root.getByRole('group', { name: 'Status' });
    this.reset = this.root.getByRole('button', { name: 'Reset filters' });
  }

  /** Expand the panel if it is collapsed (mobile). */
  async open(): Promise<void> {
    if (!(await this.reset.isVisible())) await this.root.locator('summary.fsum').click();
    await expect(this.reset).toBeVisible();
  }

  /** Expand one of the panel's sections (the later ones start closed when empty). */
  async openSection(title: string): Promise<void> {
    await this.open();
    const section = this.root.locator('details').filter({
      has: this.page.locator('summary', { hasText: title }),
    });
    if (!(await section.getAttribute('open'))) await section.locator('summary').click();
    await expect(section).toHaveAttribute('open', '');
  }

  /** The chips (confirmed values) of the keyword field labelled `label`. */
  chips(label: string): Locator {
    return this.root
      .locator('app-keywords')
      .filter({ has: this.page.locator('label', { hasText: label }) })
      .locator('.kw');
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

  /** Tick the checkbox chips named `options` in a group such as `sources`. */
  async pick(group: Locator, ...options: string[]): Promise<void> {
    await this.open();
    // Sources and Status live in "Freshness & view", closed while it holds no value; role
    // locators do not see into a closed <details>.
    if (!(await group.isVisible())) await this.openSection('Freshness');
    for (const name of options) await group.getByRole('checkbox', { name, exact: true }).check();
  }
}
