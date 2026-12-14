import { expect, type Locator, type Page } from '@playwright/test';
import { FilterPanel } from './filter-panel';
import { VacancyCard } from './vacancy-card';

export class VacanciesPage {
  readonly filters: FilterPanel;
  readonly total: Locator;
  readonly cards: Locator;
  readonly empty: Locator;
  /** The /vacancies/:id page (was a drawer). */
  readonly detail: Locator;
  readonly description: Locator;
  readonly notes: Locator;
  readonly themeToggle: Locator;

  constructor(readonly page: Page) {
    this.filters = new FilterPanel(page);
    this.total = page.getByTestId('vacancy-total');
    this.cards = page.getByTestId('vacancy-card');
    this.empty = page.getByText('No vacancies match these filters.');
    this.detail = page.getByTestId('vacancy-detail');
    this.description = this.detail.getByTestId('vacancy-description');
    this.notes = this.detail.getByLabel('Notes');
    this.themeToggle = page.getByRole('button', { name: /Switch to (dark|light) theme/ });
  }

  async goto(query = ''): Promise<void> {
    await this.page.goto(`/vacancies${query}`);
    await expect(this.total).toBeVisible();
  }

  async reload(): Promise<void> {
    await this.page.reload();
    await expect(this.total).toBeVisible();
  }

  /** The card whose text contains `text` (title, company…); must be unique. */
  card(text: string | RegExp): VacancyCard {
    return new VacancyCard(this.cards.filter({ hasText: text }));
  }

  async expectTotal(n: number): Promise<void> {
    await expect(this.total).toHaveText(`${n} vacancies`);
  }

  async openDetail(text: string | RegExp): Promise<void> {
    await this.card(text).title.click();
    await expect(this.page).toHaveURL(/\/vacancies\/\d+/);
    await expect(this.detail.getByRole('heading', { level: 2 })).toBeVisible();
  }

  async saveNotes(text: string): Promise<void> {
    await this.notes.fill(text);
    await this.detail.getByRole('button', { name: 'Save notes' }).click();
  }

  async setTheme(theme: 'light' | 'dark'): Promise<void> {
    const next = theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme';
    if (!(await this.page.getByRole('button', { name: next }).isVisible())) {
      await this.themeToggle.click();
    }
    await expect(this.page.getByRole('button', { name: next })).toBeVisible();
  }
}
