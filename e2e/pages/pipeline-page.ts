import type { Locator, Page } from '@playwright/test';

// TODO(pipeline page): placeholder until /pipeline (kanban board) exists.
export class PipelinePage {
  constructor(readonly page: Page) {}

  async goto(): Promise<void> {
    await this.page.goto('/pipeline');
  }

  column(status: string): Locator {
    return this.page.getByRole('region', { name: status });
  }

  card(column: string, text: string): Locator {
    return this.column(column).getByRole('listitem').filter({ hasText: text });
  }
}
