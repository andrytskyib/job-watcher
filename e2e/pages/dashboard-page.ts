import type { Locator, Page } from '@playwright/test';

// TODO(dashboard page): placeholder until /dashboard exists.
export class DashboardPage {
  constructor(readonly page: Page) {}

  async goto(): Promise<void> {
    await this.page.goto('/dashboard');
  }

  /** A stat tile, e.g. stat('dou') or stat('New in 24h'). */
  stat(label: string): Locator {
    return this.page.getByRole('group', { name: label });
  }
}
