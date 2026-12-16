import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';
import {join} from 'node:path';

const scenarios=[
  ['Разные реквизиты квартиры','reviewer',['extract.png','deal.pdf'],[]],
  ['Изменение реквизитов перед оплатой','analyst',['same.jpg'],['recipient','lastchange']],
  ['Продажа через представителя','other',[],['authority','contact']]
];
test.skip(!process.env.KONTUR_GGUF,'Requires local inference weights');
for(const [title,user,files,flags] of scenarios){
  test(title,async({page})=>{
    test.setTimeout(140000);page.setDefaultTimeout(15000);
    await page.setViewportSize({width:390,height:844});
    await page.goto('/cabinet');
    await page.locator('#username').fill(user);
    await page.locator('#password').fill('test-password-long-123');
    await page.locator('#login-form button').click();
    await page.locator('#case-title').fill('Учебный пример · '+title);
    await page.locator('#new-case button').click();
    await expect(page.locator('#generate')).toBeEnabled();
    await page.click('[data-key=files]');
    for(const name of files){
      await page.locator('#document').setInputFiles('tests/samples/'+name);
      await page.locator('#upload-form button').click();
      await expect(page.locator('#documents')).toContainText(name,{timeout:35000});
    }
    if(files.length===2){
      await expect(page.locator('#compare .diff').first()).toBeVisible();
      if(process.env.SHOTS){
        for(const width of [1440,390]){
          await page.setViewportSize({width,height:900});
          await page.locator('#compare').evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));
          await page.screenshot({path:'.venv/'+process.env.SHOTS+'/compare'+width+'.png',animations:'disabled'});
        }
      }
      await page.locator('#compare details').first().locator('summary').click();
      await page.locator('#compare form select').first().selectOption('Номер документа');
      await page.locator('#compare form').first().locator('input[type=text]').first().fill('УЧ-123');
      await page.locator('#compare form').first().locator('input[type=text]').last().fill('Проверено по учебному файлу');
      await page.locator('#compare form button').first().click();
      await expect(page.locator('#compare')).toContainText('История исправлений');
    }
    await page.click('[data-key=all]');
    if(flags.includes('recipient')){
      for(const phase of [1,2]){
        for(const item of await page.locator('#workspace-rules select').all())await item.selectOption('ok');
        await page.click('#save-checks');
        await expect(page.locator('#outcome')).toHaveText('Можно продолжить');
        await page.click('[data-phase="'+phase+'"]');
        await page.locator('#stage-info button').first().click();
        await page.locator('.confirm-change button').last().click();
        await expect(page.locator('#outcome')).toHaveText('Недостаточно данных');
      }
    }
    for(const flag of flags)await page.locator('#check-'+flag).selectOption('risk');
    if(flags.length)await page.locator('#save-checks').click();
    await page.click('[data-key=report]');
    await page.locator('#generate').click();
    await expect(page.locator('#model-draft strong')).toContainText('Qwen3',{timeout:90000});
    const body=await page.locator('#model-draft p').innerText();
    await expect(page.locator('#metrics strong').last()).not.toHaveText('0');
    expect(body.length).toBeGreaterThan(50);
    const pending=page.waitForEvent('download');
    await page.locator('#report-text').click();
    const file=await pending;
    expect(await readFile(await file.path(),'utf8')).toContain(body);
    if(process.env.KONTUR_EXAMPLES){
      await file.saveAs(join(process.env.KONTUR_EXAMPLES,title+'.txt'));
      for(const [id,ext] of [['pdf','pdf'],['docx','docx'],['report','json']]){
        const pending=page.waitForEvent('download');
        await page.locator('#'+id).click();
        await (await pending).saveAs(join(process.env.KONTUR_EXAMPLES,title+'.'+ext));
      }
    }
    await page.locator('#refresh').click();
    await expect(page.locator('#model-draft p')).toHaveText(body);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
  });
}
