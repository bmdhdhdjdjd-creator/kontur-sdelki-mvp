import {test,expect} from '@playwright/test';

test('profile, linked history, navigation, analytics and responsive views',async({page:p})=>{
  test.setTimeout(125000);
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.setDefaultTimeout(9500);
  async function capture(name,selector=''){
    for(const width of [1440,390]){
      await p.setViewportSize({width,height:900});
      await p.evaluate(()=>scrollTo(0,0));
      if(selector)await p.locator(selector).evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));
      await p.waitForTimeout(270);
      expect(await p.evaluate(()=>document.documentElement.scrollWidth),name).toBeLessThanOrEqual(width);
      if(process.env.SHOTS)await p.screenshot({path:'.venv/'+process.env.SHOTS+'/'+name+width+'.png',fullPage:!selector,animations:'disabled'});
    }
  }
  await p.goto('/');await capture('home');
  await p.goto('/news.html');await capture('news');
  await p.goto('/cabinet');await capture('login');
  await p.click('#signup');await capture('signup');
  await p.click('#signin');await p.fill('#username','other');
  await p.fill('#password','test-password-long-123');
  await p.click('#login-form button');await p.waitForSelector('#cabinet');
  await capture('dashboard');
  await p.fill('#case-title','Учебная сделка · Ясенево');
  await p.click('#new-case button');await p.waitForSelector('#current-title');
  await p.click('[data-key=profile]');
  for(const [name,value] of Object.entries({address:'Москва, учебный квартал, д. 7',area:'46.2',price:'14500000',seller:'Продавец А',buyer:'Покупатель Б',recipient:'Продавец А',comparables:'14000000,14400000,15000000',source:'Вымышленный договор № 7'})){
    await p.fill('#profile [name='+name+']',value);
  }
  await p.click('#profile button');
  await expect(p.locator('#revision')).toContainText('версия 1');
  await p.click('[data-key=timeline]');
  await p.fill('#timeline [name=date]','2020-06-01');
  await p.fill('#timeline [name=source]','Учебная выписка');
  await p.click('#timeline form button');
  await expect(p.locator('#timeline summary')).toContainText('2020-06-01');
  await p.click('[data-key=overview]');
  await expect(p.locator('#overview')).toContainText('учебный квартал');
  await expect(p.locator('#overview')).toContainText('Медиана');
  await capture('case');
  await p.click('[data-key=owner]');
  await p.selectOption('#check-authority','risk');await p.click('#save-checks');
  await expect(p.locator('#outcome')).toContainText('пауза');
  await p.click('[data-key=why]');
  await capture('risk','#why');
  await p.click('#rail-toggle');await p.click('#rail button:nth-child(9)');
  await capture('analytics','#analytics');
  await p.click('.theme-switch');await expect(p.locator('html')).toHaveClass(/dark/);
  await capture('dark','#analytics');
  await p.click('.vision');
  for(const width of [320,390,768,1024,1440]){
    await p.setViewportSize({width,height:850});
    expect(await p.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
  expect(errors).toEqual([]);
});
