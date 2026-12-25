import { test } from '../fixtures/app.fixture';

test.describe('Navigation', () => {
  test('management page loads', async ({ managementPage }) => {
    await managementPage.goto();
    await managementPage.expectLoaded();
  });

  test('nav links navigate between pages', async ({ trainerPage, page }) => {
    await test.step('Start at trainer', async () => {
      await trainerPage.goto();
      await trainerPage.expectLoaded();
    });

    await test.step('Navigate to dashboard via nav', async () => {
      await trainerPage.clickNavLink('/dashboard');
      await page.waitForURL('**/dashboard');
    });

    await test.step('Navigate to settings via nav', async () => {
      await trainerPage.clickNavLink('/settings');
      await page.waitForURL('**/settings');
    });

    await test.step('Navigate back to trainer', async () => {
      await page.locator('#mainNav a[href="/"]').click();
      await page.waitForURL(/\/$/);
    });
  });
});
