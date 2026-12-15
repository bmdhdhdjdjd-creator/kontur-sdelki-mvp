import {test,expect} from '@playwright/test';

test('mobile installation from cabinet caches only public pages',async({page,context})=>{
  await page.setViewportSize({width:360,height:800});
  await page.goto('/cabinet');
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('href','./app.webmanifest');
  await page.evaluate(async()=>{await navigator.serviceWorker.ready});
  await page.reload();
  await expect(page.locator('#login-panel')).toBeVisible();
  const paths=await page.evaluate(async()=>{
    const names=(await caches.keys()).filter(k=>k.startsWith('kontur-public-'));
    return (await (await caches.open(names[0])).keys()).map(r=>new URL(r.url).pathname);
  });
  expect(paths).toContain('/pwa.js');
  expect(paths.some(p=>/^\/(api|cabinet|workspace)/.test(p))).toBe(false);
  await context.setOffline(true);
  for(const path of ['/','/news.html']){
    await page.goto(path);
    await expect(page.locator('h1').first()).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  }
});

test('FAQ, footer links and registration navigation',async({page})=>{
  await page.setViewportSize({width:360,height:800});
  await page.goto('/');
  await page.locator('.site-bottom a[href="#faq"]').click();
  await page.locator('#faq summary').last().click();
  await expect(page.locator('#faq details').last().locator('p')).toBeVisible();
  await page.locator('.site-bottom a[href="#journal"]').click();
  await expect(page.locator('#journal-list')).toBeVisible();
  await page.locator('.start-action').click();
  await expect(page.locator('#login-form')).toBeVisible();
});
