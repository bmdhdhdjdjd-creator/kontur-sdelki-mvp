import {test,expect} from '@playwright/test';

test('stage previews leave answers intact; moving requires revalidation',async({page})=>{
  await page.goto('/');
  await page.locator('#rules .choice-button').first().waitFor();
  await page.selectOption('#scenario','typical');
  await page.click('#load');
  await expect(page.locator('#progress-label')).toHaveText('21 из 21');
  await page.click('[data-stage="1"]');
  await expect(page.locator('#save')).toBeDisabled();
  await expect(page.locator('#progress-label')).toHaveText('21 из 21');
  await page.click('[data-stage="0"]');
  await expect(page.locator('#rule-cadastre')).toHaveValue('ok');
  await page.click('[data-stage="1"]');
  await page.click('#stage-help button');
  await expect(page.locator('#progress-label')).toHaveText('0 из 22');
  await page.click('[data-stage="2"]');
  await expect(page.locator('#stage-help button')).toHaveCount(0);
  await page.click('[data-stage="0"]');
  await page.click('#stage-help button');
  await expect(page.locator('#progress-label')).toHaveText('0 из 21');
});

test('closing a representative signal requires a reason on mobile',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await page.locator('#rules .choice-button').first().waitFor();
  await page.selectOption('#scenario','representative');
  await page.click('#load');
  await expect(page.locator('#status')).toHaveAttribute('data-type','pause');
  await page.click('[data-stage="1"]');
  await expect(page.locator('#stage-help button')).toHaveCount(0);
  await page.click('[data-stage="0"]');
  await page.locator('#rule-authority + button').click();
  await page.click('.choice-menu [data-state="ok"]');
  const dialog=page.locator('dialog.risk-reason');
  await expect(dialog.locator('.primary')).toBeDisabled();
  await dialog.locator('textarea').fill('Сверены полномочия по оригиналу');
  await dialog.locator('.primary').click();
  await expect(page.locator('#status')).toHaveAttribute('data-type','continue');
  await expect(page.locator('#rule-authority')).toHaveValue('ok');
});
