import type { Locator, Page } from '@playwright/test';

// TODO(sources page): placeholder until /sources exists.
export class SourcesPage {
  readonly runAll: Locator;

  constructor(readonly page: Page) {
    this.runAll = page.getByRole('button', { name: 'Run all' });
  }

  async goto(): Promise<void> {
    await this.page.goto('/sources');
  }

  row(name: string): Locator {
    return this.page.getByRole('row').filter({ hasText: name });
  }

  runNow(name: string): Locator {
    return this.row(name).getByRole('button', { name: 'Run now' });
  }

  enabledToggle(name: string): Locator {
    return this.row(name).getByRole('switch');
  }
}
