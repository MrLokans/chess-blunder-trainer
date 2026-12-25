import { test, expect } from '../fixtures/app.fixture';
import { PUZZLES } from '../fixtures/known-puzzles';
import { enableFeatureFlags, resetFeatureFlags } from '../helpers/api';

const FLAGS = { 'page.game_review': true, 'review.engine': true };

test.describe('Game review', () => {
  test.beforeEach(async ({ request }) => {
    await enableFeatureFlags(request, FLAGS);
  });

  test.afterEach(async ({ request }) => {
    await resetFeatureFlags(request, { 'page.game_review': false, 'review.engine': false });
  });

  test('analysis mode reveals the engine controls and lines panel', async ({ gameReviewPage, page }) => {
    await gameReviewPage.goto(PUZZLES.forkMiddlegameWhite.gameId);
    await gameReviewPage.expectLoaded();

    // Controls render whenever the review.engine flag is on (deterministic).
    await expect(page.locator('#engineControls')).toBeVisible();

    await gameReviewPage.enableAnalysis();

    // The multi-PV selector (a Segmented control, role="group") renders as soon as
    // analysis mode is on (no engine needed).
    await expect(page.getByTestId('engine-multipv')).toBeVisible();

    // End-to-end smoke: the (single-threaded) engine actually loads and produces
    // lines, so the panel becomes visible. Generous timeout for WASM load.
    await expect(page.locator('#engineLines')).toBeVisible({ timeout: 30_000 });
  });

  for (const viewport of [{ width: 1280, height: 600 }, { width: 390, height: 844 }]) {
    test(`stepping through moves scrolls the move list, not the page (${String(viewport.width)}px)`, async ({ gameReviewPage, page }) => {
      await page.setViewportSize(viewport);
      await gameReviewPage.goto(PUZZLES.forkMiddlegameWhite.gameId);
      await gameReviewPage.expectLoaded();

      const list = page.locator('#reviewMoveList');
      const active = list.locator('.review-move-cell.active');
      const cellIsInsideList = () => list.evaluate(el => {
        const cell = el.querySelector('.review-move-cell.active')?.getBoundingClientRect();
        const box = el.getBoundingClientRect();
        return cell !== undefined && cell.top >= box.top - 1 && cell.bottom <= box.bottom + 1;
      });

      await page.keyboard.press('End');
      await expect(active).toHaveCount(1);
      await expect.poll(cellIsInsideList).toBe(true);
      expect(await page.evaluate(() => window.scrollY)).toBe(0);

      await page.keyboard.press('Home');
      await expect.poll(() => list.evaluate(el => el.scrollTop)).toBe(0);
    });
  }
});
