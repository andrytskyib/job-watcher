import { expect, type Locator, type Page } from '@playwright/test';

export class PipelinePage {
  constructor(readonly page: Page) {}

  async goto(): Promise<void> {
    await this.page.goto('/pipeline');
    // The skeleton is aria-hidden: wait for the real board, or a scan would check nothing.
    await expect(this.column('saved')).toBeVisible();
  }

  column(status: string): Locator {
    return this.page.getByRole('region', { name: status });
  }

  card(column: string, text: string): Locator {
    return this.column(column).getByRole('listitem').filter({ hasText: text });
  }

  /**
   * CDK starts a drag only after several pointer moves, which `dragTo` does not send. Aims at
   * the on-screen part of the column: on mobile only a sliver of the next column shows.
   */
  async drag(card: Locator, status: string): Promise<void> {
    await card.scrollIntoViewIfNeeded();
    const from = await box(card);
    const board = await box(this.page.locator('.board'));
    const to = await box(this.column(status));
    const x = (Math.max(to.x, board.x) + Math.min(to.x + to.width, board.x + board.width)) / 2;
    await this.page.mouse.move(from.x + from.width / 2, from.y + 20);
    await this.page.mouse.down();
    await this.page.mouse.move(x, to.y + 100, { steps: 10 });
    await this.page.mouse.up();
  }
}

async function box(l: Locator) {
  const b = await l.boundingBox();
  if (!b) throw new Error(`not visible: ${l.toString()}`);
  return b;
}
