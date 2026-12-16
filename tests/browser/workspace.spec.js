import {test,expect} from '@playwright/test';
test('mobile registration verifies code and permits subsequent login',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');await page.locator('.cabinet-link').click();await page.locator('#signup').click();
  await page.locator('#email').fill('new@example.org');
  await page.locator('#register-form button').click();
  await page.locator('#new-password').fill('synthetic-password-123');
  await page.locator('#otp').fill('111111');
  await page.locator('#verify-form .primary').click();
  await expect(page.locator('#message')).toContainText('не подтверждена');
  await page.locator('#otp').fill('012345');
  await page.locator('#verify-form .primary').click();
  await expect(page.locator('#identity')).toContainText('Аналитик');
  await page.locator('#logout').click();
  await page.locator('#signin').click();
  await page.locator('#username').fill('new@example.org');
  await page.locator('#password').fill('synthetic-password-123');
  await page.locator('#login-form button').click();
  await expect(page.locator('#cabinet')).toBeVisible();
});
async function login(page,name='reviewer'){
  await page.getByLabel('Почта или логин',{exact:true}).fill(name);
  await page.getByLabel('Пароль',{exact:true}).fill('test-password-long-123');
  await page.getByRole('button',{name:'Войти',exact:true}).click();
  await expect(page.locator('#cabinet')).toBeVisible();
}
async function create(page,title){
  await page.locator('#case-title').fill(title);
  await page.getByRole('button',{name:'Создать карточку',exact:true}).click();
  await expect(page.locator('#current-title')).toHaveText(title);
  await expect(page.locator('#refresh')).toBeEnabled();
}
test('full workflow persists, requires recheck and exports a report',async({page})=>{
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('/');await page.locator('.cabinet-link').click();await login(page);await create(page,'Учебная сделка E2E');
  await page.click('[data-key=all]');
  const selects=page.locator('#workspace-rules select');
  for(const select of await selects.all())await select.selectOption('ok');
  await page.getByRole('button',{name:'Сохранить отметки',exact:true}).click();
  await expect(page.locator('#outcome')).toHaveText('Можно продолжить');
  await page.click('[data-key=report]');
  await page.locator('#reason').fill('Сведения сопоставлены специалистом на учебном примере');
  await page.getByRole('button',{name:'Зафиксировать решение',exact:true}).click();
  await expect(page.locator('#saved-decision')).toContainText('Сведения сопоставлены');
  await page.reload();await page.locator('#case-list').selectOption({label:'Учебная сделка E2E'});
  await expect(page.locator('#saved-decision')).toContainText('Сведения сопоставлены');
  await page.locator('[data-phase="1"]').click();
  await expect(page.locator('#outcome')).toHaveText('Можно продолжить');
  await page.locator('#stage-info button').first().click();
  await page.locator('.confirm-change button').last().click();
  await expect(page.locator('#outcome')).toHaveText('Недостаточно данных');
  await page.locator('[data-phase="0"]').click();
  await expect(page.locator('#outcome')).toHaveText('Недостаточно данных');
  await page.click('[data-key=report]');
  const download=page.waitForEvent('download');await page.locator('#report').click();
  expect((await download).suggestedFilename()).toBe('kontur-report.json');
  await page.click('[data-key=files]');
  await page.locator('#document').setInputFiles({name:'example.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.4\nSynthetic\n%%EOF')});
  await page.getByRole('button',{name:'Загрузить документ',exact:true}).click();
  await expect(page.locator('#documents')).toContainText('example.pdf');
  await expect(page.locator('#audit-valid')).toContainText('подтверждена');
  expect(errors).toEqual([]);
});
test('expired session clears previous account card before another login',async({page,context})=>{
  await page.goto('/');await page.locator('.cabinet-link').click();await login(page,'analyst');await create(page,'Частная карточка аналитика');
  await context.clearCookies();await page.getByRole('button',{name:'Обновить',exact:true}).click();
  await expect(page.locator('#login-panel')).toBeVisible();await login(page,'other');
  await expect(page.locator('#case-content')).toBeHidden();
  await expect(page.locator('#current-title')).toHaveText('');
});
test('editing is locked while save is pending',async({page})=>{
  await page.goto('/');await page.locator('.cabinet-link').click();await login(page);await create(page,'Проверка сохранения');
  await page.click('[data-key=owner]');
  await page.locator('#check-authority').selectOption('risk');
  let release;const hold=new Promise(resolve=>release=resolve);
  await page.route('**/api/cases/*',async route=>{if(route.request().method()==='PUT')await hold;await route.continue();});
  await page.getByRole('button',{name:'Сохранить отметки',exact:true}).click();
  try{await expect(page.locator('#check-authority')).toBeDisabled();}finally{release();}
  await expect(page.locator('#outcome')).toHaveText('Рекомендуется пауза');
});
test('mobile layout fits the viewport',async({page})=>{
  await page.setViewportSize({width:390,height:844});await page.goto('/');await page.locator('.cabinet-link').click();await login(page);await create(page,'Мобильная карточка');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('mobile taps open both forms and reset persists without a dialog',async({browser,baseURL})=>{
  const page=await browser.newPage({baseURL,hasTouch:true,isMobile:true,viewport:{width:360,height:800}});
  try {
    await page.goto('/');
    await page.selectOption('#scenario','typical');
    await page.tap('#load');
    const dialogs=[];
    page.on('dialog',async dialog=>{dialogs.push(dialog.message());await dialog.dismiss();});
    await page.tap('#clear');
    expect(dialogs).toEqual([]);
    await page.reload();
    await expect(page.locator('#rules select').first()).toHaveValue('unknown');
    for(const form of ['#register-form','#login-form']){
      await page.tap('.cabinet-link');
      if(form==='#register-form')await page.tap('#signup');
      await expect(page.locator(form+' button')).toBeEnabled();
      await expect(page.locator(form)).toBeVisible();
      await page.tap('.back-home');
    }
  } finally {await page.close();}
});

test('menu selection and history survive reset and reload',async({page})=>{
  await page.goto('/');
  await page.locator('.choice-button').first().click();
  await page.locator('.choice-menu [data-state=risk]').click();
  await expect(page.locator('.choice-button').first()).toHaveAttribute('data-state','risk');
  await page.click('#clear');
  await page.waitForFunction(()=>!!JSON.parse(localStorage.getItem('kontur-demo-v1'))?.encrypted);
  await page.reload();
  await page.click('.jump summary');
  await page.click('.jump a[href="#journal"]');
  await expect(page.locator('#journal-list .deal-row')).toHaveCount(1);
  await expect(page.locator('#journal-list')).not.toContainText(/До подписания|Есть сигнал|\d+:\d+|из 21/);
  await page.click('#erase-history');
  await page.locator('.confirm-change button').last().click();
  await expect(page.locator('#journal-count')).toHaveText('(0)');
});

test('accessible theme and listing examples',async({page})=>{
  await page.goto('/');
  await page.click('.vision');
  await expect(page.locator('html')).toHaveClass(/contrast/);
  for(const width of [320,390,768,1024,1440]){
    await page.setViewportSize({width,height:850});
    expect(await page.locator('.stage-bar strong').first().evaluate(el=>el.offsetHeight<=parseFloat(getComputedStyle(el).lineHeight)*2)).toBeTruthy();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  }
  for(const [id,result] of [['mortgage','review'],['fraction','review'],['gift','incomplete']]){
    await page.selectOption('#scenario',id);
    await page.click('#load');
    if(id!=='mortgage')await page.locator('.confirm-change button').last().click();
    await expect(page.locator('#status')).toHaveAttribute('data-type',result);
    await expect(page.locator('#example-note a')).toBeVisible();
    await expect(page.locator('#advisor strong')).toBeVisible();
  }
  await page.goto('/cabinet');
  await expect(page.locator('.vision')).toHaveAttribute('aria-pressed','true');
  await expect(page.locator('#message')).toBeEmpty();
  await page.click('.vision');
  await expect(page.locator('html')).not.toHaveClass(/contrast/);
});

test('synthetic scans produce a source-linked report on mobile',async({page})=>{
  test.setTimeout(90000);
  await page.setViewportSize({width:390,height:844});
  await page.goto('/cabinet');
  await login(page);
  await create(page,'Учебная сверка документов');
  await page.click('[data-key=files]');
  for(const file of ['extract.png','deal.pdf']){
    await page.click('[data-key=files]');
  await page.locator('#document').setInputFiles('tests/samples/'+file);
    await page.locator('#upload-form button').click();
    await expect(page.locator('#documents')).toContainText(file,{timeout:35000});
  }
  await expect(page.locator('#expert')).toContainText('Кадастровый номер · значения расходятся');
  await expect(page.locator('#expert')).toContainText('Площадь, м² · значения расходятся');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  const download=page.waitForEvent('download');
  await page.click('[data-key=report]');
  await page.locator('#report-text').click();
  const fs=await import('node:fs/promises');
  const text=await fs.readFile(await (await download).path(),'utf8');
  if(process.env.KONTUR_SAMPLE_EXPORT)await fs.writeFile(process.env.KONTUR_SAMPLE_EXPORT,text);
  expect(text).toContain('deal.pdf, стр. 1 (OCR)');
  expect(text).toContain('77:01:0000000:1234');
  expect(text).toContain('значения расходятся');
  await page.locator('#logout').click();
  await expect(page.locator('#expert')).toBeEmpty();
});
