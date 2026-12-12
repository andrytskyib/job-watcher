import type { Locator } from '@playwright/test';

export class VacancyCard {
  readonly title: Locator;
  readonly sourceLinks: Locator;
  readonly statusBadge: Locator;
  readonly saveButton: Locator;
  readonly appliedButton: Locator;
  readonly hideButton: Locator;

  constructor(readonly root: Locator) {
    this.title = root.getByTestId('vacancy-title');
    this.sourceLinks = root.getByTestId('source-link');
    this.statusBadge = root.getByTestId('status-badge');
    this.saveButton = root.getByRole('button', { name: 'Save', exact: true });
    this.appliedButton = root.getByRole('button', { name: 'Mark applied' });
    this.hideButton = root.getByRole('button', { name: 'Hide' });
  }

  /** Badge such as "unverified: work format" (filter engine, not built yet). */
  badge(text: string | RegExp): Locator {
    return this.root.getByText(text);
  }
}
